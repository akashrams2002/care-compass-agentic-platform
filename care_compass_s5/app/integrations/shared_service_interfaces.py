
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.models.input_schema import ExplanationRequest
from app.models.output_schema import ExplanationResponse


class IntegrationBaseModel(BaseModel):
    """Base model for S5 integration contracts."""

    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True
    )


class S5InvocationEnvelope(IntegrationBaseModel):
    """
    Standard request envelope for invoking S5 from C2 or S6.

    The original explanation request remains the authoritative
    source of decision, factor, evidence and confidence information.
    """

    source_component: Literal["C2", "S6"]

    selected_agent_id: str = Field(min_length=1)
    selected_agent_name: str = Field(min_length=1)

    source_request_id: str = Field(min_length=1)
    source_decision_id: str = Field(min_length=1)
    workflow_id: str = Field(min_length=1)

    mock_execution: bool = False

    explanation_request: ExplanationRequest


class S5IntegrationResponse(IntegrationBaseModel):
    """Standard response envelope returned by S5."""

    source_component: Literal["C2", "S6"]

    selected_agent_id: str
    selected_agent_name: str

    source_request_id: str
    source_decision_id: str
    workflow_id: str

    mock_execution: bool

    explanation_response: ExplanationResponse


class S5SelectedAgentReference(IntegrationBaseModel):
    """
    Identifies one successfully executed specialist agent.

    This model deliberately does not construct an explanation
    request from generic mock execution output.
    """

    agent_id: str = Field(min_length=1)
    agent_name: str = Field(min_length=1)

    execution_id: str = Field(min_length=1)

    status: Literal["SUCCESS"]

    mock_execution: bool = False

    output: dict[str, Any] = Field(default_factory=dict)


class S5IntegrationError(Exception):
    """Raised when an S5 integration contract is invalid."""
