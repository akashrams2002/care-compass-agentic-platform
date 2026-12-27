"""Gemini Developer API adapter with backend-controlled function calling."""
from __future__ import annotations

from collections.abc import Callable
import logging
import os
import re
import ssl
import time
from typing import Any
from urllib.parse import urlparse


MAX_TOOL_ROUNDS = 4
MAX_TOOL_CALLS = 8
REQUEST_TIMEOUT_MS = 30_000
MAX_TRANSIENT_RETRIES = 2
RETRYABLE_HTTP_STATUS_CODES = {408, 429, 500, 502, 503, 504}
RETRY_BASE_DELAY_SECONDS = 0.5
RETRY_MAX_DELAY_SECONDS = 1.0
log = logging.getLogger(__name__)


class GeminiProviderError(Exception):
    """Safe provider failure; never includes a key, prompt, or response body."""


class GeminiRateLimited(GeminiProviderError):
    pass


class GeminiTimedOut(GeminiProviderError):
    pass


def _schema_for_gemini(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            key: _schema_for_gemini(item)
            for key, item in value.items()
            if key != "additionalProperties"
        }
    if isinstance(value, list):
        return [_schema_for_gemini(item) for item in value]
    return value


def _tool_declarations(types: Any, tools: list[dict[str, Any]]) -> list[Any]:
    declarations = []
    for item in tools:
        function = item.get("function") or {}
        declarations.append(types.FunctionDeclaration(
            name=function["name"],
            description=function.get("description", ""),
            parameters_json_schema=_schema_for_gemini(function.get("parameters", {})),
        ))
    return [types.Tool(function_declarations=declarations)] if declarations else []


def _history_content(types: Any, messages: list[dict[str, str]]) -> list[Any]:
    contents = []
    saw_user = False
    for item in messages:
        role = "model" if item.get("role") == "assistant" else "user"
        if role == "model" and not saw_user:
            continue
        if role == "user":
            saw_user = True
        contents.append(types.Content(
            role=role,
            parts=[types.Part.from_text(text=item.get("content", ""))],
        ))
    return contents


def _candidate_content(response: Any) -> Any:
    candidates = getattr(response, "candidates", None) or []
    if candidates and getattr(candidates[0], "content", None) is not None:
        return candidates[0].content
    return None


def _load_sdk() -> tuple[Any, Any]:
    from google import genai
    from google.genai import types
    return genai, types


def _http_status(exc: Exception) -> int | None:
    for value in (getattr(exc, "code", None), getattr(exc, "status_code", None),
                  getattr(getattr(exc, "response", None), "status_code", None)):
        try:
            status = int(value)
        except (TypeError, ValueError):
            continue
        if 100 <= status <= 599:
            return status
    return None


def _safe_cause_chain(exc: Exception, api_key: str = "") -> str:
    entries = []
    current: BaseException | None = exc
    seen: set[int] = set()
    while current is not None and id(current) not in seen and len(entries) < 5:
        seen.add(id(current))
        details = [type(current).__name__]
        for attr in ("errno", "winerror", "socket_error", "code"):
            value = getattr(current, attr, None)
            if isinstance(value, int) and not isinstance(value, bool):
                details.append(f"{attr}={value}")
        message = str(current)
        if api_key:
            message = message.replace(api_key, "[REDACTED]")
        message = re.sub(r"(?i)bearer\s+\S+", "Bearer [REDACTED]", message)
        message = re.sub(r"AIza[0-9A-Za-z_-]{20,}", "[REDACTED]", message)
        message = re.sub(r"\beyJ[A-Za-z0-9_-]*\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\b", "[REDACTED]", message)
        message = re.sub(r"https?://\S+", "[URL REDACTED]", message)
        message = re.sub(r"(?i)(authorization|api[_ -]?key|token|password|secret)\s*[:=]\s*\S+", r"\1=[REDACTED]", message)
        message = re.sub(r"\b[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}\b", "[EMAIL REDACTED]", message)
        message = re.sub(r"\b(?:\+?\d[\d ().-]{7,}\d)\b", "[NUMBER REDACTED]", message)
        message = re.sub(r"\b(?:\d{1,3}\.){3}\d{1,3}\b", "[ADDRESS REDACTED]", message)
        message = re.sub(r"\b(?:[0-9A-Fa-f]{1,4}:){2,}[0-9A-Fa-f:]*\b", "[ADDRESS REDACTED]", message)
        message = re.sub(r"[A-Za-z]:\\[^\s]+", "[PATH REDACTED]", message)
        message = re.sub(r"\b[A-Z][a-z]+(?:\s+[A-Z][a-z]+)+\b", "[NAME REDACTED]", message)
        message = re.sub(r"(?i)(prompt|contents?|request body|input text)\s*[:=].*$", r"\1=[REDACTED]", message)
        message = re.sub(r"\s+", " ", message).strip()[:240]
        if message:
            details.append(f"message={message}")
        entries.append(" ".join(details))
        current = current.__cause__ or current.__context__
    return " <- ".join(entries)


def _safe_transport_settings(client: Any) -> tuple[str, bool, Any, bool]:
    api_client = getattr(client, "_api_client", None)
    options = getattr(api_client, "_http_options", None)
    http_client = getattr(api_client, "_httpx_client", None)
    parsed = urlparse(str(getattr(options, "base_url", "")))
    endpoint_host = parsed.hostname if parsed.hostname == "generativelanguage.googleapis.com" else "unrecognized"
    verify = getattr(http_client, "_verify", True)
    tls_verified = verify is not False
    if hasattr(verify, "verify_mode"):
        tls_verified = verify.verify_mode != ssl.CERT_NONE
    proxy_from_env = any(os.environ.get(key) for key in ("HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy", "ALL_PROXY", "all_proxy"))
    proxy_configured = proxy_from_env or bool(getattr(http_client, "_mounts", {})) or bool(getattr(http_client, "_proxy", None))
    return endpoint_host, tls_verified, getattr(options, "timeout", None), proxy_configured


def _raise_safe_provider_error(exc: Exception, client: Any = None, api_key: str = "") -> None:
    name = type(exc).__name__.lower()
    if "connecterror" in name and client is not None:
        endpoint, tls_verified, timeout, proxy_configured = _safe_transport_settings(client)
        log.warning(
            "Gemini connection failure cause_chain=%s endpoint_host=%s tls_verified=%s "
            "timeout_ms=%s proxy_configured=%s trust_env=%s",
            _safe_cause_chain(exc, api_key), endpoint, tls_verified, timeout, proxy_configured,
            bool(getattr(getattr(getattr(client, "_api_client", None), "_httpx_client", None), "_trust_env", False)),
        )
    else:
        log.warning(
            "Gemini provider unavailable exception_class=%s status_code=%s",
            type(exc).__name__, _http_status(exc) or "unavailable",
        )
    if "timeout" in name or isinstance(exc, TimeoutError):
        raise GeminiTimedOut("Gemini request timed out.") from None
    if _http_status(exc) == 429 or "ratelimit" in name or "resourceexhausted" in name:
        raise GeminiRateLimited("Gemini rate limit reached.") from None
    raise GeminiProviderError("Gemini is unavailable or returned an invalid response.") from None


def _generate_content_with_retry(client: Any, *, model: str, contents: Any, config: Any) -> Any:
    for attempt in range(MAX_TRANSIENT_RETRIES + 1):
        try:
            return client.models.generate_content(model=model, contents=contents, config=config)
        except Exception as exc:
            if _http_status(exc) not in RETRYABLE_HTTP_STATUS_CODES or attempt >= MAX_TRANSIENT_RETRIES:
                raise
            time.sleep(min(RETRY_BASE_DELAY_SECONDS * (2 ** attempt), RETRY_MAX_DELAY_SECONDS))
    raise AssertionError("unreachable")


def generate_with_tools(
    *,
    api_key: str,
    model: str,
    system_instruction: str,
    messages: list[dict[str, str]],
    tools: list[dict[str, Any]],
    tool_executor: Callable[[str, dict[str, Any]], tuple[Any, str]],
) -> tuple[str, list[str]]:
    """Generate a response and run only the backend-declared tools, under a fixed budget."""
    if not api_key.strip():
        raise GeminiProviderError("Gemini is not configured.")
    if not model.strip():
        raise GeminiProviderError("Gemini model is not configured.")
    try:
        genai, types = _load_sdk()
    except ImportError:
        raise GeminiProviderError("The Gemini SDK is not installed.") from None

    try:
        client = genai.Client(
            api_key=api_key,
            http_options=types.HttpOptions(
                timeout=REQUEST_TIMEOUT_MS,
                retry_options=types.HttpRetryOptions(attempts=1),
            ),
        )
    except Exception as exc:
        _raise_safe_provider_error(exc)

    try:
        contents = _history_content(types, messages)
        config = types.GenerateContentConfig(
            system_instruction=system_instruction,
            tools=_tool_declarations(types, tools),
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
            temperature=0.2,
            max_output_tokens=1200,
        )
    except Exception as exc:
        try:
            client.close()
        except Exception:
            pass
        _raise_safe_provider_error(exc)
    invoked: list[str] = []
    total_tool_calls = 0
    try:
        for _ in range(MAX_TOOL_ROUNDS):
            try:
                response = _generate_content_with_retry(
                    client, model=model, contents=contents, config=config,
                )
            except Exception as exc:
                _raise_safe_provider_error(exc, client, api_key)

            function_calls = getattr(response, "function_calls", None) or []
            if not function_calls:
                answer = getattr(response, "text", None)
                if isinstance(answer, str) and answer.strip():
                    return answer.strip(), invoked
                raise GeminiProviderError("Gemini returned neither text nor a tool call.")

            model_content = _candidate_content(response)
            if model_content is None:
                raise GeminiProviderError("Gemini returned an invalid tool-call response.")
            contents.append(model_content)

            for call in function_calls:
                name = str(getattr(call, "name", "") or "")
                args = getattr(call, "args", None)
                if not name or not isinstance(args, dict):
                    raise GeminiProviderError("Gemini returned invalid tool arguments.")
                if total_tool_calls >= MAX_TOOL_CALLS:
                    result = {"error": "Tool-call limit reached. No additional tool was run."}
                    label = "tool-call limit"
                else:
                    total_tool_calls += 1
                    try:
                        result, label = tool_executor(name, args)
                    except Exception:
                        result = {"error": "The authorized tool failed. No operational action was performed."}
                        label = f"{name} unavailable"
                    invoked.append(label)
                contents.append(types.Content(
                    role="tool",
                    parts=[types.Part.from_function_response(
                        name=name,
                        response={"result": result},
                    )],
                ))

        raise GeminiProviderError("Gemini reached the tool-call limit before producing a final answer.")
    finally:
        try:
            client.close()
        except Exception:
            pass
