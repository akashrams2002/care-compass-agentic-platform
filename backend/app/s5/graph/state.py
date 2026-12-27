
from typing import Any, TypedDict

from app.s5.models.input_schema import ExplanationRequest


class ExplanationState(TypedDict, total=False):
    """
    Shared state for the Care Compass S5 LangGraph workflow.

    Each LangGraph node reads from and updates this state.
    """

    # Original incoming request
    request_payload: dict[str, Any]

    # Validated request
    request: ExplanationRequest

    # Deterministic processing results
    factor_mapping: dict[str, Any]
    evidence_validation: dict[str, Any]
    uncertainty_information: dict[str, Any]

    # Prepared explanation context
    explanation_context: dict[str, Any]

    # Generated Gemini prompt
    explanation_prompt: str

    # Raw response returned by Gemini
    raw_gemini_output: str

    # Parsed and validated explanation
    generated_explanation: dict[str, Any]

    # Final structured response
    response: dict[str, Any]

    # Execution tracking
    processing_status: str
    generation_status: str

    # Error handling
    error: str | None
