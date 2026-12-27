
from typing import Any

from app.s5.models.input_schema import ExplanationRequest


class EvidenceValidationService:
    """
    Validates evidence references supplied to S5.

    This service performs structural and reference validation.
    It does not invent evidence or claim semantic proof.
    """

    @staticmethod
    def validate(
        request: ExplanationRequest,
        mapping_result: dict[str, Any]
    ) -> dict[str, Any]:

        evidence_lookup = {
            evidence.evidence_id: evidence
            for evidence in request.evidence
        }

        validated_evidence = []
        evidence_warnings = []

        for evidence_id, evidence in evidence_lookup.items():

            has_source_information = bool(
                evidence.source_id
                or evidence.source_type
                or evidence.description
                or evidence.snippet
            )

            validated_evidence.append({
                "evidence_id": evidence_id,
                "source_id": evidence.source_id,
                "source_type": evidence.source_type,
                "has_source_information": has_source_information
            })

            if not has_source_information:
                evidence_warnings.append({
                    "evidence_id": evidence_id,
                    "warning": "Evidence record has no source information."
                })

        missing_references = mapping_result.get(
            "missing_evidence_references", []
        )

        factor_mappings = mapping_result.get(
            "mapped_factors", []
        )

        factors_without_evidence = [
            factor["factor_id"]
            for factor in factor_mappings
            if not factor["valid_evidence_ids"]
        ]

        reference_status = (
            "VALID"
            if not missing_references
            else "INVALID"
        )

        overall_status = (
            "VALID"
            if (
                reference_status == "VALID"
                and not evidence_warnings
            )
            else "WARNING"
            if reference_status == "VALID"
            else "INVALID"
        )

        return {
            "overall_status": overall_status,
            "reference_status": reference_status,
            "total_evidence_records": len(validated_evidence),
            "validated_evidence": validated_evidence,
            "missing_references": missing_references,
            "factors_without_evidence": factors_without_evidence,
            "evidence_warnings": evidence_warnings,
            "semantic_support_verified": False
        }
