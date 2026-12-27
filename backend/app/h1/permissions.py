"""H1 authorization adapter backed by the existing Sarah role dataset allowlist."""
from __future__ import annotations

from typing import Any

from fastapi import HTTPException

from app.routes.sarah_copilot import ROLE_DATASETS

H1_CAPABILITIES = {
    "h1_assess": {"Nurse", "Doctor", "Head Nurse"},
    "h1_review": {"Nurse", "Doctor", "Head Nurse"},
}
TABLE_DATASETS = {
    "patients": {"patients", "my_care"},
    "risk_register": {"patient_alerts"},
    "therapy_sessions": {"therapy"},
    "device_patient_assignment": {"device_alarms"},
    "device_alarms": {"device_alarms"},
    "medical_devices": {"devices"},
}
ROLE_H1_TABLES = {
    "Nurse": {"patients", "risk_register", "therapy_sessions"},
    "Doctor": set(TABLE_DATASETS),
    "Head Nurse": set(TABLE_DATASETS),
}


def require_capability(actor: dict[str, Any], capability: str, message: str) -> None:
    if actor.get("role") not in H1_CAPABILITIES.get(capability, set()):
        raise HTTPException(status_code=403, detail={"error": message})


def readable_tables(actor: dict[str, Any], tables: list[str]) -> list[str]:
    role = actor.get("role")
    role_tables = ROLE_H1_TABLES.get(role, set())
    role_datasets = ROLE_DATASETS.get(role, set())
    return [
        table for table in tables
        if table in role_tables and TABLE_DATASETS.get(table, set()) & role_datasets
    ]


def require_read(actor: dict[str, Any], dataset: str, tables: list[str]) -> None:
    if dataset not in tables or dataset not in readable_tables(actor, tables):
        raise HTTPException(status_code=403, detail={"error": f"Your role cannot read the required H1 dataset: {dataset}."})


def actor_label(actor: dict[str, Any]) -> str:
    return str(actor.get("employeeId") or actor.get("nurseId") or actor.get("email") or "authenticated-user")
