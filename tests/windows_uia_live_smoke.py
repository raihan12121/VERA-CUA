"""Manual Windows UIA smoke test using only synthetic native test controls.

Run from the repository root with:
    $env:PYTHONPATH = "src"
    .venv\\Scripts\\python.exe tests\\windows_uia_live_smoke.py
"""

from __future__ import annotations

import os
import threading
from uuid import uuid4

import win32api
import win32con
import win32gui

from vera_cua.windows_uia import WindowsUIAError, WindowsWindowSession, list_visible_windows


SYNTHETIC_SECRET = "SYNTHETIC_SECRET_SHOULD_NOT_APPEAR"


class NativeWindowFixture:
    def __init__(self) -> None:
        self.title = f"VERA CUA UIA Fixture {uuid4().hex[:8]}"
        self.class_name = f"VeraCuaFixture{uuid4().hex}"
        self.ready = threading.Event()
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.handles: list[int] = []
        self.target_handle = 0
        self.anchor_handle = 0
        self.error: BaseException | None = None

    def __enter__(self) -> NativeWindowFixture:
        self.thread.start()
        if not self.ready.wait(timeout=10):
            raise TimeoutError("Native UIA fixture did not start.")
        if self.error:
            raise RuntimeError("Native UIA fixture could not start.") from self.error
        return self

    def __exit__(self, *_: object) -> None:
        for handle in (self.target_handle, self.anchor_handle):
            if handle and win32gui.IsWindow(handle):
                win32gui.PostMessage(handle, win32con.WM_CLOSE, 0, 0)
        self.thread.join(timeout=5)
        for handle in self.handles:
            if win32gui.IsWindow(handle):
                win32gui.PostMessage(handle, win32con.WM_CLOSE, 0, 0)

    def _window_proc(self, hwnd: int, message: int, wparam: int, lparam: int) -> int:
        if message == win32con.WM_CLOSE:
            win32gui.DestroyWindow(hwnd)
            return 0
        if message == win32con.WM_DESTROY:
            remaining: list[int] = []
            win32gui.EnumThreadWindows(
                win32api.GetCurrentThreadId(),
                lambda handle, _: remaining.append(handle),
                None,
            )
            if not remaining:
                win32gui.PostQuitMessage(0)
            return 0
        return win32gui.DefWindowProc(hwnd, message, wparam, lparam)

    def _make_window(self, instance: int, title: str) -> int:
        return win32gui.CreateWindow(
            self.class_name,
            title,
            win32con.WS_OVERLAPPEDWINDOW | win32con.WS_VISIBLE,
            180,
            180,
            620,
            300,
            0,
            0,
            instance,
            None,
        )

    def _run(self) -> None:
        try:
            instance = win32gui.GetModuleHandle(None)
            window_class = win32gui.WNDCLASS()
            window_class.hInstance = instance
            window_class.lpszClassName = self.class_name
            window_class.lpfnWndProc = self._window_proc
            win32gui.RegisterClass(window_class)

            self.target_handle = self._make_window(instance, self.title)
            self.handles.append(self.target_handle)
            win32gui.CreateWindow(
                "STATIC", "Message", win32con.WS_CHILD | win32con.WS_VISIBLE,
                20, 25, 120, 24, self.target_handle, 101, instance, None,
            )
            win32gui.CreateWindowEx(
                0x200, "EDIT", "SAFE_UIA_FIXTURE_VALUE",
                win32con.WS_CHILD | win32con.WS_VISIBLE | win32con.ES_AUTOHSCROLL,
                20, 55, 400, 28, self.target_handle, 102, instance, None,
            )
            win32gui.CreateWindow(
                "STATIC", "Password", win32con.WS_CHILD | win32con.WS_VISIBLE,
                20, 100, 120, 24, self.target_handle, 103, instance, None,
            )
            win32gui.CreateWindowEx(
                0x200, "EDIT", SYNTHETIC_SECRET,
                win32con.WS_CHILD | win32con.WS_VISIBLE | win32con.ES_PASSWORD | win32con.ES_AUTOHSCROLL,
                20, 130, 400, 28, self.target_handle, 104, instance, None,
            )
            self.anchor_handle = self._make_window(instance, self.title)
            self.handles.append(self.anchor_handle)
            win32gui.UpdateWindow(self.target_handle)
            win32gui.UpdateWindow(self.anchor_handle)
            win32gui.SetForegroundWindow(self.anchor_handle)
        except BaseException as exc:
            self.error = exc
            self.ready.set()
            return
        self.ready.set()
        win32gui.PumpMessages()


def run() -> None:
    if os.name != "nt":
        raise SystemExit("This smoke test requires an interactive Windows desktop.")

    with NativeWindowFixture() as fixture:
        candidates = [window for window in list_visible_windows() if window.title == fixture.title]
        if len(candidates) != 2:
            raise AssertionError("Expected two visible windows with the same fixture title.")
        target = next(window for window in candidates if window.handle == fixture.target_handle)
        session = WindowsWindowSession(target)

        foreground_before = win32gui.GetForegroundWindow()
        observation = session.observe()
        foreground_after = win32gui.GetForegroundWindow()
        text = observation["accessibility_text"]
        if "SAFE_UIA_FIXTURE_VALUE" not in text:
            raise AssertionError("The ordinary synthetic edit value was not observed.")
        if SYNTHETIC_SECRET in text:
            raise AssertionError("The synthetic password value leaked into observation text.")
        if "[redacted]" not in text:
            raise AssertionError("The password control was not marked redacted.")
        if observation["screenshot"] is not None:
            raise AssertionError("Screenshot capture must be disabled by default.")
        if foreground_before != fixture.anchor_handle or foreground_after != foreground_before:
            raise AssertionError("Read-only observation changed the foreground window.")

        win32gui.ShowWindow(fixture.target_handle, win32con.SW_HIDE)
        try:
            session.observe()
        except WindowsUIAError:
            pass
        else:
            raise AssertionError("A hidden selected window should be rejected.")

        win32gui.ShowWindow(fixture.target_handle, win32con.SW_RESTORE)
        win32gui.ShowWindow(fixture.target_handle, win32con.SW_MINIMIZE)
        try:
            session.observe()
        except WindowsUIAError:
            pass
        else:
            raise AssertionError("A minimized selected window should be rejected.")

        print({
            "duplicate_titles_bound_by_handle": True,
            "normal_fixture_value_observed": True,
            "synthetic_password_redacted": True,
            "observation_did_not_focus_target": True,
            "hidden_target_rejected": True,
            "minimized_target_rejected": True,
        })


if __name__ == "__main__":
    run()
