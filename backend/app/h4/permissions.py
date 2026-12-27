"""H4 role gate backed by the existing Care Compass role dataset allowlist."""
from fastapi import HTTPException

from app.routes.sarah_copilot import ROLE_DATASETS

H4_ROLES = {"Head Nurse", "Nurse", "Doctor"}
H4_REQUIRED_DATASETS = {"patients", "my_care", "therapy"}


def require_h4_access(actor: dict) -> None:
    role = actor.get("role")
    datasets = ROLE_DATASETS.get(role, set())
    patient_scope = "my_care" if role == "Nurse" else "patients"
    if role not in H4_ROLES or patient_scope not in datasets or "therapy" not in datasets:
        raise HTTPException(status_code=403, detail={"error": "Your role cannot request H4 eligibility checks."})
