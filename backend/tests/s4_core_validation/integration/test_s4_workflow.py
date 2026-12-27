
from datetime import datetime, timezone

import pytest

from app.s4.agent import S4Agent
from app.s4.schemas.evidence import EvidenceRecord
from app.s4.schemas.recovery import RecoveryRecord, RecoveryUpdate
from app.s4.schemas.response import S4AgentResponse


class TestS4Workflow:

    def create_event(self, disruption_id, locations=None):
        return {
            "disruption_id": disruption_id,
            "event_type": "hospital_outage",
            "description": "Hospital operational disruption",
            "location_references": locations or ["LOC-001"],
        }

    def create_evidence(self, evidence_id, disruption_id, entity_id):
        return EvidenceRecord(
            evidence_id=evidence_id,
            disruption_id=disruption_id,
            entity_id=entity_id,
            evidence_type="operational_record",
        )

    def test_complete_disruption_workflow(self):
        agent = S4Agent()

        result = agent.invoke({
            "request_id": "REQ-S4-001",
            "event_data": self.create_event("DIS-S4-001"),
            "hospital_records": [
                {"hospital_id": "HOSP-001", "location_id": "LOC-001"},
                {"hospital_id": "HOSP-002", "location_id": "LOC-002"},
            ],
            "shipment_records": [],
            "patient_dependencies": [],
            "evidence_records": [
                self.create_evidence(
                    "EV-001", "DIS-S4-001", "HOSP-001"
                )
            ],
            "warnings": [],
        })

        assert isinstance(result, S4AgentResponse)
        assert result.agent_id == "S4"
        assert result.request_id == "REQ-S4-001"
        assert result.disruption.disruption_id == "DIS-S4-001"
        assert result.impact_assessment.total_impacted_entities == 1
        assert result.recovery_record.disruption_id == "DIS-S4-001"
        assert len(result.evidence) == 1
        assert result.processing_status == "SUCCESS"

    def test_duplicate_disruption_alerts_are_deduplicated(self):
        agent = S4Agent()

        result = agent.invoke({
            "request_id": "REQ-S4-002",
            "disruption_events": [
                {
                    **self.create_event("DIS-S4-002", ["LOC-001"]),
                    "description": "Original alert",
                },
                {
                    **self.create_event("DIS-S4-002", ["LOC-002"]),
                    "description": "Duplicate alert",
                },
            ],
            "hospital_records": [
                {"hospital_id": "HOSP-001", "location_id": "LOC-001"},
                {"hospital_id": "HOSP-002", "location_id": "LOC-002"},
            ],
            "shipment_records": [],
            "patient_dependencies": [],
            "evidence_records": [],
            "warnings": [],
        })

        assert result.disruption.description == "Original alert"
        assert result.impact_assessment.total_impacted_entities == 1
        assert (
            result.impact_assessment.impacted_hospitals[0].entity_id
            == "HOSP-001"
        )

    def test_multiple_affected_entity_types(self):
        agent = S4Agent()
        disruption_id = "DIS-S4-003"

        result = agent.invoke({
            "request_id": "REQ-S4-003",
            "event_data": self.create_event(disruption_id),
            "hospital_records": [
                {"hospital_id": "HOSP-001", "location_id": "LOC-001"},
                {"hospital_id": "HOSP-002", "location_id": "LOC-001"},
                {"hospital_id": "HOSP-003", "location_id": "LOC-002"},
            ],
            "shipment_records": [
                {
                    "shipment_id": "SHIP-001",
                    "route_location_ids": ["LOC-001", "LOC-002"],
                },
                {
                    "shipment_id": "SHIP-002",
                    "route_location_ids": ["LOC-003"],
                },
            ],
            "patient_dependencies": [
                {"patient_id": "PAT-001", "hospital_id": "HOSP-001"},
                {"patient_id": "PAT-002", "shipment_id": "SHIP-001"},
                {"patient_id": "PAT-003", "hospital_id": "HOSP-003"},
            ],
            "evidence_records": [
                self.create_evidence("EV-001", disruption_id, "HOSP-001"),
                self.create_evidence("EV-002", disruption_id, "HOSP-002"),
                self.create_evidence("EV-003", disruption_id, "SHIP-001"),
                self.create_evidence("EV-004", disruption_id, "PAT-001"),
                self.create_evidence("EV-005", disruption_id, "PAT-002"),
            ],
            "warnings": [],
        })

        assessment = result.impact_assessment

        assert len(assessment.impacted_hospitals) == 2
        assert len(assessment.impacted_shipments) == 1
        assert len(assessment.impacted_patients) == 2
        assert assessment.total_impacted_entities == 5
        assert len(result.evidence) == 5
        assert result.processing_status == "SUCCESS"

    def test_missing_evidence_returns_partial_success(self):
        agent = S4Agent()

        result = agent.invoke({
            "request_id": "REQ-S4-004",
            "event_data": self.create_event("DIS-S4-004"),
            "hospital_records": [
                {"hospital_id": "HOSP-004", "location_id": "LOC-001"}
            ],
            "shipment_records": [],
            "patient_dependencies": [],
            "evidence_records": [],
            "warnings": [],
        })

        assert result.impact_assessment.total_impacted_entities == 1
        assert result.processing_status == "PARTIAL_SUCCESS"
        assert result.warnings
        assert any("HOSP-004" in warning for warning in result.warnings)
        assert result.error_message is None

    def test_recovery_update_is_applied_to_existing_record(self):
        agent = S4Agent()
        disruption_id = "DIS-S4-005"

        existing_record = RecoveryRecord(
            disruption_id=disruption_id,
            response_status="IN_PROGRESS",
            recovery_status="ONGOING",
        )

        occurred_at = datetime(
            2026, 12, 19, 10, 30, tzinfo=timezone.utc
        )

        update = RecoveryUpdate(
            update_id="UPD-S4-001",
            disruption_id=disruption_id,
            response_status="COMPLETED",
            recovery_status="RECOVERED",
            evidence_references=["EV-REC-001"],
            occurred_at=occurred_at,
        )

        result = agent.invoke({
            "request_id": "REQ-S4-005",
            "event_data": self.create_event(disruption_id),
            "hospital_records": [],
            "shipment_records": [],
            "patient_dependencies": [],
            "recovery_record": existing_record,
            "recovery_update": update,
            "evidence_records": [],
            "warnings": [],
        })

        assert result.recovery_record.disruption_id == disruption_id
        assert result.recovery_record.response_status == "COMPLETED"
        assert result.recovery_record.recovery_status == "RECOVERED"
        assert len(result.recovery_record.updates) == 1
        assert (
            result.recovery_record.updates[0].update_id
            == "UPD-S4-001"
        )

    def test_recovery_record_with_mismatched_disruption_id_is_rejected(self):
        agent = S4Agent()

        existing_record = RecoveryRecord(
            disruption_id="DIS-OTHER"
        )

        with pytest.raises(ValueError):
            agent.invoke({
                "request_id": "REQ-S4-006",
                "event_data": self.create_event("DIS-S4-006"),
                "hospital_records": [],
                "shipment_records": [],
                "patient_dependencies": [],
                "recovery_record": existing_record,
                "evidence_records": [],
                "warnings": [],
            })

    def test_multiple_distinct_disruptions_are_rejected(self):
        agent = S4Agent()

        with pytest.raises(ValueError):
            agent.invoke({
                "request_id": "REQ-S4-007",
                "disruption_events": [
                    self.create_event("DIS-S4-007A"),
                    self.create_event("DIS-S4-007B", ["LOC-002"]),
                ],
                "hospital_records": [],
                "shipment_records": [],
                "patient_dependencies": [],
                "evidence_records": [],
                "warnings": [],
            })
