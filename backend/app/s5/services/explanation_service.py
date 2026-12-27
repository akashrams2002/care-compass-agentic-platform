
from typing import Any

from app.s5.models.input_schema import ExplanationRequest


class ExplanationService:
    """
    Prepares complete, evidence-grounded context for S5.

    The context includes the original evidence records so that
    the generation stage can refer to the actual supplied
    source information instead of relying only on validation
    summaries.
    """

    @staticmethod
    def prepare_explanation_context(
        request: ExplanationRequest,
        factor_mapping: dict[str, Any],
        evidence_validation: dict[str, Any],
        uncertainty_information: dict[str, Any]
    ) -> dict[str, Any]:

        evidence_records = [
            evidence.model_dump(mode="json")
            for evidence in request.evidence
        ]

        contributing_factors = [
            {
                "factor_id": factor.factor_id,
                "description": factor.description,
                "value": factor.value,
                "evidence_ids": list(factor.evidence_ids)
            }
            for factor in request.contributing_factors
        ]

        caller_context = None

        if request.caller is not None:
            caller_context = request.caller.model_dump(mode="json")

        return {
            "agent_id": "S5",
            "request_id": request.request_id,
            "explanation_id": request.explanation_id,
            "domain": request.domain,

            "source_agent": {
                "agent_id": request.source_agent.agent_id,
                "agent_name": request.source_agent.agent_name
            },

            "decision": {
                "decision_id": request.decision.decision_id,
                "decision_type": request.decision.decision_type,
                "decision_label": request.decision.decision_label,
                "decision_value": request.decision.decision_value
            },

            "user_role": request.user_context.user_role,
            "language": request.user_context.language,

            "contributing_factors": contributing_factors,

            # Complete evidence records, including source snippets
            # and metadata supplied by the upstream agent.
            "evidence_records": evidence_records,

            # Deterministic reference-validation results.
            "factor_mapping": factor_mapping,
            "evidence_validation": evidence_validation,

            # Original confidence, warnings and uncertainty.
            "uncertainty_information": uncertainty_information,

            "caller": caller_context,

            "additional_metadata": request.additional_metadata,

            "generation_rules": [
                "Use only the supplied decision, contributing factors and evidence records.",
                "Do not invent reasons, facts, measurements or source information.",
                "Preserve the original upstream decision and its value.",
                "Do not change or reinterpret the upstream decision.",
                "Use evidence snippets and metadata only when they are supplied.",
                "Connect each explanation to the relevant contributing factor.",
                "Reference only evidence IDs supplied in the request.",
                "Do not use missing or invalid evidence references as supporting evidence.",
                "Distinguish directly supplied facts from assumptions.",
                "Preserve supplied confidence information and uncertainty.",
                "Disclose missing evidence and validation warnings.",
                "Do not claim that semantic evidence support has been verified.",
                "Use language appropriate for the intended user role.",
                "Respond in the requested language."
            ]
        }
