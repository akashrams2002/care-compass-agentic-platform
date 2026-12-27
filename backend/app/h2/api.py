from __future__ import annotations

import logging
from typing import Any, NoReturn

from fastapi import APIRouter, HTTPException, Request

from app.auth import get_actor
from app.database import get_db_pool
from app.h2.permissions import require_capability
from app.h2.audit import write_unavailable_attempt
from app.h2.schemas import H2AssessmentRequest, H2Availability, H2UnavailableError
from app.h2.sources import get_medication_evidence_source


router = APIRouter(prefix="/api/h2", tags=["H2 Medication Adherence"])
log = logging.getLogger("care_compass.h2")

ASSESS_CAPABILITY = "h2_assess"
CAPABILITY_ERROR = "Your role cannot request H2 medication-adherence assessments."
UNAVAILABLE_MESSAGE = (
    "No approved medication-order and medication-taking evidence source is "
    "configured. No adherence assessment was performed."
)


def get_availability() -> H2Availability:
    if get_medication_evidence_source() is not None:
        return H2Availability(
            status="unavailable",
            assessment_available=False,
            evidence_source_status="configured",
            reason_code="h2_assessment_policy_not_approved",
            clinical_conclusion=None,
            message=(
                "A medication evidence source is present, but H2 assessment "
                "rules have not been approved or implemented."
            ),
        )
    return H2Availability()


def assess_for_actor(body: H2AssessmentRequest, actor: dict[str, Any]) -> NoReturn:
    require_capability(actor, ASSESS_CAPABILITY, CAPABILITY_ERROR)

    availability = get_availability()
    error = H2UnavailableError(
        error=(
            UNAVAILABLE_MESSAGE
            if availability.reason_code == "medication_evidence_source_not_configured"
            else availability.message
        ),
        code=availability.reason_code,
    )

    try:
        with get_db_pool().connection() as connection:
            with connection.transaction():
                with connection.cursor() as cursor:
                    write_unavailable_attempt(cursor, actor, error.code)
    except Exception as exc:
        log.error("H2 blocked-assessment audit failed error_type=%s", type(exc).__name__)
        raise HTTPException(
            status_code=503,
            detail=H2UnavailableError(
                error="H2 could not record the blocked assessment request.",
                code="h2_audit_unavailable",
            ).model_dump(),
        ) from None

    log.info("H2 assessment blocked code=%s", error.code)
    raise HTTPException(status_code=503, detail=error.model_dump())


@router.get("/status", response_model=H2Availability)
def status(request: Request):
    actor = get_actor(request)
    require_capability(actor, ASSESS_CAPABILITY, CAPABILITY_ERROR)
    return get_availability()


@router.post(
    "/assessments",
    status_code=503,
    responses={
        403: {"description": "Role is not granted H2 assessment access."},
        422: {"description": "Invalid assessment request."},
        503: {"description": "H2 has no approved medication evidence source or could not audit the request."},
    },
)
def create_assessment(body: H2AssessmentRequest, request: Request):
    actor = get_actor(request)
    return assess_for_actor(body, actor)

