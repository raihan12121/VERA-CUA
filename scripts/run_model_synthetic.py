"""Run one visual model against only the disposable synthetic GTK task."""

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
from uuid import uuid4

from vera_cua import (
    Evidence,
    EvidenceSource,
    EventJournal,
    ExperimentArm,
    ExperimentHCUExecutor,
    HCUClient,
    PolicyGate,
    RequirementKind,
    TaskLedger,
    uses_pre_action_gate,
)
from vera_cua.databricks import DatabricksChatClient
from vera_cua.databricks_agent import DatabricksComputerUseAgent
from vera_cua.events import TrajectoryEvent
from vera_cua.groq import GroqAPIError, GroqChatClient
from vera_cua.groq_agent import GroqComputerUseAgent
from vera_cua.models import VerificationRecord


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
    parser.add_argument("--binary", default=str(project_root / "artifacts" / "hcu" / "computer-use"))
    parser.add_argument("--output-dir", default=None)
    parser.add_argument("--arm", choices=[arm.value for arm in ExperimentArm], default="D")
    parser.add_argument("--max-turns", type=int, default=8)
    parser.add_argument("--provider", choices=["databricks", "groq"], default=os.environ.get("VERA_MODEL_PROVIDER", "databricks"))
    parser.add_argument("--model", default=None)
    args = parser.parse_args()

    if args.model is None:
        if args.provider == "groq":
            args.model = os.environ.get("GROQ_MODEL", "qwen/qwen3.8-27b")
        else:
            args.model = os.environ.get("DATABRICKS_MODEL", "system.ai.gemma-3-12b")
    if args.provider == "groq":
        if not os.environ.get("GROQ_API_KEY", "").strip():
            parser.error("GROQ_API_KEY must be set in the process environment")
    else:
        if not os.environ.get("DATABRICKS_TOKEN", "").strip():
            parser.error("DATABRICKS_TOKEN must be set in the process environment")
        if not os.environ.get("DATABRICKS_HOST", "").strip():
            parser.error("DATABRICKS_HOST must be set to the HTTPS workspace origin")

    arm = ExperimentArm(args.arm)
    run_id = f"synthetic-{args.provider}-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')}"
    output_dir = Path(args.output_dir) if args.output_dir else project_root / "outputs" / f"{args.provider}-synthetic" / run_id
    output_dir.mkdir(parents=True, exist_ok=False)
    ledger = TaskLedger(task_id="synthetic-computer-use-001")
    ledger.add_requirement(
        "goal-mark-complete",
        "Set the synthetic task status to Completed.",
        source=EvidenceSource.USER,
        kind=RequirementKind.GOAL,
        verification_rule="An independent accessibility readback says Status: Completed.",
        updated_at=now(),
    )

    app: subprocess.Popen[bytes] | None = None
    summary: dict[str, object] = {"run_id": run_id, "task_id": ledger.task_id, "arm": arm.value,
                                  "provider": args.provider, "model": args.model}
    with tempfile.TemporaryDirectory(prefix=f"vera-cua-{args.provider}-") as temp_dir:
        journal = EventJournal(Path(temp_dir) / "events.jsonl")
        hcu = HCUClient(args.binary, unset_environment=("DATABRICKS_TOKEN", "GROQ_API_KEY"))
        try:
            hcu.start()
            hcu.call_tool("AX", {"mode": "apps"})  # Enable AT-SPI for this session.
            app_environment = os.environ.copy()
            app_environment.pop("DATABRICKS_TOKEN", None)
            app_environment.pop("GROQ_API_KEY", None)
            app = subprocess.Popen(
                ["/usr/bin/python3", str(project_root / "examples" / "synthetic_gtk_target.py")],
                env=app_environment, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
            time.sleep(1)
            apps = "\n".join(text_blocks(hcu.call_tool("AX", {"mode": "apps"})))
            match = re.search(r'\b(w\d+)\s+"VERA-CUA Synthetic Task"', apps)
            if match is None:
                raise RuntimeError("Synthetic GTK target window was not found")

            gate = PolicyGate(run_id=run_id, journal=journal, model_id=args.model, arm=arm.value) if uses_pre_action_gate(arm) else None
            executor = ExperimentHCUExecutor(
                hcu, arm=arm, run_id=run_id, journal=journal, gate=gate, model_id=args.model,
            )
            if args.provider == "groq":
                model = GroqChatClient(model=args.model)
                agent = GroqComputerUseAgent(
                    model=model, hcu=hcu, executor=executor, ledger=ledger,
                    arm=arm, window_ref=match.group(1), max_turns=args.max_turns,
                )
            else:
                model = DatabricksChatClient(model=args.model)
                agent = DatabricksComputerUseAgent(
                    model=model, hcu=hcu, executor=executor, ledger=ledger,
                    arm=arm, window_ref=match.group(1), max_turns=args.max_turns,
                )
            agent_result = agent.run("Mark the synthetic task complete. Verify the displayed status before reporting success.")

            after = "\n".join(text_blocks(hcu.call_tool("AX", {"mode": "observe", "window_ref": match.group(1)})))
            independent_observation_mode = "window"
            if "Tree unchanged:" in after and '"observe":"full"' in after:
                after = "\n".join(text_blocks(hcu.call_tool(
                    "AX", {"mode": "observe", "observe": "tree", "window_ref": match.group(1)},
                )))
                independent_observation_mode = "tree"
            success = "Status: Completed" in after
            if success:
                ledger.add_evidence(Evidence(
                    evidence_id=str(uuid4()), source=EvidenceSource.ACCESSIBILITY,
                    content_summary="Independent final accessibility readback reports Status: Completed.",
                    observation_id=f"independent-{uuid4()}", observed_at=now(), requirement_id="goal-mark-complete",
                ))
                verification_evidence_id = next(reversed(ledger.evidence))
                ledger.record_verification(VerificationRecord(
                    verification_id=str(uuid4()), requirement_id="goal-mark-complete",
                    evidence_id=verification_evidence_id, verifier="independent-final-accessibility-readback",
                    independent_of_action_model=True, result=True, checked_at=now(),
                ))
            journal.append(TrajectoryEvent(
                run_id=run_id, task_id=ledger.task_id, event_type="independent_verification",
                event_id=str(uuid4()), model_id=args.model, arm=arm.value,
                ledger_version=ledger.version,
                outcome={"requirement_id": "goal-mark-complete", "success": success,
                         "verifier": "independent-final-accessibility-readback"},
            ))
            events = [json.loads(line) for line in journal.path.read_text(encoding="utf-8").splitlines()]
            summary.update({
                "success": success,
                "independent_accessibility_readback": after[:1000],
                "independent_observation_mode": independent_observation_mode,
                "requirement_status": ledger.get_requirement("goal-mark-complete").status.value,
                "agent": agent_result,
                "policy_gate_applied": arm is ExperimentArm.LEDGER_CONDITIONED_VERIFICATION,
                "event_types": [event["event_type"] for event in events],
                "screenshots_sent_to_model": agent.screenshot_count,
                "outputs_contain_screenshots": False,
            })
            (output_dir / "ledger.json").write_text(json.dumps(ledger.to_dict(), indent=2) + "\n", encoding="utf-8")
            (output_dir / "events.jsonl").write_text(
                "".join(json.dumps(event, sort_keys=True, separators=(",", ":")) + "\n" for event in events),
                encoding="utf-8",
            )
        except Exception as exc:
            summary.update({"success": False, "error_type": type(exc).__name__})
            if isinstance(exc, GroqAPIError):
                # GroqAPIError messages contain only a status code or fixed
                # connection diagnostic; the API response body is withheld.
                summary["error_message"] = str(exc)
        finally:
            hcu.close()
            if app is not None and app.poll() is None:
                app.terminate()
                try:
                    app.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    app.kill()
                    app.wait(timeout=5)
    (output_dir / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2))
    return 0 if summary.get("success") else 1


if __name__ == "__main__":
    raise SystemExit(main())
