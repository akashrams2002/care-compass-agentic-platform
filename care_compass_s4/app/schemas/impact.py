
from datetime import datetime, timezone
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class ImpactedEntity(BaseModel):
    """Represents an entity affected by an operational disruption."""

    model_config = ConfigDict(extra="forbid")

    entity_id: str = Field(..., min_length=1)
    entity_type: Literal["hospital", "shipment", "patient"]

    disruption_id: str = Field(..., min_length=1)

    impact_description: str | None = None
    severity: str | None = None

    impact_start_time: datetime | None = None
    impact_end_time: datetime | None = None

    source_id: str | None = None
    source_system: str | None = None

    dependency_reference: str | None = None

    metadata: dict[str, Any] = Field(default_factory=dict)

    identified_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc)
    )


class ImpactAssessment(BaseModel):
    """Contains the overall impact assessment for a disruption."""

    model_config = ConfigDict(extra="forbid")

    disruption_id: str = Field(..., min_length=1)

    impacted_hospitals: list[ImpactedEntity] = Field(
        default_factory=list
    )

    impacted_shipments: list[ImpactedEntity] = Field(
        default_factory=list
    )

    impacted_patients: list[ImpactedEntity] = Field(
        default_factory=list
    )

    overall_severity: str | None = None

    impact_summary: str | None = None

    assessed_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc)
    )

    @property
    def total_impacted_entities(self) -> int:
        return (
            len(self.impacted_hospitals)
            + len(self.impacted_shipments)
            + len(self.impacted_patients)
        )
