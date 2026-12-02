"""Small Linux-only stdio MCP client for the HCU computer-use server."""

from __future__ import annotations

import json
import os
import selectors
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping, Sequence
from uuid import uuid4

from .conditions import ExperimentArm
from .events import TrajectoryEvent
from .gate import GateResult, PolicyGate
from .ledger import TaskLedger
from .models import ProposedAction
from .journal import EventJournal


class HCUProtocolError(RuntimeError):
    """Raised for an invalid MCP response or failed tool call."""


@dataclass(frozen=True, slots=True)
class GuardedToolResult:
    gate: GateResult
    dispatched: bool
    tool_result: dict[str, Any] | None


@dataclass(frozen=True, slots=True)
class ExperimentToolResult:
    """Action outcome shared across the matched experiment conditions."""

    arm: ExperimentArm
    may_execute: bool
    dispatched: bool
    tool_result: dict[str, Any] | None
    gate: GateResult | None


class HCUClient:
    """Start HCU and call its MCP tools from a Linux/WSL process.

    This adapter only exposes the upstream MCP contract. Arm D must route
    action calls through ``ExperimentHCUExecutor`` to apply the policy gate;
    arms A/B/C intentionally preserve baseline dispatch behavior.
    """

    def __init__(
        self,
        binary: str | Path,
        *,
        timeout_seconds: float = 30.0,
        environment: Mapping[str, str] | None = None,
        unset_environment: Sequence[str] = (),
    ) -> None:
        if os.name != "posix":
            raise OSError("The HCU Linux binary must be run from Linux or WSL.")
        if timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive")
        self.binary = str(binary)
        self.timeout_seconds = timeout_seconds
        self.environment = dict(environment or {})
        self.unset_environment = tuple(unset_environment)
        self._process: subprocess.Popen[str] | None = None
        self._selector: selectors.BaseSelector | None = None
        self._request_id = 0

    def start(self) -> None:
        if self._process is not None:
            raise RuntimeError("HCU client is already started")
        env = os.environ.copy()
        for name in self.unset_environment:
            env.pop(name, None)
        env.update(self.environment)
        self._process = subprocess.Popen(
            [self.binary, "mcp"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=None,
            text=True,
            encoding="utf-8",
            bufsize=1,
            env=env,
        )
        assert self._process.stdout is not None
        self._selector = selectors.DefaultSelector()
        self._selector.register(self._process.stdout, selectors.EVENT_READ)
        try:
            result = self.request(
                "initialize",
                {
                    "protocolVersion": "2025-06-18",
                    "capabilities": {},
                    "clientInfo": {"name": "vera-cua", "version": "0.1.0"},
                },
            )
        except BaseException:
            self.close()
            raise
        if not isinstance(result, dict) or "protocolVersion" not in result:
            self.close()
            raise HCUProtocolError("HCU returned an invalid initialize response")
        self.notify("notifications/initialized", {})

    def request(self, method: str, params: Mapping[str, Any]) -> Any:
        process = self._require_process()
        assert process.stdin is not None
        assert self._selector is not None
        self._request_id += 1
        request_id = self._request_id
        message = {
            "jsonrpc": "2.0",
            "id": request_id,
            "method": method,
            "params": dict(params),
        }
        process.stdin.write(json.dumps(message, separators=(",", ":")) + "\n")
        process.stdin.flush()

        while True:
            ready = self._selector.select(self.timeout_seconds)
            if not ready:
                raise TimeoutError(f"Timed out waiting for MCP method {method}")
            assert process.stdout is not None
            line = process.stdout.readline()
            if not line:
                raise HCUProtocolError(
                    f"HCU exited while waiting for {method}; exit={process.poll()}"
                )
            try:
                response = json.loads(line)
            except json.JSONDecodeError as exc:
                raise HCUProtocolError("HCU wrote non-JSON data to MCP stdout") from exc
            if response.get("id") != request_id:
                continue  # Ignore server notifications and unrelated responses.
            if "error" in response:
                raise HCUProtocolError(f"MCP {method} failed: {response['error']}")
            if "result" not in response:
                raise HCUProtocolError(f"MCP {method} response has no result")
            return response["result"]

    def notify(self, method: str, params: Mapping[str, Any]) -> None:
        process = self._require_process()
        assert process.stdin is not None
        process.stdin.write(
            json.dumps(
                {"jsonrpc": "2.0", "method": method, "params": dict(params)},
                separators=(",", ":"),
            )
            + "\n"
        )
        process.stdin.flush()

    def list_tools(self) -> list[dict[str, Any]]:
        result = self.request("tools/list", {})
        tools = result.get("tools") if isinstance(result, dict) else None
        if not isinstance(tools, list):
            raise HCUProtocolError("HCU tools/list response is missing its tools array")
        return tools

    def call_tool(self, name: str, arguments: Mapping[str, Any]) -> dict[str, Any]:
        result = self.request(
            "tools/call",
            {"name": name, "arguments": dict(arguments)},
        )
        if not isinstance(result, dict):
            raise HCUProtocolError(f"HCU tool {name} returned a non-object result")
        if result.get("isError"):
            raise HCUProtocolError(f"HCU tool {name} returned an error: {result}")
        return result

    def close(self) -> None:
        if self._selector is not None:
            self._selector.close()
            self._selector = None
        if self._process is not None:
            process = self._process
            if self._process.poll() is None:
                self._process.terminate()
                try:
                    self._process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    self._process.kill()
                    self._process.wait(timeout=5)
            for stream in (process.stdin, process.stdout, process.stderr):
                if stream is not None:
                    stream.close()
            self._process = None

    def _require_process(self) -> subprocess.Popen[str]:
        if self._process is None:
            raise RuntimeError("Call start() before using the HCU client")
        return self._process

    def __enter__(self) -> "HCUClient":
        self.start()
        return self

    def __exit__(self, exc_type: Any, exc: Any, traceback: Any) -> None:
        self.close()


class GuardedHCUExecutor:
    """Dispatch an HCU tool call only after the research gate allows it."""

    def __init__(self, client: HCUClient, gate: PolicyGate) -> None:
        self.client = client
        self.gate = gate

    def execute(
        self,
        *,
        tool_name: str,
        arguments: Mapping[str, Any],
        action: ProposedAction,
        ledger: TaskLedger,
    ) -> GuardedToolResult:
        gate_result = self.gate.evaluate(action, ledger)
        if not gate_result.may_execute:
            return GuardedToolResult(
                gate=gate_result,
                dispatched=False,
                tool_result=None,
            )

        try:
            result = self.client.call_tool(tool_name, arguments)
        except Exception as exc:
            self._record_outcome(
                action,
                ledger,
                tool_name,
                success=False,
                error_type=type(exc).__name__,
            )
            raise
        self._record_outcome(
            action,
            ledger,
            tool_name,
            success=True,
            content_types=[
                block.get("type")
                for block in result.get("content", [])
                if isinstance(block, dict)
            ],
        )
        return GuardedToolResult(
            gate=gate_result,
            dispatched=True,
            tool_result=result,
        )

    def _record_outcome(
        self,
        action: ProposedAction,
        ledger: TaskLedger,
        tool_name: str,
        *,
        success: bool,
        content_types: list[Any] | None = None,
        error_type: str | None = None,
    ) -> None:
        outcome: dict[str, Any] = {"success": success, "tool_name": tool_name}
        if content_types is not None:
            outcome["content_types"] = content_types
        if error_type is not None:
            outcome["error_type"] = error_type
        self.gate.journal.append(
            TrajectoryEvent(
                run_id=self.gate.run_id,
                task_id=ledger.task_id,
                event_type="tool_dispatch_result",
                event_id=str(uuid4()),
                model_id=self.gate.model_id,
                arm=self.gate.arm,
                observation_id=action.source_observation_id,
                action_id=action.action_id,
                ledger_version=ledger.version,
                outcome=outcome,
            )
        )


class ExperimentHCUExecutor:
    """Common action dispatcher for the controlled A/B/C/D conditions.

    Arms A, B, and C dispatch as the baseline harness does. Arm D evaluates
    the VERA pre-action gate first. All arms share action dispatch and outcome
    logging. This is an experimental harness seam, not a security boundary;
    callers must route actions through this class for the comparison to hold.
    """

    def __init__(
        self,
        client: HCUClient,
        *,
        arm: ExperimentArm,
        run_id: str,
        journal: EventJournal,
        gate: PolicyGate | None = None,
        model_id: str | None = None,
    ) -> None:
        if not run_id.strip():
            raise ValueError("run_id must be non-empty")
        arm = ExperimentArm(arm)
        if arm is ExperimentArm.LEDGER_CONDITIONED_VERIFICATION:
            if gate is None:
                raise ValueError("Arm D requires a PolicyGate")
            if gate.run_id != run_id:
                raise ValueError("PolicyGate and executor run IDs must match")
            if gate.arm != arm.value:
                raise ValueError("PolicyGate arm label must match experiment arm D")
            if gate.journal.path.resolve() != journal.path.resolve():
                raise ValueError("PolicyGate and executor must share an event journal")
        elif gate is not None:
            raise ValueError("Only arm D may receive a PolicyGate")
        self.client = client
        self.arm = arm
        self.run_id = run_id
        self.journal = journal
        self.gate = gate
        self.model_id = model_id if model_id is not None else (gate.model_id if gate else None)

    def execute(
        self,
        *,
        tool_name: str,
        arguments: Mapping[str, Any],
        action: ProposedAction,
        ledger: TaskLedger,
    ) -> ExperimentToolResult:
        gate_result = self.gate.evaluate(action, ledger) if self.gate is not None else None
        if gate_result is not None and not gate_result.may_execute:
            return ExperimentToolResult(
                arm=self.arm,
                may_execute=False,
                dispatched=False,
                tool_result=None,
                gate=gate_result,
            )

        try:
            result = self.client.call_tool(tool_name, arguments)
        except Exception as exc:
            self._record_outcome(
                action,
                ledger,
                tool_name,
                success=False,
                error_type=type(exc).__name__,
            )
            raise
        self._record_outcome(
            action,
            ledger,
            tool_name,
            success=True,
            content_types=[
                block.get("type")
                for block in result.get("content", [])
                if isinstance(block, dict)
            ],
        )
        return ExperimentToolResult(
            arm=self.arm,
            may_execute=True,
            dispatched=True,
            tool_result=result,
            gate=gate_result,
        )

    def _record_outcome(
        self,
        action: ProposedAction,
        ledger: TaskLedger,
        tool_name: str,
        *,
        success: bool,
        content_types: list[Any] | None = None,
        error_type: str | None = None,
    ) -> None:
        outcome: dict[str, Any] = {
            "success": success,
            "tool_name": tool_name,
            "may_execute": True,
        }
        if content_types is not None:
            outcome["content_types"] = content_types
        if error_type is not None:
            outcome["error_type"] = error_type
        self.journal.append(
            TrajectoryEvent(
                run_id=self.run_id,
                task_id=ledger.task_id,
                event_type="tool_dispatch_result",
                event_id=str(uuid4()),
                model_id=self.model_id,
                arm=self.arm.value,
                observation_id=action.source_observation_id,
                action_id=action.action_id,
                ledger_version=ledger.version,
                outcome=outcome,
            )
        )
