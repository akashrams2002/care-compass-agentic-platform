"""Host service that supplies trusted PostgreSQL records to the original S4 agent."""
from __future__ import annotations

from typing import Any
from uuid import uuid4

from app.s4.agent import S4Agent
from app.s4.adapters import CareCompassS4Repository
from app.s4.schemas.evidence import EvidenceRecord


class S4AlertNotFound(Exception):
    pass


def run_s4_for_alert(alert_id: str, *, request_id: str | None = None, datasets: set[str], repository=None) -> dict[str, Any]:
    repo = repository or CareCompassS4Repository()
    alert = repo.get_alert(alert_id)
    if alert is None:
        raise S4AlertNotFound

    include_logistics = "logistics" in datasets
    include_patients = "patients" in datasets
    dependencies = repo.load_dependencies(
        alert, include_logistics=include_logistics, include_patients=include_patients,
    )
    disruption_id = str(alert["alert_id"])
    evidence = [EvidenceRecord(
        evidence_id=f"S4-EV-{disruption_id}-ALERT",
        disruption_id=disruption_id,
        entity_id=disruption_id,
        entity_type="disruption",
        evidence_type="resilience_alert_record",
        description="Care Compass resilience alert record used as the S4 disruption source.",
        source_id=disruption_id,
        source_system="Care Compass PostgreSQL",
        reference=f"public.resilience_alerts/{disruption_id}",
        observed_at=alert.get("start_datetime_utc"),
        metadata={"synthetic_record": bool(alert.get("synthetic_record")), "alert_status": alert.get("alert_status")},
    )]

    warnings = ["No S4 recovery table or linked recovery record exists in the current Care Compass schema; no recovery progress was inferred."]
    if not include_logistics:
        warnings.append("Shipment dependencies were not queried because this authenticated role lacks the logistics dataset scope.")
    if not include_patients:
        warnings.append("Patient dependencies were not queried because this authenticated role lacks the patient dataset scope.")
    if alert.get("synthetic_record"):
        warnings.append("The selected resilience alert is marked as synthetic/demo data in PostgreSQL.")
    if not dependencies["location_references"]:
        warnings.append("The selected alert has no usable hospital or affected-location reference.")
    if not dependencies["hospital_records"]:
        warnings.append("No hospital records matched the selected alert's recorded location.")
    if dependencies["shipment_records"]:
        warnings.append("Shipment matching uses recorded origin and destination endpoints; the database has no intermediate route path.")
    if dependencies["patient_dependencies"]:
        warnings.append("Patient results indicate recorded hospital or shipment dependencies, not confirmed patient harm.")

    for hospital in dependencies["hospital_records"]:
        hospital_id = str(hospital["hospital_id"])
        evidence.append(EvidenceRecord(
            evidence_id=f"S4-EV-{disruption_id}-HOSP-{hospital_id}", disruption_id=disruption_id,
            entity_id=hospital_id, entity_type="hospital", evidence_type="hospital_location_dependency",
            description="Hospital record location matched the alert's recorded affected location; this does not independently confirm service impact.",
            source_id=hospital.get("source_id"), source_system=hospital.get("source_system"),
            reference=f"public.hospitals/{hospital_id}", observed_at=hospital.get("last_updated_utc"),
        ))
    for shipment in dependencies["shipment_records"]:
        shipment_id = str(shipment["shipment_id"])
        evidence.append(EvidenceRecord(
            evidence_id=f"S4-EV-{disruption_id}-SHIP-{shipment_id}", disruption_id=disruption_id,
            entity_id=shipment_id, entity_type="shipment", evidence_type="shipment_endpoint_dependency",
            description="Shipment origin or destination record matched the alert reference; no intermediate route is represented.",
            source_id=shipment.get("source_id"), source_system=shipment.get("source_system"),
            reference=f"public.logistics_shipments/{shipment_id}",
        ))
    for patient in dependencies["patient_dependencies"]:
        patient_id = str(patient["patient_id"])
        source_table = patient.get("source_table") or "public.patients"
        evidence.append(EvidenceRecord(
            evidence_id=f"S4-EV-{disruption_id}-PAT-{patient_id}-{patient.get('source_id')}", disruption_id=disruption_id,
            entity_id=patient_id, entity_type="patient", evidence_type="recorded_patient_dependency",
            description="Care Compass patient or shipment-allocation record establishes a dependency only; it does not establish clinical harm.",
            source_id=patient.get("source_id"), source_system=patient.get("source_system"),
            reference=f"{source_table}/{patient.get('source_id')}",
            metadata={"synthetic_record": bool(patient.get("synthetic_record"))},
        ))
        if patient.get("synthetic_record"):
            warnings.append("One or more matched patient dependency records are marked synthetic/demo data.")

    event_data = {
        "disruption_id": disruption_id,
        "event_type": alert.get("alert_type") or "resilience_alert",
        "description": alert.get("title") or alert.get("description"),
        "start_time": alert.get("start_datetime_utc"),
        "end_time": alert.get("end_datetime_utc"),
        "source_id": disruption_id,
        "source_system": "Care Compass PostgreSQL",
        "location_references": dependencies["location_references"],
        "additional_data": {
            "hospital_id": alert.get("hospital_id"),
            "severity": alert.get("severity"),
            "alert_status": alert.get("alert_status"),
            "response_action": alert.get("response_action"),
            "synthetic_record": bool(alert.get("synthetic_record")),
        },
    }
    response = S4Agent().invoke({
        "request_id": request_id or f"S4-{uuid4()}",
        "event_data": event_data,
        "hospital_records": dependencies["hospital_records"],
        "shipment_records": dependencies["shipment_records"],
        "patient_dependencies": dependencies["patient_dependencies"],
        "evidence_records": evidence,
        "warnings": list(dict.fromkeys(warnings)),
    })
    return {
        "source_data_classification": "SYNTHETIC_DEMO" if alert.get("synthetic_record") else "OPERATIONAL_RECORD",
        "source_record": {"source_system": "Care Compass PostgreSQL", "table": "resilience_alerts", "record_id": disruption_id},
        "response": response.model_dump(mode="json"),
        "workflow_stages": [
            "Disruption Ingestion", "Alert Correlation", "Dependency Resolution", "Impact Assessment",
            "Recovery Tracking", "Evidence Validation", "Response Construction",
        ],
    }
