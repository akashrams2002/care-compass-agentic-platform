from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class H2AssessmentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    patient_id: str = Field(min_length=1, max_length=80)


class H2Availability(BaseModel):
    model_config = ConfigDict(extra="forbid")

    agent: Literal["H2 Adherence Agent"] = "H2 Adherence Agent"
    status: Literal["unavailable"] = "unavailable"
    assessment_available: Literal[False] = False
    evidence_source_status: Literal["not_configured", "configured"] = "not_configured"
    reason_code: Literal[
        "medication_evidence_source_not_configured",
        "h2_assessment_policy_not_approved",
    ] = "medication_evidence_source_not_configured"
    clinical_conclusion: Literal[None] = None
    message: str = (
        "No approved medication-order and medication-taking evidence source "
        "is configured. H2 cannot assess adherence."
    )


class H2UnavailableError(BaseModel):
    model_config = ConfigDict(extra="forbid")

    error: str
    code: str
    assessment_performed: Literal[False] = False
    adherence_conclusion: Literal[None] = None
