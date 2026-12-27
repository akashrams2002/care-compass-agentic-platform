
from datetime import datetime, timezone

import pytest

from app.s4.schemas.recovery import RecoveryRecord, RecoveryUpdate
from app.s4.services.recovery_tracking_service import RecoveryTrackingService


class TestRecoveryTrackingService:

    def create_update(
        self,
        update_id="UPD-001",
        disruption_id="DIS-001",
        response_status=None,
        recovery_status=None,
        evidence_references=None,
        occurred_at=None,
    ):
        return RecoveryUpdate(
            update_id=update_id,
            disruption_id=disruption_id,
            response_status=response_status,
            recovery_status=recovery_status,
            evidence_references=evidence_references or [],
            occurred_at=occurred_at,
        )

    def test_apply_update_creates_new_recovery_record(self):
        update = self.create_update(
            response_status="IN_PROGRESS",
            recovery_status="ONGOING",
        )

        result = RecoveryTrackingService.apply_update(None, update)

        assert isinstance(result, RecoveryRecord)
        assert result.disruption_id == "DIS-001"
        assert result.response_status == "IN_PROGRESS"
        assert result.recovery_status == "ONGOING"
        assert len(result.updates) == 1

    def test_apply_update_appends_to_existing_record(self):
        record = RecoveryRecord(disruption_id="DIS-001")

        update = self.create_update(
            update_id="UPD-002",
            response_status="ACTION_TAKEN",
        )

        result = RecoveryTrackingService.apply_update(record, update)

        assert len(result.updates) == 1
        assert result.updates[0].update_id == "UPD-002"
        assert result.response_status == "ACTION_TAKEN"

    def test_apply_update_preserves_historical_updates(self):
        first_update = self.create_update(
            update_id="UPD-001",
            response_status="IN_PROGRESS",
        )

        record = RecoveryTrackingService.apply_update(
            None, first_update
        )

        second_update = self.create_update(
            update_id="UPD-002",
            response_status="COMPLETED",
        )

        result = RecoveryTrackingService.apply_update(
            record, second_update
        )

        assert len(result.updates) == 2
        assert result.updates[0].update_id == "UPD-001"
        assert result.updates[1].update_id == "UPD-002"

    def test_apply_update_ignores_duplicate_update_id(self):
        update = self.create_update(
            response_status="IN_PROGRESS",
            evidence_references=["EV-001"],
        )

        record = RecoveryTrackingService.apply_update(None, update)

        duplicate_update = self.create_update(
            update_id="UPD-001",
            response_status="COMPLETED",
            evidence_references=["EV-002"],
        )

        result = RecoveryTrackingService.apply_update(
            record, duplicate_update
        )

        assert result is record
        assert len(result.updates) == 1
        assert result.response_status == "IN_PROGRESS"
        assert result.recovery_evidence == ["EV-001"]

    def test_apply_update_rejects_mismatched_disruption_id(self):
        record = RecoveryRecord(disruption_id="DIS-001")

        update = self.create_update(
            disruption_id="DIS-002"
        )

        with pytest.raises(ValueError):
            RecoveryTrackingService.apply_update(record, update)

    def test_apply_update_preserves_existing_status_when_new_status_is_none(self):
        record = RecoveryRecord(
            disruption_id="DIS-001",
            response_status="IN_PROGRESS",
            recovery_status="ONGOING",
        )

        update = self.create_update(
            update_id="UPD-002",
            response_status=None,
            recovery_status=None,
        )

        result = RecoveryTrackingService.apply_update(record, update)

        assert result.response_status == "IN_PROGRESS"
        assert result.recovery_status == "ONGOING"

    def test_apply_update_collects_unique_recovery_evidence(self):
        record = RecoveryRecord(
            disruption_id="DIS-001",
            recovery_evidence=["EV-001", "EV-002"],
        )

        update = self.create_update(
            evidence_references=[
                "EV-002",
                "EV-003",
                "EV-004",
            ],
        )

        result = RecoveryTrackingService.apply_update(record, update)

        assert result.recovery_evidence == [
            "EV-001",
            "EV-002",
            "EV-003",
            "EV-004",
        ]

    def test_apply_update_sets_latest_update_timestamp(self):
        occurred_at = datetime(
            2026, 12, 19, 10, 30, tzinfo=timezone.utc
        )

        update = self.create_update(occurred_at=occurred_at)

        result = RecoveryTrackingService.apply_update(None, update)

        assert result.latest_update_at == occurred_at
        assert result.last_updated_at is not None
        assert result.last_updated_at.tzinfo is not None
