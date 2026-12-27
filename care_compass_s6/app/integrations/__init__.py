
"""
Care Compass S6 integration interfaces.

This package contains adapters for receiving
outputs from other Care Compass components.
"""

from app.integrations.c2_adapter import (
    C2HandoffAdapter,
    C2IntegrationError,
)

__all__ = [
    "C2HandoffAdapter",
    "C2IntegrationError",
]
