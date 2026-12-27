
from langgraph.graph import END, START, StateGraph

from app.s4.graph.state import S4State
from app.s4.graph.nodes import (
    ingest_disruption_node,
    correlate_alerts_node,
    resolve_dependencies_node,
    assess_impact_node,
    track_recovery_node,
    validate_evidence_node,
    build_response_node,
)


def build_s4_graph():
    """
    Build and compile the S4 Component Resilience Agent workflow.

    Workflow:
        1. Ingest disruption
        2. Correlate alerts
        3. Resolve dependencies
        4. Assess impact
        5. Track recovery
        6. Validate evidence
        7. Build final response
    """

    workflow = StateGraph(S4State)

    # Register workflow nodes
    workflow.add_node(
        "ingest_disruption",
        ingest_disruption_node,
    )

    workflow.add_node(
        "correlate_alerts",
        correlate_alerts_node,
    )

    workflow.add_node(
        "resolve_dependencies",
        resolve_dependencies_node,
    )

    workflow.add_node(
        "assess_impact",
        assess_impact_node,
    )

    workflow.add_node(
        "track_recovery",
        track_recovery_node,
    )

    workflow.add_node(
        "validate_evidence",
        validate_evidence_node,
    )

    workflow.add_node(
        "build_response",
        build_response_node,
    )

    # Define workflow execution order
    workflow.add_edge(START, "ingest_disruption")

    workflow.add_edge(
        "ingest_disruption",
        "correlate_alerts",
    )

    workflow.add_edge(
        "correlate_alerts",
        "resolve_dependencies",
    )

    workflow.add_edge(
        "resolve_dependencies",
        "assess_impact",
    )

    workflow.add_edge(
        "assess_impact",
        "track_recovery",
    )

    workflow.add_edge(
        "track_recovery",
        "validate_evidence",
    )

    workflow.add_edge(
        "validate_evidence",
        "build_response",
    )

    workflow.add_edge(
        "build_response",
        END,
    )

    return workflow.compile()


# Compiled S4 workflow
s4_graph = build_s4_graph()
