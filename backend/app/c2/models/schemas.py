
from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field


class BaseSchema(BaseModel):
    """Allow forward-compatible fields from C1."""

    model_config = ConfigDict(extra="allow")


class WorkflowSchema(BaseSchema):
    workflow_id: str
    workflow_name: Optional[str] = None
    workflow_demo: Optional[str] = None
    description: Optional[str] = None


class ClassificationSchema(BaseSchema):
    intent: Optional[str] = None
    domain: Optional[str] = None
    entities: dict[str, Any] = Field(default_factory=dict)
    confidence: Optional[float] = None


class AgentSchema(BaseSchema):
    demo: str
    agent_id: str
    component: str = ""
    component_type: str = ""
    responsibility: str = ""


class ExecutionGroupSchema(BaseSchema):
    group_id: str
    mode: Literal["parallel", "sequential"]
    agents: list[AgentSchema] = Field(min_length=1)


class AgentChainSchema(BaseSchema):
    total_agents: int = Field(ge=0)
    execution_groups: list[ExecutionGroupSchema]


class SharedServiceSchema(BaseSchema):
    demo: str
    component: str
    invoke_when: list[str] = Field(min_length=1)


class ValidationSchema(BaseSchema):
    validation_status: str
    validation_errors: list[str] = Field(default_factory=list)


class HandoffSchema(BaseSchema):
    target: str
    ready: bool
    execution_permission: bool


class C1HandoffSchema(BaseSchema):
    """
    Represents the actual routing decision produced by C1.

    C1 prepares the handoff but does not authorize
    or execute agents.
    """

    decision_id: str
    request_id: str
    created_at: str

    router: str
    status: str

    routing_ready: bool
    execution_started: bool

    workflow: WorkflowSchema
    classification: ClassificationSchema
    agent_chain: AgentChainSchema

    conditional_shared_services: dict[
        str, SharedServiceSchema
    ] = Field(default_factory=dict)

    validation: ValidationSchema
    handoff: HandoffSchema

