from __future__ import annotations

from io import BytesIO, StringIO
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from vera_cua.runtime import RuntimeDispatchError, dispatch_request, serve
from vera_cua.runtime_protocol import parse_request
from vera_cua.windows_uia import WindowSummary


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
        self.assertEqual(responses[0]["result"], {"windows": [
            {"title": "Editor", "handle": 21, "processId": 7},
            {"title": "Browser", "handle": 22, "processId": None},
        ]})
        self.assertNotIn("screenshot", json.dumps(responses))
        self.assertEqual(diagnostics, "")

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


if __name__ == "__main__":
    unittest.main()
