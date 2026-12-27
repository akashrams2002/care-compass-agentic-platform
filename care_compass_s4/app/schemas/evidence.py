
from datetime import datetime, timezone
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class EvidenceRecord(BaseModel):
    """Represents traceable evidence supporting an S4 assessment."""

    model_config = ConfigDict(extra="forbid")

    evidence_id: str = Field(..., min_length=1)

    disruption_id: str = Field(..., min_length=1)

    entity_id: str | None = None

    entity_type: Literal[
        "hospital",
        "shipment",
        "patient",
        "disruption",
        "recovery",
    ] | None = None

    evidence_type: str = Field(..., min_length=1)

    description: str | None = None

    source_id: str | None = None
    source_system: str | None = None

    reference: str | None = None

    observed_at: datetime | None = None

    recorded_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc)
    )

    metadata: dict[str, Any] = Field(default_factory=dict)
