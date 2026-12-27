
from datetime import datetime, timezone

from app.s4.schemas.recovery import RecoveryRecord, RecoveryUpdate


class RecoveryTrackingService:
    """Processes and maintains disruption recovery updates."""

    @staticmethod
    def apply_update(
        record: RecoveryRecord | None,
        update: RecoveryUpdate,
    ) -> RecoveryRecord:
        """
        Apply a new response or recovery update.

        Historical updates are preserved. The latest non-null
        status values are reflected in the recovery record.
        """

        if record is None:
            record = RecoveryRecord(
                disruption_id=update.disruption_id
            )

        if record.disruption_id != update.disruption_id:
            raise ValueError(
                "Recovery update disruption_id does not match "
                "the recovery record."
            )

        if any(
            existing.update_id == update.update_id
            for existing in record.updates
        ):
            return record

        record.updates.append(update)

        if update.response_status is not None:
            record.response_status = update.response_status

        if update.recovery_status is not None:
            record.recovery_status = update.recovery_status

        if update.evidence_references:
            record.recovery_evidence = list(
                dict.fromkeys(
                    record.recovery_evidence
                    + update.evidence_references
                )
            )

        record.latest_update_at = update.occurred_at or update.received_at

        record.last_updated_at = datetime.now(timezone.utc)

        return record
