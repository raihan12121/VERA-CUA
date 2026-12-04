"""Native Windows UI Automation and screenshot adapter."""

from __future__ import annotations

import base64
from collections import deque
from dataclasses import dataclass
from io import BytesIO
import os
from typing import Any
from uuid import uuid4

MAX_VISIBLE_WINDOWS = 100
MAX_TREE_DEPTH = 8
MAX_OBSERVATION_BYTES = 64 * 1024
MAX_SCREENSHOT_BYTES = 512 * 1024
MAX_CONTROL_NAME_BYTES = 240
MAX_AUTOMATION_ID_BYTES = 120
MAX_CONTROL_VALUE_BYTES = 1200
UIA_IS_PASSWORD_PROPERTY_ID = 30019
_SENSITIVE_HINTS = (
    "password", "passcode", "credential", "secret", "token", "auth",
    "one-time code", "otp", "security code", "social security", "ssn",
    "credit card", "card number", "cvv", "cvc", "pin", "email", "phone",
    "address", "bank", "account number", "date of birth", "dob", "tax id",
)


class WindowsUIAError(RuntimeError):
    """A target window or UI Automation operation could not be completed."""


@dataclass(frozen=True, slots=True)
class WindowSummary:
    title: str
    handle: int
    process_id: int | None


def _desktop_type() -> Any:
    if os.name != "nt":
        raise OSError("The Windows CUA backend must run on Windows.")
    try:
        from pywinauto import Desktop
    except ImportError as exc:
        raise RuntimeError(
            "Install the Windows CUA dependencies with scripts\\setup-windows-cua.ps1."
        ) from exc
    return Desktop


def _native_window_state(handle: int) -> tuple[bool, bool, bool]:
    """Return whether an HWND exists, is visible, and is minimized."""
    try:
        import win32gui
    except ImportError as exc:
        raise RuntimeError("pywin32 is required for Windows window identity checks.") from exc
    return (
        bool(win32gui.IsWindow(handle)),
        bool(win32gui.IsWindowVisible(handle)),
        bool(win32gui.IsIconic(handle)),
    )


def list_visible_windows() -> list[WindowSummary]:
    """List titled, visible top-level windows without capturing their contents."""
    try:
        import win32gui
        import win32process
    except ImportError as exc:
        raise RuntimeError("pywin32 is required for Windows window discovery.") from exc

    summaries: list[WindowSummary] = []
    seen: set[tuple[int, int | None]] = set()

    def collect_window(handle: int, _: int) -> None:
        if len(summaries) >= MAX_VISIBLE_WINDOWS:
            return
        try:
            if not win32gui.IsWindow(handle) or not win32gui.IsWindowVisible(handle) or win32gui.IsIconic(handle):
                return
            title = str(win32gui.GetWindowText(handle) or "").strip()
            if not title:
                return
            _, process_id_value = win32process.GetWindowThreadProcessId(handle)
            process_id_value = int(process_id_value)
            process_id = process_id_value if process_id_value > 0 else None
            identity = (handle, process_id)
            if identity in seen:
                return
            seen.add(identity)
            summaries.append(WindowSummary(title, handle, process_id))
        except Exception:
            return

    win32gui.EnumWindows(collect_window, 0)
    return summaries


class WindowsWindowSession:
    """Read and act inside one exact, user-selected top-level window."""

    editable_control_types = frozenset({"Edit", "Document"})

    def __init__(self, target: WindowSummary, *, max_controls: int = 120) -> None:
        if not isinstance(target, WindowSummary):
            raise TypeError("target must be a WindowSummary selected from the visible window list")
        if target.handle <= 0:
            raise ValueError("target.handle must be positive")
        if target.process_id is None or target.process_id <= 0:
            raise ValueError("target.process_id must be a known positive process ID")
        if max_controls < 1:
            raise ValueError("max_controls must be positive")
        if max_controls > 500:
            raise ValueError("max_controls cannot exceed 500")
        self.window_title = target.title.strip() or "Selected window"
        self.handle = target.handle
        self.process_id = target.process_id
        self.max_controls = max_controls
        self._desktop = _desktop_type()(backend="uia")
        self._get_native_window_state = _native_window_state
        self._refs: dict[str, Any] = {}
        self._metadata: dict[str, dict[str, Any]] = {}
        self.latest_observation_id: str | None = None
        self.latest_accessibility_text = ""

    def observe(self, *, include_screenshot: bool = False) -> dict[str, Any]:
        window = self._get_window()
        self._refs = {}
        self._metadata = {}
        current_title = self._safe(lambda: str(window.window_text() or "").strip(), "")
        title = _bounded_text(current_title or self.window_title, MAX_CONTROL_NAME_BYTES)
        lines: list[str] = [f"Target window: {title}"]
        controls: list[dict[str, Any]] = []
        queue: deque[tuple[Any, int]] = deque([(window, 0)])
        visited = 0
        truncated = False
        text_bytes = len((lines[0] + "\n").encode("utf-8"))
        while queue and visited < self.max_controls:
            wrapper, depth = queue.popleft()
            visited += 1
            if len(controls) >= self.max_controls:
                truncated = True
                break
            info = getattr(wrapper, "element_info", None)
            control_type = _bounded_text(
                self._safe(lambda: str(info.control_type or "Unknown"), "Unknown"),
                64,
            )
            name = self._safe(lambda: str(info.name or ""), "")
            if not name:
                name = self._safe(lambda: str(wrapper.window_text() or ""), "")
            automation_id = self._safe(lambda: str(info.automation_id or ""), "")
            enabled = self._safe(lambda: bool(wrapper.is_enabled()), False)
            bounds = self._bounds(wrapper)
            sensitive = self._is_sensitive(wrapper, control_type, name, automation_id)
            if sensitive:
                name = "[redacted]"
                automation_id = ""
                value = "[redacted]"
            else:
                name = _bounded_text(name, MAX_CONTROL_NAME_BYTES)
                automation_id = _bounded_text(automation_id, MAX_AUTOMATION_ID_BYTES)
                value = _bounded_text(
                    self._value(wrapper, control_type), MAX_CONTROL_VALUE_BYTES
                )

            is_visible = self._visible(wrapper)
            ref = f"c{len(controls) + 1}"
            metadata = {
                "ref": ref,
                "control_type": control_type,
                "name": name,
                "automation_id": automation_id,
                "enabled": enabled,
                "bounds": bounds,
                "value": value,
                "sensitive": sensitive,
            }
            if is_visible:
                description = f"[{ref}] {control_type} name={name!r}"
                if automation_id:
                    description += f" automation_id={automation_id!r}"
                description += f" enabled={enabled} bounds={bounds}"
                if value:
                    description += f" value={value!r}"
                line_bytes = len((description + "\n").encode("utf-8"))
                if text_bytes + line_bytes > MAX_OBSERVATION_BYTES:
                    truncated = True
                    break
                text_bytes += line_bytes
                lines.append(description)
                controls.append(metadata)
                self._refs[ref] = wrapper
                self._metadata[ref] = metadata

            if depth >= MAX_TREE_DEPTH:
                truncated = True
                continue
            try:
                child_iterator = iter(wrapper.iter_children())
                while visited + len(queue) < self.max_controls:
                    try:
                        child = next(child_iterator)
                    except StopIteration:
                        break
                    queue.append((child, depth + 1))
                else:
                    truncated = True
            except Exception:
                # A broken provider must not abort a bounded partial observation.
                truncated = True

        if queue:
            truncated = True
        if truncated:
            marker = "[observation truncated by safety limits]"
            marker_bytes = len((marker + "\n").encode("utf-8"))
            while lines and text_bytes + marker_bytes > MAX_OBSERVATION_BYTES:
                removed = lines.pop()
                text_bytes -= len((removed + "\n").encode("utf-8"))
            if text_bytes + marker_bytes <= MAX_OBSERVATION_BYTES:
                lines.append(marker)

        self.latest_observation_id = f"winobs-{uuid4()}"
        self.latest_accessibility_text = "\n".join(lines)
        observation: dict[str, Any] = {
            "observation_id": self.latest_observation_id,
            "title": title,
            "accessibility_text": self.latest_accessibility_text,
            "controls": controls,
            "screenshot": self._capture_screenshot(window) if include_screenshot else None,
        }
        return observation

    def control(self, element_ref: str) -> tuple[Any, dict[str, Any]]:
        self._get_window()
        wrapper = self._refs.get(element_ref)
        metadata = self._metadata.get(element_ref)
        if wrapper is None or metadata is None or self.latest_observation_id is None:
            raise WindowsUIAError("The control ref is stale; observe the selected window again.")
        if not metadata["enabled"] or not self._visible(wrapper):
            raise WindowsUIAError("The selected control is disabled or no longer visible.")
        if metadata.get("sensitive"):
            raise WindowsUIAError("Actions on sensitive controls are disabled in this release.")
        return wrapper, metadata

    def click_editable(self, element_ref: str) -> dict[str, Any]:
        wrapper, metadata = self.control(element_ref)
        if metadata["control_type"] not in self.editable_control_types:
            raise WindowsUIAError("This prototype only clicks editable controls in the selected window.")
        try:
            wrapper.click_input()
        except Exception as exc:
            raise WindowsUIAError("Could not click the selected editable control.") from exc
        return metadata

    def type_into(self, element_ref: str, text: str) -> dict[str, Any]:
        wrapper, metadata = self.control(element_ref)
        if metadata["control_type"] not in self.editable_control_types:
            raise WindowsUIAError("Text can only be typed into an Edit or Document control.")
        if len(text) > 4000:
            raise ValueError("A single text action is limited to 4000 characters.")
        try:
            wrapper.set_focus()
            wrapper.type_keys(text, with_spaces=True, vk_packet=True)
        except Exception as exc:
            raise WindowsUIAError("Could not type into the selected editable control.") from exc
        return metadata

    def readback_contains(self, expected_text: str) -> bool:
        self.observe(include_screenshot=False)
        if not expected_text:
            return False
        if expected_text.casefold() in self.latest_accessibility_text.casefold():
            return True
        return any(
            expected_text.casefold() in str(item.get("value", "")).casefold()
            for item in self._metadata.values()
        )

    def _get_window(self) -> Any:
        try:
            exists, is_visible, is_minimized = self._get_native_window_state(self.handle)
            if not exists:
                raise WindowsUIAError("The selected window is no longer available.")
            if not is_visible:
                raise WindowsUIAError("The selected window is no longer visible.")
            if is_minimized:
                raise WindowsUIAError("The selected window is minimized; restore it before continuing.")
            window = self._desktop.window(handle=self.handle).wrapper_object()
            current_process_id = int(window.element_info.process_id)
            if current_process_id != self.process_id:
                raise WindowsUIAError("The selected window identity changed; select it again.")
            return window
        except WindowsUIAError:
            raise
        except Exception as exc:
            raise WindowsUIAError("The selected window is no longer available.") from exc

    def _capture_screenshot(self, window: Any) -> dict[str, Any]:
        try:
            from PIL import Image
        except ImportError as exc:
            raise RuntimeError("Pillow is required for Windows screenshot capture.") from exc
        try:
            image = window.capture_as_image()
            if image is None:
                raise WindowsUIAError("The selected window returned an empty screenshot.")
            image.thumbnail((1280, 800), Image.Resampling.LANCZOS)
            encoded_bytes = b""
            while True:
                buffer = BytesIO()
                image.convert("RGB").save(buffer, format="JPEG", quality=65, optimize=True)
                encoded_bytes = buffer.getvalue()
                if len(encoded_bytes) <= MAX_SCREENSHOT_BYTES:
                    break
                width, height = image.size
                if width <= 320 or height <= 200:
                    raise WindowsUIAError("The selected window screenshot exceeds the size limit.")
                image = image.resize((max(320, width * 3 // 4), max(200, height * 3 // 4)), Image.Resampling.LANCZOS)
            encoded = base64.b64encode(encoded_bytes).decode("ascii")
        except Exception as exc:
            raise WindowsUIAError("Could not capture the selected window screenshot.") from exc
        return {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{encoded}"}}

    @staticmethod
    def _visible(wrapper: Any) -> bool:
        try:
            return bool(wrapper.is_visible())
        except Exception:
            return False

    @staticmethod
    def _safe(function: Any, default: Any) -> Any:
        try:
            return function()
        except Exception:
            return default

    @classmethod
    def _value(cls, wrapper: Any, control_type: str) -> str:
        if control_type not in cls.editable_control_types:
            return ""
        for getter in (
            lambda: wrapper.get_value(),
            lambda: wrapper.window_text(),
        ):
            value = cls._safe(getter, "")
            if value:
                return str(value)
        return ""

    @classmethod
    def _is_sensitive(
        cls, wrapper: Any, control_type: str, name: str, automation_id: str,
    ) -> bool:
        if control_type.casefold() in {"password", "passwordbox"}:
            return True
        hints = f"{name} {automation_id}".casefold()
        if any(hint in hints for hint in _SENSITIVE_HINTS):
            return True
        if control_type not in cls.editable_control_types:
            return False
        state = cls._password_state(wrapper)
        # Fail closed: if the provider cannot report IsPassword, do not read
        # potentially secret text from an editable control.
        return state is not False

    @staticmethod
    def _password_state(wrapper: Any) -> bool | None:
        info = WindowsWindowSession._safe(lambda: wrapper.element_info, None)
        exposed = WindowsWindowSession._safe(lambda: getattr(info, "is_password", None), None)
        if isinstance(exposed, bool):
            return exposed
        element = WindowsWindowSession._safe(lambda: getattr(info, "element", None), None)
        if element is None:
            return None
        try:
            return bool(element.CurrentIsPassword)
        except Exception:
            pass
        try:
            # UIA_IsPasswordPropertyId is 30019 in Microsoft's UI Automation API.
            return bool(element.GetCurrentPropertyValue(UIA_IS_PASSWORD_PROPERTY_ID))
        except Exception:
            return None

    @classmethod
    def _bounds(cls, wrapper: Any) -> str:
        rect = cls._safe(lambda: wrapper.rectangle(), None)
        if rect is None:
            return "unknown"
        return f"{rect.left},{rect.top},{rect.width()},{rect.height()}"


def _bounded_text(value: str, max_bytes: int) -> str:
    """Truncate UTF-8 without exceeding a byte-oriented IPC budget."""
    return value.encode("utf-8", errors="replace")[:max_bytes].decode("utf-8", errors="ignore")
