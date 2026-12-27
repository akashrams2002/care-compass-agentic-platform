"""In-process C2 Supervisor application adapter."""
from typing import Any

from app.c2.graph.workflow import supervisor_graph
from app.c2.supervisor.handoff_validator import validate_c1_handoff


def process_routing_decision(routing_decision: dict[str, Any]) -> dict[str, Any]:
    """Validate a C1 decision, run the existing C2 graph, and label mock output."""
    handoff = validate_c1_handoff(routing_decision)
    graph_result = supervisor_graph.invoke({"handoff": handoff.model_dump(mode="json")})
    result = {
        "c2_status": graph_result.get("final_status", "UNKNOWN"),
        "execution_authorized": graph_result.get("execution_authorized", False),
        "authorization_reason": graph_result.get("authorization_reason", ""),
        "execution_status": graph_result.get("execution_status", "NOT_STARTED"),
        "request_id": graph_result.get("request_id"),
        "decision_id": graph_result.get("decision_id"),
        "workflow_id": graph_result.get("workflow_id"),
        "total_agents": graph_result.get("total_agents", 0),
        "total_groups": graph_result.get("total_groups", 0),
        "execution_plan": graph_result.get("execution_plan", {}),
        "execution_result": graph_result.get("execution_result", {}),
        "aggregated_result": graph_result.get("aggregated_result", {}),
        "errors": graph_result.get("errors", []),
    }
    agent_results = result["aggregated_result"].get("agent_results", [])
    result["mock_execution"] = bool(agent_results) and all(
        agent.get("mock_execution") is True for agent in agent_results
    )
    return result
