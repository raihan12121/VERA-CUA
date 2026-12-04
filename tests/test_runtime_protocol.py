from __future__ import annotations

from io import BytesIO, StringIO
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from vera_cua.runtime import RuntimeDispatchError, dispatch_request, serve
from vera_cua.runtime_protocol import parse_request
from vera_cua.windows_uia import WindowSummary, WindowsUIAError


ROOT = Path(__file__).resolve().parents[1]


def run_server(payload: bytes, *, dispatcher=dispatch_request, max_frame_bytes=1_048_576):
    output = BytesIO()
    diagnostics = StringIO()
    serve(BytesIO(payload), output, diagnostics, dispatcher=dispatcher, max_frame_bytes=max_frame_bytes)
    lines = output.getvalue().splitlines()
    return [json.loads(line) for line in lines], diagnostics.getvalue()


class RuntimeProtocolTests(unittest.TestCase):
    def test_health_fixture_round_trips_with_stable_envelope(self):
        request = (ROOT / "protocol/fixtures/runtime-health.request.json").read_bytes()
        expected = json.loads((ROOT / "protocol/fixtures/runtime-health.response.json").read_text(encoding="utf-8"))
        with patch("vera_cua.runtime.sys.platform", "win32"):
            responses, diagnostics = run_server(request.rstrip(b"\r\n") + b"\n")
        self.assertEqual(responses, [expected])
        self.assertEqual(diagnostics, "")

    def test_windows_list_returns_only_bounded_window_metadata(self):
        request = {
            "protocolVersion": 1,
            "kind": "request",
            "requestId": "windows-1",
            "method": "windows.list",
            "params": {},
        }
        with patch("vera_cua.windows_uia.list_visible_windows", return_value=[
            WindowSummary("Editor", 21, 7),
            WindowSummary("Browser", 22, None),
        ]):
            responses, diagnostics = run_server(json.dumps(request).encode() + b"\n")
        windows = responses[0]["result"]["windows"]
        self.assertEqual([window["title"] for window in windows], ["Editor", "Browser"])
        self.assertTrue(windows[0]["windowId"])
        self.assertIsNone(windows[1]["windowId"])
        self.assertNotIn("handle", json.dumps(responses))
        self.assertNotEqual(windows[0]["windowId"], windows[1]["windowId"])
        self.assertNotIn("screenshot", json.dumps(responses))
        self.assertEqual(diagnostics, "")

    def test_window_ids_remain_stable_when_the_same_window_is_refreshed(self):
        request = {
            "protocolVersion": 1,
            "kind": "request",
            "requestId": "windows-refresh-1",
            "method": "windows.list",
            "params": {},
        }
        with patch("vera_cua.windows_uia.list_visible_windows", return_value=[
            WindowSummary("Editor", 21, 7),
        ]):
            first = dispatch_request(request)["windows"][0]["windowId"]
            second = dispatch_request(request)["windows"][0]["windowId"]
        self.assertEqual(first, second)

    def test_window_list_refresh_revokes_tokens_for_closed_targets(self):
        list_request = {
            "protocolVersion": 1,
            "kind": "request",
            "requestId": "windows-refresh-2",
            "method": "windows.list",
            "params": {},
        }
        with patch("vera_cua.windows_uia.list_visible_windows", return_value=[
            WindowSummary("Editor", 21, 7),
        ]):
            old_window_id = dispatch_request(list_request)["windows"][0]["windowId"]
        with patch("vera_cua.windows_uia.list_visible_windows", return_value=[]):
            dispatch_request(list_request)

        observe_request = {
            "protocolVersion": 1,
            "kind": "request",
            "requestId": "observe-stale-1",
            "method": "windows.observe",
            "params": {"windowId": old_window_id},
        }
        with self.assertRaises(RuntimeDispatchError) as context:
            dispatch_request(observe_request)
        self.assertEqual(context.exception.code, "window_selection_stale")

    def test_windows_list_bounds_unicode_titles_by_utf8_bytes(self):
        request = {
            "protocolVersion": 1,
            "kind": "request",
            "requestId": "windows-unicode-1",
            "method": "windows.list",
            "params": {},
        }
        with patch("vera_cua.windows_uia.list_visible_windows", return_value=[
            WindowSummary("🪟" * 200, 21, 7),
        ]):
            responses, _ = run_server(json.dumps(request).encode() + b"\n")
        title = responses[0]["result"]["windows"][0]["title"]
        self.assertLessEqual(len(title.encode("utf-8")), 240)
        self.assertTrue(title)

    def test_window_observation_dispatch_is_scoped_and_never_requests_screenshot(self):
        request = json.loads(
            (ROOT / "protocol/fixtures/runtime-windows-observe.request.json").read_text(encoding="utf-8")
        )
        observed = {
            "observation_id": "winobs-fixture-1",
            "title": "Demo window",
            "accessibility_text": "Target window: Demo window",
            "controls": [{
                "ref": "c1",
                "control_type": "Window",
                "name": "Demo window",
                "automation_id": "",
                "enabled": True,
                "bounds": "0,0,640,480",
                "value": "",
                "sensitive": False,
            }],
            "screenshot": None,
        }
        selected = WindowSummary("Demo window", 21, 7)
        window_id = request["params"]["windowId"]
        with patch.dict("vera_cua.runtime._WINDOW_TARGETS", {window_id: selected}, clear=True):
            with patch("vera_cua.windows_uia.WindowsWindowSession") as session_class:
                session_class.return_value.observe.return_value = observed
                result = dispatch_request(request)

        session_class.assert_called_once_with(selected)
        session_class.return_value.observe.assert_called_once_with(include_screenshot=False)
        self.assertEqual(result["title"], "Demo window")
        self.assertEqual(result["controls"][0]["ref"], "c1")
        self.assertNotIn("screenshot", result)

    def test_window_observation_errors_do_not_echo_provider_or_window_text(self):
        request = json.loads(
            (ROOT / "protocol/fixtures/runtime-windows-observe.request.json").read_text(encoding="utf-8")
        )
        window_id = request["params"]["windowId"]
        with patch.dict(
            "vera_cua.runtime._WINDOW_TARGETS",
            {window_id: WindowSummary("Demo window", 21, 7)},
            clear=True,
        ):
            with patch("vera_cua.windows_uia.WindowsWindowSession") as session_class:
                session_class.return_value.observe.side_effect = WindowsUIAError("private UI title")
                with self.assertRaises(RuntimeDispatchError) as context:
                    dispatch_request(request)
        self.assertEqual(context.exception.code, "window_unavailable")
        self.assertNotIn("private UI title", str(context.exception))

    def test_runtime_serialization_redacts_controls_marked_sensitive(self):
        request = json.loads(
            (ROOT / "protocol/fixtures/runtime-windows-observe.request.json").read_text(encoding="utf-8")
        )
        observed = {
            "observation_id": "winobs-fixture-1",
            "title": "Demo window",
            "accessibility_text": "Target window: Demo window",
            "controls": [{
                "ref": "c1",
                "control_type": "Edit",
                "name": "Password",
                "automation_id": "passwordInput",
                "enabled": True,
                "bounds": "0,0,640,40",
                "value": "SYNTHETIC_SECRET",
                "sensitive": True,
            }],
        }
        window_id = request["params"]["windowId"]
        with patch.dict(
            "vera_cua.runtime._WINDOW_TARGETS",
            {window_id: WindowSummary("Demo window", 21, 7)},
            clear=True,
        ):
            with patch("vera_cua.windows_uia.WindowsWindowSession") as session_class:
                session_class.return_value.observe.return_value = observed
                result = dispatch_request(request)
        control = result["controls"][0]
        self.assertEqual(control["name"], "[redacted]")
        self.assertEqual(control["automationId"], "")
        self.assertEqual(control["value"], "[redacted]")
        self.assertNotIn("SYNTHETIC_SECRET", json.dumps(result))

    def test_rejects_unknown_fields_and_nonempty_params(self):
        request = {
            "protocolVersion": 1,
            "kind": "request",
            "requestId": "strict-1",
            "method": "runtime.health",
            "params": {"extra": "private text"},
        }
        responses, diagnostics = run_server(json.dumps(request).encode() + b"\n")
        self.assertFalse(responses[0]["ok"])
        self.assertEqual(responses[0]["error"]["code"], "invalid_params")
        self.assertNotIn("private text", json.dumps(responses) + diagnostics)

    def test_rejects_unsupported_version_without_echoing_payload(self):
        frame = b'{"protocolVersion":9,"kind":"request","requestId":"bad-version","method":"runtime.health","params":{}}\n'
        responses, diagnostics = run_server(frame)
        self.assertEqual(responses[0]["error"]["code"], "unsupported_version")
        self.assertNotIn("private", json.dumps(responses) + diagnostics)

    def test_rejects_invalid_json_without_logging_raw_input(self):
        responses, diagnostics = run_server(b'{"sensitive-marker":"never-echo"\n')
        self.assertEqual(responses[0]["error"]["code"], "invalid_json")
        self.assertNotIn("never-echo", json.dumps(responses) + diagnostics)

    def test_unknown_method_is_rejected(self):
        frame = b'{"protocolVersion":1,"kind":"request","requestId":"unknown-1","method":"shell.execute","params":{}}\n'
        responses, _ = run_server(frame)
        self.assertEqual(responses[0]["error"]["code"], "unknown_method")

    def test_oversized_frame_is_drained_then_server_continues(self):
        request = b'{"protocolVersion":1,"kind":"request","requestId":"ok-1","method":"runtime.health","params":{}}\n'
        oversized = b"x" * 201 + b"\n"
        responses, _ = run_server(oversized + request, max_frame_bytes=200)
        self.assertEqual(responses[0]["error"]["code"], "payload_too_large")
        self.assertEqual(responses[1]["requestId"], "ok-1")
        self.assertTrue(responses[1]["ok"])

    def test_dispatch_failure_is_sanitized(self):
        request = b'{"protocolVersion":1,"kind":"request","requestId":"fail-1","method":"windows.list","params":{}}\n'

        def fail(_request):
            raise RuntimeDispatchError("windows_unavailable", "safe message")

        responses, diagnostics = run_server(request, dispatcher=fail)
        self.assertEqual(responses[0]["error"], {"code": "windows_unavailable", "message": "safe message"})
        self.assertNotIn("safe message", diagnostics)

    def test_unexpected_exception_does_not_leak_exception_text(self):
        request = b'{"protocolVersion":1,"kind":"request","requestId":"fail-2","method":"runtime.health","params":{}}\n'

        def fail(_request):
            raise RuntimeError("SECRET-CONTENT")

        responses, diagnostics = run_server(request, dispatcher=fail)
        self.assertEqual(responses[0]["error"]["code"], "runtime_error")
        self.assertNotIn("SECRET-CONTENT", diagnostics + json.dumps(responses))

    def test_parser_rejects_duplicate_protocol_fields_as_invalid_json(self):
        with self.assertRaises(ValueError):
            parse_request(b'{"protocolVersion":1,"protocolVersion":1,"kind":"request","requestId":"dup","method":"runtime.health","params":{}}')

    def test_window_observation_requires_an_exact_uuid_selection_token(self):
        fixture = json.loads(
            (ROOT / "protocol/fixtures/runtime-windows-observe.request.json").read_text(encoding="utf-8")
        )
        self.assertEqual(parse_request(json.dumps(fixture).encode()), fixture)
        for params in (
            {"windowId": True},
            {"windowId": "not-a-uuid"},
            {"windowId": fixture["params"]["windowId"], "handle": 21},
        ):
            invalid = {**fixture, "params": params}
            with self.assertRaises(ValueError):
                parse_request(json.dumps(invalid).encode())


if __name__ == "__main__":
    unittest.main()
