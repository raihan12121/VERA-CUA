"""Local JSONL runtime entry point used by the Tauri host sidecar."""

from __future__ import annotations

import json
import sys
from typing import BinaryIO, Callable, TextIO

from .runtime_protocol import (
    MAX_FRAME_BYTES,
    PROTOCOL_VERSION,
    ProtocolError,
    parse_request,
    response_line,
)


RUNTIME_VERSION = "0.1.0"
MAX_WINDOWS = 100
MAX_WINDOW_TITLE_BYTES = 240


class RuntimeDispatchError(RuntimeError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def dispatch_request(request: dict[str, object]) -> dict[str, object]:
    method = request["method"]
    if method == "runtime.health":
        if sys.platform == "win32":
            platform = "windows"
        elif sys.platform == "darwin":
            platform = "macos"
        elif sys.platform.startswith("linux"):
            platform = "linux"
        else:
            platform = "other"
        return {
            "status": "ready",
            "runtimeVersion": RUNTIME_VERSION,
            "platform": platform,
            "desktopControlEnabled": platform == "windows",
        }
    if method == "windows.list":
        from .windows_uia import list_visible_windows

        try:
            windows = list_visible_windows()
        except Exception:
            raise RuntimeDispatchError(
                "windows_unavailable",
                "Visible windows could not be enumerated on this desktop.",
            ) from None
        result = []
        for window in windows[:MAX_WINDOWS]:
            result.append({
                "title": _bounded_utf8(str(window.title), MAX_WINDOW_TITLE_BYTES),
                "handle": max(0, int(window.handle)),
                "processId": int(window.process_id) if window.process_id is not None else None,
            })
        return {"windows": result}
    raise RuntimeDispatchError("unknown_method", "Runtime method is not supported.")


def _bounded_utf8(value: str, max_bytes: int) -> str:
    """Truncate text by encoded size so the Rust response validator agrees."""
    return value.encode("utf-8", errors="replace")[:max_bytes].decode("utf-8", errors="ignore")


def _discard_oversized_frame(stream: BinaryIO, first_chunk: bytes) -> None:
    chunk = first_chunk
    while chunk and not chunk.endswith(b"\n"):
        chunk = stream.readline(MAX_FRAME_BYTES + 1)


def serve(
    input_stream: BinaryIO,
    output_stream: BinaryIO,
    error_stream: TextIO,
    *,
    dispatcher: Callable[[dict[str, object]], dict[str, object]] = dispatch_request,
    max_frame_bytes: int = MAX_FRAME_BYTES,
) -> int:
    """Serve bounded one-request/one-response JSONL frames until stdin closes."""
    while True:
        frame = input_stream.readline(max_frame_bytes + 1)
        if not frame:
            return 0
        if len(frame) > max_frame_bytes:
            _discard_oversized_frame(input_stream, frame)
            output_stream.write(response_line(None, error=("payload_too_large", "Runtime request exceeds the size limit.")) + b"\n")
            output_stream.flush()
            error_stream.write("runtime_protocol_rejected code=payload_too_large\n")
            error_stream.flush()
            continue

        try:
            request = parse_request(frame, max_frame_bytes=max_frame_bytes)
        except ProtocolError as exc:
            response = response_line(exc.request_id, error=(exc.code, exc.message))
            error_stream.write(f"runtime_protocol_rejected code={exc.code}\n")
        else:
            try:
                result = dispatcher(request)
                response = response_line(request["requestId"], result=result)
            except RuntimeDispatchError as exc:
                response = response_line(request["requestId"], error=(exc.code, exc.message))
                error_stream.write(f"runtime_request_failed code={exc.code}\n")
            except Exception:
                response = response_line(
                    request["requestId"],
                    error=("runtime_error", "Runtime could not complete the request."),
                )
                error_stream.write("runtime_request_failed code=runtime_error\n")
        output_stream.write(response + b"\n")
        output_stream.flush()
        error_stream.flush()


def main() -> int:
    return serve(sys.stdin.buffer, sys.stdout.buffer, sys.stderr)


if __name__ == "__main__":
    raise SystemExit(main())
