"""H3-specific capabilities and bounded reads over existing role datasets."""
from __future__ import annotations

from typing import Any

from fastapi import HTTPException

from app.routes.sarah_copilot import ROLE_DATASETS

CAPABILITIES = {
    "h3_read": {"Head Nurse", "Nurse", "Doctor"},
    "h3_plan_edit": {"Head Nurse", "Nurse", "Doctor"},
    "h3_task_update": {"Head Nurse", "Nurse", "Doctor"},
    "h3_plan_approve": {"Head Nurse", "Doctor"},
    "h3_review_summary": {"Head Nurse", "Nurse", "Doctor"},
}

# H3 reads only fixed, patient-scoped queries. Care-team rows are exposed from
# H6's active assignment records after the patient scope check; H3 never writes
# assignments. Nurses can see only their assigned patient's active care team.
TABLE_DATASETS = {
    "patients": {"patients", "my_care"},
    "therapy_episodes": {"therapy"},
    "therapy_sessions": {"therapy"},
    "intervention_cases": {"patient_alerts"},
    "nurse_patient_assignment": {"nursing_workforce", "my_care", "therapy"},
    "nurses": {"nursing_workforce", "my_care", "therapy"},
}


def load_policy() -> dict[str, Any]:
    return {"capabilities": CAPABILITIES}


def actor_label(actor: dict[str, Any]) -> str:
    name = str(actor.get("name") or "").strip()
    identity = next((str(actor.get(k) or "").strip() for k in ("employeeId", "nurseId", "email") if str(actor.get(k) or "").strip()), "")
    return f"{name} ({identity})" if name and identity else name or identity or str(actor.get("role") or "Authenticated user")


def readable_tables(actor: dict[str, Any], tables: list[str]) -> list[str]:
    datasets = ROLE_DATASETS.get(str(actor.get("role") or ""), set())
    return [table for table in tables if TABLE_DATASETS.get(table, set()) & datasets]


def require_read(actor: dict[str, Any], table: str, tables: list[str]) -> None:
    if table not in tables or table not in readable_tables(actor, tables):
        raise HTTPException(status_code=403, detail={"error": "This account cannot access the required H3 operational dataset."})
