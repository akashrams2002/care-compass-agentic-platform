
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class BaseSchema(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True
    )


class SourceAgent(BaseSchema):
    agent_id: str = Field(min_length=1)
    agent_name: str = Field(min_length=1)


class Decision(BaseSchema):
    decision_id: str = Field(min_length=1)

    decision_type: Literal[
        "flag",
        "risk_assessment",
        "alert",
        "decision",
        "recommendation",
        "sla_status",
        "other"
    ]

    decision_label: str = Field(min_length=1)
    decision_value: Any


class ContributingFactor(BaseSchema):
    factor_id: str = Field(min_length=1)
    description: str = Field(min_length=1)
    value: Any | None = None
    evidence_ids: list[str] = Field(default_factory=list)


class EvidenceItem(BaseSchema):
    evidence_id: str = Field(min_length=1)
    source_id: str | None = None
    source_type: str | None = None
    description: str | None = None
    snippet: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class Confidence(BaseSchema):
    score: float | None = Field(
        default=None,
        ge=0.0,
        le=1.0
    )

    level: str | None = None
    explanation: str | None = None


class UserContext(BaseSchema):
    user_role: str = Field(min_length=1)
    language: str = "en"


class CallerContext(BaseSchema):
    component_id: str = Field(min_length=1)
    request_purpose: str | None = None

    authorization_context: dict[str, Any] = Field(
        default_factory=dict
    )


class ExplanationRequest(BaseSchema):
    request_id: str = Field(min_length=1)
    explanation_id: str = Field(min_length=1)

    domain: Literal["CARE", "DEVICE"]

    source_agent: SourceAgent
    decision: Decision

    contributing_factors: list[ContributingFactor] = Field(
        default_factory=list
    )

    evidence: list[EvidenceItem] = Field(
        default_factory=list
    )

    confidence: Confidence | None = None

    warnings: list[str] = Field(default_factory=list)

    user_context: UserContext

    caller: CallerContext | None = None

    additional_metadata: dict[str, Any] = Field(
        default_factory=dict
    )

    @model_validator(mode="after")
    def validate_unique_ids(self):

        factor_ids = [
            factor.factor_id
            for factor in self.contributing_factors
        ]

        evidence_ids = [
            evidence.evidence_id
            for evidence in self.evidence
        ]

        if len(factor_ids) != len(set(factor_ids)):
            raise ValueError(
                "Duplicate factor_id values are not allowed."
            )

        if len(evidence_ids) != len(set(evidence_ids)):
            raise ValueError(
                "Duplicate evidence_id values are not allowed."
            )

        return self
