"""Sarah's routing boundary for the H3 Care Planning Agent.

The Sarah workspace calls these endpoints; each authenticates the session,
dispatches to H3's operation with that same actor (so H3's capability, patient
scope, lifecycle and audit controls always apply), validates H3's response
shape and returns it in Sarah's envelope. Sarah adds no write path of its own.
"""
from __future__ import annotations

from typing import Any
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request

from app.auth import get_actor
from app.h3 import api as h3
from app.h3.schemas import (
    AGENT_NAME,
    CarePlanView,
    CreatePlanRequest,
    ObjectiveCreateRequest,
    ObjectiveUpdateRequest,
    TaskCreateRequest,
    TaskStatusRequest,
    TaskUpdateRequest,
    TransitionRequest,
)


router = APIRouter(prefix="/api/sarah/copilot/care-planning", tags=["Sarah → H3 Care Planning"])


def _envelope(payload: Any) -> dict[str, Any]:
    if hasattr(payload, "model_dump"):
        payload = payload.model_dump(mode="json")
    return {"orchestrator": "sarah", "routed_agent": AGENT_NAME, "result": payload}


def _mutation_envelope(payload: dict[str, Any]) -> dict[str, Any]:
    # Sarah validates H3's response before presenting it: a malformed result is
    # reported as an H3 failure rather than shown as success.
    try:
        CarePlanView.model_validate(payload["care_plan"])
    except Exception:
        raise HTTPException(status_code=502, detail={"error": "H3 returned an invalid care-plan response.", "code": "h3_invalid_response"}) from None
    return _envelope(payload)


@router.get("/status")
def dispatch_status(request: Request):
    return _envelope(h3.get_status(get_actor(request)))


@router.get("/patients/{patient_id}")
def dispatch_care_plan(patient_id: str, request: Request):
    return _envelope(h3.get_care_plan(get_actor(request), patient_id))


@router.post("/patients/{patient_id}/review-summary")
def dispatch_review_summary(patient_id: str, request: Request):
    return _envelope(h3.create_review_summary(get_actor(request), patient_id))


@router.post("/patients/{patient_id}/care-plans", status_code=201)
def dispatch_create_plan(patient_id: str, body: CreatePlanRequest, request: Request):
    return _mutation_envelope(h3.create_plan(get_actor(request), patient_id, body))


@router.post("/care-plans/{plan_id}/objectives", status_code=201)
def dispatch_add_objective(plan_id: UUID, body: ObjectiveCreateRequest, request: Request):
    return _mutation_envelope(h3.add_objective(get_actor(request), plan_id, body))


@router.patch("/care-plans/{plan_id}/objectives/{objective_id}")
def dispatch_update_objective(plan_id: UUID, objective_id: UUID, body: ObjectiveUpdateRequest, request: Request):
    return _mutation_envelope(h3.update_objective(get_actor(request), plan_id, objective_id, body))


@router.post("/care-plans/{plan_id}/tasks", status_code=201)
def dispatch_add_task(plan_id: UUID, body: TaskCreateRequest, request: Request):
    return _mutation_envelope(h3.add_task(get_actor(request), plan_id, body))


@router.patch("/care-plans/{plan_id}/tasks/{task_id}")
def dispatch_update_task(plan_id: UUID, task_id: UUID, body: TaskUpdateRequest, request: Request):
    return _mutation_envelope(h3.update_task(get_actor(request), plan_id, task_id, body))


@router.post("/care-plans/{plan_id}/tasks/{task_id}/status")
def dispatch_task_status(plan_id: UUID, task_id: UUID, body: TaskStatusRequest, request: Request):
    return _mutation_envelope(h3.update_task_status(get_actor(request), plan_id, task_id, body))


@router.post("/care-plans/{plan_id}/transitions")
def dispatch_transition(plan_id: UUID, body: TransitionRequest, request: Request):
    return _mutation_envelope(h3.transition(get_actor(request), plan_id, body))


@router.get("/care-plans/{plan_id}/audit")
def dispatch_audit(plan_id: UUID, request: Request):
    return _envelope(h3.get_audit(get_actor(request), plan_id))
