from langgraph.graph import StateGraph, START, END

from app.c1.graph.state import C1State

from app.c1.graph.nodes import (
    classification_node,
    workflow_selection_node,
    route_after_workflow_selection,
    agent_chain_selection_node,
    output_validation_node,
    routing_decision_node,
)


def route_after_classification_result(state: C1State) -> str:
    """
    Routes valid classifications to workflow selection.

    The workflow-selection node checks the confidence threshold.
    Invalid classifications go directly to routing decision.
    """

    if state.get("status") == "classified":
        return "workflow_selection"

    return "routing_decision"


def build_c1_graph():
    """
    Builds and compiles the Care Compass C1 LangGraph.

    Successful flow:

        START
          |
        Classification
          |
        Workflow Selection
          |
        Agent Chain Selection
          |
        Output Validation
          |
        Routing Decision
          |
         END

    Unsuccessful flow:

        Classification / Workflow Selection
          |
        Routing Decision
          |
         END

    C1 selects and validates the workflow and agent chain.
    C2 is responsible for executing the selected agents.
    """

    graph = StateGraph(C1State)

    # -----------------------------------------
    # REGISTER NODES
    # -----------------------------------------

    graph.add_node(
        "classification",
        classification_node
    )

    graph.add_node(
        "workflow_selection",
        workflow_selection_node
    )

    graph.add_node(
        "agent_chain_selection",
        agent_chain_selection_node
    )

    graph.add_node(
        "output_validation",
        output_validation_node
    )

    graph.add_node(
        "routing_decision",
        routing_decision_node
    )

    # -----------------------------------------
    # DEFINE EXECUTION SEQUENCE
    # -----------------------------------------

    graph.add_edge(
        START,
        "classification"
    )

    graph.add_conditional_edges(
        "classification",
        route_after_classification_result,
        {
            "workflow_selection": "workflow_selection",
            "routing_decision": "routing_decision",
        }
    )

    graph.add_conditional_edges(
        "workflow_selection",
        route_after_workflow_selection,
        {
            "agent_chain_selection": "agent_chain_selection",
            "routing_decision": "routing_decision",
        }
    )

    graph.add_edge(
        "agent_chain_selection",
        "output_validation"
    )

    graph.add_edge(
        "output_validation",
        "routing_decision"
    )

    graph.add_edge(
        "routing_decision",
        END
    )

    return graph.compile()


# Create executable C1 application
c1_app = build_c1_graph()
