"""Bounded H1 structured-output adapter over the installed Gemini Developer SDK."""
from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any

from app.gemini_provider import GeminiProviderError, GeminiRateLimited, GeminiTimedOut, _load_sdk


class GeminiAuthorizationError(GeminiProviderError):
    pass


class GeminiConfigurationError(GeminiProviderError):
    pass


class GeminiInvalidResponse(GeminiProviderError):
    pass


def generate_structured(
    *, api_key: str, model: str, system_instruction: str, prompt: str,
    response_schema: dict[str, Any], request_timeout_ms: int = 30_000,
    max_transient_retries: int = 1, max_output_tokens: int = 1200,
    on_model_version: Callable[[str], None] | None = None,
) -> str:
    if not api_key.strip() or not model.strip():
        raise GeminiConfigurationError("Gemini is not configured.")
    try:
        genai, types = _load_sdk()
    except ImportError:
        raise GeminiConfigurationError("The Gemini SDK is unavailable.") from None

    try:
        client = genai.Client(
            api_key=api_key,
            http_options=types.HttpOptions(timeout=request_timeout_ms),
        )
    except Exception as exc:
        _raise_provider_error(exc)

    try:
        config = types.GenerateContentConfig(
            system_instruction=system_instruction,
            response_mime_type="application/json",
            response_schema=response_schema,
            temperature=0.1,
            max_output_tokens=max_output_tokens,
        )
        for attempt in range(max_transient_retries + 1):
            try:
                response = client.models.generate_content(model=model, contents=prompt, config=config)
                text = getattr(response, "text", None)
                if not isinstance(text, str) or not text.strip():
                    raise GeminiInvalidResponse("Gemini returned no structured response.")
                returned_version = getattr(response, "model_version", None)
                if on_model_version and isinstance(returned_version, str) and returned_version.strip():
                    on_model_version(returned_version.strip())
                return text
            except GeminiProviderError:
                raise
            except Exception as exc:
                status = _status(exc)
                if status in {408, 429, 500, 502, 503, 504} and attempt < max_transient_retries:
                    time.sleep(0.25 * (attempt + 1))
                    continue
                _raise_provider_error(exc)
        raise GeminiProviderError("Gemini request failed.")
    finally:
        try:
            client.close()
        except Exception:
            pass


def _status(exc: Exception) -> int | None:
    value = getattr(exc, "status_code", None) or getattr(exc, "code", None)
    try:
        return int(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def _raise_provider_error(exc: Exception) -> None:
    status = _status(exc)
    name = type(exc).__name__.casefold()
    if status in {401, 403} or "permissiondenied" in name or "unauthorized" in name:
        raise GeminiAuthorizationError("Gemini authorization failed.") from None
    if status == 429 or "resourceexhausted" in name or "ratelimit" in name:
        raise GeminiRateLimited("Gemini rate limit reached.") from None
    if status in {408, 504} or "timeout" in name or "deadlineexceeded" in name:
        raise GeminiTimedOut("Gemini request timed out.") from None
    if status == 400 or "invalidargument" in name:
        raise GeminiInvalidResponse("Gemini rejected the structured request.") from None
    raise GeminiProviderError("Gemini is unavailable or returned an invalid response.") from None
