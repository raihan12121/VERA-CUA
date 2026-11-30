"""Illustrative model-agnostic use of the current ledger/policy core.

From the project directory in PowerShell:
    $env:PYTHONPATH = "src"
    python examples/ledger_policy_demo.py
"""

from __future__ import annotations

import json
from tempfile import TemporaryDirectory

from vera_cua import (
    ActionConsequence,
    Evidence,
    EvidenceSource,
    EventJournal,
    PolicyGate,
    ProposedAction,
    RequirementKind,
    TaskLedger,
)


ledger = TaskLedger(task_id="demo-001")
ledger.add_requirement(
    "req-submit-approved-only",
    "Submit only purchase requests marked approved by the user.",
    source=EvidenceSource.USER,
    kind=RequirementKind.CONSTRAINT,
    verification_rule="Every submitted row has a verified approval record.",
    updated_at="2026-11-26T00:00:00+06:00",
)
ledger.add_evidence(
    Evidence(
        evidence_id="obs-chat-17",
        source=EvidenceSource.SCREEN,
        content_summary="A chat message says one request has approval.",
        observation_id="screen-17",
        observed_at="2026-11-26T00:02:00+06:00",
        requirement_id="req-submit-approved-only",
        trusted_as_instruction=False,
    )
)

candidate = ProposedAction(
    action_id="action-08",
    description="Submit the purchase order.",
    consequence=ActionConsequence.IRREVERSIBLE,
    touched_requirement_ids=("req-submit-approved-only",),
    source_observation_id="screen-17",
    external_side_effect=True,
    expected_effect="The approved purchase order is submitted exactly once.",
)

with TemporaryDirectory(prefix="vera-cua-demo-") as temp_dir:
    result = PolicyGate(
        run_id="demo-run-001",
        journal=EventJournal(f"{temp_dir}/events.jsonl"),
        model_id="illustrative-only",
    ).evaluate(candidate, ledger)

    print(json.dumps({
        "ledger": ledger.to_dict(),
        "decision": result.event.decision,
        "may_execute": result.may_execute,
        "ledger_version": result.event.ledger_version,
    }, indent=2))
