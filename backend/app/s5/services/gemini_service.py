
"""
Gemini Service
--------------
Handles communication with the Google Gemini API for S5.
"""

from typing import Any, Optional

from google import genai

from app.s5.config.settings import settings


class GeminiServiceError(Exception):
    """Raised when Gemini explanation generation fails."""


class GeminiService:
    """Manages Gemini client initialization and text generation."""

    def __init__(self, client: Optional[Any] = None):
        self.api_key = settings.GEMINI_API_KEY
        self.model = settings.GEMINI_MODEL

        self.client = client

        if self.client is None:
            if not self.api_key:
                raise GeminiServiceError(
                    "GEMINI_API_KEY is not configured."
                )

            if not self.model:
                raise GeminiServiceError(
                    "GEMINI_MODEL is not configured."
                )

            try:
                self.client = genai.Client(
                    api_key=self.api_key
                )
            except Exception as exc:
                raise GeminiServiceError(
                    f"Failed to initialize Gemini client: {exc}"
                ) from exc

    def generate_explanation(self, prompt: str) -> str:
        """
        Generate a plain-language explanation using Gemini.

        Args:
            prompt: Explanation prompt containing validated
                    decision factors and evidence context.

        Returns:
            Generated explanation as a string.
        """

        if not isinstance(prompt, str) or not prompt.strip():
            raise ValueError(
                "Explanation prompt cannot be empty."
            )

        try:
            response = self.client.models.generate_content(
                model=self.model,
                contents=prompt
            )

            explanation = response.text

            if not explanation or not explanation.strip():
                raise GeminiServiceError(
                    "Gemini returned an empty explanation."
                )

            return explanation.strip()

        except GeminiServiceError:
            raise

        except Exception as exc:
            raise GeminiServiceError(
                f"Gemini explanation generation failed: {exc}"
            ) from exc

    def close(self) -> None:
        """Close the Gemini client and release resources."""

        if self.client is not None:
            close_method = getattr(self.client, "close", None)

            if callable(close_method):
                close_method()
