"""H3 service layer: view assembly, governed mutations and AI review summaries.

Every function receives an open cursor inside the caller's transaction and the
authenticated actor. Authorisation is enforced here (not in the UI): capability
grants from shared/access-policy.json, patient-level scope, plan ownership of
every objective/task id, lifecycle state, optimistic concurrency and
separation of duties.
"""
from __future__ import annotations

import logging
import uuid
from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from fastapi import HTTPException

from app.h3.gemini import (
    GeminiAuthorizationError,
    GeminiConfigurationError,
    GeminiInvalidResponse,
    GeminiProviderError,
    GeminiRateLimited,
    GeminiTimedOut,
)
from app.h3 import audit
from app.h3.agents import h1_risk_context, h2_adherence_context, h6_care_team_context
from app.h3.context import (
    assert_patient_access,
    current_plan,
    load_care_team,
    load_episodes,
    load_interventions,
    load_objectives,
    load_plans,
    load_sessions,
    load_tasks,
    lock_plan,
    persistence_available,
    readable,
    require_persistence,
)
from app.h3.findings import activities, as_datetime, compute_findings, evidence, follow_ups
from app.h3.lifecycle import (
    CAP_APPROVE,
    CAP_EDIT,
    CAP_SUMMARY,
    CAP_TASK,
    EDITABLE_PLAN_STATUSES,
    OPEN_TASK_STATUSES,
    PLAN_TRANSITIONS,
    TASK_TRACKING_PLAN_STATUSES,
    LifecycleError,
    actor_key,
    allowed_transitions,
    check_objective_status_change,
    check_plan_transition,
    check_task_transition,
    has_capability,
    require_editable,
)
from app.h3.llm import DATA_SENT_TO_PROVIDER, InvalidGeminiReview, gemini_review, mock_review
from app.h3.schemas import (
    AgentCapabilityMetadata,
    AgentContext,
    AuditEntry,
    AuditHistory,
    CarePlan,
    CarePlanView,
    CareTeamMember,
    CreatePlanRequest,
    EpisodeContext,
    Objective,
    ObjectiveCreateRequest,
    ObjectiveUpdateRequest,
    PatientContext,
    Permissions,
    PlanSummary,
    ReviewSummaryResponse,
    Task,
    TaskCreateRequest,
    TaskStatusRequest,
    TaskUpdateRequest,
    TransitionRequest,
)
from app.h3.permissions import actor_label


log = logging.getLogger("care_compass.h3")

MAX_OBJECTIVES = 30
MAX_TASKS = 100
SOURCE_PRIMARY_KEYS = {
    "therapy_sessions": "session_id",
    "intervention_cases": "intervention_id",
    "risk_register": "risk_id",
}
LIMITATIONS = [
    "H3 organises and tracks care-plan coordination. It does not diagnose, prescribe, change treatment or make clinical decisions.",
    "The approved schema records one therapy episode per patient with care_plan_tier, therapy type and clinical focus, but no care-plan objectives, outcomes or session notes; objectives and tasks exist only when authorised staff enter them in H3.",
    "Coordination priorities (attention, review, information) describe operational follow-through, not clinical severity.",
    "H3 does not write therapy episodes, sessions, intervention cases or nurse assignments. Source-record corrections and assignment changes go through their owning workflows (H6 for nurse assignment).",
    "Medication adherence is not assessed: H2 has no approved evidence source.",
    "All records in the local database are synthetic.",
]


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _stale() -> LifecycleError:
    return LifecycleError(
        "The care plan changed since it was loaded. Reload it and try again.",
        status_code=409, code="h3_stale_version",
    )


def _require(actor: dict[str, Any], capability: str, message: str) -> None:
    if not has_capability(actor, capability):
        raise LifecycleError(message, status_code=403, code="h3_forbidden")


# ------------------------------------------------------------------ read model

def _gather(cursor: Any, actor: dict[str, Any], patient_id: str, now: datetime) -> dict[str, Any]:
    patient = assert_patient_access(cursor, actor, patient_id)
    sources = readable(actor)
    available = set(sources)
    if not {"nurse_patient_assignment", "nurses"}.issubset(sources):
        available.discard("nurse_patient_assignment")
    persistence = persistence_available(cursor)
    plans = load_plans(cursor, patient_id) if persistence else []
    plan = current_plan(plans)
    context = {
        "patient": patient,
        "available_sources": available,
        "persistence": persistence,
        "episodes": load_episodes(cursor, patient_id),
        "sessions": load_sessions(cursor, patient_id) if "therapy_sessions" in available else [],
        "interventions": load_interventions(cursor, patient_id) if "intervention_cases" in available else [],
        "care_team": load_care_team(cursor, patient_id) if "nurse_patient_assignment" in available else [],
        "plans": plans,
        "plan": plan,
        "objectives": load_objectives(cursor, plan["plan_id"]) if plan else [],
        "tasks": load_tasks(cursor, plan["plan_id"]) if plan else [],
    }
    context["h1"] = h1_risk_context(cursor, actor, patient_id, now)
    context["h2"] = h2_adherence_context(actor)
    context["h6"] = h6_care_team_context(context["care_team"], "nurse_patient_assignment" in available)
    return context


def _permissions(context: dict[str, Any], actor: dict[str, Any]) -> Permissions:
    plan = context["plan"]
    status = plan["status"] if plan else None
    has_active_episode = any(str(e.get("status") or "").casefold() == "active" for e in context["episodes"])
    blocked: list[str] = []
    if not context["persistence"]:
        blocked.append("H3 care-plan storage is not installed on this database (migration 004 not applied).")
    if (plan and status == "PENDING_REVIEW" and has_capability(actor, CAP_APPROVE)
            and actor_key(actor) == (plan.get("submitted_by_key") or "")):
        blocked.append("You submitted this plan, so a second authorised reviewer must approve it.")
    if not plan and not has_active_episode:
        blocked.append("No active therapy episode is recorded, so a care plan cannot be created.")
    return Permissions(
        can_create_plan=bool(context["persistence"] and not plan and has_active_episode and has_capability(actor, CAP_EDIT)),
        can_edit_content=bool(plan and status in EDITABLE_PLAN_STATUSES and has_capability(actor, CAP_EDIT)),
        can_record_objective_status=bool(plan and (
            (status in EDITABLE_PLAN_STATUSES and has_capability(actor, CAP_EDIT))
            or (status == "ACTIVE" and has_capability(actor, CAP_APPROVE))
        )),
        can_update_tasks=bool(plan and status in TASK_TRACKING_PLAN_STATUSES and has_capability(actor, CAP_TASK)),
        can_cancel_tasks=bool(plan and (
            (status in EDITABLE_PLAN_STATUSES and has_capability(actor, CAP_EDIT))
            or (status in TASK_TRACKING_PLAN_STATUSES and has_capability(actor, CAP_APPROVE))
        )),
        can_request_review_summary=has_capability(actor, CAP_SUMMARY),
        allowed_transitions=allowed_transitions(plan, actor),  # type: ignore[arg-type]
        blocked_reasons=blocked,
    )


def _plan_model(plan: dict[str, Any], objectives: list[dict[str, Any]], tasks: list[dict[str, Any]], now: datetime) -> CarePlan:
    return CarePlan(
        **{key: plan.get(key) for key in (
            "plan_id", "therapy_episode_id", "status", "plan_version", "row_version", "created_by",
            "created_by_role", "created_at", "updated_by", "updated_at", "submitted_by", "submitted_at",
            "approved_by", "approved_at", "status_reason",
        )},
        objectives=[Objective(**{k: o[k] for k in (
            "objective_id", "description", "status", "created_by", "created_at", "updated_by", "updated_at")}) for o in objectives],
        tasks=[
            Task(
                **{k: t.get(k) for k in (
                    "task_id", "objective_id", "title", "task_type", "assigned_nurse_id", "assigned_nurse_name",
                    "due_at", "status", "origin", "source_table", "source_record_id", "status_note", "row_version",
                    "created_by", "created_at", "updated_by", "updated_at", "completed_by", "completed_at")},
                is_overdue=bool(
                    t.get("status") in OPEN_TASK_STATUSES
                    and as_datetime(t.get("due_at")) is not None
                    and as_datetime(t.get("due_at")) < now
                ),
            )
            for t in tasks
        ],
    )


def build_view(cursor: Any, actor: dict[str, Any], patient_id: str, now: datetime | None = None) -> CarePlanView:
    now = now or _now()
    context = _gather(cursor, actor, patient_id, now)
    findings, missing, warnings = compute_findings(context, now)
    patient = context["patient"]
    plan = context["plan"]
    return CarePlanView(
        patient_id=patient_id,
        generated_at=now,
        persistence_available=context["persistence"],
        patient=PatientContext(**{k: patient.get(k) for k in (
            "patient_id", "hospital_id", "discharge_status", "acuity_level", "synthetic_record")}),
        episodes=[
            EpisodeContext(
                **{k: e.get(k) for k in (
                    "therapy_episode_id", "therapy_type", "clinical_focus", "care_plan_tier",
                    "start_datetime_utc", "planned_end_datetime_utc", "status")},
                evidence=evidence("therapy_episodes", e.get("therapy_episode_id"), "status", e.get("status"), e.get("start_datetime_utc")),
            )
            for e in context["episodes"]
        ],
        care_team=[CareTeamMember(**{k: m.get(k) for k in (
            "assignment_id", "nurse_id", "nurse_name", "care_role", "visit_frequency", "start_datetime_utc")})
            for m in context["care_team"]],
        activities=activities(context["sessions"], now),
        follow_ups=follow_ups(context["interventions"]),
        plan=_plan_model(plan, context["objectives"], context["tasks"], now) if plan else None,
        plan_history=[PlanSummary(**{k: p[k] for k in (
            "plan_id", "therapy_episode_id", "status", "plan_version", "created_at", "updated_at")})
            for p in context["plans"] if not plan or p["plan_id"] != plan["plan_id"]],
        findings=findings,
        missing_information=missing,
        agent_context=AgentContext(h1_risk=context["h1"], h2_adherence=context["h2"], h6_care_team=context["h6"]),
        permissions=_permissions(context, actor),
        limitations=LIMITATIONS,
        data_quality_warnings=warnings,
    )


def audit_history(cursor: Any, actor: dict[str, Any], plan_id: UUID) -> AuditHistory:
    require_persistence(cursor)
    plan = lock_plan(cursor, actor, plan_id)
    entries = audit.load_plan_history(cursor, str(plan_id))
    return AuditHistory(plan_id=plan_id, patient_id=plan["patient_id"], entries=[AuditEntry(**e) for e in entries])


# ------------------------------------------------------------------ mutations

def _check_version(row: dict[str, Any], expected: int) -> None:
    if int(row["row_version"]) != int(expected):
        raise _stale()


def _touch_plan(cursor: Any, actor: dict[str, Any], plan_id: UUID, **fields: Any) -> dict[str, Any]:
    assignments = ["row_version=row_version+1", "updated_by=%s", "updated_at=NOW()"]
    params: list[Any] = [actor_label(actor)]
    for column, value in fields.items():
        assignments.append(f"{column}=%s")  # column names come from fixed call sites only
        params.append(value)
    cursor.execute(
        f"UPDATE public.h3_care_plans SET {', '.join(assignments)} WHERE plan_id=%s RETURNING *",
        (*params, plan_id),
    )
    return cursor.fetchone()


def _episode_for_plan(cursor: Any, plan: dict[str, Any]) -> dict[str, Any] | None:
    cursor.execute(
        "SELECT therapy_episode_id,status,hospital_id FROM public.therapy_episodes WHERE therapy_episode_id=%s AND patient_id=%s",
        (plan["therapy_episode_id"], plan["patient_id"]),
    )
    return cursor.fetchone()


def _care_team_ids(cursor: Any, patient_id: str) -> set[str]:
    cursor.execute(
        "SELECT nurse_id FROM public.nurse_patient_assignment WHERE patient_id=%s AND active_status=TRUE",
        (patient_id,),
    )
    return {row["nurse_id"] for row in cursor.fetchall()}


def _validate_assignee(cursor: Any, patient_id: str, nurse_id: str | None) -> None:
    if nurse_id and nurse_id not in _care_team_ids(cursor, patient_id):
        raise LifecycleError(
            "Tasks can be assigned only to a nurse with an active H6-approved assignment for this patient.",
            status_code=422, code="h3_assignee_not_on_care_team",
        )


def _validate_objective(cursor: Any, plan_id: UUID, objective_id: UUID | None) -> None:
    if objective_id is None:
        return
    cursor.execute(
        "SELECT status FROM public.h3_care_plan_objectives WHERE objective_id=%s AND plan_id=%s",
        (objective_id, plan_id),
    )
    row = cursor.fetchone()
    if not row:
        raise LifecycleError("The objective does not belong to this care plan.", status_code=422, code="h3_invalid_reference")
    if row["status"] != "ACTIVE":
        raise LifecycleError("Tasks can be linked only to an active objective.", status_code=422, code="h3_invalid_reference")


def _validate_source(cursor: Any, patient_id: str, table: str | None, record_id: str | None) -> None:
    if (table is None) != (record_id is None):
        raise LifecycleError("source_table and source_record_id must be supplied together.", status_code=422, code="h3_invalid_reference")
    if table is None:
        return
    key = SOURCE_PRIMARY_KEYS[table]  # table is restricted by the request schema
    cursor.execute(f"SELECT 1 FROM public.{table} WHERE {key}=%s AND patient_id=%s", (record_id, patient_id))
    if not cursor.fetchone():
        raise LifecycleError("The linked source record does not exist for this patient.", status_code=422, code="h3_invalid_reference")


def _utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value


def create_plan(cursor: Any, actor: dict[str, Any], patient_id: str, body: CreatePlanRequest) -> dict[str, Any]:
    require_persistence(cursor)
    _require(actor, CAP_EDIT, "Your role cannot create care plans.")
    patient = assert_patient_access(cursor, actor, patient_id)
    cursor.execute(
        """
        SELECT therapy_episode_id,status,hospital_id FROM public.therapy_episodes
        WHERE therapy_episode_id=%s AND patient_id=%s FOR SHARE
        """,
        (body.therapy_episode_id, patient_id),
    )
    episode = cursor.fetchone()
    if not episode:
        raise LifecycleError("Therapy episode not found for this patient.", status_code=404, code="h3_not_found")
    if str(episode.get("status") or "").casefold() != "active":
        raise LifecycleError("A care plan can be created only for an active therapy episode.", code="h3_episode_not_active")
    cursor.execute(
        "SELECT plan_id FROM public.h3_care_plans WHERE therapy_episode_id=%s AND status NOT IN ('COMPLETED','CANCELLED')",
        (body.therapy_episode_id,),
    )
    if cursor.fetchone():
        raise LifecycleError("An open care plan already exists for this episode.", code="h3_plan_exists")
    plan_id = uuid.uuid4()
    label = actor_label(actor)
    cursor.execute(
        """
        INSERT INTO public.h3_care_plans
          (plan_id,patient_id,therapy_episode_id,hospital_id,status,created_by,created_by_key,created_by_role,updated_by)
        VALUES (%s,%s,%s,%s,'DRAFT',%s,%s,%s,%s)
        """,
        (plan_id, patient_id, body.therapy_episode_id, episode.get("hospital_id") or patient.get("hospital_id"),
         label, actor_key(actor), str(actor.get("role") or ""), label),
    )
    audit.write_audit(cursor, actor, entity_type=audit.ENTITY_PLAN, entity_id=str(plan_id), action="H3_PLAN_CREATED",
                      previous={}, new={"plan_id": str(plan_id), "patient_id": patient_id,
                                        "therapy_episode_id": body.therapy_episode_id, "status": "DRAFT"})
    return {"action": "plan_created", "plan_id": str(plan_id), "patient_id": patient_id}


def add_objective(cursor: Any, actor: dict[str, Any], plan_id: UUID, body: ObjectiveCreateRequest) -> dict[str, Any]:
    require_persistence(cursor)
    plan = lock_plan(cursor, actor, plan_id)
    require_editable(plan, actor)
    _check_version(plan, body.expected_row_version)
    cursor.execute("SELECT COUNT(*) AS n FROM public.h3_care_plan_objectives WHERE plan_id=%s", (plan_id,))
    if int(cursor.fetchone()["n"]) >= MAX_OBJECTIVES:
        raise LifecycleError(f"A care plan can hold at most {MAX_OBJECTIVES} objectives.", status_code=422, code="h3_limit")
    objective_id = uuid.uuid4()
    label = actor_label(actor)
    cursor.execute(
        """
        INSERT INTO public.h3_care_plan_objectives (objective_id,plan_id,description,status,created_by,updated_by)
        VALUES (%s,%s,%s,'ACTIVE',%s,%s)
        """,
        (objective_id, plan_id, body.description, label, label),
    )
    _touch_plan(cursor, actor, plan_id)
    audit.write_audit(cursor, actor, entity_type=audit.ENTITY_OBJECTIVE, entity_id=str(plan_id), action="H3_OBJECTIVE_ADDED",
                      previous={}, new={"objective_id": str(objective_id), "status": "ACTIVE",
                                        "description": audit.text_digest(body.description)})
    return {"action": "objective_added", "plan_id": str(plan_id), "objective_id": str(objective_id), "patient_id": plan["patient_id"]}


def update_objective(cursor: Any, actor: dict[str, Any], plan_id: UUID, objective_id: UUID, body: ObjectiveUpdateRequest) -> dict[str, Any]:
    require_persistence(cursor)
    if body.description is None and body.status is None:
        raise LifecycleError("Provide a description or status to update.", status_code=422, code="h3_no_change")
    plan = lock_plan(cursor, actor, plan_id)
    if body.description is not None:
        require_editable(plan, actor)
    if body.status is not None:
        check_objective_status_change(plan, actor)
    _check_version(plan, body.expected_row_version)
    cursor.execute(
        "SELECT * FROM public.h3_care_plan_objectives WHERE objective_id=%s AND plan_id=%s FOR UPDATE",
        (objective_id, plan_id),
    )
    current = cursor.fetchone()
    if not current:
        raise LifecycleError("Objective not found in this care plan.", status_code=404, code="h3_not_found")
    description = body.description if body.description is not None else current["description"]
    status = body.status or current["status"]
    cursor.execute(
        """
        UPDATE public.h3_care_plan_objectives SET description=%s,status=%s,updated_by=%s,updated_at=NOW()
        WHERE objective_id=%s AND plan_id=%s
        """,
        (description, status, actor_label(actor), objective_id, plan_id),
    )
    _touch_plan(cursor, actor, plan_id)
    audit.write_audit(
        cursor, actor, entity_type=audit.ENTITY_OBJECTIVE, entity_id=str(plan_id), action="H3_OBJECTIVE_UPDATED",
        previous={"objective_id": str(objective_id), "status": current["status"],
                  "description": audit.text_digest(current["description"])},
        new={"objective_id": str(objective_id), "status": status, "description": audit.text_digest(description)},
    )
    return {"action": "objective_updated", "plan_id": str(plan_id), "objective_id": str(objective_id), "patient_id": plan["patient_id"]}


def add_task(cursor: Any, actor: dict[str, Any], plan_id: UUID, body: TaskCreateRequest) -> dict[str, Any]:
    require_persistence(cursor)
    plan = lock_plan(cursor, actor, plan_id)
    require_editable(plan, actor)
    _check_version(plan, body.expected_row_version)
    cursor.execute("SELECT COUNT(*) AS n FROM public.h3_care_plan_tasks WHERE plan_id=%s", (plan_id,))
    if int(cursor.fetchone()["n"]) >= MAX_TASKS:
        raise LifecycleError(f"A care plan can hold at most {MAX_TASKS} tasks.", status_code=422, code="h3_limit")
    _validate_objective(cursor, plan_id, body.objective_id)
    _validate_assignee(cursor, plan["patient_id"], body.assigned_nurse_id)
    _validate_source(cursor, plan["patient_id"], body.source_table, body.source_record_id)
    task_id = uuid.uuid4()
    label = actor_label(actor)
    due_at = _utc(body.due_at)
    cursor.execute(
        """
        INSERT INTO public.h3_care_plan_tasks
          (task_id,plan_id,objective_id,title,task_type,assigned_nurse_id,due_at,status,origin,
           source_table,source_record_id,created_by,updated_by)
        VALUES (%s,%s,%s,%s,%s,%s,%s,'OPEN',%s,%s,%s,%s,%s)
        """,
        (task_id, plan_id, body.objective_id, body.title, body.task_type, body.assigned_nurse_id, due_at,
         body.origin, body.source_table, body.source_record_id, label, label),
    )
    _touch_plan(cursor, actor, plan_id)
    audit.write_audit(
        cursor, actor, entity_type=audit.ENTITY_TASK, entity_id=str(plan_id), action="H3_TASK_ADDED", previous={},
        new={"task_id": str(task_id), "task_type": body.task_type, "status": "OPEN",
             "assigned_nurse_id": body.assigned_nurse_id, "due_at": due_at, "origin": body.origin,
             "objective_id": str(body.objective_id) if body.objective_id else None,
             "source_table": body.source_table, "source_record_id": body.source_record_id,
             "title": audit.text_digest(body.title)},
    )
    return {"action": "task_added", "plan_id": str(plan_id), "task_id": str(task_id), "patient_id": plan["patient_id"]}


def _load_task(cursor: Any, plan_id: UUID, task_id: UUID) -> dict[str, Any]:
    cursor.execute(
        "SELECT * FROM public.h3_care_plan_tasks WHERE task_id=%s AND plan_id=%s FOR UPDATE",
        (task_id, plan_id),
    )
    task = cursor.fetchone()
    if not task:
        raise LifecycleError("Task not found in this care plan.", status_code=404, code="h3_not_found")
    return task


def update_task(cursor: Any, actor: dict[str, Any], plan_id: UUID, task_id: UUID, body: TaskUpdateRequest) -> dict[str, Any]:
    require_persistence(cursor)
    changes = {name: getattr(body, name) for name in body.model_fields_set if name != "expected_row_version"}
    if not changes:
        raise LifecycleError("No task fields were supplied.", status_code=422, code="h3_no_change")
    for required in ("title", "task_type"):
        if required in changes and changes[required] is None:
            raise LifecycleError(f"{required} cannot be cleared.", status_code=422, code="h3_invalid_value")
    plan = lock_plan(cursor, actor, plan_id)
    require_editable(plan, actor)
    _check_version(plan, body.expected_row_version)
    task = _load_task(cursor, plan_id, task_id)
    if task["status"] not in OPEN_TASK_STATUSES:
        raise LifecycleError("Completed or cancelled tasks cannot be edited.", code="h3_task_closed")
    if "objective_id" in changes:
        _validate_objective(cursor, plan_id, changes["objective_id"])
    if "assigned_nurse_id" in changes:
        _validate_assignee(cursor, plan["patient_id"], changes["assigned_nurse_id"])
    if "due_at" in changes:
        changes["due_at"] = _utc(changes["due_at"])
    columns = sorted(changes)  # validated field names from the request schema only
    cursor.execute(
        f"""
        UPDATE public.h3_care_plan_tasks
        SET {', '.join(f'{c}=%s' for c in columns)}, row_version=row_version+1, updated_by=%s, updated_at=NOW()
        WHERE task_id=%s AND plan_id=%s
        """,
        (*[changes[c] for c in columns], actor_label(actor), task_id, plan_id),
    )
    _touch_plan(cursor, actor, plan_id)

    def _audit_value(column: str, value: Any) -> Any:
        return audit.text_digest(value) if column == "title" else (str(value) if value is not None else None)

    audit.write_audit(
        cursor, actor, entity_type=audit.ENTITY_TASK, entity_id=str(plan_id), action="H3_TASK_UPDATED",
        previous={"task_id": str(task_id), **{c: _audit_value(c, task.get(c)) for c in columns}},
        new={"task_id": str(task_id), **{c: _audit_value(c, changes[c]) for c in columns}},
    )
    return {"action": "task_updated", "plan_id": str(plan_id), "task_id": str(task_id), "patient_id": plan["patient_id"]}


def update_task_status(cursor: Any, actor: dict[str, Any], plan_id: UUID, task_id: UUID, body: TaskStatusRequest) -> dict[str, Any]:
    require_persistence(cursor)
    plan = lock_plan(cursor, actor, plan_id)
    task = _load_task(cursor, plan_id, task_id)
    _check_version(task, body.expected_row_version)
    check_task_transition(plan_status=plan["status"], task=task, new_status=body.status, actor=actor, note=body.note)
    label = actor_label(actor)
    completed = body.status == "COMPLETED"
    cursor.execute(
        """
        UPDATE public.h3_care_plan_tasks
        SET status=%s, status_note=%s, row_version=row_version+1, updated_by=%s, updated_at=NOW(),
            completed_by=CASE WHEN %s THEN %s ELSE completed_by END,
            completed_at=CASE WHEN %s THEN NOW() ELSE completed_at END
        WHERE task_id=%s AND plan_id=%s
        """,
        (body.status, body.note if body.note else task.get("status_note"), label, completed, label, completed, task_id, plan_id),
    )
    if plan["status"] in EDITABLE_PLAN_STATUSES:
        _touch_plan(cursor, actor, plan_id)
    audit.write_audit(
        cursor, actor, entity_type=audit.ENTITY_TASK, entity_id=str(plan_id), action="H3_TASK_STATUS_CHANGED",
        previous={"task_id": str(task_id), "status": task["status"]},
        new={"task_id": str(task_id), "status": body.status, "note": audit.text_digest(body.note)},
    )
    return {"action": "task_status_changed", "plan_id": str(plan_id), "task_id": str(task_id),
            "status": body.status, "patient_id": plan["patient_id"]}


def _validate_reviewable(cursor: Any, plan: dict[str, Any]) -> None:
    episode = _episode_for_plan(cursor, plan)
    if not episode or str(episode.get("status") or "").casefold() != "active":
        raise LifecycleError("The plan's therapy episode is not active.", code="h3_episode_not_active")
    cursor.execute(
        "SELECT COUNT(*) AS n FROM public.h3_care_plan_objectives WHERE plan_id=%s AND status='ACTIVE'",
        (plan["plan_id"],),
    )
    if int(cursor.fetchone()["n"]) == 0:
        raise LifecycleError("At least one active objective is required before review.", status_code=422, code="h3_incomplete_plan")
    team = _care_team_ids(cursor, plan["patient_id"])
    cursor.execute(
        """
        SELECT task_id FROM public.h3_care_plan_tasks
        WHERE plan_id=%s AND status IN ('OPEN','IN_PROGRESS') AND assigned_nurse_id IS NOT NULL
          AND NOT (assigned_nurse_id = ANY(%s))
        """,
        (plan["plan_id"], list(team)),
    )
    if cursor.fetchall():
        raise LifecycleError(
            "One or more open tasks are assigned to a nurse who is no longer on the care team.",
            status_code=422, code="h3_assignee_not_on_care_team",
        )


def transition_plan(cursor: Any, actor: dict[str, Any], plan_id: UUID, body: TransitionRequest) -> dict[str, Any]:
    require_persistence(cursor)
    plan = lock_plan(cursor, actor, plan_id)
    target = check_plan_transition(body.action, plan, actor, reason=body.reason)
    _check_version(plan, body.expected_row_version)
    if body.action in {"submit", "approve"}:
        _validate_reviewable(cursor, plan)
    if body.action == "activate":
        episode = _episode_for_plan(cursor, plan)
        if not episode or str(episode.get("status") or "").casefold() != "active":
            raise LifecycleError("The plan's therapy episode is not active.", code="h3_episode_not_active")
    if body.action == "complete":
        cursor.execute(
            "SELECT COUNT(*) AS n FROM public.h3_care_plan_tasks WHERE plan_id=%s AND status IN ('OPEN','IN_PROGRESS')",
            (plan_id,),
        )
        if int(cursor.fetchone()["n"]) > 0:
            raise LifecycleError("Complete or cancel every open task before completing the plan.", code="h3_open_tasks")

    fields: dict[str, Any] = {"status": target, "status_reason": body.reason or None}
    label, key = actor_label(actor), actor_key(actor)
    plan_version = plan["plan_version"]
    if body.action == "submit":
        fields.update(submitted_by=label, submitted_by_key=key, submitted_at=_now())
    if body.action == "approve":
        if plan.get("approved_at"):
            plan_version += 1
        fields.update(approved_by=label, approved_by_key=key, approved_at=_now(), plan_version=plan_version)
    updated = _touch_plan(cursor, actor, plan_id, **fields)
    audit.write_audit(
        cursor, actor, entity_type=audit.ENTITY_PLAN, entity_id=str(plan_id),
        action=PLAN_TRANSITIONS[body.action].audit_action,
        previous={"status": plan["status"], "plan_version": plan["plan_version"]},
        new={"status": target, "plan_version": updated["plan_version"], "reason": audit.text_digest(body.reason)},
    )
    return {"action": body.action, "plan_id": str(plan_id), "previous_status": plan["status"],
            "status": target, "plan_version": updated["plan_version"], "patient_id": plan["patient_id"]}


# ------------------------------------------------------------------ AI summary

def _provider_error_code(exc: GeminiProviderError) -> str:
    if isinstance(exc, InvalidGeminiReview) and "bounded finding limit" in str(exc):
        return "context_limit"
    if isinstance(exc, (GeminiInvalidResponse, InvalidGeminiReview)):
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


def _gemini_configured(settings: Any) -> bool:
    return bool(
        settings.carecompass_enable_gemini
        and settings.gemini_api_key.strip()
        and settings.gemini_model.strip()
        and settings.gemini_enabled_for_local
    )


def review_summary(cursor: Any, actor: dict[str, Any], patient_id: str, settings: Any) -> ReviewSummaryResponse:
    _require(actor, CAP_SUMMARY, "Your role cannot request H3 care-plan review summaries.")
    now = _now()
    view = build_view(cursor, actor, patient_id, now)
    missing_codes = [m.code for m in view.missing_information]
    plan_status = view.plan.status if view.plan else None
    versions: list[str] = []
    ai_review = None
    error_code = None
    warnings = list(view.data_quality_warnings)
    if settings.carecompass_h3_mode == "mock":
        mode, provider_status, agent_status = "mock", "mock_mode", "test_only"
        ai_review = mock_review(view.findings, missing_codes)
        provider = "mock"
    elif not _gemini_configured(settings):
        mode, provider_status, agent_status, provider = "gemini_unavailable", "not_configured", "degraded", "unavailable"
        error_code = "configuration_incomplete"
        warnings.append("Gemini is not configured; deterministic findings only.")
    else:
        try:
            ai_review = gemini_review(view.findings, missing_codes, plan_status, settings, on_model_version=versions.append)
            mode, provider_status, agent_status, provider = "gemini_ai", "available", "complete", "developer_api"
        except GeminiProviderError as exc:
            error_code = _provider_error_code(exc)
            log.warning("H3 Gemini review unavailable error_code=%s", error_code)
            mode, provider_status, agent_status, provider = "gemini_unavailable", "unavailable", "degraded", "unavailable"
            warnings.append("Gemini review failed validation or was unavailable; deterministic findings only. No model output was used.")
    summary_id = uuid.uuid4()
    response = ReviewSummaryResponse(
        summary_id=summary_id,
        patient_id=patient_id,
        generated_at=now,
        mode=mode,  # type: ignore[arg-type]
        provider_status=provider_status,  # type: ignore[arg-type]
        agent_status=agent_status,  # type: ignore[arg-type]
        provider_error_code=error_code,  # type: ignore[arg-type]
        plan_status=plan_status,
        findings=view.findings,
        missing_information=view.missing_information,
        ai_review=ai_review,
        agent_capabilities=AgentCapabilityMetadata(
            provider=provider,  # type: ignore[arg-type]
            model=versions[-1] if mode == "gemini_ai" and versions else None,
            configured_model=settings.gemini_model.strip() if mode != "mock" else None,
            data_sent_to_provider=DATA_SENT_TO_PROVIDER if mode == "gemini_ai" else [],
            tools=[],
        ),
        limitations=LIMITATIONS,
        data_quality_warnings=warnings,
    )
    audit.write_audit(
        cursor, actor, entity_type=audit.ENTITY_SUMMARY, entity_id=patient_id, action="H3_REVIEW_SUMMARY_GENERATED",
        previous={}, new={"summary_id": str(summary_id), "finding_count": len(view.findings), "mode": mode,
                          "agent_status": agent_status, "provider_error_code": error_code},
    )
    log.info("H3 review summary summary_id=%s mode=%s findings=%s", summary_id, mode, len(view.findings))
    return response


def sarah_digest(view: CarePlanView) -> dict[str, Any]:
    """Minimal, free-text-free summary used by Sarah's conversational tool."""
    plan = view.plan
    return {
        "agent": view.agent,
        "mode": "read_only",
        "patient_id": view.patient_id,
        "plan_status": plan.status if plan else None,
        "plan_version": plan.plan_version if plan else None,
        "active_objective_count": sum(1 for o in plan.objectives if o.status == "ACTIVE") if plan else 0,
        "open_task_count": sum(1 for t in plan.tasks if t.status in OPEN_TASK_STATUSES) if plan else 0,
        "overdue_task_count": sum(1 for t in plan.tasks if t.is_overdue) if plan else 0,
        "care_team_size": len(view.care_team),
        "findings": [{"ref": f.finding_ref, "code": f.code, "coordination_priority": f.coordination_priority,
                      "label": f.label} for f in view.findings],
        "missing_information_codes": [m.code for m in view.missing_information],
        "notice": "Read-only H3 summary. Plan changes and approvals require an authorised person in the H3 workflow.",
    }


def raise_http(exc: LifecycleError) -> None:
    raise HTTPException(status_code=exc.status_code, detail={"error": exc.message, "code": exc.code})
