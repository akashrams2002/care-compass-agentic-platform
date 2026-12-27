
from app.s4.schemas.disruption import DisruptionEvent
from app.s4.schemas.impact import ImpactAssessment
from app.s4.services.dependency_resolution_service import (
    DependencyResolutionService,
)


class TestDependencyResolutionService:

    def create_disruption(self, locations=None):
        return DisruptionEvent(
            disruption_id="DIS-001",
            event_type="hospital_outage",
            location_references=locations or [],
        )

    def test_identifies_impacted_hospital(self):
        disruption = self.create_disruption(["LOC-001"])

        hospitals = [
            {
                "hospital_id": "HOSP-001",
                "location_id": "LOC-001",
            },
            {
                "hospital_id": "HOSP-002",
                "location_id": "LOC-002",
            },
        ]

        result = DependencyResolutionService.resolve_affected_entities(
            disruption, hospitals, [], []
        )

        assert isinstance(result, ImpactAssessment)
        assert len(result.impacted_hospitals) == 1
        assert result.impacted_hospitals[0].entity_id == "HOSP-001"

    def test_identifies_impacted_shipment(self):
        disruption = self.create_disruption(["LOC-001"])

        shipments = [
            {
                "shipment_id": "SHIP-001",
                "route_location_ids": ["LOC-001", "LOC-002"],
            },
            {
                "shipment_id": "SHIP-002",
                "route_location_ids": ["LOC-003"],
            },
        ]

        result = DependencyResolutionService.resolve_affected_entities(
            disruption, [], shipments, []
        )

        assert len(result.impacted_shipments) == 1
        assert result.impacted_shipments[0].entity_id == "SHIP-001"
        assert result.impacted_shipments[0].dependency_reference == "LOC-001"

    def test_identifies_impacted_patient_through_hospital(self):
        disruption = self.create_disruption(["LOC-001"])

        hospitals = [
            {
                "hospital_id": "HOSP-001",
                "location_id": "LOC-001",
            }
        ]

        patients = [
            {
                "patient_id": "PAT-001",
                "hospital_id": "HOSP-001",
            },
            {
                "patient_id": "PAT-002",
                "hospital_id": "HOSP-002",
            },
        ]

        result = DependencyResolutionService.resolve_affected_entities(
            disruption, hospitals, [], patients
        )

        assert len(result.impacted_patients) == 1
        assert result.impacted_patients[0].entity_id == "PAT-001"

    def test_identifies_impacted_patient_through_shipment(self):
        disruption = self.create_disruption(["LOC-001"])

        shipments = [
            {
                "shipment_id": "SHIP-001",
                "route_location_ids": ["LOC-001"],
            }
        ]

        patients = [
            {
                "patient_id": "PAT-001",
                "shipment_id": "SHIP-001",
            }
        ]

        result = DependencyResolutionService.resolve_affected_entities(
            disruption, [], shipments, patients
        )

        assert len(result.impacted_patients) == 1
        assert result.impacted_patients[0].entity_id == "PAT-001"

    def test_identifies_multiple_impacted_entity_types(self):
        disruption = self.create_disruption(["LOC-001"])

        hospitals = [
            {
                "hospital_id": "HOSP-001",
                "location_id": "LOC-001",
            }
        ]

        shipments = [
            {
                "shipment_id": "SHIP-001",
                "route_location_ids": ["LOC-001"],
            }
        ]

        patients = [
            {
                "patient_id": "PAT-001",
                "hospital_id": "HOSP-001",
            },
            {
                "patient_id": "PAT-002",
                "shipment_id": "SHIP-001",
            },
        ]

        result = DependencyResolutionService.resolve_affected_entities(
            disruption, hospitals, shipments, patients
        )

        assert len(result.impacted_hospitals) == 1
        assert len(result.impacted_shipments) == 1
        assert len(result.impacted_patients) == 2
        assert result.total_impacted_entities == 4

    def test_returns_empty_assessment_when_no_locations_affected(self):
        disruption = self.create_disruption([])

        hospitals = [
            {
                "hospital_id": "HOSP-001",
                "location_id": "LOC-001",
            }
        ]

        shipments = [
            {
                "shipment_id": "SHIP-001",
                "route_location_ids": ["LOC-001"],
            }
        ]

        patients = [
            {
                "patient_id": "PAT-001",
                "hospital_id": "HOSP-001",
            }
        ]

        result = DependencyResolutionService.resolve_affected_entities(
            disruption, hospitals, shipments, patients
        )

        assert result.disruption_id == "DIS-001"
        assert result.total_impacted_entities == 0

    def test_ignores_unaffected_entities(self):
        disruption = self.create_disruption(["LOC-001"])

        hospitals = [
            {
                "hospital_id": "HOSP-002",
                "location_id": "LOC-002",
            }
        ]

        shipments = [
            {
                "shipment_id": "SHIP-002",
                "route_location_ids": ["LOC-003", "LOC-004"],
            }
        ]

        patients = [
            {
                "patient_id": "PAT-002",
                "hospital_id": "HOSP-002",
                "shipment_id": "SHIP-002",
            }
        ]

        result = DependencyResolutionService.resolve_affected_entities(
            disruption, hospitals, shipments, patients
        )

        assert result.total_impacted_entities == 0

    def test_preserves_source_information(self):
        disruption = self.create_disruption(["LOC-001"])

        hospitals = [
            {
                "hospital_id": "HOSP-001",
                "location_id": "LOC-001",
                "source_id": "SRC-001",
                "source_system": "hospital_system",
            }
        ]

        result = DependencyResolutionService.resolve_affected_entities(
            disruption, hospitals, [], []
        )

        hospital = result.impacted_hospitals[0]

        assert hospital.source_id == "SRC-001"
        assert hospital.source_system == "hospital_system"
        assert hospital.disruption_id == "DIS-001"
