"""Pre-action verification gate and trace emission."""

from __future__ import annotations

from dataclasses import dataclass
from uuid import uuid4

from .events import TrajectoryEvent
from .journal import EventJournal
from .ledger import TaskLedger
from .models import ProposedAction
from .policy import VerificationDecision, VerificationPolicy


@dataclass(frozen=True, slots=True)
class GateResult:
    decision: VerificationDecision
    may_execute: bool
    event: TrajectoryEvent


class PolicyGate:
    """Evaluate a proposed action, pause when needed, and record the decision.

    The gate does not operate a desktop. An HCU or other driver must call it
    before dispatch and must honor ``may_execute``. This keeps the experiment
    policy independent of any one model API or UI provider.
    """

    def __init__(
        self,
        *,
        run_id: str,
        journal: EventJournal,
        policy: VerificationPolicy | None = None,
        model_id: str | None = None,
        arm: str = "ledger_conditioned_verification",
    ) -> None:
        if not run_id.strip():
            raise ValueError("run_id must be non-empty")
        if not arm.strip():
            raise ValueError("arm must be non-empty")
        self.run_id = run_id
        self.journal = journal
        self.policy = policy or VerificationPolicy()
        self.model_id = model_id
        self.arm = arm

    def evaluate(self, action: ProposedAction, ledger: TaskLedger) -> GateResult:
        decision = self.policy.select(action, ledger)
        event = TrajectoryEvent(
            run_id=self.run_id,
            task_id=ledger.task_id,
            event_type="verification_gate_decision",
            event_id=str(uuid4()),
            model_id=self.model_id,
            arm=self.arm,
            observation_id=action.source_observation_id,
            action_id=action.action_id,
            ledger_version=ledger.version,
            decision={
                "level": decision.level.value,
                "reasons": list(decision.reasons),
                "touched_requirement_ids": list(action.touched_requirement_ids),
                "requires_pause_before_execution": decision.requires_pause_before_execution,
                "may_execute": not decision.requires_pause_before_execution,
            },
        )
        self.journal.append(event)
        return GateResult(
            decision=decision,
            may_execute=not decision.requires_pause_before_execution,
            event=event,
        )
