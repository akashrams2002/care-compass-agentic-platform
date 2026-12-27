
from enum import Enum
from typing import Any, Optional

from pydantic import BaseModel, Field


# =====================================================
# 1. QUERY TYPES
# =====================================================

class QueryType(str, Enum):
    OPERATIONAL_QUESTION = "operational_question"
    CASE_SUMMARY = "case_summary"
    INCIDENT_SUMMARY = "incident_summary"
    OPERATIONAL_BRIEFING = "operational_briefing"
    UNKNOWN = "unknown"


# =====================================================
# 2. OPERATOR REQUEST
# =====================================================

class OperatorRequest(BaseModel):
    request_id: Optional[str] = None

    user_query: str = Field(
        ...,
        min_length=1,
        description="Question or briefing request from the operator"
    )

    user_id: str
    user_role: str

    case_id: Optional[str] = None
    workflow_id: Optional[str] = None

    request_context: dict[str, Any] = Field(
        default_factory=dict
    )

    access_context: dict[str, Any] = Field(
        default_factory=dict
    )

    # -------------------------------------------------
    # C2 -> S6 INTEGRATION INPUTS
    # -------------------------------------------------

    agent_outputs: list[dict[str, Any]] = Field(
        default_factory=list,
        description="Agent execution outputs received from C2"
    )

    integration_metadata: dict[str, Any] = Field(
        default_factory=dict,
        description="Metadata describing the upstream C1-C2-S6 integration"
    )


# =====================================================
# 3. QUERY CLASSIFICATION
# =====================================================

class QueryClassification(BaseModel):
    query_type: QueryType

    query_intent: str

    query_entities: dict[str, Any] = Field(
        default_factory=dict
    )

    confidence: float = Field(
        default=0.0,
        ge=0.0,
        le=1.0
    )

    clarification_required: bool = False

    clarification_message: Optional[str] = None


# =====================================================
# 4. EVIDENCE SOURCE
# =====================================================

class EvidenceSource(BaseModel):
    source_id: str

    source_type: str

    source_name: Optional[str] = None

    record_id: Optional[str] = None

    description: Optional[str] = None

    reference: Optional[str] = None

    retrieved_at: Optional[str] = None

    metadata: dict[str, Any] = Field(
        default_factory=dict
    )


# =====================================================
# 5. OPERATIONAL BRIEFING
# =====================================================

class OperationalBriefing(BaseModel):
    title: str

    summary: str

    key_facts: list[str] = Field(
        default_factory=list
    )

    operational_status: str = "unknown"

    identified_risks: list[str] = Field(
        default_factory=list
    )

    recommendations: list[str] = Field(
        default_factory=list
    )

    evidence_sources: list[EvidenceSource] = Field(
        default_factory=list
    )

    limitations: list[str] = Field(
        default_factory=list
    )


# =====================================================
# 6. FINAL S6 RESPONSE
# =====================================================

class S6Response(BaseModel):
    request_id: str

    response_type: QueryType

    response_status: str

    answer: str

    key_facts: list[str] = Field(
        default_factory=list
    )

    operational_status: str = "unknown"

    identified_risks: list[str] = Field(
        default_factory=list
    )

    recommendations: list[str] = Field(
        default_factory=list
    )

    evidence_sources: list[EvidenceSource] = Field(
        default_factory=list
    )

    limitations: list[str] = Field(
        default_factory=list
    )

    clarification_required: bool = False

    clarification_message: Optional[str] = None

    error_code: Optional[str] = None

    error_message: Optional[str] = None
