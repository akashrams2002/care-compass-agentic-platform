from __future__ import annotations

import logging
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException, Request
from psycopg.rows import dict_row

from app.auth import get_actor
from app.config import get_settings
from app.database import get_db_pool
from app.gemini_provider import GeminiProviderError, GeminiRateLimited, GeminiTimedOut
from app.h1.gemini import GeminiAuthorizationError, GeminiConfigurationError, GeminiInvalidResponse
from app.h1.audit import assessment_audit_values, write_audit
from app.h1.classification import assess_context
from app.h1.context import (
    H1_TABLES,
    assert_patient_access,
    retrieve_patient_context,
    reviewable_assessment_exists,
)
from app.h1.llm import InvalidGeminiReasoning, mock_reasoning, gemini_reasoning
from app.h1.schemas import AssessmentRequest, AssessmentResponse, ReviewRequest
from app.h1.schemas import AgentCapabilityMetadata
from app.h1.permissions import require_capability, require_read


router = APIRouter(prefix="/api/h1", tags=["H1 Patient Risk Assessment"])
log = logging.getLogger("care_compass.h1")


def _gemini_configuration_error(settings) -> str | None:
    if (
        not settings.carecompass_enable_gemini
        or not settings.gemini_api_key.strip()
        or not settings.gemini_model.strip()
        or not settings.gemini_enabled_for_local
    ):
        return "configuration_incomplete"
    return None


def _provider_error_code(exc: GeminiProviderError) -> str:
    if isinstance(exc, InvalidGeminiReasoning) and str(exc).startswith("H1 reasoning context exceeds"):
        return "context_limit"
    if isinstance(exc, (GeminiInvalidResponse, InvalidGeminiReasoning)):
        return "invalid_response"
    if isinstance(exc, GeminiTimedOut):
        return "timeout"
    if isinstance(exc, GeminiAuthorizationError):
        return "authentication_failed"
    if isinstance(exc, GeminiRateLimited):
        return "quota_exhausted"
    if isinstance(exc, GeminiConfigurationError):
        return "configuration_incomplete"
    return "provider_unavailable"


@router.post("/assessments", response_model=AssessmentResponse)
def create_assessment(body: AssessmentRequest, request: Request):
    actor = get_actor(request)
    require_capability(actor, "h1_assess", "Your role cannot request H1 patient-risk assessments.")
    require_read(actor, "patients", H1_TABLES)
    require_read(actor, "risk_register", H1_TABLES)
    settings = get_settings()
    assessment_id = uuid.uuid4()
    assessed_at = datetime.now(timezone.utc)
    returned_model_versions: list[str] = []
    try:
        with get_db_pool().connection() as connection:
            with connection.transaction():
                with connection.cursor(row_factory=dict_row) as cursor:
                    context = retrieve_patient_context(cursor, actor, body.patient_id, assessment_id)
                    result = assess_context(context, assessed_at=assessed_at)
                    if settings.carecompass_h1_mode == "mock":
                        result = result.model_copy(update={
                            "mode": "mock",
                            "provider_status": "mock_mode",
                            "agent_status": "test_only",
                            "provider_error_code": None,
                            "reasoning": mock_reasoning(result),
                        })
                    elif error_code := _gemini_configuration_error(settings):
                        result = result.model_copy(update={
                            "mode": "gemini_unavailable",
                            "provider_status": "not_configured",
                            "agent_status": "degraded",
                            "provider_error_code": error_code,
                            "data_quality_warnings": [
                                *result.data_quality_warnings,
                                "Gemini reasoning is not configured; deterministic results only.",
                            ],
                        })
                    else:
                        try:
                            reasoning = gemini_reasoning(
                                result,
                                settings,
                                on_model_version=returned_model_versions.append,
                            )
                            result = result.model_copy(update={
                                "mode": "gemini_ai",
                                "provider_status": "available",
                                "agent_status": "complete",
                                "provider_error_code": None,
                                "reasoning": reasoning,
                            })
                        except GeminiProviderError as exc:
                            error_code = _provider_error_code(exc)
                            log.warning("H1 Gemini reasoning unavailable error_code=%s", error_code)
                            result = result.model_copy(update={
                                "mode": "gemini_unavailable",
                                "provider_status": "unavailable",
                                "agent_status": "degraded",
                                "provider_error_code": error_code,
                                "reasoning": None,
                                "data_quality_warnings": [
                                    *result.data_quality_warnings,
                                    "Gemini reasoning failed; deterministic results only and no model explanation was used.",
                                ],
                            })
                    provider = "mock" if result.mode == "mock" else (
                        "developer_api" if result.mode == "gemini_ai" else "unavailable"
                    )
                    result = result.model_copy(update={
                        "agent_capabilities": AgentCapabilityMetadata(
                            provider=provider,
                            model=returned_model_versions[-1] if result.mode == "gemini_ai" and returned_model_versions else None,
                            configured_model=settings.gemini_model.strip() if result.mode != "mock" else None,
                            tools=[],
                            data_sources=["patients", "risk_register", "therapy_sessions", "device_alarms"],
                            independently_portable=True,
                            external_dependencies=[
                                "PostgreSQL",
                                "Gemini Developer API",
                            ] if provider != "mock" else ["isolated local PostgreSQL"],
                        )
                    })
                    write_audit(
                        cursor,
                        actor,
                        body.patient_id,
                        "H1_ASSESSMENT_CREATED",
                        assessment_audit_values(
                            assessment_id,
                            len(result.factors),
                            result.mode,
                            result.agent_status,
                            result.provider_error_code,
                        ),
                    )
        log.info(
            "H1 assessment completed assessment_id=%s mode=%s agent_status=%s provider_status=%s factor_count=%s",
            assessment_id,
            result.mode,
            result.agent_status,
            result.provider_status,
            len(result.factors),
        )
        return result
    except HTTPException:
        raise
    except Exception as exc:
        log.error("H1 assessment failed: %s", type(exc).__name__)
        raise HTTPException(status_code=503, detail={"error": "H1 could not complete or audit the assessment."}) from None


@router.post("/patients/{patient_id}/assessments/{assessment_id}/review")
def record_review(patient_id: str, assessment_id: uuid.UUID, body: ReviewRequest, request: Request):
    actor = get_actor(request)
    require_capability(actor, "h1_review", "Your role cannot record H1 clinical review actions.")
    try:
        with get_db_pool().connection() as connection:
            with connection.transaction():
                with connection.cursor(row_factory=dict_row) as cursor:
                    assert_patient_access(cursor, actor, patient_id)
                    if not reviewable_assessment_exists(cursor, patient_id, assessment_id):
                        raise HTTPException(status_code=404, detail={"error": "H1 assessment not found"})
                    action = (
                        "H1_REVIEW_ACKNOWLEDGED"
                        if body.status == "reviewed"
                        else "H1_ESCALATION_REQUESTED"
                    )
                    write_audit(
                        cursor,
                        actor,
                        patient_id,
                        action,
                        {
                            "assessment_id": str(assessment_id),
                            "review_status": body.status,
                            "reviewed_at": datetime.now(timezone.utc).isoformat(),
                        },
                    )
        return {
            "assessment_id": assessment_id,
            "patient_id": patient_id,
            "review_status": body.status,
            "recorded": True,
        }
    except HTTPException:
        raise
    except Exception as exc:
        log.error("H1 review audit failed: %s", type(exc).__name__)
        raise HTTPException(status_code=503, detail={"error": "H1 could not verify or record the review."}) from None

