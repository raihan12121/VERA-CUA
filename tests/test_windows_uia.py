from __future__ import annotations

import unittest
from unittest.mock import patch

from vera_cua.windows_uia import WindowSummary, WindowsUIAError, WindowsWindowSession


class FakeRect:
    left = 10
    top = 20

    def width(self) -> int:
        return 300

    def height(self) -> int:
        return 40


class FakeElement:
    def __init__(self, is_password: bool | None = False) -> None:
        self._is_password = is_password
        self.value_reads = 0

    @property
    def CurrentIsPassword(self) -> bool:
        if self._is_password is None:
            raise RuntimeError("CurrentIsPassword is unavailable")
        return self._is_password

    def GetCurrentPropertyValue(self, property_id: int) -> bool:
        self.assert_password_property_id = property_id
        if self._is_password is None:
            raise RuntimeError("property unavailable")
        return self._is_password


class FakeInfo:
    def __init__(
        self,
        *,
        process_id: int,
        control_type: str = "Window",
        name: str = "Target",
        automation_id: str = "",
        is_password: bool | None = False,
    ) -> None:
        self.process_id = process_id
        self.control_type = control_type
        self.name = name
        self.automation_id = automation_id
        self.element = FakeElement(is_password)


class FakeWrapper:
    def __init__(
        self,
        *,
        handle: int = 42,
        process_id: int = 1234,
        title: str = "Target",
        control_type: str = "Window",
        name: str = "Target",
        automation_id: str = "",
        value: str = "",
        is_password: bool | None = False,
        children=(),
    ) -> None:
        self.handle = handle
        self.title = title
        self.element_info = FakeInfo(
            process_id=process_id,
            control_type=control_type,
            name=name,
            automation_id=automation_id,
            is_password=is_password,
        )
        self.value = value
        self._children = children
        self.focus_count = 0
        self.capture_count = 0
        self.minimized = False
        self.hidden = False

    def window_text(self) -> str:
        return self.title

    def is_visible(self) -> bool:
        return not self.hidden

    def is_minimized(self) -> bool:
        return self.minimized

    def is_enabled(self) -> bool:
        return True

    def rectangle(self) -> FakeRect:
        return FakeRect()

    def iter_children(self):
        yield from self._children

    def get_value(self) -> str:
        self.element_info.element.value_reads += 1
        return self.value

    def set_focus(self) -> None:
        self.focus_count += 1

    def capture_as_image(self):
        self.capture_count += 1
        return None


class FakeWindowSpecification:
    def __init__(self, wrapper: FakeWrapper) -> None:
        self.wrapper = wrapper

    def wrapper_object(self) -> FakeWrapper:
        return self.wrapper


class FakeDesktop:
    def __init__(self, wrapper: FakeWrapper) -> None:
        self.wrapper = wrapper

    def window(self, *, handle: int) -> FakeWindowSpecification:
        if handle != self.wrapper.handle:
            raise LookupError("window not found")
        return FakeWindowSpecification(self.wrapper)


class WindowsWindowSessionTests(unittest.TestCase):
    def make_session(
        self,
        wrapper: FakeWrapper,
        *,
        target: WindowSummary | None = None,
        max_controls: int = 120,
    ) -> WindowsWindowSession:
        selected = target or WindowSummary(wrapper.title, wrapper.handle, 1234)
        with patch("vera_cua.windows_uia._desktop_type", return_value=lambda **_: FakeDesktop(wrapper)):
            session = WindowsWindowSession(selected, max_controls=max_controls)
        session._get_native_window_state = lambda _: (
            True,
            not wrapper.hidden,
            wrapper.minimized,
        )
        return session

    def test_observation_is_read_only_and_screenshot_is_opt_in(self) -> None:
        window = FakeWrapper()
        session = self.make_session(window)

        observed = session.observe()

        self.assertIsNone(observed["screenshot"])
        self.assertEqual(window.focus_count, 0)
        self.assertEqual(window.capture_count, 0)

    def test_selection_uses_handle_and_process_identity_not_title(self) -> None:
        window = FakeWrapper(handle=77, title="Renamed since selection")
        session = self.make_session(
            window,
            target=WindowSummary("Duplicate title", 77, 1234),
        )

        observed = session.observe()

        self.assertIn("Renamed since selection", observed["accessibility_text"])
        self.assertEqual(session.handle, 77)

    def test_process_change_invalidates_selected_window(self) -> None:
        window = FakeWrapper(process_id=1234)
        session = self.make_session(
            window,
            target=WindowSummary("Target", 42, 9999),
        )

        with self.assertRaisesRegex(WindowsUIAError, "identity changed"):
            session.observe()

    def test_minimized_window_must_be_restored_before_observation(self) -> None:
        window = FakeWrapper()
        window.minimized = True
        session = self.make_session(window)

        with self.assertRaisesRegex(WindowsUIAError, "minimized"):
            session.observe()

    def test_hidden_window_must_be_shown_before_observation(self) -> None:
        window = FakeWrapper()
        window.hidden = True
        session = self.make_session(window)

        with self.assertRaisesRegex(WindowsUIAError, "no longer visible"):
            session.observe()

    def test_password_value_is_redacted_before_reading(self) -> None:
        password = FakeWrapper(
            control_type="Edit",
            name="Password",
            automation_id="passwordInput",
            value="do-not-leak-this",
            is_password=True,
            children=(),
        )
        window = FakeWrapper(children=[password])
        session = self.make_session(window)

        observed = session.observe()

        self.assertNotIn("do-not-leak-this", observed["accessibility_text"])
        self.assertIn("[redacted]", observed["accessibility_text"])
        password_control = next(control for control in observed["controls"] if control["sensitive"])
        self.assertEqual(password_control["name"], "[redacted]")
        self.assertEqual(password.element_info.element.value_reads, 0)
        with self.assertRaisesRegex(WindowsUIAError, "sensitive controls"):
            session.control(password_control["ref"])

    def test_unknown_password_property_fails_closed_for_editable_controls(self) -> None:
        edit = FakeWrapper(
            control_type="Edit",
            name="Message",
            value="private draft text",
            is_password=None,
        )
        session = self.make_session(FakeWrapper(children=[edit]))

        observed = session.observe()

        self.assertNotIn("private draft text", observed["accessibility_text"])
        self.assertEqual(edit.element_info.element.value_reads, 0)

    def test_known_non_password_edit_value_can_be_read(self) -> None:
        edit = FakeWrapper(
            control_type="Edit",
            name="Message",
            value="safe fixture text",
            is_password=False,
        )
        session = self.make_session(FakeWrapper(children=[edit]))

        observed = session.observe()

        self.assertIn("safe fixture text", observed["accessibility_text"])
        self.assertEqual(edit.element_info.element.value_reads, 1)

    def test_tree_walk_is_lazy_and_node_bounded(self) -> None:
        yielded = 0

        def many_children():
            nonlocal yielded
            for index in range(10000):
                yielded += 1
                yield FakeWrapper(control_type="Text", name=f"item-{index}")

        window = FakeWrapper(children=many_children())
        session = self.make_session(window, max_controls=4)

        observed = session.observe()

        self.assertLessEqual(yielded, 3)
        self.assertLessEqual(len(observed["controls"]), 4)
        self.assertIn("observation truncated", observed["accessibility_text"])

    def test_observation_text_is_bounded_by_utf8_bytes(self) -> None:
        from vera_cua.windows_uia import MAX_OBSERVATION_BYTES

        edits = [
            FakeWrapper(
                control_type="Edit",
                name=f"field-{index}",
                value="x" * 1200,
                is_password=False,
            )
            for index in range(100)
        ]
        session = self.make_session(FakeWrapper(children=edits))

        observed = session.observe()

        self.assertLessEqual(
            len(observed["accessibility_text"].encode("utf-8")),
            MAX_OBSERVATION_BYTES,
        )
        self.assertIn("observation truncated", observed["accessibility_text"])

    def test_sensitive_name_redacts_non_editable_control_text(self) -> None:
        label = FakeWrapper(
            control_type="Text",
            name="Credit card number: 4111111111111111",
            value="4111111111111111",
        )
        session = self.make_session(FakeWrapper(children=[label]))

        observed = session.observe()

        self.assertNotIn("4111111111111111", observed["accessibility_text"])
        self.assertNotIn("Credit card number", observed["accessibility_text"])


if __name__ == "__main__":
    unittest.main()
