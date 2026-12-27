"""Sarah dispatch endpoints for the fail-closed H2 availability contract."""
from __future__ import annotations

from fastapi import APIRouter, Request

from app.auth import get_actor
from app.h2.api import assess_for_actor, get_availability, ASSESS_CAPABILITY, CAPABILITY_ERROR
from app.h2.permissions import require_capability
from app.h2.schemas import H2AssessmentRequest

router = APIRouter(prefix="/api/sarah/copilot/adherence", tags=["Sarah H2 Adherence"])


@router.get("/status")
def status(request: Request):
    actor = get_actor(request)
    require_capability(actor, ASSESS_CAPABILITY, CAPABILITY_ERROR)
    return {
        **get_availability().model_dump(),
        "orchestrator": "sarah",
        "routed_agent": "H2 Adherence Agent",
    }


@router.post(
    "/assessments",
    status_code=503,
    responses={
        403: {"description": "Role is not granted H2 assessment access."},
        422: {"description": "Invalid assessment request."},
        503: {"description": "No approved medication evidence source/rules or audit persistence is unavailable."},
    },
)
def assessment(body: H2AssessmentRequest, request: Request):
    actor = get_actor(request)
    assess_for_actor(body, actor)
