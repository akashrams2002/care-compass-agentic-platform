
from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.s4.schemas.disruption import DisruptionEvent
from app.s4.schemas.evidence import EvidenceRecord
from app.s4.schemas.impact import ImpactAssessment
from app.s4.schemas.recovery import RecoveryRecord


class S4AgentResponse(BaseModel):
    """Standardized response returned by the S4 Component Resilience Agent."""

    model_config = ConfigDict(extra="forbid")

    agent_id: Literal["S4"] = "S4"

    request_id: str = Field(..., min_length=1)

    disruption: DisruptionEvent

    processing_status: Literal[
        "SUCCESS",
        "PARTIAL_SUCCESS",
        "FAILED",
    ]

    impact_assessment: ImpactAssessment

    recovery_record: RecoveryRecord

    evidence: list[EvidenceRecord] = Field(default_factory=list)

    warnings: list[str] = Field(default_factory=list)

    error_message: str | None = None

    processed_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc)
    )
