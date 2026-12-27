
from pydantic import BaseModel, Field, ConfigDict
from typing import Any


class ClassificationResult(BaseModel):

    model_config = ConfigDict(extra="forbid")

    intent: str = Field(
        description="The user's intended action"
    )

    domain: str = Field(
        description="The Care Compass domain related to the request"
    )

    entities: dict[str, Any] = Field(
        default_factory=dict,
        description="Important entities extracted from the request"
    )

    confidence: float = Field(
        ge=0.0,
        le=1.0,
        description="Classification confidence between 0 and 1"
    )

