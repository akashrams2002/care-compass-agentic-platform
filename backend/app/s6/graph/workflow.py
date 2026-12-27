
from typing import Any

from langgraph.graph import StateGraph, START, END

from app.s6.graph.state import S6State

from app.s6.graph.nodes import (
    input_validation_node,
    query_classification_node,
    authorization_node,
    memory_retrieval_node,
    data_retrieval_node,
    synthesis_node,
    evidence_validation_node,
    response_node,
    error_node,
)


# =====================================================
# 1. CONDITIONAL ROUTING FUNCTIONS
# =====================================================

def route_after_input(state: S6State) -> str:
    """
    Routes execution after input validation.
    """

    if state.get("execution_status") == "failed":
        return "error"

    return "classify"


def route_after_classification(state: S6State) -> str:
    """
    Routes execution after query classification.
    """

    if state.get("execution_status") == "failed":
        return "error"

    if state.get("clarification_required"):
        return "clarification"

    return "authorize"


def route_after_authorization(state: S6State) -> str:
    """
    Stops execution when authorization is denied.
    """

    if state.get("authorization_decision") != "ALLOW":
        return "response"

    return "memory"


def route_after_synthesis(state: S6State) -> str:
    """
    Routes successful synthesis to evidence validation.
    """

    if state.get("synthesis_status") == "success":
        return "evidence"

    return "response"


# =====================================================
# 2. CLARIFICATION RESPONSE NODE
# =====================================================

def clarification_response_node(
    state: S6State,
) -> dict[str, Any]:
    """
    Produces a clarification response without
    accessing operational information.
    """

    message = state.get(
        "clarification_message"
    ) or "Please provide additional information."

    response = {
        "request_id": state.get("request_id", ""),
        "response_type": state.get("query_type", "unknown"),
        "response_status": "clarification_required",
        "answer": message,
        "key_facts": [],
        "operational_status": "unknown",
        "identified_risks": [],
        "recommendations": [],
        "evidence_sources": [],
        "limitations": [
            "Additional information is required."
        ],
        "clarification_required": True,
        "clarification_message": message,
        "error_code": None,
        "error_message": None,
    }

    return {
        "response": response,
        "response_type": response["response_type"],
        "response_status": "clarification_required",
        "final_answer": message,
        "execution_status": "clarification_required",
    }


# =====================================================
# 3. BUILD S6 LANGGRAPH WORKFLOW
# =====================================================

def build_s6_graph():
    """
    Constructs the S6 Operations Copilot
    and Briefing Agent workflow.
    """

    workflow = StateGraph(S6State)

    # -------------------------------------------------
    # REGISTER NODES
    # -------------------------------------------------

    workflow.add_node(
        "input_validation",
        input_validation_node,
    )

    workflow.add_node(
        "query_classification",
        query_classification_node,
    )

    workflow.add_node(
        "authorization",
        authorization_node,
    )

    workflow.add_node(
        "memory_retrieval",
        memory_retrieval_node,
    )

    workflow.add_node(
        "data_retrieval",
        data_retrieval_node,
    )

    workflow.add_node(
        "synthesis",
        synthesis_node,
    )

    workflow.add_node(
        "evidence_validation",
        evidence_validation_node,
    )

    workflow.add_node(
        "response",
        response_node,
    )

    workflow.add_node(
        "clarification_response",
        clarification_response_node,
    )

    workflow.add_node(
        "error",
        error_node,
    )

    # -------------------------------------------------
    # DEFINE INITIAL EDGE
    # -------------------------------------------------

    workflow.add_edge(
        START,
        "input_validation",
    )

    # -------------------------------------------------
    # INPUT VALIDATION ROUTING
    # -------------------------------------------------

    workflow.add_conditional_edges(
        "input_validation",
        route_after_input,
        {
            "classify": "query_classification",
            "error": "error",
        },
    )

    # -------------------------------------------------
    # QUERY CLASSIFICATION ROUTING
    # -------------------------------------------------

    workflow.add_conditional_edges(
        "query_classification",
        route_after_classification,
        {
            "authorize": "authorization",
            "clarification": "clarification_response",
            "error": "error",
        },
    )

    # -------------------------------------------------
    # AUTHORIZATION ROUTING
    # -------------------------------------------------

    workflow.add_conditional_edges(
        "authorization",
        route_after_authorization,
        {
            "memory": "memory_retrieval",
            "response": "response",
        },
    )

    # -------------------------------------------------
    # MEMORY AND DATA RETRIEVAL
    # -------------------------------------------------

    workflow.add_edge(
        "memory_retrieval",
        "data_retrieval",
    )

    workflow.add_edge(
        "data_retrieval",
        "synthesis",
    )

    # -------------------------------------------------
    # SYNTHESIS ROUTING
    # -------------------------------------------------

    workflow.add_conditional_edges(
        "synthesis",
        route_after_synthesis,
        {
            "evidence": "evidence_validation",
            "response": "response",
        },
    )

    # -------------------------------------------------
    # FINAL RESPONSE
    # -------------------------------------------------

    workflow.add_edge(
        "evidence_validation",
        "response",
    )

    workflow.add_edge(
        "response",
        END,
    )

    workflow.add_edge(
        "clarification_response",
        END,
    )

    workflow.add_edge(
        "error",
        END,
    )

    # -------------------------------------------------
    # COMPILE GRAPH
    # -------------------------------------------------

    return workflow.compile()


# =====================================================
# 4. DEFAULT COMPILED S6 GRAPH
# =====================================================

s6_graph = build_s6_graph()


# =====================================================
# 5. PUBLIC GRAPH ACCESS
# =====================================================

def get_s6_graph():
    """
    Returns the compiled S6 LangGraph application.
    """

    return s6_graph


def execute_s6(
    request: dict[str, Any],
) -> dict[str, Any]:
    """
    Executes the S6 workflow.

    Accepts an operator request as a dictionary
    and returns the final LangGraph state.
    """

    if not isinstance(request, dict):
        raise ValueError(
            "S6 request must be a dictionary."
        )

    result = s6_graph.invoke(request)

    return result
