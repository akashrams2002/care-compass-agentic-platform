
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class BaseSchema(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True
    )


class FactorExplanation(BaseSchema):
    factor_id: str
    explanation: str

    evidence_ids: list[str] = Field(
        default_factory=list
    )


class DecisionExplanation(BaseSchema):
    title: str
    summary: str

    contributing_factors: list[FactorExplanation] = Field(
        default_factory=list
    )


class EvidenceReference(BaseSchema):
    evidence_id: str
    source_id: str | None = None


class ValidationResult(BaseSchema):
    evidence_reference_status: str
    factor_mapping_status: str

    unsupported_claims: list[str] = Field(
        default_factory=list
    )


class ExplanationResponse(BaseSchema):
    request_id: str
    explanation_id: str

    domain: Literal["CARE", "DEVICE"]

    source_agent_id: str

    explanation_status: Literal[
        "SUCCESS",
        "INSUFFICIENT_INFORMATION",
        "VALIDATION_FAILED",
        "NOT_IMPLEMENTED",
        "ERROR"
    ]

    decision_explanation: DecisionExplanation | None = None

    facts: list[str] = Field(default_factory=list)

    assumptions: list[str] = Field(default_factory=list)

    uncertainties: list[str] = Field(default_factory=list)

    evidence_references: list[EvidenceReference] = Field(
        default_factory=list
    )

    limitations: list[str] = Field(default_factory=list)

    validation: ValidationResult

    metadata: dict[str, Any] = Field(default_factory=dict)
