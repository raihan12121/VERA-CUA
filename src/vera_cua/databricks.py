"""Minimal OpenAI-compatible Databricks Unity Gateway client.

The token is read from ``DATABRICKS_TOKEN`` and is never written to disk or
included in raised error messages. The small stdlib client keeps the research
prototype installable without pulling a second SDK into benchmark images.
"""

from __future__ import annotations

import json
import os
import time
from typing import Any, Callable, Mapping, Sequence
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen


class DatabricksAPIError(RuntimeError):
    """A Databricks request failed; response bodies are withheld from logs."""


class DatabricksChatClient:
    """Call a Databricks Unity Gateway model service using Chat Completions."""

    def __init__(
        self,
        *,
        workspace_host: str | None = None,
        token: str | None = None,
        model: str = "system.ai.gemma-3-12b",
        timeout_seconds: float = 120.0,
        opener: Callable[..., Any] = urlopen,
    ) -> None:
        raw_host = workspace_host or os.environ.get("DATABRICKS_HOST", "")
        self.workspace_host = self._normalize_host(raw_host)
        self.token = token or os.environ.get("DATABRICKS_TOKEN", "")
        if not self.token.strip():
            raise ValueError("Set DATABRICKS_TOKEN in the process environment.")
        if not model.strip():
            raise ValueError("model must be non-empty")
        if timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive")
        self.model = model
        self.timeout_seconds = timeout_seconds
        self._opener = opener
        self.last_usage: dict[str, Any] | None = None
        self.last_request_seconds: float | None = None
        self.endpoint_url = (
            f"{self.workspace_host}/ai-gateway/mlflow/v1/chat/completions"
        )

    @staticmethod
    def _normalize_host(value: str) -> str:
        if not value.strip():
            raise ValueError("Set DATABRICKS_HOST to the workspace origin URL.")
        parsed = urlsplit(value.strip().rstrip("/"))
        if parsed.scheme != "https" or not parsed.hostname:
            raise ValueError("DATABRICKS_HOST must be an https workspace URL.")
        if parsed.username or parsed.password or parsed.query or parsed.fragment:
            raise ValueError("DATABRICKS_HOST must not contain credentials or query data.")
        if parsed.path not in ("", "/"):
            raise ValueError("DATABRICKS_HOST must be the workspace origin, without a path.")
        return f"https://{parsed.netloc}"

    def complete(
        self,
        messages: Sequence[Mapping[str, Any]],
        tools: Sequence[Mapping[str, Any]] | None = None,
        *,
        max_tokens: int = 1200,
        temperature: float = 0.0,
    ) -> dict[str, Any]:
        """Return the assistant message, including its original tool-call data."""
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": list(messages),
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if tools:
            payload["tools"] = list(tools)
            payload["tool_choice"] = "auto"
        request = Request(
            self.endpoint_url,
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {self.token}",
                "Content-Type": "application/json",
                "Accept": "application/json",
            },
            method="POST",
        )
        started_at = time.perf_counter()
        try:
            with self._opener(request, timeout=self.timeout_seconds) as response:
                response_payload = json.loads(response.read().decode("utf-8"))
        except HTTPError as exc:
            raise DatabricksAPIError(
                f"Databricks returned HTTP {exc.code}; response body withheld."
            ) from None
        except URLError as exc:
            raise DatabricksAPIError(
                "Could not reach the Databricks model service; check network and workspace URL."
            ) from None
        except (TimeoutError, OSError) as exc:
            raise DatabricksAPIError(
                "Databricks request timed out or the connection failed."
            ) from None
        except json.JSONDecodeError as exc:
            raise DatabricksAPIError("Databricks returned invalid JSON.") from None
        finally:
            self.last_request_seconds = time.perf_counter() - started_at

        choices = response_payload.get("choices") if isinstance(response_payload, dict) else None
        if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
            raise DatabricksAPIError("Databricks response is missing its first choice.")
        message = choices[0].get("message")
        if not isinstance(message, dict) or message.get("role") != "assistant":
            raise DatabricksAPIError("Databricks response is missing an assistant message.")
        usage = response_payload.get("usage")
        self.last_usage = usage if isinstance(usage, dict) else None
        return message
