
from app.s4.schemas.disruption import DisruptionEvent
from app.s4.schemas.evidence import EvidenceRecord
from app.s4.schemas.impact import ImpactAssessment
from app.s4.schemas.recovery import RecoveryRecord
from app.s4.schemas.response import S4AgentResponse


class ResponseBuilderService:
    """Builds the standardized response returned by S4."""

    @staticmethod
    def build_response(
        request_id: str,
        disruption: DisruptionEvent,
        impact_assessment: ImpactAssessment,
        recovery_record: RecoveryRecord,
        evidence: list[EvidenceRecord] | None = None,
        warnings: list[str] | None = None,
        processing_status: str = "SUCCESS",
        error_message: str | None = None,
    ) -> S4AgentResponse:

        return S4AgentResponse(
            request_id=request_id,
            disruption=disruption,
            processing_status=processing_status,
            impact_assessment=impact_assessment,
            recovery_record=recovery_record,
            evidence=evidence or [],
            warnings=warnings or [],
            error_message=error_message,
        )
