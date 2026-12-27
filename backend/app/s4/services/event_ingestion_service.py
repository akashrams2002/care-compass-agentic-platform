
from typing import Any

from pydantic import ValidationError

from app.s4.schemas.disruption import DisruptionEvent


class EventIngestionService:
    """Validates and prepares disruption events for S4 processing."""

    @staticmethod
    def ingest_event(
        event_data: dict[str, Any] | DisruptionEvent,
    ) -> DisruptionEvent:
        """
        Validate an incoming disruption event.

        Args:
            event_data: Raw event dictionary or validated event model.

        Returns:
            A validated DisruptionEvent object.

        Raises:
            ValidationError: If the incoming event is invalid.
            TypeError: If the input has an unsupported type.
        """

        if isinstance(event_data, DisruptionEvent):
            return event_data

        if not isinstance(event_data, dict):
            raise TypeError(
                "Event input must be a dictionary or DisruptionEvent."
            )

        return DisruptionEvent.model_validate(event_data)

    @staticmethod
    def ingest_events(
        events: list[dict[str, Any] | DisruptionEvent],
    ) -> list[DisruptionEvent]:
        """Validate a collection of disruption events."""

        if not isinstance(events, list):
            raise TypeError("Events input must be a list.")

        return [
            EventIngestionService.ingest_event(event)
            for event in events
        ]
