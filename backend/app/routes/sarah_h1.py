"""Sarah dispatch endpoints for the H1 patient-care workflow."""
from __future__ import annotations

from typing import Any
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request

from app.auth import get_actor
from app.h1.api import create_assessment, record_review
from app.h1.schemas import AssessmentRequest, ReviewRequest

router = APIRouter(prefix="/api/sarah/copilot/patient-care", tags=["Sarah H1 Patient Care"])


def _require_sarah(request: Request) -> dict[str, Any]:
    actor = get_actor(request)
    if actor.get("role") != "Head Nurse" or actor.get("employeeId") != "NUR0001":
        raise HTTPException(status_code=403, detail="Sarah Patient Care dispatch is restricted to the authenticated Head Nurse workspace.")
    return actor


@router.post("/assessments")
def assess(body: AssessmentRequest, request: Request):
    _require_sarah(request)
    assessment = create_assessment(body, request)
    return {"orchestrator": "sarah", "routed_agent": "H1 Patient Care Agent", "assessment": assessment}


@router.post("/patients/{patient_id}/assessments/{assessment_id}/review")
def review(patient_id: str, assessment_id: UUID, body: ReviewRequest, request: Request):
    _require_sarah(request)
    result = record_review(patient_id, assessment_id, body, request)
    return {"orchestrator": "sarah", "routed_agent": "H1 Patient Care Agent", "result": result}
