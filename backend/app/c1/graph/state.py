from typing import TypedDict, Optional, Any


class C1State(TypedDict, total=False):

    # 1. Incoming request
    request_id: str
    user_input: str
    request_context: dict[str, Any]

    # 2. Classification results
    intent: str
    domain: str
    entities: dict[str, Any]
    confidence: float

    # 3. Workflow selection
    selected_workflow: str
    workflow_name: str
    workflow_resources: list[str]

    # 4. Agent chain selection
    available_agents: list[str]
    selected_agent_chain: list[dict[str, Any]]
    total_agents: int
    agent_selection_status: str
    agent_selection_error: str
    conditional_shared_services: dict[str, Any]

    # 5. Routing output
    routing_output: dict[str, Any]

    # 6. Output validation
    validation_status: str
    validation_errors: list[str]

    # 7. Routing decision and C2 handoff
    routing_decision: dict[str, Any]
    routing_decision_status: str

    # 8. Execution status and errors
    status: str
    error_message: Optional[str]
    clarification_required: bool

    # 9. Controlled routing outcome
    route_outcome: str
    clarification_message: str
    fallback_message: str
