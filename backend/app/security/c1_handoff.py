"""Short-lived C1-to-C2 handoff signatures bound to a bearer session."""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
from typing import Any

from fastapi import Request

from app.config import get_settings

TOKEN_TTL_SECONDS = 300


class HandoffBindingError(ValueError):
    """Raised when a handoff was not issued for this decision and session."""


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")


def _session_token(request: Request) -> str:
    authorization = request.headers.get("authorization", "")
    if not authorization.startswith("Bearer ") or not authorization[7:].strip():
        raise HandoffBindingError("Authenticated bearer session is required.")
    return authorization[7:].strip()


def _principal(actor: dict[str, Any]) -> tuple[str, str]:
    role = actor.get("role")
    subject = actor.get("email") or actor.get("employeeId") or actor.get("nurseId")
    if not isinstance(role, str) or not role or not isinstance(subject, str) or not subject:
        raise HandoffBindingError("Authenticated identity and role are required.")
    return subject.casefold(), role


def _decision_digest(decision: dict[str, Any]) -> str:
    canonical = json.dumps(decision, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


def _signature(encoded_payload: str) -> str:
    secret = get_settings().carecompass_session_secret.encode("utf-8")
    return _b64(hmac.new(secret, encoded_payload.encode("ascii"), hashlib.sha256).digest())


def issue_c1_handoff_token(decision: dict[str, Any], actor: dict[str, Any], request: Request) -> str:
    subject, role = _principal(actor)
    session_hash = hashlib.sha256(_session_token(request).encode("utf-8")).hexdigest()
    now = int(time.time())
    payload = {
        "purpose": "c1-c2-handoff",
        "decision_digest": _decision_digest(decision),
        "request_id": decision.get("request_id"),
        "decision_id": decision.get("decision_id"),
        "subject": subject,
        "role": role,
        "session_hash": session_hash,
        "issued_at": now,
        "expires_at": now + TOKEN_TTL_SECONDS,
    }
    encoded = _b64(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8"))
    return f"{encoded}.{_signature(encoded)}"


def verify_c1_handoff_token(token: str, decision: dict[str, Any], actor: dict[str, Any], request: Request) -> None:
    try:
        encoded, supplied_signature = token.split(".", 1)
        expected_signature = _signature(encoded)
        if not hmac.compare_digest(supplied_signature, expected_signature):
            raise HandoffBindingError("C1 handoff signature is invalid.")
        payload = json.loads(base64.urlsafe_b64decode(encoded + "=" * (-len(encoded) % 4)))
        subject, role = _principal(actor)
        session_hash = hashlib.sha256(_session_token(request).encode("utf-8")).hexdigest()
        if payload.get("purpose") != "c1-c2-handoff":
            raise HandoffBindingError("C1 handoff purpose is invalid.")
        if not isinstance(payload.get("expires_at"), int) or payload["expires_at"] < int(time.time()):
            raise HandoffBindingError("C1 handoff has expired.")
        if payload.get("decision_digest") != _decision_digest(decision):
            raise HandoffBindingError("C1 handoff does not match the submitted decision.")
        if payload.get("request_id") != decision.get("request_id") or payload.get("decision_id") != decision.get("decision_id"):
            raise HandoffBindingError("C1 handoff identifiers do not match.")
        if payload.get("subject") != subject or payload.get("role") != role:
            raise HandoffBindingError("C1 handoff belongs to a different authenticated principal.")
        if not hmac.compare_digest(str(payload.get("session_hash", "")), session_hash):
            raise HandoffBindingError("C1 handoff belongs to a different authenticated session.")
    except HandoffBindingError:
        raise
    except Exception:
        raise HandoffBindingError("C1 handoff token is invalid.") from None
