"""Minimal Groq Chat Completions client for the Qwen visual pilot."""

from __future__ import annotations

import json
import os
import time
from typing import Any, Callable, Mapping, Sequence
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


class GroqAPIError(RuntimeError):
    """A Groq request failed; response bodies are withheld from logs."""


class GroqChatClient:
    """Use Groq's OpenAI-compatible API without storing the API key."""

    endpoint_url = "https://api.groq.com/openai/v1/chat/completions"

    def __init__(
        self,
        *,
        api_key: str | None = None,
        model: str = "qwen/qwen3.8-27b",
        timeout_seconds: float = 120.0,
        opener: Callable[..., Any] = urlopen,
    ) -> None:
        self.api_key = api_key or os.environ.get("GROQ_API_KEY", "")
        if not self.api_key.strip():
            raise ValueError("Set GROQ_API_KEY in the process environment.")
        if not model.strip():
            raise ValueError("model must be non-empty")
        if timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive")
        self.model = model
        self.timeout_seconds = timeout_seconds
        self._opener = opener
        self.last_usage: dict[str, Any] | None = None
        self.last_request_seconds: float | None = None

    def complete(
        self,
        messages: Sequence[Mapping[str, Any]],
        tools: Sequence[Mapping[str, Any]] | None = None,
        *,
        max_tokens: int = 900,
        temperature: float = 0.2,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": list(messages),
            "temperature": temperature,
            "max_completion_tokens": max_tokens,
        }
        if tools:
            payload["tools"] = list(tools)
            payload["tool_choice"] = "auto"
            payload["parallel_tool_calls"] = False
        request = Request(
            self.endpoint_url,
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
                "Accept": "application/json",
                "User-Agent": "vera-cua-research/0.1",
            },
            method="POST",
        )
        started_at = time.perf_counter()
        try:
            for attempt in range(2):
                try:
                    with self._opener(request, timeout=self.timeout_seconds) as response:
                        response_payload = json.loads(response.read().decode("utf-8"))
                    break
                except HTTPError as exc:
                    retry_after = exc.headers.get("retry-after", "")
                    try:
                        retry_seconds = float(retry_after)
                    except (TypeError, ValueError):
                        retry_seconds = None
                    if exc.code == 429 and attempt == 0 and retry_seconds is not None and 0 <= retry_seconds <= 30:
                        exc.close()
                        time.sleep(retry_seconds)
                        continue
                    safe_retry = str(retry_seconds) if retry_seconds is not None else "unavailable"
                    raise GroqAPIError(
                        f"Groq returned HTTP {exc.code}; response body withheld; retry_after_seconds={safe_retry}."
                    ) from None
        except URLError:
            raise GroqAPIError("Could not reach Groq; check network connectivity.") from None
        except (TimeoutError, OSError):
            raise GroqAPIError("Groq request timed out or the connection failed.") from None
        except (json.JSONDecodeError, UnicodeDecodeError):
            raise GroqAPIError("Groq returned an invalid JSON response.") from None
        finally:
            self.last_request_seconds = time.perf_counter() - started_at

        choices = response_payload.get("choices") if isinstance(response_payload, dict) else None
        if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
            raise GroqAPIError("Groq response is missing its first choice.")
        message = choices[0].get("message")
        if not isinstance(message, dict) or message.get("role") != "assistant":
            raise GroqAPIError("Groq response is missing an assistant message.")
        usage = response_payload.get("usage")
        self.last_usage = usage if isinstance(usage, dict) else None
        return message
