
from app.s4.schemas.disruption import DisruptionEvent
from app.s4.services.alert_correlation_service import AlertCorrelationService


class TestAlertCorrelationService:

    def create_event(self, disruption_id, event_type="hospital_outage"):
        return DisruptionEvent(
            disruption_id=disruption_id,
            event_type=event_type,
        )

    def test_deduplicate_events_removes_duplicate_ids(self):
        events = [
            self.create_event("DIS-001"),
            self.create_event("DIS-002"),
            self.create_event("DIS-001"),
        ]

        result = AlertCorrelationService.deduplicate_events(events)

        assert len(result) == 2
        assert [event.disruption_id for event in result] == [
            "DIS-001",
            "DIS-002",
        ]

    def test_deduplicate_events_keeps_first_occurrence(self):
        first_event = self.create_event("DIS-001", "hospital_outage")
        second_event = self.create_event("DIS-001", "shipment_delay")

        result = AlertCorrelationService.deduplicate_events(
            [first_event, second_event]
        )

        assert len(result) == 1
        assert result[0] is first_event

    def test_deduplicate_events_with_no_duplicates(self):
        events = [
            self.create_event("DIS-001"),
            self.create_event("DIS-002"),
            self.create_event("DIS-003"),
        ]

        result = AlertCorrelationService.deduplicate_events(events)

        assert len(result) == 3
        assert result == events

    def test_deduplicate_events_with_empty_list(self):
        result = AlertCorrelationService.deduplicate_events([])

        assert result == []

    def test_is_duplicate_returns_true_for_existing_event(self):
        existing_events = [
            self.create_event("DIS-001"),
            self.create_event("DIS-002"),
        ]

        incoming_event = self.create_event("DIS-001")

        result = AlertCorrelationService.is_duplicate(
            incoming_event,
            existing_events,
        )

        assert result is True

    def test_is_duplicate_returns_false_for_new_event(self):
        existing_events = [
            self.create_event("DIS-001"),
            self.create_event("DIS-002"),
        ]

        incoming_event = self.create_event("DIS-003")

        result = AlertCorrelationService.is_duplicate(
            incoming_event,
            existing_events,
        )

        assert result is False

    def test_is_duplicate_with_empty_existing_events(self):
        incoming_event = self.create_event("DIS-001")

        result = AlertCorrelationService.is_duplicate(
            incoming_event,
            [],
        )

        assert result is False

    def test_is_duplicate_checks_only_disruption_id(self):
        existing_events = [
            self.create_event("DIS-001", "hospital_outage")
        ]

        incoming_event = self.create_event(
            "DIS-001",
            "shipment_delay",
        )

        result = AlertCorrelationService.is_duplicate(
            incoming_event,
            existing_events,
        )

        assert result is True
