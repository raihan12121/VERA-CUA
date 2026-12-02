"""Run Groq Qwen against one exact, explicitly selected Windows window."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import tempfile
from uuid import uuid4

from vera_cua.conditions import ExperimentArm
from vera_cua.events import TrajectoryEvent
from vera_cua.gate import PolicyGate
from vera_cua.groq import GroqAPIError, GroqChatClient
from vera_cua.journal import EventJournal
from vera_cua.ledger import TaskLedger
from vera_cua.models import Evidence, EvidenceSource, RequirementKind, VerificationRecord
from vera_cua.windows_agent import WindowsGroqComputerUseAgent
from vera_cua.windows_uia import WindowsWindowSession, list_visible_windows


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def main() -> int:
    project_root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--list-windows", action="store_true", help="List visible titled windows without capturing their content.")
    parser.add_argument("--window-title", default=os.environ.get("VERA_WINDOW_TITLE", ""))
    parser.add_argument("--task", default=os.environ.get("VERA_TASK", ""))
    parser.add_argument("--expected-text", default=os.environ.get("VERA_EXPECTED_TEXT", ""))
    parser.add_argument("--arm", choices=[ExperimentArm.LEDGER_CONDITIONED_VERIFICATION.value], default="D")
    parser.add_argument("--max-turns", type=int, default=6)
    parser.add_argument("--model", default=os.environ.get("GROQ_MODEL", "qwen/qwen3.8-27b"))
    parser.add_argument("--output-dir", default=None)
    args = parser.parse_args()

    if args.list_windows:
        print(json.dumps([
            {"title": window.title, "process_id": window.process_id}
            for window in list_visible_windows()
        ], indent=2))
        return 0

    if not os.environ.get("GROQ_API_KEY", "").strip():
        parser.error("GROQ_API_KEY must be set in the process environment")
    if not args.window_title.strip():
        parser.error("Select one exact visible window title with --window-title")
    if not args.task.strip():
        parser.error("Describe the task with --task")
    if not args.expected_text:
        parser.error("Set --expected-text for independent readback")

    arm = ExperimentArm(args.arm)
    run_id = f"windows-groq-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')}"
    output_dir = Path(args.output_dir) if args.output_dir else project_root / "outputs" / "windows-cua" / run_id
    output_dir.mkdir(parents=True, exist_ok=False)
    ledger = TaskLedger(task_id=f"windows-task-{uuid4()}")
    ledger.add_requirement(
        "windows-task",
        args.task,
        source=EvidenceSource.USER,
        kind=RequirementKind.GOAL,
        verification_rule="The selected window independently exposes the expected text.",
        updated_at=now(),
    )
    summary: dict[str, object] = {
        "run_id": run_id,
        "arm": arm.value,
        "provider": "groq",
        "model": args.model,
        "platform": "windows",
        "success": False,
        "screenshots_persisted": False,
    }

    try:
        desktop = WindowsWindowSession(args.window_title)
        with tempfile.TemporaryDirectory(prefix="vera-cua-windows-") as temp_dir:
            journal = EventJournal(Path(temp_dir) / "events.jsonl")
            gate = PolicyGate(run_id=run_id, journal=journal, model_id=args.model, arm=arm.value)
            model = GroqChatClient(model=args.model)
            agent = WindowsGroqComputerUseAgent(
                model=model,
                desktop=desktop,
                gate=gate,
                ledger=ledger,
                arm=arm,
                expected_text=args.expected_text,
                max_turns=args.max_turns,
            )
            agent_result = agent.run(args.task)
            success = desktop.readback_contains(args.expected_text)
            if success:
                evidence_id = str(uuid4())
                observation_id = f"winverify-{uuid4()}"
                ledger.add_evidence(Evidence(
                    evidence_id=evidence_id,
                    source=EvidenceSource.ACCESSIBILITY,
                    content_summary="Independent UI Automation readback contains the expected text.",
                    observation_id=observation_id,
                    observed_at=now(),
                    requirement_id="windows-task",
                ))
                ledger.record_verification(VerificationRecord(
                    verification_id=str(uuid4()),
                    requirement_id="windows-task",
                    evidence_id=evidence_id,
                    verifier="independent-windows-uia-readback",
                    independent_of_action_model=True,
                    result=True,
                    checked_at=now(),
                ))
            journal.append(TrajectoryEvent(
                run_id=run_id,
                task_id=ledger.task_id,
                event_type="independent_verification",
                event_id=str(uuid4()),
                model_id=args.model,
                arm=arm.value,
                ledger_version=ledger.version,
                outcome={"success": success, "verifier": "independent-windows-uia-readback"},
            ))
            events = [json.loads(line) for line in journal.path.read_text(encoding="utf-8").splitlines()]
            summary.update({
                "success": success,
                "requirement_status": ledger.get_requirement("windows-task").status.value,
                "agent": agent_result,
                "policy_gate_applied": True,
                "event_types": [event["event_type"] for event in events],
            })
            (output_dir / "events.jsonl").write_text(
                "".join(json.dumps(event, sort_keys=True, separators=(",", ":")) + "\n" for event in events),
                encoding="utf-8",
            )
    except Exception as exc:
        summary.update({"success": False, "error_type": type(exc).__name__})
        if isinstance(exc, GroqAPIError):
            summary["error_message"] = str(exc)

    (output_dir / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2))
    return 0 if summary.get("success") else 1


if __name__ == "__main__":
    raise SystemExit(main())
