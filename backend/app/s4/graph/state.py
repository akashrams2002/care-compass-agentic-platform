
from typing import Any, Literal, TypedDict

from app.s4.schemas.disruption import DisruptionEvent
from app.s4.schemas.evidence import EvidenceRecord
from app.s4.schemas.impact import ImpactAssessment
from app.s4.schemas.recovery import RecoveryRecord, RecoveryUpdate
from app.s4.schemas.response import S4AgentResponse


class S4State(TypedDict, total=False):
    """
    Shared state for the S4 Component Resilience Agent.

    The state is passed between LangGraph nodes during
    disruption assessment, impact analysis and recovery tracking.
    """

    # Request information
    request_id: str

    # Incoming disruption information
    event_data: dict[str, Any] | DisruptionEvent
    disruption_events: list[DisruptionEvent]
    disruption: DisruptionEvent

    # Dependency information supplied to S4
    hospital_records: list[dict[str, Any]]
    shipment_records: list[dict[str, Any]]
    patient_dependencies: list[dict[str, Any]]

    # Impact assessment
    impact_assessment: ImpactAssessment

    # Recovery information
    recovery_update: RecoveryUpdate
    recovery_record: RecoveryRecord

    # Evidence information
    evidence_records: list[EvidenceRecord]

    # Workflow result
    response: S4AgentResponse

    # Processing information
    processing_status: Literal[
        "SUCCESS",
        "PARTIAL_SUCCESS",
        "FAILED",
    ]

    warnings: list[str]
    error_message: str | None
