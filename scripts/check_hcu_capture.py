"""Run one isolated, policy-gated action against the synthetic GTK target."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import time

from vera_cua import (
    ActionConsequence,
    Evidence,
    EvidenceSource,
    EventJournal,
    HCUClient,
    PolicyGate,
    ProposedAction,
    ExperimentArm,
    ExperimentHCUExecutor,
    RequirementKind,
    TaskLedger,
    render_task_memory,
    uses_pre_action_gate,
)
from vera_cua.models import VerificationRecord
from vera_cua.events import TrajectoryEvent
from uuid import uuid4


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def text_blocks(result: dict[str, object]) -> list[str]:
    return [
        str(block.get("text", ""))
        for block in result.get("content", [])
        if isinstance(block, dict) and block.get("type") == "text"
    ]


def main() -> int:
    project_root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--binary",
        default=str(project_root / "artifacts" / "hcu" / "computer-use"),
    )
    parser.add_argument("--output-dir", default=None)
    parser.add_argument("--arm", choices=[arm.value for arm in ExperimentArm], default="D")
    args = parser.parse_args()

    arm = ExperimentArm(args.arm)
    run_id = f"synthetic-hcu-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')}"
    output_dir = (
        Path(args.output_dir)
        if args.output_dir
        else project_root / "outputs" / "synthetic-smoke" / run_id
    )
    output_dir.mkdir(parents=True, exist_ok=False)

    app: subprocess.Popen[bytes] | None = None
    ledger = TaskLedger(task_id="synthetic-hcu-001")
    ledger.add_requirement(
        "goal-mark-complete",
        "Set the synthetic task status to Completed.",
        source=EvidenceSource.USER,
        kind=RequirementKind.GOAL,
        verification_rule="The independent accessibility readback says Status: Completed.",
        updated_at=now(),
    )

    with tempfile.TemporaryDirectory(prefix="vera-cua-hcu-") as temp_dir:
        journal = EventJournal(Path(temp_dir) / "events.jsonl")
        client = HCUClient(args.binary)
        try:
            client.start()
            # HCU enables AT-SPI for the session on its first AX request.
            client.call_tool("AX", {"mode": "apps"})
            app = subprocess.Popen(
                ["/usr/bin/python3", str(project_root / "examples" / "synthetic_gtk_target.py")],
                env=os.environ.copy(),
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            time.sleep(1)

            apps = client.call_tool("AX", {"mode": "apps"})
            app_listing = "\n".join(text_blocks(apps))
            window_match = re.search(r"\b(w\d+)\s+\"VERA-CUA Synthetic Task\"", app_listing)
            if window_match is None:
                raise RuntimeError(f"Synthetic GTK window is not addressable: {app_listing}")
            window_ref = window_match.group(1)

            before = client.call_tool(
                "AX",
                {"mode": "observe", "window_ref": window_ref},
            )
            before_text = "\n".join(text_blocks(before))
            button_match = re.search(
                r'button "Complete task"[^\n]*\[ref=(r\d+)\]',
                before_text,
            )
            if button_match is None or "Status: Not completed" not in before_text:
                raise RuntimeError(f"Unexpected initial synthetic state: {before_text}")
            button_ref = button_match.group(1)
            observation_id = "synthetic-ax-before-001"
            ledger.add_evidence(
                Evidence(
                    evidence_id="evidence-before-001",
                    source=EvidenceSource.ACCESSIBILITY,
                    content_summary="The synthetic window exposes a Complete task button and an incomplete status.",
                    observation_id=observation_id,
                    observed_at=now(),
                    requirement_id="goal-mark-complete",
                )
            )
            memory_context = render_task_memory(arm, ledger)

            screenshot = client.call_tool(
                "GUI",
                {"actions": [{"type": "screenshot"}]},
            )
            action = ProposedAction(
                action_id="synthetic-click-complete-001",
                description="Click the Complete task button in the disposable GTK app.",
                consequence=ActionConsequence.REVERSIBLE,
                touched_requirement_ids=("goal-mark-complete",),
                source_observation_id=observation_id,
                expected_effect="Status: Completed",
            )
            gate = (
                PolicyGate(run_id=run_id, journal=journal, arm=arm.value)
                if uses_pre_action_gate(arm)
                else None
            )
            execution = ExperimentHCUExecutor(
                client,
                arm=arm,
                run_id=run_id,
                journal=journal,
                gate=gate,
            ).execute(
                tool_name="AX",
                arguments={
                    "mode": "act",
                    "window_ref": window_ref,
                    "actions": [{"type": "click", "ref": button_ref}],
                },
                action=action,
                ledger=ledger,
            )
            if not execution.dispatched or not execution.may_execute:
                raise RuntimeError("The policy gate unexpectedly blocked the synthetic goal action")

            after = client.call_tool(
                "AX",
                {"mode": "observe", "window_ref": window_ref},
            )
            after_text = "\n".join(text_blocks(after))
            success = "Status: Completed" in after_text
            if not success:
                raise RuntimeError(f"Independent AX readback did not confirm completion: {after_text}")

            ledger.add_evidence(
                Evidence(
                    evidence_id="evidence-after-001",
                    source=EvidenceSource.ACCESSIBILITY,
                    content_summary="An independent post-action accessibility readback reports the expected completed status.",
                    observation_id="synthetic-ax-after-001",
                    observed_at=now(),
                    requirement_id="goal-mark-complete",
                )
            )
            checked_at = now()
            ledger.record_verification(
                VerificationRecord(
                    verification_id="verification-after-001",
                    requirement_id="goal-mark-complete",
                    evidence_id="evidence-after-001",
                    verifier="synthetic-ax-readback",
                    independent_of_action_model=True,
                    result=True,
                    checked_at=checked_at,
                )
            )
            journal.append(
                TrajectoryEvent(
                    run_id=gate.run_id,
                    task_id=ledger.task_id,
                    event_type="independent_verification",
                    event_id=str(uuid4()),
                    arm=arm.value,
                    action_id=action.action_id,
                    ledger_version=ledger.version,
                    outcome={
                        "requirement_id": "goal-mark-complete",
                        "success": success,
                        "verifier": "synthetic-ax-readback",
                    },
                )
            )

            image_blocks = [
                block for block in screenshot.get("content", [])
                if isinstance(block, dict) and block.get("type") == "image"
            ]
            events = [
                json.loads(line)
                for line in journal.path.read_text(encoding="utf-8").splitlines()
            ]
            try:
                display_output_path = output_dir.relative_to(project_root).as_posix()
            except ValueError:
                display_output_path = str(output_dir)
            summary = {
                "run_id": run_id,
                "task_id": ledger.task_id,
                "arm": arm.value,
                "policy_gate_applied": execution.gate is not None,
                "task_memory_characters": len(memory_context),
                "hcu_tools": ["AX", "GUI"],
                "screenshot": {
                    "captured": bool(image_blocks),
                    "mimeType": image_blocks[0].get("mimeType") if image_blocks else None,
                    "encoded_bytes": len(image_blocks[0].get("data", "")) if image_blocks else 0,
                },
                "action": {
                    "gate_level": execution.gate.decision.level.value if execution.gate else None,
                    "may_execute": execution.may_execute,
                    "dispatched": execution.dispatched,
                    "button_ref": button_ref,
                },
                "readback": {
                    "before_completed": "Status: Not completed" in before_text,
                    "after_completed": success,
                    "requirement_status": ledger.get_requirement("goal-mark-complete").status.value,
                },
                "event_types": [event["event_type"] for event in events],
                "output_dir": display_output_path,
            }
        finally:
            client.close()
            if app is not None and app.poll() is None:
                app.terminate()
                try:
                    app.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    app.kill()
                    app.wait(timeout=5)
        (output_dir / "summary.json").write_text(
            json.dumps(summary, indent=2) + "\n",
            encoding="utf-8",
        )
        (output_dir / "ledger.json").write_text(
            json.dumps(ledger.to_dict(), indent=2) + "\n",
            encoding="utf-8",
        )
        (output_dir / "events.jsonl").write_text(
            "".join(json.dumps(event, sort_keys=True, separators=(",", ":")) + "\n" for event in events),
            encoding="utf-8",
        )
        print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
