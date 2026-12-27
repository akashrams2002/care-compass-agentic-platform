
from langgraph.graph import StateGraph, START, END

from app.c2.graph.state import C2SupervisorState
from app.c2.graph.nodes import (
    initialize_state_node,
    authorization_gate_node,
    execution_planner_node,
    execution_group_manager_node,
    result_aggregation_node,
)


def authorization_router(state: C2SupervisorState) -> str:
    if state.get("execution_authorized", False):
        return "authorized"
    return "blocked"


def build_supervisor_graph():
    builder = StateGraph(C2SupervisorState)

    builder.add_node("initialize_state", initialize_state_node)
    builder.add_node("authorization_gate", authorization_gate_node)
    builder.add_node("execution_planner", execution_planner_node)
    builder.add_node("execution_group_manager", execution_group_manager_node)
    builder.add_node("result_aggregation", result_aggregation_node)

    builder.add_edge(START, "initialize_state")
    builder.add_edge("initialize_state", "authorization_gate")

    builder.add_conditional_edges(
        "authorization_gate",
        authorization_router,
        {
            "authorized": "execution_planner",
            "blocked": END,
        },
    )

    builder.add_edge("execution_planner", "execution_group_manager")
    builder.add_edge("execution_group_manager", "result_aggregation")
    builder.add_edge("result_aggregation", END)

    return builder.compile()


supervisor_graph = build_supervisor_graph()
