"""Provenance-aware task ledger.

Only user-originated entries can create or revise requirements. Environment
observations can be attached as evidence but cannot silently rewrite intent.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace

from .models import (
    Evidence,
    EvidenceSource,
    Requirement,
    RequirementKind,
    RequirementStatus,
    VerificationRecord,
)


class LedgerError(ValueError):
    """Raised when an operation would violate ledger provenance rules."""


@dataclass(slots=True)
class TaskLedger:
    task_id: str
    requirements: dict[str, Requirement] = field(default_factory=dict)
    evidence: dict[str, Evidence] = field(default_factory=dict)
    verifications: dict[str, VerificationRecord] = field(default_factory=dict)
    version: int = 0
    agent_version: int = 0

    def add_requirement(
        self,
        requirement_id: str,
        text: str,
        *,
        source: EvidenceSource,
        kind: RequirementKind = RequirementKind.CONSTRAINT,
        verification_rule: str | None = None,
        updated_at: str | None = None,
    ) -> Requirement:
        if source is not EvidenceSource.USER:
            raise LedgerError("Requirements must originate from a user instruction or explicit user update.")
        if not requirement_id.strip() or not text.strip():
            raise LedgerError("Requirement ID and text must be non-empty.")
        if requirement_id in self.requirements:
            raise LedgerError(f"Requirement already exists: {requirement_id}")
        requirement = Requirement(
            requirement_id=requirement_id,
            text=text,
            source=source,
            kind=kind,
            verification_rule=verification_rule,
            updated_at=updated_at,
        )
        self.requirements[requirement_id] = requirement
        self.version += 1
        self.agent_version += 1
        return requirement

    def revise_requirement(
        self,
        requirement_id: str,
        new_text: str,
        *,
        source: EvidenceSource,
        updated_at: str | None = None,
    ) -> Requirement:
        if source is not EvidenceSource.USER:
            raise LedgerError("Only an explicit user update can revise a requirement.")
        requirement = self.get_requirement(requirement_id)
        if not new_text.strip():
            raise LedgerError("Requirement text must be non-empty.")
        requirement.text = new_text
        requirement.revision += 1
        requirement.status = RequirementStatus.OPEN
        requirement.evidence_ids.clear()
        requirement.updated_at = updated_at
        self.version += 1
        self.agent_version += 1
        return requirement

    def add_evidence(self, evidence: Evidence) -> None:
        if evidence.evidence_id in self.evidence:
            raise LedgerError(f"Evidence already exists: {evidence.evidence_id}")
        if evidence.source is not EvidenceSource.USER and evidence.trusted_as_instruction:
            raise LedgerError("Non-user evidence cannot be marked as a trusted instruction.")
        if evidence.requirement_id is not None:
            requirement = self.get_requirement(evidence.requirement_id)
            if evidence.requirement_revision not in (None, requirement.revision):
                raise LedgerError(
                    "Evidence revision must match the current requirement revision."
                )
            evidence = replace(
                evidence,
                requirement_revision=requirement.revision,
            )
        self.evidence[evidence.evidence_id] = evidence
        if evidence.requirement_id is not None:
            requirement = self.get_requirement(evidence.requirement_id)
            requirement.evidence_ids.append(evidence.evidence_id)
            if requirement.status is RequirementStatus.OPEN:
                requirement.status = RequirementStatus.SUPPORTED
        self.version += 1
        if evidence.source is not EvidenceSource.EVALUATOR:
            self.agent_version += 1

    def record_verification(self, record: VerificationRecord) -> None:
        requirement = self.get_requirement(record.requirement_id)
        evidence = self.evidence.get(record.evidence_id)
        if evidence is None:
            raise LedgerError(f"Unknown evidence: {record.evidence_id}")
        if evidence.requirement_id != record.requirement_id:
            raise LedgerError("Verification evidence must be linked to the same requirement.")
        if evidence.requirement_revision != requirement.revision:
            raise LedgerError("Verification evidence is stale for the current requirement revision.")
        if record.verification_id in self.verifications:
            raise LedgerError(f"Verification already exists: {record.verification_id}")
        self.verifications[record.verification_id] = record
        if record.result and record.independent_of_action_model:
            requirement.status = RequirementStatus.VERIFIED
        elif not record.result:
            requirement.status = RequirementStatus.CONTRADICTED
        self.version += 1
        if evidence.source is not EvidenceSource.EVALUATOR:
            self.agent_version += 1

    def get_requirement(self, requirement_id: str) -> Requirement:
        try:
            return self.requirements[requirement_id]
        except KeyError as exc:
            raise LedgerError(f"Unknown requirement: {requirement_id}") from exc

    def unresolved_requirement_ids(
        self,
        *,
        kind: RequirementKind | None = None,
    ) -> tuple[str, ...]:
        unresolved = {
            RequirementStatus.OPEN,
            RequirementStatus.SUPPORTED,
            RequirementStatus.CONTRADICTED,
            RequirementStatus.UNRESOLVED,
        }
        return tuple(
            requirement_id
            for requirement_id, requirement in self.requirements.items()
            if requirement.status in unresolved
            and (kind is None or requirement.kind is kind)
        )

    def to_dict(self) -> dict[str, object]:
        return {
            "task_id": self.task_id,
            "version": self.version,
            "agent_version": self.agent_version,
            "requirements": [
                {
                    "requirement_id": req.requirement_id,
                    "text": req.text,
                    "source": req.source.value,
                    "revision": req.revision,
                    "kind": req.kind.value,
                    "status": req.status.value,
                    "evidence_ids": list(req.evidence_ids),
                    "verification_rule": req.verification_rule,
                    "updated_at": req.updated_at,
                }
                for req in self.requirements.values()
            ],
            "evidence": [
                {
                    "evidence_id": item.evidence_id,
                    "source": item.source.value,
                    "content_summary": item.content_summary,
                    "observation_id": item.observation_id,
                    "observed_at": item.observed_at,
                    "requirement_id": item.requirement_id,
                    "requirement_revision": item.requirement_revision,
                    "trusted_as_instruction": item.trusted_as_instruction,
                    "metadata": item.metadata,
                }
                for item in self.evidence.values()
            ],
            "verifications": [
                {
                    "verification_id": item.verification_id,
                    "requirement_id": item.requirement_id,
                    "evidence_id": item.evidence_id,
                    "verifier": item.verifier,
                    "independent_of_action_model": item.independent_of_action_model,
                    "result": item.result,
                    "checked_at": item.checked_at,
                }
                for item in self.verifications.values()
            ],
        }

    def to_agent_dict(self) -> dict[str, object]:
        """Return a ledger view that cannot expose evaluator-only evidence.

        Evaluator records are kept for experiment scoring, not supplied to the
        agent. Requirement status is projected from the remaining visible
        evidence and verification records so evaluator-derived status cannot
        leak through after its evidence has been filtered out.
        """
        result = self.to_dict()
        # The full internal version changes for evaluator-only writes. Expose
        # only the counter for state that can appear in this agent projection.
        result["version"] = self.agent_version
        current_evidence_ids = {
            evidence.evidence_id
            for evidence in self.evidence.values()
            if evidence.requirement_id is None
            or evidence.requirement_revision
            == self.get_requirement(evidence.requirement_id).revision
        }
        evaluator_evidence_ids = {
            evidence.evidence_id
            for evidence in self.evidence.values()
            if evidence.source is EvidenceSource.EVALUATOR
        }
        visible_evidence_ids = current_evidence_ids - evaluator_evidence_ids
        result["evidence"] = [
            record
            for record in result["evidence"]
            if record["evidence_id"] in visible_evidence_ids
        ]
        visible_verifications = [
            verification
            for verification in self.verifications.values()
            if verification.evidence_id in visible_evidence_ids
        ]
        result["verifications"] = [
            {
                "verification_id": item.verification_id,
                "requirement_id": item.requirement_id,
                "evidence_id": item.evidence_id,
                "verifier": item.verifier,
                "independent_of_action_model": item.independent_of_action_model,
                "result": item.result,
                "checked_at": item.checked_at,
            }
            for item in visible_verifications
        ]
        visible_evidence_by_requirement: dict[str, list[str]] = {}
        for evidence in self.evidence.values():
            if evidence.requirement_id is not None and evidence.evidence_id in visible_evidence_ids:
                visible_evidence_by_requirement.setdefault(evidence.requirement_id, []).append(evidence.evidence_id)

        projected_requirements = []
        for record in result["requirements"]:
            requirement_id = record["requirement_id"]
            evidence_ids = visible_evidence_by_requirement.get(requirement_id, [])
            verifications = [
                item for item in visible_verifications
                if item.requirement_id == requirement_id
            ]
            successful_independent = any(
                item.result and item.independent_of_action_model for item in verifications
            )
            failed_visible = any(not item.result for item in verifications)
            if successful_independent and failed_visible:
                status = RequirementStatus.UNRESOLVED.value
            elif successful_independent:
                status = RequirementStatus.VERIFIED.value
            elif failed_visible:
                status = RequirementStatus.CONTRADICTED.value
            elif evidence_ids:
                status = RequirementStatus.SUPPORTED.value
            else:
                status = RequirementStatus.OPEN.value
            projected = dict(record)
            projected["status"] = status
            projected["evidence_ids"] = evidence_ids
            projected_requirements.append(projected)
        result["requirements"] = projected_requirements
        return result
