
from datetime import datetime, timezone
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class RecoveryUpdate(BaseModel):
    """Represents a response or recovery update for a disruption."""

    model_config = ConfigDict(extra="forbid")

    update_id: str = Field(..., min_length=1)
    disruption_id: str = Field(..., min_length=1)

    entity_id: str | None = None
    entity_type: str | None = None

    response_status: str | None = None
    recovery_status: str | None = None

    mitigation_description: str | None = None
    recovery_description: str | None = None

    source_id: str | None = None
    source_system: str | None = None

    evidence_references: list[str] = Field(default_factory=list)

    occurred_at: datetime | None = None

    received_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc)
    )

    additional_data: dict[str, Any] = Field(default_factory=dict)


class RecoveryRecord(BaseModel):
    """Maintains the latest response and recovery information."""

    model_config = ConfigDict(extra="forbid")

    disruption_id: str = Field(..., min_length=1)

    response_status: str | None = None
    recovery_status: str | None = None

    latest_update_at: datetime | None = None

    updates: list[RecoveryUpdate] = Field(default_factory=list)

    recovery_evidence: list[str] = Field(default_factory=list)

    last_updated_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc)
    )
