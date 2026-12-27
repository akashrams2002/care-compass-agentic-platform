"""H4 endpoint bound to the host app session, PostgreSQL pool and audit log."""
from __future__ import annotations

import json
import logging
import secrets
import time
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field, field_validator
from psycopg.rows import dict_row

from app.auth import get_actor
from app.database import get_db_pool
from app.h4.eligibility import EligibilityAssessment, evaluate_h4, load_policy_registry
from app.h4.permissions import require_h4_access

router = APIRouter(prefix="/api/v1/agents/h4", tags=["H4 Eligibility and Policy"])
log = logging.getLogger("care_compass.h4")


class EligibilityCheckRequest(BaseModel):
    patient_id: str | None = Field(default=None, max_length=64)
    therapy_episode_id: str | None = Field(default=None, max_length=64)
    action_types: list[str] = Field(default_factory=list, max_length=50)
    patient_context: dict[str, str | int | float | bool] = Field(default_factory=dict)
    scenario_id: str | None = Field(default=None, max_length=64)

    @field_validator("patient_id", "therapy_episode_id", "scenario_id")
    @classmethod
    def trim_optional_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = " ".join(value.strip().split())
        return cleaned or None

    @field_validator("action_types")
    @classmethod
    def trim_action_types(cls, values: list[str]) -> list[str]:
        return [" ".join(value.strip().split()) for value in values]


def _actor_label(actor: dict[str, Any]) -> str:
    name = str(actor.get("name") or "").strip()
    identity = next((str(actor.get(k) or "").strip() for k in ("employeeId", "nurseId", "email") if str(actor.get(k) or "").strip()), "")
    return f"{name} ({identity})" if name and identity else name or identity or str(actor.get("role") or "Authenticated user")


def _same_context_value(submitted: Any, stored: Any) -> bool:
    if isinstance(stored, bool):
        return isinstance(submitted, bool) and submitted is stored
    if isinstance(stored, (int, float)) and not isinstance(stored, bool):
        return isinstance(submitted, (int, float)) and not isinstance(submitted, bool) and float(submitted) == float(stored)
    return isinstance(submitted, str) and submitted.strip() == str(stored).strip()


def _load_context(cursor: Any, actor: dict[str, Any], body: EligibilityCheckRequest) -> tuple[str | None, str | None, dict[str, Any], list[str]]:
    tier = None
    encounter = None
    patient_context: dict[str, Any] = {}
    reasons: list[str] = []
    if not body.patient_id:
        reasons.append("MISSING_PATIENT_ID")
        return tier, encounter, patient_context, reasons

    columns = ("patient_id,encounter_type,assigned_nurse_id,age,sex_at_birth,acuity_level,"
               "risk_score,readmission_risk_30d,discharge_status")
    if actor.get("role") == "Nurse":
        nurse_id = str(actor.get("nurseId") or "").strip()
        if not nurse_id:
            reasons.append("PATIENT_NOT_FOUND")
            return tier, encounter, patient_context, reasons
        cursor.execute(
            f"""SELECT {columns} FROM public.patients p WHERE p.patient_id=%s AND (
                p.assigned_nurse_id=%s OR EXISTS (
                    SELECT 1 FROM public.nurse_patient_assignment a
                    WHERE a.patient_id=p.patient_id AND a.nurse_id=%s AND a.active_status=TRUE
                ))""",
            (body.patient_id, nurse_id, nurse_id),
        )
    else:
        cursor.execute(f"SELECT {columns} FROM public.patients WHERE patient_id=%s", (body.patient_id,))
    patient = cursor.fetchone()
    if not patient:
        reasons.append("PATIENT_NOT_FOUND")
        return tier, encounter, patient_context, reasons

    encounter = " ".join(str(patient.get("encounter_type") or "").split()) or None
    if not encounter:
        reasons.append("MISSING_ENCOUNTER_TYPE")
    patient_context = {
        key: (float(patient[key]) if isinstance(patient[key], Decimal) else patient[key]) for key in (
            "age", "sex_at_birth", "acuity_level", "risk_score", "readmission_risk_30d", "discharge_status"
        ) if patient.get(key) is not None
    }
    # Request context is retained in the contract but cannot override stored facts.
    for key, submitted in body.patient_context.items():
        if key not in patient_context or not _same_context_value(submitted, patient_context[key]):
            reasons.append("POLICY_CONTEXT_INVALID")
            break

    if not body.therapy_episode_id:
        reasons.append("MISSING_THERAPY_EPISODE_ID")
        return tier, encounter, patient_context, reasons
    cursor.execute(
        """SELECT care_plan_tier FROM public.therapy_episodes
           WHERE therapy_episode_id=%s AND patient_id=%s""",
        (body.therapy_episode_id, body.patient_id),
    )
    episode = cursor.fetchone()
    if not episode:
        reasons.append("CARE_PLAN_EPISODE_NOT_FOUND")
    else:
        tier = " ".join(str(episode.get("care_plan_tier") or "").split()) or None
        if not tier:
            reasons.append("MISSING_CARE_PLAN_TIER")
    return tier, encounter, patient_context, reasons


def check_eligibility_for_actor(body: EligibilityCheckRequest, actor: dict[str, Any]) -> EligibilityAssessment:
    require_h4_access(actor)
    now = datetime.now(timezone.utc)
    try:
        with get_db_pool().connection() as connection:
            with connection.transaction():
                with connection.cursor(row_factory=dict_row) as cursor:
                    tier, encounter, stored_context, context_reasons = _load_context(cursor, actor, body)
                    registry, registry_error = load_policy_registry()
                    assessment = evaluate_h4(
                        patient_id=body.patient_id,
                        care_plan_tier=tier,
                        encounter_type=encounter,
                        action_types=body.action_types,
                        patient_context=stored_context,
                        policy_registry=registry,
                        policy_registry_error=registry_error,
                        context_reason_codes=context_reasons,
                        evaluated_at_utc=now,
                    )
                    audit_id = f"AUD-H4-{int(time.time() * 1000)}-{secrets.token_hex(4)}"
                    cursor.execute(
                        """INSERT INTO public.audit_log
                           (audit_id,event_datetime_utc,entity_type,entity_id,action,previous_value,new_value,performed_by,scenario_id)
                           VALUES (%s,NOW(),%s,%s,%s,%s,%s,%s,%s)""",
                        (
                            audit_id, "h4_eligibility_check", assessment.evaluation_id,
                            "ELIGIBILITY_CHECKED", json.dumps(None),
                            json.dumps(assessment.model_dump(mode="json"), separators=(",", ":")),
                            _actor_label(actor), body.scenario_id or "API",
                        ),
                    )
                    return assessment
    except HTTPException:
        raise
    except Exception as exc:
        log.error("H4 eligibility check could not complete error_type=%s", type(exc).__name__)
        raise HTTPException(status_code=503, detail={"error": "Eligibility result could not be evaluated and audited."}) from None


@router.post("/eligibility-check", response_model=EligibilityAssessment)
def check_eligibility(body: EligibilityCheckRequest, request: Request):
    return check_eligibility_for_actor(body, get_actor(request))
