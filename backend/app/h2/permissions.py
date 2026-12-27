"""H2 role gate sourced from the existing Care Compass role allowlist."""
from __future__ import annotations

from typing import Any

from fastapi import HTTPException

from app.routes.sarah_copilot import ROLE_DATASETS

H2_CAPABILITIES = {"h2_assess": {"Head Nurse", "Nurse", "Doctor"}}


def require_capability(actor: dict[str, Any], capability: str, message: str) -> None:
    role = actor.get("role")
    if role not in H2_CAPABILITIES.get(capability, set()) or role not in ROLE_DATASETS:
        raise HTTPException(status_code=403, detail={"error": message})


def actor_label(actor: dict[str, Any]) -> str:
    return str(actor.get("employeeId") or actor.get("nurseId") or actor.get("email") or "authenticated-user")
