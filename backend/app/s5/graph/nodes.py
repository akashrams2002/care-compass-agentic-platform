
from typing import Any, Callable

from app.s5.graph.state import ExplanationState

from app.s5.models.output_schema import ExplanationResponse

from app.s5.services.input_validator import InputValidator
from app.s5.services.factor_mapping_service import FactorMappingService
from app.s5.services.evidence_validation_service import EvidenceValidationService
from app.s5.services.uncertainty_service import UncertaintyService
from app.s5.services.explanation_service import ExplanationService
from app.s5.services.prompt_builder_service import PromptBuilderService
from app.s5.services.gemini_service import GeminiService, GeminiServiceError
from app.s5.services.output_validation_service import (
    OutputValidationService,
    OutputValidationError
)


def input_validation_node(
    state: ExplanationState
) -> dict[str, Any]:
    """Validate the incoming S5 request."""

    request = InputValidator.validate(
        state["request_payload"]
    )

    return {
        "request": request,
        "processing_status": "INPUT_VALIDATED",
        "generation_status": "PENDING",
        "error": None
    }


def factor_mapping_node(
    state: ExplanationState
) -> dict[str, Any]:
    """Map contributing factors to supplied evidence IDs."""

    request = state["request"]

    result = FactorMappingService.map_factors(request)

    return {
        "factor_mapping": result,
        "processing_status": "FACTORS_MAPPED"
    }


def evidence_validation_node(
    state: ExplanationState
) -> dict[str, Any]:
    """Validate evidence references and source information."""

    request = state["request"]

    mapping_result = state["factor_mapping"]

    result = EvidenceValidationService.validate(
        request,
        mapping_result
    )

    return {
        "evidence_validation": result,
        "processing_status": "EVIDENCE_VALIDATED"
    }


def uncertainty_processing_node(
    state: ExplanationState
) -> dict[str, Any]:
    """Preserve upstream confidence and uncertainty metadata."""

    request = state["request"]

    result = UncertaintyService.process(request)

    return {
        "uncertainty_information": result,
        "processing_status": "UNCERTAINTY_PROCESSED"
    }


def explanation_context_node(
    state: ExplanationState
) -> dict[str, Any]:
    """Prepare grounded context for explanation generation."""

    request = state["request"]

    context = ExplanationService.prepare_explanation_context(
        request=request,
        factor_mapping=state["factor_mapping"],
        evidence_validation=state["evidence_validation"],
        uncertainty_information=state["uncertainty_information"]
    )

    return {
        "explanation_context": context,
        "processing_status": "CONTEXT_PREPARED",
        "generation_status": "PENDING"
    }


def prompt_generation_node(
    state: ExplanationState
) -> dict[str, Any]:
    """Build the structured Gemini prompt."""

    prompt = PromptBuilderService.build_prompt(
        state["explanation_context"]
    )

    return {
        "explanation_prompt": prompt,
        "processing_status": "PROMPT_GENERATED",
        "generation_status": "PROMPT_READY",
        "error": None
    }


def create_gemini_generation_node(
    gemini_service: Any = None
) -> Callable[[ExplanationState], dict[str, Any]]:
    """
    Create a Gemini generation node.

    An injected service can be supplied for testing.
    If no service is injected, GeminiService is initialized
    only when this node is executed.
    """

    def gemini_generation_node(
        state: ExplanationState
    ) -> dict[str, Any]:

        try:
            service = gemini_service

            if service is None:
                service = GeminiService()

            raw_output = service.generate_explanation(
                state["explanation_prompt"]
            )

            if not isinstance(raw_output, str) or not raw_output.strip():
                raise GeminiServiceError(
                    "Gemini returned an empty explanation."
                )

            return {
                "raw_gemini_output": raw_output,
                "processing_status": "GEMINI_GENERATION_COMPLETED",
                "generation_status": "GENERATED",
                "error": None
            }

        except Exception as exc:
            return {
                "raw_gemini_output": "",
                "processing_status": "GEMINI_GENERATION_FAILED",
                "generation_status": "FAILED",
                "error": str(exc)
            }

    return gemini_generation_node


def output_validation_node(
    state: ExplanationState
) -> dict[str, Any]:
    """Validate Gemini output against the S5 contract."""

    try:
        validated_output = OutputValidationService.validate(
            raw_output=state["raw_gemini_output"],
            request=state["request"],
            factor_mapping=state["factor_mapping"],
            evidence_validation=state["evidence_validation"]
        )

        return {
            "generated_explanation": validated_output,
            "processing_status": "OUTPUT_VALIDATED",
            "generation_status": "VALIDATED",
            "error": None
        }

    except OutputValidationError as exc:
        return {
            "generated_explanation": {},
            "processing_status": "OUTPUT_VALIDATION_FAILED",
            "generation_status": "VALIDATION_FAILED",
            "error": str(exc)
        }

    except Exception as exc:
        return {
            "generated_explanation": {},
            "processing_status": "OUTPUT_VALIDATION_FAILED",
            "generation_status": "VALIDATION_FAILED",
            "error": f"Unexpected output validation error: {exc}"
        }


def response_construction_node(
    state: ExplanationState
) -> dict[str, Any]:
    """
    Construct the final S5 response.

    Validated Gemini output is returned as the explanation.
    Generation and validation failures produce structured
    error responses instead of being reported as success.
    """

    request = state["request"]

    generation_status = state.get(
        "generation_status",
        "PENDING"
    )

    error_message = state.get("error")

    if generation_status == "VALIDATED":

        response_data = state["generated_explanation"]

    else:

        if generation_status == "FAILED":
            explanation_status = "ERROR"
            limitation = (
                "S5 could not generate an explanation because "
                "the Gemini generation stage failed."
            )

        else:
            explanation_status = "VALIDATION_FAILED"
            limitation = (
                "S5 could not accept the generated explanation "
                "because it failed output validation."
            )

        response_data = {
            "request_id": request.request_id,
            "explanation_id": request.explanation_id,
            "domain": request.domain,
            "source_agent_id": request.source_agent.agent_id,
            "explanation_status": explanation_status,
            "decision_explanation": None,
            "facts": [],
            "assumptions": [],
            "uncertainties": [],
            "evidence_references": [],
            "limitations": [limitation],
            "validation": {
                "evidence_reference_status": state.get(
                    "evidence_validation", {}
                ).get("reference_status", "UNKNOWN"),
                "factor_mapping_status": state.get(
                    "factor_mapping", {}
                ).get("overall_mapping_status", "UNKNOWN"),
                "unsupported_claims": []
            },
            "metadata": {
                "agent_id": "S5",
                "generation_status": generation_status,
                "processing_status": state.get(
                    "processing_status"
                ),
                "error": error_message
            }
        }

    response = ExplanationResponse.model_validate(
        response_data
    )

    return {
        "response": response.model_dump(mode="json"),
        "processing_status": "RESPONSE_CONSTRUCTED"
    }
