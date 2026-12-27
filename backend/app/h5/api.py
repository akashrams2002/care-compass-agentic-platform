"""Authenticated H5 care coordination using H3 and H4 host contracts."""
from __future__ import annotations

import json
import logging
import secrets
import time
from typing import Any
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field, field_validator
from psycopg.rows import dict_row

from app.auth import get_actor
from app.database import get_db_pool
from app.h3.api import get_care_plan
from app.h4.api import EligibilityCheckRequest, check_eligibility_for_actor
from app.h4.eligibility import EligibilityAssessment
from app.h4.permissions import require_h4_access

router = APIRouter(prefix="/api/v1/agents/h5", tags=["H5 Care Coordination"])
log = logging.getLogger("care_compass.h5")
OPEN_INTERVENTION_STATUSES = {"open", "pending", "active"}


class CoordinationRequest(BaseModel):
    patient_id: str = Field(min_length=1, max_length=64)
    therapy_episode_id: str = Field(min_length=1, max_length=64)
    candidate_action_types: list[str] = Field(min_length=1, max_length=50)
    patient_context: dict[str, str | int | float | bool] = Field(default_factory=dict)
    rationale: str = Field(min_length=1, max_length=2000)
    evidence_ids: list[str] = Field(default_factory=list, max_length=100)
    scenario_id: str | None = Field(default=None, max_length=64)

    @field_validator("patient_id", "therapy_episode_id", "rationale", "scenario_id")
    @classmethod
    def trim_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = " ".join(value.strip().split())
        return cleaned or None

    @field_validator("candidate_action_types", "evidence_ids")
    @classmethod
    def trim_list_values(cls, values: list[str]) -> list[str]:
        return [" ".join(value.strip().split()) for value in values]


class CoordinationResponse(BaseModel):
    coordination_id: str
    status: str
    patient_id: str
    therapy_episode_id: str
    recommended_action_type: str | None
    rationale: str
    evidence_ids: list[str]
    evidence_status: str
    existing_intervention_id: str | None
    task_created: bool
    approval_status: str
    next_step: str
    context_status: dict[str, Any]
    eligibility: EligibilityAssessment


def _actor_label(actor: dict[str, Any]) -> str:
    name = str(actor.get("name") or "").strip()
    identity = next((str(actor.get(key) or "").strip() for key in ("employeeId", "nurseId", "email") if str(actor.get(key) or "").strip()), "")
    return f"{name} ({identity})" if name and identity else name or identity or str(actor.get("role") or "Authenticated user")


def _context_status(view: Any) -> dict[str, Any]:
    agent_context = getattr(view, "agent_context", None)
    if agent_context is None:
        raise HTTPException(status_code=503, detail={"error": "H3 context is unavailable; H5 did not propose a care action."})
    h1 = getattr(agent_context, "h1_risk", None)
    h2 = getattr(agent_context, "h2_adherence", None)
    h6 = getattr(agent_context, "h6_care_team", None)
    if not all(isinstance(item, dict) for item in (h1, h2, h6)):
        raise HTTPException(status_code=503, detail={"error": "H3 did not return the documented H1/H2/H6 context contract."})
    return {
        "h3": "available",
        "h3_persistence_available": bool(getattr(view, "persistence_available", False)),
        "h1": h1.get("status", "unavailable"),
        "h1_message": h1.get("message"),
        "h2": h2.get("status", "unavailable"),
        "h2_assessment_available": bool(h2.get("assessment_available", False)),
        "h2_message": h2.get("message"),
        "h6": h6.get("status", "unavailable"),
        "h6_active_assignment_count": h6.get("active_assignment_count"),
        "h6_message": h6.get("message"),
    }


def _matching_intervention(cursor: Any, patient_id: str, episode_id: str, permitted: set[str]) -> dict[str, Any] | None:
    if not permitted:
        return None
    cursor.execute(
        """SELECT intervention_id,intervention_type,status
           FROM public.intervention_cases
           WHERE patient_id=%s AND therapy_episode_id=%s
           ORDER BY created_datetime_utc DESC NULLS LAST, intervention_id""",
        (patient_id, episode_id),
    )
    for row in cursor.fetchall():
        action = " ".join(str(row.get("intervention_type") or "").casefold().split())
        status = str(row.get("status") or "").strip().casefold()
        if action in permitted and status in OPEN_INTERVENTION_STATUSES:
            return row
    return None


def coordinate_for_actor(body: CoordinationRequest, actor: dict[str, Any]) -> CoordinationResponse:
    require_h4_access(actor)
    # H3 is the documented read contract carrying the actual H1/H2/H6 status.
    # It is read-only here; H5 does not modify care plans or assignments.
    view = get_care_plan(actor, body.patient_id)
    if view.patient_id != body.patient_id:
        raise HTTPException(status_code=502, detail={"error": "H3 returned context for a different patient."})
    context_status = _context_status(view)

    eligibility = check_eligibility_for_actor(
        EligibilityCheckRequest(
            patient_id=body.patient_id,
            therapy_episode_id=body.therapy_episode_id,
            action_types=body.candidate_action_types,
            patient_context=body.patient_context,
            scenario_id=body.scenario_id,
        ),
        actor,
    )
    permitted = {" ".join(value.casefold().split()) for value in eligibility.permitted_actions}
    chosen = next((value for value in body.candidate_action_types if " ".join(value.casefold().split()) in permitted), None)
    status = "needs_review"
    existing_id = None
    approval_status = "not_requested"
    next_step = "Resolve H4 eligibility or missing context before coordinating care."

    if eligibility.decision == "needs_review":
        status = "needs_review"
    elif eligibility.decision == "escalation_required" or eligibility.escalation_required:
        status = "escalation_required"
        next_step = "H4 requires human escalation; no task or intervention was created."
    elif chosen is None:
        status = "no_permitted_action"
        next_step = "No candidate action is permitted by the active H4 policy."
    else:
        try:
            with get_db_pool().connection() as connection:
                with connection.transaction():
                    with connection.cursor(row_factory=dict_row) as cursor:
                        existing = _matching_intervention(cursor, body.patient_id, body.therapy_episode_id, permitted)
                        if existing is not None:
                            status = "existing_intervention"
                            existing_id = str(existing["intervention_id"])
                            chosen = str(existing["intervention_type"])
                            approval_status = "not_required_existing"
                            next_step = "Review or continue the existing intervention; no duplicate was created."
                        else:
                            status = "authorization_pending"
                            approval_status = "unavailable"
                            next_step = (
                                "H4 permits this proposal, but no C5 approval/task-creation gateway is configured. "
                                "No intervention or task was created."
                            )

                        result = CoordinationResponse(
                            coordination_id=str(uuid4()),
                            status=status,
                            patient_id=body.patient_id,
                            therapy_episode_id=body.therapy_episode_id,
                            recommended_action_type=chosen,
                            rationale=body.rationale,
                            evidence_ids=body.evidence_ids,
                            evidence_status="caller_supplied_unverified" if body.evidence_ids else "none_supplied",
                            existing_intervention_id=existing_id,
                            task_created=False,
                            approval_status=approval_status,
                            next_step=next_step,
                            context_status=context_status,
                            eligibility=eligibility,
                        )
                        _audit_result(cursor, result, actor, body.scenario_id)
                        return result
        except HTTPException:
            raise
        except Exception as exc:
            log.error("H5 coordination transaction failed error_type=%s", type(exc).__name__)
            raise HTTPException(status_code=503, detail={"error": "Coordination result could not be checked and audited."}) from None

    result = CoordinationResponse(
        coordination_id=str(uuid4()),
        status=status,
        patient_id=body.patient_id,
        therapy_episode_id=body.therapy_episode_id,
        recommended_action_type=chosen,
        rationale=body.rationale,
        evidence_ids=body.evidence_ids,
        evidence_status="caller_supplied_unverified" if body.evidence_ids else "none_supplied",
        existing_intervention_id=existing_id,
        task_created=False,
        approval_status=approval_status,
        next_step=next_step,
        context_status=context_status,
        eligibility=eligibility,
    )
    try:
        with get_db_pool().connection() as connection:
            with connection.transaction():
                with connection.cursor(row_factory=dict_row) as cursor:
                    _audit_result(cursor, result, actor, body.scenario_id)
    except Exception as exc:
        log.error("H5 result audit failed error_type=%s", type(exc).__name__)
        raise HTTPException(status_code=503, detail={"error": "Coordination result could not be audited."}) from None
    return result


def _audit_result(cursor: Any, result: CoordinationResponse, actor: dict[str, Any], scenario_id: str | None) -> None:
    cursor.execute(
        """INSERT INTO public.audit_log
           (audit_id,event_datetime_utc,entity_type,entity_id,action,previous_value,new_value,performed_by,scenario_id)
           VALUES (%s,NOW(),%s,%s,%s,%s,%s,%s,%s)""",
        (
            f"AUD-H5-{int(time.time() * 1000)}-{secrets.token_hex(4)}",
            "h5_care_coordination", result.coordination_id, "CARE_COORDINATION_EVALUATED",
            json.dumps(None), json.dumps(result.model_dump(mode="json"), separators=(",", ":")),
            _actor_label(actor), scenario_id or "API",
        ),
    )


@router.post("/coordinate", response_model=CoordinationResponse)
def coordinate_care(body: CoordinationRequest, request: Request):
    return coordinate_for_actor(body, get_actor(request))
