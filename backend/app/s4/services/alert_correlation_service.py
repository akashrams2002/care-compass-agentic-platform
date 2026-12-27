
from collections.abc import Sequence

from app.s4.schemas.disruption import DisruptionEvent


class AlertCorrelationService:
    """
    Identifies exact duplicate disruption alerts.

    The initial implementation uses disruption_id as the
    deduplication key. More advanced correlation rules can
    be introduced when business rules are provided.
    """

    @staticmethod
    def deduplicate_events(
        events: Sequence[DisruptionEvent],
    ) -> list[DisruptionEvent]:
        """
        Remove events with duplicate disruption IDs.

        The first occurrence is retained.
        """

        unique_events: list[DisruptionEvent] = []
        seen_ids: set[str] = set()

        for event in events:
            if event.disruption_id in seen_ids:
                continue

            seen_ids.add(event.disruption_id)
            unique_events.append(event)

        return unique_events

    @staticmethod
    def is_duplicate(
        event: DisruptionEvent,
        existing_events: Sequence[DisruptionEvent],
    ) -> bool:
        """Check whether an event ID already exists."""

        return any(
            existing.disruption_id == event.disruption_id
            for existing in existing_events
        )
