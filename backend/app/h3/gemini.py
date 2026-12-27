"""H3 structured Gemini adapter reusing the existing bounded H1 SDK adapter."""
from app.gemini_provider import GeminiProviderError, GeminiRateLimited, GeminiTimedOut
from app.h1.gemini import (
    GeminiAuthorizationError,
    GeminiConfigurationError,
    GeminiInvalidResponse,
    generate_structured,
)

__all__ = [
    "GeminiAuthorizationError", "GeminiConfigurationError", "GeminiInvalidResponse",
    "GeminiProviderError", "GeminiRateLimited", "GeminiTimedOut", "generate_structured",
]
