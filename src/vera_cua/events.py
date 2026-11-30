"""JSONL-friendly trajectory events for reproducible experiments."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any


@dataclass(frozen=True, slots=True)
class TrajectoryEvent:
    run_id: str
    task_id: str
    event_type: str
    event_id: str
    timestamp: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    model_id: str | None = None
    arm: str | None = None
    observation_id: str | None = None
    action_id: str | None = None
    ledger_version: int | None = None
    decision: dict[str, Any] | None = None
    outcome: dict[str, Any] | None = None
    cost: dict[str, float] | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
