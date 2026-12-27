
from app.s4.schemas.impact import ImpactAssessment


class ImpactAssessmentService:
    """Generates an overall summary of disruption impact."""

    @staticmethod
    def assess_impact(
        assessment: ImpactAssessment,
    ) -> ImpactAssessment:
        """
        Calculate impact counts and prepare a factual summary.

        No severity classification is applied because
        severity thresholds have not been defined.
        """

        hospital_count = len(assessment.impacted_hospitals)
        shipment_count = len(assessment.impacted_shipments)
        patient_count = len(assessment.impacted_patients)

        total = assessment.total_impacted_entities

        assessment.impact_summary = (
            f"The disruption affects {total} identified entities: "
            f"{hospital_count} hospitals, "
            f"{shipment_count} shipments, and "
            f"{patient_count} patients."
        )

        return assessment
