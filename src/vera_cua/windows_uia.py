"""Native Windows UI Automation and screenshot adapter."""

from __future__ import annotations

import base64
from dataclasses import dataclass
from io import BytesIO
import os
from typing import Any
from uuid import uuid4

MAX_VISIBLE_WINDOWS = 100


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


def list_visible_windows() -> list[WindowSummary]:
    """List titled, visible top-level windows without capturing their contents."""
    desktop = _desktop_type()(backend="uia")
    summaries: list[WindowSummary] = []
    for wrapper in desktop.windows(visible_only=True):
        if len(summaries) >= MAX_VISIBLE_WINDOWS:
            break
        try:
            title = str(wrapper.window_text() or "").strip()
            if not title:
                continue
            process_id = int(wrapper.element_info.process_id)
            summaries.append(WindowSummary(title, int(wrapper.handle), process_id))
        except Exception:
            continue
    return summaries


class WindowsWindowSession:
    """Read and act inside one exact, user-selected top-level window."""

    editable_control_types = frozenset({"Edit", "Document"})

    def __init__(self, window_title: str, *, max_controls: int = 120) -> None:
        if not window_title.strip():
            raise ValueError("window_title must be non-empty")
        if max_controls < 1:
            raise ValueError("max_controls must be positive")
        self.window_title = window_title.strip()
        self.max_controls = max_controls
        self._desktop = _desktop_type()(backend="uia")
        matches = [
            wrapper
            for wrapper in self._desktop.windows(visible_only=True)
            if str(wrapper.window_text() or "").strip().casefold() == self.window_title.casefold()
        ]
        if len(matches) != 1:
            raise WindowsUIAError(
                f"Expected one visible window titled {self.window_title!r}; found {len(matches)}."
            )
        self.handle = int(matches[0].handle)
        self.process_id = int(matches[0].element_info.process_id)
        self._refs: dict[str, Any] = {}
        self._metadata: dict[str, dict[str, Any]] = {}
        self.latest_observation_id: str | None = None
        self.latest_accessibility_text = ""

    def observe(self, *, include_screenshot: bool = True) -> dict[str, Any]:
        window = self._get_window()
        self._refs = {}
        self._metadata = {}
        lines: list[str] = [f"Target window: {self.window_title}"]
        controls: list[dict[str, Any]] = []
        try:
            wrappers = [window, *window.descendants()]
        except Exception as exc:
            raise WindowsUIAError("Could not read the selected window's UI Automation tree.") from exc

        for wrapper in wrappers:
            if len(controls) >= self.max_controls:
                lines.append(f"[tree capped at {self.max_controls} controls]")
                break
            if not self._visible(wrapper):
                continue
            info = getattr(wrapper, "element_info", None)
            control_type = self._safe(lambda: str(info.control_type or "Unknown"), "Unknown")
            name = self._safe(lambda: str(info.name or ""), "")[:240]
            if not name:
                name = self._safe(lambda: str(wrapper.window_text() or ""), "")[:240]
            automation_id = self._safe(lambda: str(info.automation_id or ""), "")[:120]
            enabled = self._safe(lambda: bool(wrapper.is_enabled()), False)
            bounds = self._bounds(wrapper)
            ref = f"c{len(controls) + 1}"
            value = self._value(wrapper, control_type)[:1200]
            metadata = {
                "ref": ref,
                "control_type": control_type,
                "name": name,
                "automation_id": automation_id,
                "enabled": enabled,
                "bounds": bounds,
                "value": value,
            }
            controls.append(metadata)
            self._refs[ref] = wrapper
            self._metadata[ref] = metadata
            description = f"[{ref}] {control_type} name={name!r}"
            if automation_id:
                description += f" automation_id={automation_id!r}"
            description += f" enabled={enabled} bounds={bounds}"
            if value:
                description += f" value={value!r}"
            lines.append(description)

        self.latest_observation_id = f"winobs-{uuid4()}"
        self.latest_accessibility_text = "\n".join(lines)
        observation: dict[str, Any] = {
            "observation_id": self.latest_observation_id,
            "accessibility_text": self.latest_accessibility_text,
            "controls": controls,
            "screenshot": self._capture_screenshot(window) if include_screenshot else None,
        }
        return observation

    def control(self, element_ref: str) -> tuple[Any, dict[str, Any]]:
        wrapper = self._refs.get(element_ref)
        metadata = self._metadata.get(element_ref)
        if wrapper is None or metadata is None or self.latest_observation_id is None:
            raise WindowsUIAError("The control ref is stale; observe the selected window again.")
        if not metadata["enabled"] or not self._visible(wrapper):
            raise WindowsUIAError("The selected control is disabled or no longer visible.")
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
            window = self._desktop.window(handle=self.handle).find()
            if not window.is_visible():
                raise WindowsUIAError("The selected window is no longer visible.")
            window.set_focus()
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
            image.thumbnail((1600, 1000), Image.Resampling.LANCZOS)
            buffer = BytesIO()
            image.convert("RGB").save(buffer, format="JPEG", quality=82, optimize=True)
            encoded = base64.b64encode(buffer.getvalue()).decode("ascii")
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
    def _bounds(cls, wrapper: Any) -> str:
        rect = cls._safe(lambda: wrapper.rectangle(), None)
        if rect is None:
            return "unknown"
        return f"{rect.left},{rect.top},{rect.width()},{rect.height()}"
