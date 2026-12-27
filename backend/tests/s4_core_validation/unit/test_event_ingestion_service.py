
import pytest
from pydantic import ValidationError

from app.s4.schemas.disruption import DisruptionEvent
from app.s4.services.event_ingestion_service import EventIngestionService


class TestEventIngestionService:

    def test_ingest_valid_event(self):
        event_data = {
            "disruption_id": "DIS-001",
            "event_type": "hospital_outage",
            "description": "Hospital power outage",
            "location_references": ["LOC-001"],
        }

        result = EventIngestionService.ingest_event(event_data)

        assert isinstance(result, DisruptionEvent)
        assert result.disruption_id == "DIS-001"
        assert result.event_type == "hospital_outage"
        assert result.location_references == ["LOC-001"]

    def test_ingest_existing_disruption_event(self):
        event = DisruptionEvent(
            disruption_id="DIS-002",
            event_type="shipment_delay",
        )

        result = EventIngestionService.ingest_event(event)

        assert result is event

    def test_ingest_event_rejects_missing_disruption_id(self):
        event_data = {
            "event_type": "hospital_outage",
        }

        with pytest.raises(ValidationError):
            EventIngestionService.ingest_event(event_data)

    def test_ingest_event_rejects_missing_event_type(self):
        event_data = {
            "disruption_id": "DIS-003",
        }

        with pytest.raises(ValidationError):
            EventIngestionService.ingest_event(event_data)

    def test_ingest_event_rejects_invalid_input_type(self):
        with pytest.raises(TypeError):
            EventIngestionService.ingest_event("invalid input")

    def test_ingest_event_rejects_invalid_time_range(self):
        event_data = {
            "disruption_id": "DIS-004",
            "event_type": "hospital_outage",
            "start_time": "2026-12-19T12:00:00Z",
            "end_time": "2026-12-19T10:00:00Z",
        }

        with pytest.raises(ValidationError):
            EventIngestionService.ingest_event(event_data)

    def test_ingest_multiple_events(self):
        events = [
            {
                "disruption_id": "DIS-005",
                "event_type": "hospital_outage",
            },
            {
                "disruption_id": "DIS-006",
                "event_type": "shipment_delay",
            },
        ]

        results = EventIngestionService.ingest_events(events)

        assert len(results) == 2
        assert results[0].disruption_id == "DIS-005"
        assert results[1].disruption_id == "DIS-006"

    def test_ingest_multiple_events_rejects_non_list_input(self):
        with pytest.raises(TypeError):
            EventIngestionService.ingest_events("invalid input")
