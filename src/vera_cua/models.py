"""Typed data structures shared by the ledger, policy, and future adapters."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any


class EvidenceSource(StrEnum):
    USER = "user"
    SCREEN = "screen"
    ACCESSIBILITY = "accessibility"
    DOM = "dom"
    APPLICATION_STATE = "application_state"
    EVALUATOR = "evaluator"
    AGENT = "agent"


class RequirementStatus(StrEnum):
    OPEN = "open"
    SUPPORTED = "supported"
    VERIFIED = "verified"
    CONTRADICTED = "contradicted"
    UNRESOLVED = "unresolved"


class RequirementKind(StrEnum):
    GOAL = "goal"
    CONSTRAINT = "constraint"


class ActionConsequence(StrEnum):
    REVERSIBLE = "reversible"
    COMPENSATABLE = "compensatable"
    IRREVERSIBLE = "irreversible"
    UNKNOWN = "unknown"


class VerificationLevel(StrEnum):
    DIRECT = "direct"
    REFRESH_AND_GROUND = "refresh_and_ground"
    CROSS_CHANNEL = "cross_channel"
    LEDGER_CRITIC = "ledger_critic"
    USER_CONFIRMATION = "user_confirmation"


@dataclass(frozen=True, slots=True)
class Evidence:
    evidence_id: str
    source: EvidenceSource
    content_summary: str
    observation_id: str
    observed_at: str
    requirement_id: str | None = None
    requirement_revision: int | None = None
    trusted_as_instruction: bool = False
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class Requirement:
    requirement_id: str
    text: str
    source: EvidenceSource
    revision: int = 1
    kind: RequirementKind = RequirementKind.CONSTRAINT
    status: RequirementStatus = RequirementStatus.OPEN
    evidence_ids: list[str] = field(default_factory=list)
    verification_rule: str | None = None
    updated_at: str | None = None


@dataclass(frozen=True, slots=True)
class ProposedAction:
    action_id: str
    description: str
    consequence: ActionConsequence
    touched_requirement_ids: tuple[str, ...] = ()
    source_observation_id: str | None = None
    evidence_conflict: bool = False
    evidence_stale: bool = False
    external_side_effect: bool = False
    expected_effect: str | None = None


@dataclass(frozen=True, slots=True)
class VerificationRecord:
    verification_id: str
    requirement_id: str
    evidence_id: str
    verifier: str
    independent_of_action_model: bool
    result: bool
    checked_at: str
