
from app.s4.schemas.disruption import DisruptionEvent
from app.s4.schemas.evidence import EvidenceRecord
from app.s4.schemas.impact import ImpactAssessment
from app.s4.schemas.recovery import RecoveryRecord
from app.s4.schemas.response import S4AgentResponse
from app.s4.services.response_builder_service import ResponseBuilderService


class TestResponseBuilderService:

    def create_disruption(self):
        return DisruptionEvent(
            disruption_id="DIS-001",
            event_type="hospital_outage",
            description="Hospital power outage",
        )

    def create_impact_assessment(self):
        return ImpactAssessment(
            disruption_id="DIS-001",
        )

    def create_recovery_record(self):
        return RecoveryRecord(
            disruption_id="DIS-001",
        )

    def test_build_response_returns_s4_agent_response(self):
        result = ResponseBuilderService.build_response(
            request_id="REQ-001",
            disruption=self.create_disruption(),
            impact_assessment=self.create_impact_assessment(),
            recovery_record=self.create_recovery_record(),
        )

        assert isinstance(result, S4AgentResponse)
        assert result.agent_id == "S4"

    def test_build_response_preserves_request_id(self):
        result = ResponseBuilderService.build_response(
            request_id="REQ-002",
            disruption=self.create_disruption(),
            impact_assessment=self.create_impact_assessment(),
            recovery_record=self.create_recovery_record(),
        )

        assert result.request_id == "REQ-002"

    def test_build_response_preserves_disruption(self):
        disruption = self.create_disruption()

        result = ResponseBuilderService.build_response(
            request_id="REQ-003",
            disruption=disruption,
            impact_assessment=self.create_impact_assessment(),
            recovery_record=self.create_recovery_record(),
        )

        assert result.disruption is disruption
        assert result.disruption.disruption_id == "DIS-001"

    def test_build_response_preserves_impact_assessment(self):
        assessment = self.create_impact_assessment()

        result = ResponseBuilderService.build_response(
            request_id="REQ-004",
            disruption=self.create_disruption(),
            impact_assessment=assessment,
            recovery_record=self.create_recovery_record(),
        )

        assert result.impact_assessment is assessment

    def test_build_response_preserves_recovery_record(self):
        recovery = self.create_recovery_record()

        result = ResponseBuilderService.build_response(
            request_id="REQ-005",
            disruption=self.create_disruption(),
            impact_assessment=self.create_impact_assessment(),
            recovery_record=recovery,
        )

        assert result.recovery_record is recovery

    def test_build_response_includes_evidence_and_warnings(self):
        evidence = EvidenceRecord(
            evidence_id="EV-001",
            disruption_id="DIS-001",
            evidence_type="operational_record",
        )

        result = ResponseBuilderService.build_response(
            request_id="REQ-006",
            disruption=self.create_disruption(),
            impact_assessment=self.create_impact_assessment(),
            recovery_record=self.create_recovery_record(),
            evidence=[evidence],
            warnings=["Some evidence is unavailable."],
        )

        assert len(result.evidence) == 1
        assert result.evidence[0].evidence_id == "EV-001"
        assert result.warnings == [
            "Some evidence is unavailable."
        ]

    def test_build_response_defaults_to_success(self):
        result = ResponseBuilderService.build_response(
            request_id="REQ-007",
            disruption=self.create_disruption(),
            impact_assessment=self.create_impact_assessment(),
            recovery_record=self.create_recovery_record(),
        )

        assert result.processing_status == "SUCCESS"
        assert result.error_message is None
        assert result.evidence == []
        assert result.warnings == []

    def test_build_response_supports_partial_success_and_error(self):
        result = ResponseBuilderService.build_response(
            request_id="REQ-008",
            disruption=self.create_disruption(),
            impact_assessment=self.create_impact_assessment(),
            recovery_record=self.create_recovery_record(),
            processing_status="PARTIAL_SUCCESS",
            error_message="Some dependency data was unavailable.",
        )

        assert result.processing_status == "PARTIAL_SUCCESS"
        assert result.error_message == (
            "Some dependency data was unavailable."
        )
