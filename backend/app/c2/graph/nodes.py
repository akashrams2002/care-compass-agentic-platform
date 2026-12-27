
from app.c2.graph.state import C2SupervisorState
from app.c2.config.settings import settings
from app.c2.models.schemas import C1HandoffSchema
from app.c2.supervisor.execution_planner import build_execution_plan
from app.c2.supervisor.execution_group_manager import (
    execution_group_manager,
    ExecutionGroupManagerError,
)


def initialize_state_node(state: C2SupervisorState) -> dict:
    handoff = C1HandoffSchema.model_validate(state["handoff"])

    return {
        "request_id": handoff.request_id,
        "decision_id": handoff.decision_id,
        "workflow_id": handoff.workflow.workflow_id,
        "supervisor_status": "INITIALIZED",
        "current_node": "initialize_state",
        "authorization_checked": False,
        "execution_authorized": False,
        "authorization_reason": "Authorization pending.",
        "execution_plan": {},
        "total_agents": handoff.agent_chain.total_agents,
        "total_groups": len(handoff.agent_chain.execution_groups),
        "execution_status": "NOT_STARTED",
        "execution_result": {},
        "aggregated_result": {},
        "errors": [],
        "final_status": "INITIALIZED",
    }


def authorization_gate_node(state: C2SupervisorState) -> dict:
    """Authorize mock execution under C2 control, never C1 control."""
    handoff = C1HandoffSchema.model_validate(state["handoff"])

    authorized = False
    if not settings.enable_mock_agents:
        reason = "Mock agent execution is disabled."
    elif not handoff.routing_ready:
        reason = "C1 routing decision is not ready."
    elif not handoff.handoff.ready:
        reason = "C1 handoff is not ready."
    elif handoff.execution_started:
        reason = "C1 execution must not have started."
    elif handoff.handoff.execution_permission:
        reason = "C1 cannot authorize C2 execution."
    else:
        authorized = True
        reason = (
            "C2 development authorization granted for the "
            "validated mock-agent execution plan."
        )

    return {
        "authorization_checked": True,
        "execution_authorized": authorized,
        "authorization_reason": reason,
        "supervisor_status": "AUTHORIZED" if authorized else "BLOCKED",
        "current_node": "authorization_gate",
        "final_status": (
            "AUTHORIZATION_GRANTED" if authorized else "AUTHORIZATION_BLOCKED"
        ),
    }


def execution_planner_node(state: C2SupervisorState) -> dict:
    if not state.get("execution_authorized", False):
        return {
            "errors": ["Execution planner called without authorization."],
            "supervisor_status": "BLOCKED",
            "final_status": "AUTHORIZATION_BLOCKED",
        }

    handoff = C1HandoffSchema.model_validate(state["handoff"])
    plan = build_execution_plan(handoff)

    return {
        "execution_plan": plan,
        "total_agents": plan["total_agents"],
        "total_groups": plan["total_groups"],
        "supervisor_status": "PLAN_READY",
        "current_node": "execution_planner",
        "final_status": "EXECUTION_PLAN_READY",
    }


def execution_group_manager_node(state: C2SupervisorState) -> dict:
    """Execute the validated plan through the existing group manager."""
    if not state.get("execution_authorized", False):
        return {
            "execution_status": "NOT_STARTED",
            "supervisor_status": "BLOCKED",
            "current_node": "execution_group_manager",
            "errors": state.get("errors", []) + [
                "Execution manager called without C2 authorization."
            ],
            "final_status": "AUTHORIZATION_BLOCKED",
        }

    execution_plan = state.get("execution_plan")
    if not isinstance(execution_plan, dict) or not execution_plan:
        return {
            "execution_status": "FAILED",
            "supervisor_status": "EXECUTION_FAILED",
            "current_node": "execution_group_manager",
            "errors": state.get("errors", []) + [
                "Execution plan is missing or invalid."
            ],
            "final_status": "EXECUTION_FAILED",
        }

    try:
        manager_result = execution_group_manager.execute(
            execution_plan=execution_plan,
            decision_id=state.get("decision_id"),
            initial_input={"handoff": state.get("handoff", {})},
        )
        result_data = manager_result.to_dict()

        return {
            "execution_plan": execution_plan,
            "execution_result": result_data,
            "execution_status": manager_result.status,
            "supervisor_status": "EXECUTION_FINISHED",
            "current_node": "execution_group_manager",
            "errors": state.get("errors", []),
            "final_status": "EXECUTION_GROUPS_FINISHED",
        }

    except ExecutionGroupManagerError as exc:
        failure_result = {
            "request_id": state.get("request_id"),
            "workflow_id": state.get("workflow_id"),
            "status": "FAILED",
            "total_groups": len(execution_plan.get("execution_groups", [])),
            "successful_groups": 0,
            "failed_groups": 0,
            "skipped_groups": 0,
            "group_results": [],
            "error": str(exc),
        }
        return {
            "execution_result": failure_result,
            "execution_status": "FAILED",
            "supervisor_status": "EXECUTION_FAILED",
            "current_node": "execution_group_manager",
            "errors": state.get("errors", []) + [str(exc)],
            "final_status": "EXECUTION_FAILED",
        }


def result_aggregation_node(state: C2SupervisorState) -> dict:
    """Aggregate group and agent outcomes into one C2 result."""
    execution_result = state.get("execution_result", {})
    group_results = execution_result.get("group_results", [])

    flattened_agent_results = []
    execution_order = []
    total_agents = 0
    successful_agents = 0
    failed_agents = 0
    skipped_agents = 0

    for group_result in group_results:
        group_total = int(group_result.get("total_agents", 0) or 0)
        group_success = int(group_result.get("successful_agents", 0) or 0)
        group_failed = int(group_result.get("failed_agents", 0) or 0)
        group_skipped = int(
            group_result.get(
                "skipped_agents",
                max(group_total - group_success - group_failed, 0),
            ) or 0
        )

        total_agents += group_total
        successful_agents += group_success
        failed_agents += group_failed
        skipped_agents += group_skipped

        for agent_result in group_result.get("agent_results", []):
            flattened_agent_results.append({
                "group_id": group_result.get("group_id"),
                "group_number": group_result.get("group_number"),
                "execution_mode": group_result.get(
                    "execution_mode", group_result.get("mode")
                ),
                **agent_result,
            })

        execution_order.extend(group_result.get("execution_order", []))

    execution_status = execution_result.get(
        "status", state.get("execution_status", "FAILED")
    )
    is_success = execution_status == "SUCCESS"

    aggregated = {
        "request_id": state.get("request_id"),
        "decision_id": state.get("decision_id"),
        "workflow_id": state.get("workflow_id"),
        "status": execution_status,
        "total_groups": execution_result.get(
            "total_groups", state.get("total_groups", 0)
        ),
        "successful_groups": execution_result.get("successful_groups", 0),
        "failed_groups": execution_result.get("failed_groups", 0),
        "skipped_groups": execution_result.get("skipped_groups", 0),
        "total_agents": total_agents or state.get("total_agents", 0),
        "successful_agents": successful_agents,
        "failed_agents": failed_agents,
        "skipped_agents": skipped_agents,
        "agent_results": flattened_agent_results,
        "group_results": group_results,
        "execution_order": execution_order,
        "error": execution_result.get("error"),
    }

    return {
        "aggregated_result": aggregated,
        "execution_status": execution_status,
        "supervisor_status": "COMPLETED" if is_success else "EXECUTION_FAILED",
        "current_node": "result_aggregation",
        "final_status": "EXECUTION_COMPLETED" if is_success else "EXECUTION_FAILED",
    }

