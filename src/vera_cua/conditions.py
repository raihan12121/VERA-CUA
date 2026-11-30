"""Matched task-memory projections for the planned A/B/C/D study."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from enum import StrEnum

from .ledger import TaskLedger


class ExperimentArm(StrEnum):
    HYBRID_BASELINE = "A"
    FLAT_CHECKLIST = "B"
    PROVENANCE_LEDGER = "C"
    LEDGER_CONDITIONED_VERIFICATION = "D"


def uses_pre_action_gate(arm: ExperimentArm) -> bool:
    """Only arm D adds the ledger-conditioned pre-action gate."""
    arm = ExperimentArm(arm)
    return arm is ExperimentArm.LEDGER_CONDITIONED_VERIFICATION


@dataclass(slots=True)
class FlatChecklistState:
    """Plain completion flags with no evidence provenance or selector rules."""

    completed: dict[str, tuple[int, bool]] = field(default_factory=dict)

    def mark(self, ledger: TaskLedger, requirement_id: str, completed: bool = True) -> None:
        requirement = ledger.get_requirement(requirement_id)
        self.completed[requirement_id] = (requirement.revision, bool(completed))

    def is_complete(self, ledger: TaskLedger, requirement_id: str) -> bool:
        requirement = ledger.get_requirement(requirement_id)
        recorded = self.completed.get(requirement_id)
        return recorded == (requirement.revision, True)


def render_task_memory(
    arm: ExperimentArm,
    ledger: TaskLedger,
    *,
    checklist: FlatChecklistState | None = None,
) -> str:
    """Render only the added memory supplied by an experiment arm.

    Arms C and D receive the same structured memory. Their difference is the
    explicit verification gate, allowing the study to separate representation
    from policy. The evaluator-only evidence projection is filtered by the
    ledger before any arm context is built.
    """
    arm = ExperimentArm(arm)
    if arm is ExperimentArm.HYBRID_BASELINE:
        return ""
    if arm is ExperimentArm.FLAT_CHECKLIST:
        lines = ["Task requirements:"]
        checklist = checklist or FlatChecklistState()
        known_requirements = set(ledger.requirements)
        unknown = set(checklist.completed) - known_requirements
        if unknown:
            raise ValueError(f"Checklist has unknown requirement IDs: {sorted(unknown)}")
        for requirement in ledger.requirements.values():
            checked = checklist.is_complete(ledger, requirement.requirement_id)
            mark = "x" if checked else " "
            lines.append(f"- [{mark}] {requirement.text}")
        return "\n".join(lines)
    return json.dumps(ledger.to_agent_dict(), indent=2, sort_keys=True)
