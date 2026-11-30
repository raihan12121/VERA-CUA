"""Transparent, rule-based verification selection for the first baseline."""

from __future__ import annotations

from dataclasses import dataclass

from .ledger import TaskLedger
from .models import (
    ActionConsequence,
    ProposedAction,
    RequirementKind,
    VerificationLevel,
)


@dataclass(frozen=True, slots=True)
class VerificationDecision:
    level: VerificationLevel
    reasons: tuple[str, ...]
    requires_pause_before_execution: bool


class VerificationPolicy:
    """Select a verification rung using explicit rules, not a risk score.

    This policy is deliberately uncalibrated. It establishes a reproducible
    baseline before learning thresholds or claiming statistical guarantees.
    """

    def select(self, action: ProposedAction, ledger: TaskLedger) -> VerificationDecision:
        reasons: list[str] = []

        touched = set(action.touched_requirement_ids)
        unknown_requirements = touched - set(ledger.requirements)
        if unknown_requirements:
            reasons.append("action references unknown requirement(s)")
            return VerificationDecision(
                level=VerificationLevel.USER_CONFIRMATION,
                reasons=tuple(reasons),
                requires_pause_before_execution=True,
            )

        if action.consequence is ActionConsequence.UNKNOWN:
            reasons.append("action consequence is unknown")
            return VerificationDecision(
                level=VerificationLevel.USER_CONFIRMATION,
                reasons=tuple(reasons),
                requires_pause_before_execution=True,
            )

        if action.consequence is ActionConsequence.IRREVERSIBLE or action.external_side_effect:
            reasons.append("action may have an irreversible or external side effect")
            return VerificationDecision(
                level=VerificationLevel.USER_CONFIRMATION,
                reasons=tuple(reasons),
                requires_pause_before_execution=True,
            )

        if action.evidence_stale:
            reasons.append("action is grounded in stale observation evidence")
            return VerificationDecision(
                level=VerificationLevel.REFRESH_AND_GROUND,
                reasons=tuple(reasons),
                requires_pause_before_execution=True,
            )

        if action.source_observation_id is None:
            reasons.append("action has no source observation to ground its target")
            return VerificationDecision(
                level=VerificationLevel.REFRESH_AND_GROUND,
                reasons=tuple(reasons),
                requires_pause_before_execution=True,
            )

        if action.evidence_conflict:
            reasons.append("available evidence channels disagree")
            return VerificationDecision(
                level=VerificationLevel.CROSS_CHANNEL,
                reasons=tuple(reasons),
                requires_pause_before_execution=True,
            )

        unresolved_touched_constraints = [
            requirement_id
            for requirement_id in action.touched_requirement_ids
            if requirement_id in ledger.unresolved_requirement_ids(
                kind=RequirementKind.CONSTRAINT
            )
        ]
        if unresolved_touched_constraints:
            reasons.append("action may affect an unverified user constraint")
            return VerificationDecision(
                level=VerificationLevel.LEDGER_CRITIC,
                reasons=tuple(reasons),
                requires_pause_before_execution=True,
            )

        if action.consequence is ActionConsequence.COMPENSATABLE:
            reasons.append("action is compensatable; verify its expected effect")
            return VerificationDecision(
                level=VerificationLevel.REFRESH_AND_GROUND,
                reasons=tuple(reasons),
                requires_pause_before_execution=False,
            )

        return VerificationDecision(
            level=VerificationLevel.DIRECT,
            reasons=("reversible action with no detected evidence conflict",),
            requires_pause_before_execution=False,
        )
