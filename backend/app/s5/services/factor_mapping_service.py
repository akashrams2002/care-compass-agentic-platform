
from typing import Any

from app.s5.models.input_schema import ExplanationRequest


class FactorMappingService:
    """
    Maps contributing factors to their supplied evidence references.

    This service performs deterministic reference validation.
    It does not generate explanations or infer missing evidence.
    """

    @staticmethod
    def map_factors(request: ExplanationRequest) -> dict[str, Any]:

        available_evidence_ids = {
            evidence.evidence_id
            for evidence in request.evidence
        }

        factor_mappings = []
        missing_evidence_references = []

        for factor in request.contributing_factors:

            valid_evidence_ids = []
            missing_evidence_ids = []

            for evidence_id in factor.evidence_ids:

                if evidence_id in available_evidence_ids:
                    valid_evidence_ids.append(evidence_id)

                else:
                    missing_evidence_ids.append(evidence_id)

                    missing_evidence_references.append({
                        "factor_id": factor.factor_id,
                        "evidence_id": evidence_id
                    })

            factor_mappings.append({
                "factor_id": factor.factor_id,
                "factor_description": factor.description,
                "valid_evidence_ids": valid_evidence_ids,
                "missing_evidence_ids": missing_evidence_ids,
                "mapping_status": (
                    "VALID"
                    if not missing_evidence_ids
                    else "INVALID"
                )
            })

        return {
            "total_factors": len(factor_mappings),
            "total_evidence_items": len(available_evidence_ids),
            "mapped_factors": factor_mappings,
            "missing_evidence_references": missing_evidence_references,
            "overall_mapping_status": (
                "VALID"
                if not missing_evidence_references
                else "INVALID"
            )
        }
