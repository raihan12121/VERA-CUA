"""Strict, bounded framing and validation for the local desktop runtime."""

from __future__ import annotations

from dataclasses import dataclass
import json
import re
from typing import Any
from uuid import UUID


PROTOCOL_VERSION = 1
MAX_FRAME_BYTES = 1_048_576
MAX_REQUEST_ID_LENGTH = 128
_REQUEST_ID = re.compile(r"^[A-Za-z0-9._:-]{1,128}$")
_SUPPORTED_METHODS = frozenset({"runtime.health", "windows.list", "windows.observe"})


@dataclass(frozen=True, slots=True)
class ProtocolError(ValueError):
    code: str
    message: str
    request_id: str | None = None

    def __str__(self) -> str:
        return self.message


def _safe_request_id(value: Any) -> str | None:
    if isinstance(value, str) and len(value) <= MAX_REQUEST_ID_LENGTH and _REQUEST_ID.fullmatch(value):
        return value
    return None


def parse_request(frame: bytes, *, max_frame_bytes: int = MAX_FRAME_BYTES) -> dict[str, Any]:
    """Parse one UTF-8 JSON frame and reject unknown fields and unsupported versions."""
    if len(frame) > max_frame_bytes:
        raise ProtocolError("payload_too_large", "Runtime request exceeds the size limit.")

    try:
        text = frame.decode("utf-8", errors="strict").strip()
    except UnicodeDecodeError:
        raise ProtocolError("invalid_encoding", "Runtime request must use UTF-8.") from None
    if not text:
        raise ProtocolError("invalid_json", "Runtime request is empty.")

    def reject_constant(_: str) -> None:
        raise ValueError("non-finite JSON number")

    def reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        result: dict[str, Any] = {}
        for key, item in pairs:
            if key in result:
                raise ValueError("duplicate JSON field")
            result[key] = item
        return result

    try:
        value = json.loads(
            text,
            parse_constant=reject_constant,
            object_pairs_hook=reject_duplicate_keys,
        )
    except (json.JSONDecodeError, ValueError):
        raise ProtocolError("invalid_json", "Runtime request is not valid JSON.") from None
    if not isinstance(value, dict):
        raise ProtocolError("invalid_request", "Runtime request must be a JSON object.")

    request_id = _safe_request_id(value.get("requestId"))
    required = {"protocolVersion", "kind", "requestId", "method", "params"}
    if set(value) != required:
        raise ProtocolError("invalid_request", "Runtime request fields do not match protocol v1.", request_id)
    if type(value["protocolVersion"]) is not int or value["protocolVersion"] != PROTOCOL_VERSION:
        raise ProtocolError("unsupported_version", "Runtime protocol version is not supported.", request_id)
    if value["kind"] != "request":
        raise ProtocolError("invalid_request", "Expected a runtime request message.", request_id)
    if request_id is None:
        raise ProtocolError("invalid_request_id", "Runtime request ID is invalid.")
    if not isinstance(value["method"], str) or value["method"] not in _SUPPORTED_METHODS:
        raise ProtocolError("unknown_method", "Runtime method is not supported.", request_id)
    params = value["params"]
    if not isinstance(params, dict):
        raise ProtocolError("invalid_params", "Runtime method parameters are invalid.", request_id)
    if value["method"] == "windows.observe":
        if set(params) != {"windowId"}:
            raise ProtocolError("invalid_params", "Window observation identity is invalid.", request_id)
        window_id = params["windowId"]
        try:
            valid_window_id = isinstance(window_id, str) and str(UUID(window_id)) == window_id
        except (ValueError, AttributeError):
            valid_window_id = False
        if not valid_window_id:
            raise ProtocolError("invalid_params", "Window observation identity is invalid.", request_id)
    elif params:
        raise ProtocolError("invalid_params", "This runtime method does not accept parameters.", request_id)
    return value


def response_line(
    request_id: str | None,
    *,
    result: dict[str, Any] | None = None,
    error: tuple[str, str] | None = None,
) -> bytes:
    """Serialize exactly one response; callers must provide either result or error."""
    if (result is None) == (error is None):
        raise ValueError("provide exactly one of result or error")
    response: dict[str, Any] = {
        "protocolVersion": PROTOCOL_VERSION,
        "kind": "response",
        "requestId": _safe_request_id(request_id),
        "ok": error is None,
    }
    if error is not None:
        code, message = error
        response["error"] = {"code": code, "message": message[:240]}
    else:
        response["result"] = result
    return json.dumps(response, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8")
