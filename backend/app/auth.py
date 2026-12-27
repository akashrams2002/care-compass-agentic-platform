"""Small signed session tokens for the existing demo employee accounts."""
import base64
import hashlib
import hmac
import json
import time
import uuid

from fastapi import HTTPException, Request
from app.config import get_settings

_secret = get_settings().carecompass_session_secret.encode()
def accounts_for_login() -> dict:
    """Return explicitly configured local demo accounts; fail closed by default."""
    settings = get_settings()
    if (
        settings.node_env.lower() == "production"
        or not settings.carecompass_enable_demo_accounts
        or not settings.carecompass_local_database_only
        or not settings.is_configured_local_database
    ):
        return {}

    raw_accounts = settings.carecompass_demo_accounts_json
    if not raw_accounts:
        return {}
    try:
        configured = json.loads(raw_accounts)
    except (TypeError, ValueError):
        return {}
    if not isinstance(configured, dict):
        return {}

    accounts = {}
    for login, entry in configured.items():
        if not isinstance(login, str) or not login.strip() or not isinstance(entry, dict):
            return {}
        password = entry.get("password")
        user = entry.get("user")
        if not isinstance(password, str) or len(password) < 12 or not isinstance(user, dict):
            return {}
        if not isinstance(user.get("name"), str) or not user["name"].strip():
            return {}
        if not isinstance(user.get("role"), str) or not user["role"].strip():
            return {}
        if not any(isinstance(user.get(key), str) and user[key].strip() for key in ("employeeId", "nurseId")):
            return {}
        accounts[login.strip().casefold()] = (password, dict(user))
    return accounts


def _b64(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).decode().rstrip("=")


def issue_token(user: dict) -> str:
    payload = _b64(json.dumps({**user, "exp": int(time.time()) + 86400, "purpose": "session", "sid": uuid.uuid4().hex}, separators=(",", ":")).encode())
    signature = _b64(hmac.new(_secret, payload.encode(), hashlib.sha256).digest())
    return payload + "." + signature


def get_actor(request: Request) -> dict:
    authorization = request.headers.get("authorization", "")
    if not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Sign in required")
    try:
        payload, signature = authorization[7:].split(".", 1)
        expected = _b64(hmac.new(_secret, payload.encode(), hashlib.sha256).digest())
        if not hmac.compare_digest(signature, expected):
            raise ValueError("signature")
        user = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
        if user.get("exp", 0) < time.time():
            raise ValueError("expired")
        if user.get("purpose") != "session":
            raise ValueError("purpose")
        if user.get("role") == "Head Nurse" and user.get("employeeId") in {"0001", "NUR0001"}:
            # Keep existing signed sessions valid while exposing the canonical app identity.
            user["name"] = "Emily Carter"
            user["employeeId"] = "NUR0001"
        return user
    except Exception:
        raise HTTPException(status_code=401, detail="Session expired or invalid")


def issue_iot_token(patient_id: str) -> str:
    payload = _b64(json.dumps({"patient_id": patient_id, "exp": int(time.time()) + 30 * 86400, "purpose": "iot_patient"}, separators=(",", ":")).encode())
    signature = _b64(hmac.new(_secret, payload.encode(), hashlib.sha256).digest())
    return payload + "." + signature


def patient_simulator_enabled() -> bool:
    settings = get_settings()
    if settings.node_env.lower() == "production":
        return False
    if not settings.carecompass_enable_patient_simulator:
        return False
    return settings.is_configured_local_database


def issue_simulator_iot_token(patient_id: str) -> str:
    payload = _b64(json.dumps({
        "patient_id": patient_id,
        "exp": int(time.time()) + 15 * 60,
        "purpose": "iot_patient_simulator",
    }, separators=(",", ":")).encode())
    signature = _b64(hmac.new(_secret, payload.encode(), hashlib.sha256).digest())
    return payload + "." + signature


def get_iot_patient(token: str, *, allow_simulator: bool = False) -> str:
    try:
        payload, signature = token.split(".", 1)
        expected = _b64(hmac.new(_secret, payload.encode(), hashlib.sha256).digest())
        if not hmac.compare_digest(signature, expected):
            raise ValueError("signature")
        claims = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
        purpose = claims.get("purpose")
        valid_purpose = purpose == "iot_patient" or (allow_simulator and purpose == "iot_patient_simulator")
        if claims.get("exp", 0) < time.time() or not valid_purpose:
            raise ValueError("expired or invalid purpose")
        return str(claims["patient_id"])
    except Exception:
        raise HTTPException(status_code=401, detail="Patient QR link is invalid or expired")
