"""H3 Care Planning Agent HTTP API (independently testable; Sarah dispatches here)."""
from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any, TypeVar
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request
from psycopg import errors as pg_errors
from psycopg.rows import dict_row

from app.auth import get_actor
from app.config import get_settings
from app.database import get_db_pool
from app.h3 import service
from app.h3.context import PersistenceUnavailable, persistence_available, require_h3_read
from app.h3.lifecycle import CAP_APPROVE, CAP_EDIT, CAP_READ, CAP_SUMMARY, CAP_TASK, LifecycleError, has_capability
from app.h3.schemas import (
    AgentStatus,
    AuditHistory,
    CarePlanView,
    CreatePlanRequest,
    ObjectiveCreateRequest,
    ObjectiveUpdateRequest,
    ReviewSummaryResponse,
    TaskCreateRequest,
    TaskStatusRequest,
    TaskUpdateRequest,
    TransitionRequest,
)


router = APIRouter(prefix="/api/h3", tags=["H3 Care Planning Agent"])
log = logging.getLogger("care_compass.h3")
T = TypeVar("T")

PERSISTENCE_ERROR = {
    "error": "H3 care-plan storage is not installed on this database. Apply server/sql/004_h3_care_planning.sql.",
    "code": "h3_persistence_unavailable",
}


def run(actor: dict[str, Any], operation: Callable[[Any], T], *, failure: str) -> T:
    """Run one H3 operation in a single transaction with safe, structured errors."""
    try:
        with get_db_pool().connection() as connection:
            with connection.transaction():
                with connection.cursor(row_factory=dict_row) as cursor:
                    return operation(cursor)
    except HTTPException:
        raise
    except LifecycleError as exc:
        raise HTTPException(status_code=exc.status_code, detail={"error": exc.message, "code": exc.code}) from None
    except PersistenceUnavailable:
        raise HTTPException(status_code=503, detail=PERSISTENCE_ERROR) from None
    except pg_errors.UniqueViolation:
        raise HTTPException(status_code=409, detail={"error": "The change conflicts with an existing care plan record.", "code": "h3_conflict"}) from None
    except (pg_errors.CheckViolation, pg_errors.ForeignKeyViolation, pg_errors.NotNullViolation):
        raise HTTPException(status_code=422, detail={"error": "The change violates a care-plan data rule.", "code": "h3_invalid_value"}) from None
    except Exception as exc:
        log.error("H3 operation failed error_type=%s", type(exc).__name__)
        raise HTTPException(status_code=503, detail={"error": failure, "code": "h3_unavailable"}) from None


def mutate(actor: dict[str, Any], change: Callable[[Any], dict[str, Any]]) -> dict[str, Any]:
    """Apply a change and return the refreshed view from the same transaction."""
    def operation(cursor: Any) -> dict[str, Any]:
        result = change(cursor)
        view = service.build_view(cursor, actor, result["patient_id"])
        return {"result": result, "care_plan": view.model_dump(mode="json")}
    return run(actor, operation, failure="H3 could not save or audit the care-plan change; no change was committed.")


# ---------------------------------------------------------------- operations
# Each function takes the authenticated actor so Sarah can dispatch the same code.

def get_status(actor: dict[str, Any]) -> AgentStatus:
    require_h3_read(actor)
    settings = get_settings()
    ready = run(actor, persistence_available, failure="H3 status could not be verified.")
    return AgentStatus(
        persistence_available=ready,
        ai_mode=settings.carecompass_h3_mode,
        ai_provider_configured=service._gemini_configured(settings),
        capabilities={cap: has_capability(actor, cap) for cap in (CAP_READ, CAP_EDIT, CAP_TASK, CAP_APPROVE, CAP_SUMMARY)},
    )


def get_care_plan(actor: dict[str, Any], patient_id: str) -> CarePlanView:
    require_h3_read(actor)
    return run(actor, lambda cur: service.build_view(cur, actor, patient_id), failure="H3 could not load the care plan.")


def create_review_summary(actor: dict[str, Any], patient_id: str) -> ReviewSummaryResponse:
    require_h3_read(actor)
    settings = get_settings()
    return run(actor, lambda cur: service.review_summary(cur, actor, patient_id, settings),
               failure="H3 could not complete or audit the review summary.")


def create_plan(actor: dict[str, Any], patient_id: str, body: CreatePlanRequest) -> dict[str, Any]:
    return mutate(actor, lambda cur: service.create_plan(cur, actor, patient_id, body))


def add_objective(actor: dict[str, Any], plan_id: UUID, body: ObjectiveCreateRequest) -> dict[str, Any]:
    return mutate(actor, lambda cur: service.add_objective(cur, actor, plan_id, body))


def update_objective(actor: dict[str, Any], plan_id: UUID, objective_id: UUID, body: ObjectiveUpdateRequest) -> dict[str, Any]:
    return mutate(actor, lambda cur: service.update_objective(cur, actor, plan_id, objective_id, body))


def add_task(actor: dict[str, Any], plan_id: UUID, body: TaskCreateRequest) -> dict[str, Any]:
    return mutate(actor, lambda cur: service.add_task(cur, actor, plan_id, body))


def update_task(actor: dict[str, Any], plan_id: UUID, task_id: UUID, body: TaskUpdateRequest) -> dict[str, Any]:
    return mutate(actor, lambda cur: service.update_task(cur, actor, plan_id, task_id, body))


def update_task_status(actor: dict[str, Any], plan_id: UUID, task_id: UUID, body: TaskStatusRequest) -> dict[str, Any]:
    return mutate(actor, lambda cur: service.update_task_status(cur, actor, plan_id, task_id, body))


def transition(actor: dict[str, Any], plan_id: UUID, body: TransitionRequest) -> dict[str, Any]:
    return mutate(actor, lambda cur: service.transition_plan(cur, actor, plan_id, body))


def get_audit(actor: dict[str, Any], plan_id: UUID) -> AuditHistory:
    require_h3_read(actor)
    return run(actor, lambda cur: service.audit_history(cur, actor, plan_id), failure="H3 could not load the audit history.")


# ---------------------------------------------------------------- routes

@router.get("/status", response_model=AgentStatus)
def status_route(request: Request):
    return get_status(get_actor(request))


@router.get("/patients/{patient_id}/care-plan", response_model=CarePlanView)
def care_plan_route(patient_id: str, request: Request):
    return get_care_plan(get_actor(request), patient_id)


@router.post("/patients/{patient_id}/review-summary", response_model=ReviewSummaryResponse)
def review_summary_route(patient_id: str, request: Request):
    return create_review_summary(get_actor(request), patient_id)


@router.post("/patients/{patient_id}/care-plans", status_code=201)
def create_plan_route(patient_id: str, body: CreatePlanRequest, request: Request):
    return create_plan(get_actor(request), patient_id, body)


@router.post("/care-plans/{plan_id}/objectives", status_code=201)
def add_objective_route(plan_id: UUID, body: ObjectiveCreateRequest, request: Request):
    return add_objective(get_actor(request), plan_id, body)


@router.patch("/care-plans/{plan_id}/objectives/{objective_id}")
def update_objective_route(plan_id: UUID, objective_id: UUID, body: ObjectiveUpdateRequest, request: Request):
    return update_objective(get_actor(request), plan_id, objective_id, body)


@router.post("/care-plans/{plan_id}/tasks", status_code=201)
def add_task_route(plan_id: UUID, body: TaskCreateRequest, request: Request):
    return add_task(get_actor(request), plan_id, body)


@router.patch("/care-plans/{plan_id}/tasks/{task_id}")
def update_task_route(plan_id: UUID, task_id: UUID, body: TaskUpdateRequest, request: Request):
    return update_task(get_actor(request), plan_id, task_id, body)


@router.post("/care-plans/{plan_id}/tasks/{task_id}/status")
def task_status_route(plan_id: UUID, task_id: UUID, body: TaskStatusRequest, request: Request):
    return update_task_status(get_actor(request), plan_id, task_id, body)


@router.post("/care-plans/{plan_id}/transitions")
def transition_route(plan_id: UUID, body: TransitionRequest, request: Request):
    return transition(get_actor(request), plan_id, body)


@router.get("/care-plans/{plan_id}/audit", response_model=AuditHistory)
def audit_route(plan_id: UUID, request: Request):
    return get_audit(get_actor(request), plan_id)
