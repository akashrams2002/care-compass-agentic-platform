
from typing import Any

from app.s5.models.input_schema import ExplanationRequest


class UncertaintyService:
    """
    Preserves uncertainty, confidence metadata and warnings
    supplied by upstream agents.

    S5 must never manufacture confidence values or remove
    uncertainty from the original agent output.
    """

    @staticmethod
    def process(request: ExplanationRequest) -> dict[str, Any]:

        confidence = request.confidence

        confidence_information = {
            "score": None,
            "level": None,
            "explanation": None
        }

        if confidence is not None:
            confidence_information = {
                "score": confidence.score,
                "level": confidence.level,
                "explanation": confidence.explanation
            }

        uncertainties = []
        limitations = []

        if confidence is None:
            uncertainties.append(
                "Confidence information was not supplied by the source agent."
            )

        else:
            if confidence.score is not None and confidence.score < 0.5:
                uncertainties.append(
                    "The source agent supplied a low confidence score."
                )

            if confidence.level:
                normalized_level = confidence.level.strip().upper()

                if normalized_level in {"LOW", "VERY_LOW"}:
                    uncertainties.append(
                        "The source agent classified its confidence as low."
                    )

            if confidence.explanation:
                uncertainties.append(
                    confidence.explanation
                )

        warnings = list(request.warnings)

        for warning in warnings:
            limitations.append(
                f"Upstream warning: {warning}"
            )

        if not request.contributing_factors:
            limitations.append(
                "No contributing factors were supplied by the source agent."
            )

        if not request.evidence:
            limitations.append(
                "No evidence records were supplied by the source agent."
            )

        return {
            "confidence": confidence_information,
            "warnings": warnings,
            "uncertainties": uncertainties,
            "limitations": limitations,
            "uncertainty_present": bool(
                uncertainties or warnings or limitations
            )
        }
