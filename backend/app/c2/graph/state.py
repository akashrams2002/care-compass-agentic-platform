
from typing import Any, TypedDict


class C2SupervisorState(TypedDict, total=False):
    # Original C1 JSON handoff
    handoff: dict[str, Any]

    # Request identification
    request_id: str
    decision_id: str
    workflow_id: str

    # Supervisor initialization
    supervisor_status: str
    current_node: str

    # C2-owned authorization
    authorization_checked: bool
    execution_authorized: bool
    authorization_reason: str

    # Execution planning
    execution_plan: dict[str, Any]
    total_agents: int
    total_groups: int

    # Execution
    execution_status: str
    execution_result: dict[str, Any]
    aggregated_result: dict[str, Any]

    # Error handling
    errors: list[str]

    # Final status
    final_status: str

