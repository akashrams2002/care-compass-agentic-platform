
from datetime import datetime, timezone
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator


class DisruptionEvent(BaseModel):
    """Represents an operational disruption received by S4."""

    model_config = ConfigDict(
        extra="allow",
        str_strip_whitespace=True,
    )

    disruption_id: str = Field(
        ...,
        min_length=1,
        description="Unique identifier of the disruption.",
    )

    event_type: str = Field(
        ...,
        min_length=1,
        description="Type of operational disruption.",
    )

    description: str | None = Field(
        default=None,
        description="Description of the disruption.",
    )

    start_time: datetime | None = Field(default=None)
    end_time: datetime | None = Field(default=None)

    source_id: str | None = Field(default=None)
    source_system: str | None = Field(default=None)

    location_references: list[str] = Field(default_factory=list)

    additional_data: dict[str, Any] = Field(default_factory=dict)

    received_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc)
    )

    @model_validator(mode="after")
    def validate_event_times(self):
        if (
            self.start_time is not None
            and self.end_time is not None
            and self.end_time < self.start_time
        ):
            raise ValueError(
                "Disruption end_time cannot be earlier than start_time."
            )

        return self
