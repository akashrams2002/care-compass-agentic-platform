
from typing import Any

from app.s4.graph.state import S4State
from app.s4.schemas.disruption import DisruptionEvent
from app.s4.schemas.recovery import RecoveryRecord

from app.s4.services.event_ingestion_service import EventIngestionService
from app.s4.services.alert_correlation_service import AlertCorrelationService
from app.s4.services.dependency_resolution_service import DependencyResolutionService
from app.s4.services.impact_assessment_service import ImpactAssessmentService
from app.s4.services.recovery_tracking_service import RecoveryTrackingService
from app.s4.services.evidence_service import EvidenceService
from app.s4.services.response_builder_service import ResponseBuilderService


def ingest_disruption_node(state: S4State) -> dict[str, Any]:
    """Validate incoming disruption information."""

    event_data = state.get("event_data")
    disruption_events = state.get("disruption_events", [])

    if event_data is not None:
        events = [
            EventIngestionService.ingest_event(event_data)
        ]

    elif disruption_events:
        events = EventIngestionService.ingest_events(
            disruption_events
        )

    else:
        raise ValueError(
            "S4 requires at least one disruption event."
        )

    return {
        "disruption_events": events,
        "warnings": state.get("warnings", []),
    }


def correlate_alerts_node(state: S4State) -> dict[str, Any]:
    """Remove duplicate disruption alerts."""

    events = state.get("disruption_events", [])

    unique_events = AlertCorrelationService.deduplicate_events(
        events
    )

    if not unique_events:
        raise ValueError(
            "No valid disruption events available for correlation."
        )

    if len(unique_events) > 1:
        raise ValueError(
            "Multiple distinct disruptions were received. "
            "Process one disruption per S4 workflow execution."
        )

    return {
        "disruption_events": unique_events,
        "disruption": unique_events[0],
    }


def resolve_dependencies_node(state: S4State) -> dict[str, Any]:
    """Identify hospitals, shipments and patients affected."""

    disruption: DisruptionEvent = state["disruption"]

    assessment = (
        DependencyResolutionService.resolve_affected_entities(
            disruption=disruption,
            hospital_records=state.get("hospital_records", []),
            shipment_records=state.get("shipment_records", []),
            patient_dependencies=state.get(
                "patient_dependencies", []
            ),
        )
    )

    return {
        "impact_assessment": assessment,
    }


def assess_impact_node(state: S4State) -> dict[str, Any]:
    """Generate the overall impact assessment."""

    assessment = state["impact_assessment"]

    assessed_result = ImpactAssessmentService.assess_impact(
        assessment
    )

    return {
        "impact_assessment": assessed_result,
    }


def track_recovery_node(state: S4State) -> dict[str, Any]:
    """Apply the incoming recovery update when available."""

    disruption = state["disruption"]

    recovery_record = state.get("recovery_record")
    recovery_update = state.get("recovery_update")

    if recovery_update is not None:
        recovery_record = RecoveryTrackingService.apply_update(
            recovery_record,
            recovery_update,
        )

    elif recovery_record is None:
        recovery_record = RecoveryRecord(
            disruption_id=disruption.disruption_id
        )

    if recovery_record.disruption_id != disruption.disruption_id:
        raise ValueError(
            "Recovery record disruption ID does not match "
            "the current disruption."
        )

    return {
        "recovery_record": recovery_record,
    }


def validate_evidence_node(state: S4State) -> dict[str, Any]:
    """Collect evidence and identify unsupported impact entities."""

    disruption = state["disruption"]
    assessment = state["impact_assessment"]

    evidence_records = state.get("evidence_records", [])

    recovery_evidence = EvidenceService.collect_recovery_evidence(
        evidence_records,
        disruption.disruption_id,
    )

    impacted_entity_ids = {
        entity.entity_id
        for entity in (
            assessment.impacted_hospitals
            + assessment.impacted_shipments
            + assessment.impacted_patients
        )
    }

    unsupported_entities = (
        EvidenceService.validate_impact_evidence(
            impacted_entity_ids,
            evidence_records,
            disruption.disruption_id,
        )
    )

    warnings = list(state.get("warnings", []))

    if unsupported_entities:
        warnings.append(
            "Supporting evidence is unavailable for impacted "
            "entities: " + ", ".join(unsupported_entities)
        )

    return {
        "evidence_records": recovery_evidence,
        "warnings": warnings,
    }


def build_response_node(state: S4State) -> dict[str, Any]:
    """Build the final standardized S4 response."""

    request_id = state.get("request_id")

    if not request_id:
        raise ValueError(
            "S4 request_id is required to build the response."
        )

    warnings = state.get("warnings", [])

    processing_status = (
        "PARTIAL_SUCCESS" if warnings else "SUCCESS"
    )

    response = ResponseBuilderService.build_response(
        request_id=request_id,
        disruption=state["disruption"],
        impact_assessment=state["impact_assessment"],
        recovery_record=state["recovery_record"],
        evidence=state.get("evidence_records", []),
        warnings=warnings,
        processing_status=processing_status,
    )

    return {
        "response": response,
        "processing_status": processing_status,
    }
