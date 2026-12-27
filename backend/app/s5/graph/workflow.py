
from typing import Any

from langgraph.graph import StateGraph, START, END

from app.s5.graph.state import ExplanationState

from app.s5.graph.nodes import (
    input_validation_node,
    factor_mapping_node,
    evidence_validation_node,
    uncertainty_processing_node,
    explanation_context_node,
    prompt_generation_node,
    create_gemini_generation_node,
    output_validation_node,
    response_construction_node
)


def route_after_gemini_generation(
    state: ExplanationState
) -> str:
    """
    Route successful Gemini generation to output validation.

    Generation failures go directly to response construction.
    """

    if state.get("generation_status") == "GENERATED":
        return "output_validation"

    return "response_construction"


def build_explanation_graph(
    gemini_service: Any = None
):
    """
    Build and compile the complete S5 Explanation Agent workflow.

    Execution stages:

    1. Input Validation
    2. Factor Mapping
    3. Evidence Validation
    4. Uncertainty Processing
    5. Explanation Context Preparation
    6. Prompt Generation
    7. Gemini Explanation Generation
    8. Output Validation
    9. Final Response Construction

    A Gemini service can be injected for testing.
    """

    workflow = StateGraph(ExplanationState)

    # --------------------------------------------------
    # Register existing validation and preparation nodes
    # --------------------------------------------------

    workflow.add_node(
        "input_validation",
        input_validation_node
    )

    workflow.add_node(
        "factor_mapping",
        factor_mapping_node
    )

    workflow.add_node(
        "evidence_validation",
        evidence_validation_node
    )

    workflow.add_node(
        "uncertainty_processing",
        uncertainty_processing_node
    )

    workflow.add_node(
        "explanation_context",
        explanation_context_node
    )

    # --------------------------------------------------
    # Register generation and validation nodes
    # --------------------------------------------------

    workflow.add_node(
        "prompt_generation",
        prompt_generation_node
    )

    workflow.add_node(
        "gemini_generation",
        create_gemini_generation_node(gemini_service)
    )

    workflow.add_node(
        "output_validation",
        output_validation_node
    )

    workflow.add_node(
        "response_construction",
        response_construction_node
    )

    # --------------------------------------------------
    # Define sequential execution
    # --------------------------------------------------

    workflow.add_edge(
        START,
        "input_validation"
    )

    workflow.add_edge(
        "input_validation",
        "factor_mapping"
    )

    workflow.add_edge(
        "factor_mapping",
        "evidence_validation"
    )

    workflow.add_edge(
        "evidence_validation",
        "uncertainty_processing"
    )

    workflow.add_edge(
        "uncertainty_processing",
        "explanation_context"
    )

    workflow.add_edge(
        "explanation_context",
        "prompt_generation"
    )

    workflow.add_edge(
        "prompt_generation",
        "gemini_generation"
    )

    # --------------------------------------------------
    # Conditional routing after Gemini generation
    # --------------------------------------------------

    workflow.add_conditional_edges(
        "gemini_generation",
        route_after_gemini_generation,
        {
            "output_validation": "output_validation",
            "response_construction": "response_construction"
        }
    )

    # --------------------------------------------------
    # Complete the response construction path
    # --------------------------------------------------

    workflow.add_edge(
        "output_validation",
        "response_construction"
    )

    workflow.add_edge(
        "response_construction",
        END
    )

    return workflow.compile()


# Default compiled S5 graph.
# Gemini is initialized only when the generation node executes.
explanation_graph = build_explanation_graph()
