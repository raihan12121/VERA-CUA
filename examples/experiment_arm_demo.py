"""Show matched A/B/C/D memory and confirm evaluator data stays hidden."""

from __future__ import annotations

from tempfile import TemporaryDirectory

from vera_cua import (
    ActionConsequence,
    Evidence,
    EvidenceSource,
    EventJournal,
    ExperimentArm,
    ExperimentHCUExecutor,
    FlatChecklistState,
    PolicyGate,
    ProposedAction,
    RequirementKind,
    TaskLedger,
    VerificationRecord,
    render_task_memory,
    uses_pre_action_gate,
)


ledger = TaskLedger(task_id="arm-demo")
ledger.add_requirement(
    "goal-save",
    "Save the draft locally.",
    source=EvidenceSource.USER,
    kind=RequirementKind.GOAL,
)
ledger.add_evidence(Evidence(
    evidence_id="agent-evidence",
    source=EvidenceSource.ACCESSIBILITY,
    content_summary="The editor reports a saved draft.",
    observation_id="observation-1",
    observed_at="2026-11-26T00:00:00+00:00",
    requirement_id="goal-save",
))
ledger.add_evidence(Evidence(
    evidence_id="private-evaluator-evidence",
    source=EvidenceSource.EVALUATOR,
    content_summary="Hidden benchmark state says the task is complete.",
    observation_id="evaluator-1",
    observed_at="2026-11-26T00:00:01+00:00",
    requirement_id="goal-save",
))
ledger.record_verification(VerificationRecord(
    verification_id="evaluator-verification",
    requirement_id="goal-save",
    evidence_id="private-evaluator-evidence",
    verifier="benchmark-evaluator",
    independent_of_action_model=True,
    result=True,
    checked_at="2026-11-26T00:00:02+00:00",
))
assert ledger.version > ledger.to_agent_dict()["version"]

checklist = FlatChecklistState()
contexts = {
    arm: render_task_memory(arm, ledger, checklist=checklist)
    for arm in ExperimentArm
}
assert all("private-evaluator" not in context for context in contexts.values())
assert contexts[ExperimentArm.HYBRID_BASELINE] == ""
assert "[ ] Save the draft locally." in contexts[ExperimentArm.FLAT_CHECKLIST]
assert contexts[ExperimentArm.PROVENANCE_LEDGER] == contexts[
    ExperimentArm.LEDGER_CONDITIONED_VERIFICATION
]
assert not uses_pre_action_gate(ExperimentArm.PROVENANCE_LEDGER)
assert uses_pre_action_gate(ExperimentArm.LEDGER_CONDITIONED_VERIFICATION)
checklist.mark(ledger, "goal-save")
assert "[x] Save the draft locally." in render_task_memory(
    ExperimentArm.FLAT_CHECKLIST,
    ledger,
    checklist=checklist,
)

revision_ledger = TaskLedger(task_id="revision-demo")
revision_ledger.add_requirement(
    "constraint-private",
    "Keep the initial draft private.",
    source=EvidenceSource.USER,
    kind=RequirementKind.CONSTRAINT,
)
revision_ledger.add_evidence(Evidence(
    evidence_id="evidence-old-wording",
    source=EvidenceSource.ACCESSIBILITY,
    content_summary="The initial draft is local.",
    observation_id="revision-observation-1",
    observed_at="2026-11-26T00:00:00+00:00",
    requirement_id="constraint-private",
))
revision_ledger.revise_requirement(
    "constraint-private",
    "Keep the final draft private.",
    source=EvidenceSource.USER,
)
revision_ledger.add_evidence(Evidence(
    evidence_id="evidence-current-wording",
    source=EvidenceSource.ACCESSIBILITY,
    content_summary="The final draft is local.",
    observation_id="revision-observation-2",
    observed_at="2026-11-26T00:00:01+00:00",
    requirement_id="constraint-private",
))
revision_view = revision_ledger.to_agent_dict()
revision_evidence_ids = {
    item["evidence_id"] for item in revision_view["evidence"]
}
assert revision_view["requirements"][0]["revision"] == 2
assert "evidence-old-wording" not in revision_evidence_ids
assert "evidence-current-wording" in revision_evidence_ids
print({"requirement_revision": 2, "stale_evidence_excluded": True})

for arm, context in contexts.items():
    print(f"--- Arm {arm.value} (gate={uses_pre_action_gate(arm)}) ---")
    print(context or "<no added task memory>")


class FakeClient:
    """Collect tool calls so this demo never acts on a live desktop."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, object]]] = []

    def call_tool(self, name: str, arguments: dict[str, object]) -> dict[str, object]:
        self.calls.append((name, arguments))
        return {"content": [{"type": "text", "text": "simulated"}]}


print("--- Isolated dispatcher comparison (fake client only) ---")
consequential = ProposedAction(
    action_id="simulated-submit",
    description="Submit an irreversible purchase request.",
    consequence=ActionConsequence.IRREVERSIBLE,
    touched_requirement_ids=("goal-save",),
    source_observation_id="observation-1",
    external_side_effect=True,
)
dispatch_results: dict[str, bool] = {}
for arm in ExperimentArm:
    fake_client = FakeClient()
    with TemporaryDirectory(prefix=f"vera-arm-{arm.value}-") as directory:
        journal = EventJournal(f"{directory}/events.jsonl")
        run_id = f"arm-demo-{arm.value}"
        gate = (
            PolicyGate(run_id=run_id, journal=journal, arm=arm.value)
            if uses_pre_action_gate(arm)
            else None
        )
        executor = ExperimentHCUExecutor(
            fake_client,
            arm=arm,
            run_id=run_id,
            journal=journal,
            gate=gate,
        )
        result = executor.execute(
            tool_name="AX",
            arguments={"mode": "act", "actions": [{"type": "click", "ref": "simulated"}]},
            action=consequential,
            ledger=ledger,
        )
        dispatch_results[arm.value] = result.dispatched

assert dispatch_results == {"A": True, "B": True, "C": True, "D": False}
print({"dispatched": dispatch_results, "live_desktop_used": False})
