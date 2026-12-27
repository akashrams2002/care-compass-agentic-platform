
from app.s4.schemas.evidence import EvidenceRecord
from app.s4.services.evidence_service import EvidenceService


class TestEvidenceService:

    def create_evidence(
        self,
        evidence_id,
        disruption_id="DIS-001",
        entity_id=None,
        evidence_type="operational_record",
    ):
        return EvidenceRecord(
            evidence_id=evidence_id,
            disruption_id=disruption_id,
            entity_id=entity_id,
            evidence_type=evidence_type,
        )

    def test_add_evidence_appends_new_record(self):
        evidence_records = []
        new_evidence = self.create_evidence("EV-001")

        result = EvidenceService.add_evidence(
            evidence_records, new_evidence
        )

        assert len(result) == 1
        assert result[0] is new_evidence

    def test_add_evidence_preserves_existing_records(self):
        existing = self.create_evidence("EV-001")
        new_evidence = self.create_evidence("EV-002")
        evidence_records = [existing]

        result = EvidenceService.add_evidence(
            evidence_records, new_evidence
        )

        assert len(result) == 2
        assert result[0] is existing
        assert result[1] is new_evidence

    def test_add_evidence_ignores_duplicate_evidence_id(self):
        existing = self.create_evidence("EV-001")
        duplicate = self.create_evidence(
            "EV-001",
            evidence_type="different_record",
        )
        evidence_records = [existing]

        result = EvidenceService.add_evidence(
            evidence_records, duplicate
        )

        assert len(result) == 1
        assert result[0] is existing

    def test_collect_recovery_evidence_filters_by_disruption(self):
        evidence_records = [
            self.create_evidence("EV-001", "DIS-001"),
            self.create_evidence("EV-002", "DIS-002"),
            self.create_evidence("EV-003", "DIS-001"),
        ]

        result = EvidenceService.collect_recovery_evidence(
            evidence_records, "DIS-001"
        )

        assert len(result) == 2
        assert [item.evidence_id for item in result] == [
            "EV-001",
            "EV-003",
        ]

    def test_collect_recovery_evidence_returns_empty_list_when_no_match(self):
        evidence_records = [
            self.create_evidence("EV-001", "DIS-001"),
        ]

        result = EvidenceService.collect_recovery_evidence(
            evidence_records, "DIS-999"
        )

        assert result == []

    def test_validate_impact_evidence_identifies_missing_entities(self):
        impacted_entity_ids = {
            "HOSP-001",
            "HOSP-002",
            "SHIP-001",
        }

        evidence_records = [
            self.create_evidence(
                "EV-001",
                entity_id="HOSP-001",
            ),
            self.create_evidence(
                "EV-002",
                entity_id="SHIP-001",
            ),
        ]

        result = EvidenceService.validate_impact_evidence(
            impacted_entity_ids,
            evidence_records,
            "DIS-001",
        )

        assert result == ["HOSP-002"]

    def test_validate_impact_evidence_returns_empty_when_all_supported(self):
        impacted_entity_ids = {
            "HOSP-001",
            "SHIP-001",
        }

        evidence_records = [
            self.create_evidence(
                "EV-001",
                entity_id="HOSP-001",
            ),
            self.create_evidence(
                "EV-002",
                entity_id="SHIP-001",
            ),
        ]

        result = EvidenceService.validate_impact_evidence(
            impacted_entity_ids,
            evidence_records,
            "DIS-001",
        )

        assert result == []

    def test_validate_impact_evidence_ignores_other_disruptions(self):
        impacted_entity_ids = {
            "HOSP-001",
            "HOSP-002",
        }

        evidence_records = [
            self.create_evidence(
                "EV-001",
                disruption_id="DIS-002",
                entity_id="HOSP-001",
            ),
            self.create_evidence(
                "EV-002",
                disruption_id="DIS-001",
                entity_id="HOSP-002",
            ),
        ]

        result = EvidenceService.validate_impact_evidence(
            impacted_entity_ids,
            evidence_records,
            "DIS-001",
        )

        assert result == ["HOSP-001"]
