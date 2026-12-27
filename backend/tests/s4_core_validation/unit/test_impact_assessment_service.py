
from app.s4.schemas.impact import ImpactAssessment, ImpactedEntity
from app.s4.services.impact_assessment_service import ImpactAssessmentService


class TestImpactAssessmentService:

    def create_entity(self, entity_id, entity_type):
        return ImpactedEntity(
            entity_id=entity_id,
            entity_type=entity_type,
            disruption_id="DIS-001",
        )

    def test_assess_impact_returns_impact_assessment(self):
        assessment = ImpactAssessment(
            disruption_id="DIS-001"
        )

        result = ImpactAssessmentService.assess_impact(assessment)

        assert isinstance(result, ImpactAssessment)

    def test_assess_impact_returns_same_assessment_object(self):
        assessment = ImpactAssessment(
            disruption_id="DIS-001"
        )

        result = ImpactAssessmentService.assess_impact(assessment)

        assert result is assessment

    def test_assess_impact_calculates_total_entities(self):
        assessment = ImpactAssessment(
            disruption_id="DIS-001",
            impacted_hospitals=[
                self.create_entity("HOSP-001", "hospital"),
                self.create_entity("HOSP-002", "hospital"),
            ],
            impacted_shipments=[
                self.create_entity("SHIP-001", "shipment"),
            ],
            impacted_patients=[
                self.create_entity("PAT-001", "patient"),
                self.create_entity("PAT-002", "patient"),
            ],
        )

        result = ImpactAssessmentService.assess_impact(assessment)

        assert result.total_impacted_entities == 5

    def test_assess_impact_generates_correct_summary(self):
        assessment = ImpactAssessment(
            disruption_id="DIS-001",
            impacted_hospitals=[
                self.create_entity("HOSP-001", "hospital"),
                self.create_entity("HOSP-002", "hospital"),
            ],
            impacted_shipments=[
                self.create_entity("SHIP-001", "shipment"),
            ],
            impacted_patients=[
                self.create_entity("PAT-001", "patient"),
                self.create_entity("PAT-002", "patient"),
            ],
        )

        result = ImpactAssessmentService.assess_impact(assessment)

        assert result.impact_summary == (
            "The disruption affects 5 identified entities: "
            "2 hospitals, 1 shipments, and 2 patients."
        )

    def test_assess_impact_with_no_impacted_entities(self):
        assessment = ImpactAssessment(
            disruption_id="DIS-002"
        )

        result = ImpactAssessmentService.assess_impact(assessment)

        assert result.total_impacted_entities == 0
        assert result.impact_summary == (
            "The disruption affects 0 identified entities: "
            "0 hospitals, 0 shipments, and 0 patients."
        )

    def test_assess_impact_with_only_hospitals(self):
        assessment = ImpactAssessment(
            disruption_id="DIS-003",
            impacted_hospitals=[
                self.create_entity("HOSP-001", "hospital"),
                self.create_entity("HOSP-002", "hospital"),
            ],
        )

        result = ImpactAssessmentService.assess_impact(assessment)

        assert result.total_impacted_entities == 2
        assert result.impact_summary == (
            "The disruption affects 2 identified entities: "
            "2 hospitals, 0 shipments, and 0 patients."
        )

    def test_assess_impact_does_not_assign_severity(self):
        assessment = ImpactAssessment(
            disruption_id="DIS-004",
            impacted_hospitals=[
                self.create_entity("HOSP-001", "hospital"),
            ],
        )

        result = ImpactAssessmentService.assess_impact(assessment)

        assert result.overall_severity is None

    def test_assess_impact_preserves_disruption_id(self):
        assessment = ImpactAssessment(
            disruption_id="DIS-005"
        )

        result = ImpactAssessmentService.assess_impact(assessment)

        assert result.disruption_id == "DIS-005"
