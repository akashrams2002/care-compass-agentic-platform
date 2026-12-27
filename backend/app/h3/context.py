"""Authorised, patient-scoped data retrieval for H3.

All SQL is parameterised. Every read first proves the caller may access the
patient (Nurse sessions are limited to their own active assignments); plan,
objective and task reads are additionally bound to that patient's plan id so a
record from one patient can never be returned through another patient's path.
"""
from __future__ import annotations

from typing import Any
from uuid import UUID

from fastapi import HTTPException

from app.h3.lifecycle import CAP_READ, TERMINAL_PLAN_STATUSES, has_capability
from app.h3.permissions import readable_tables, require_read


H3_SOURCE_TABLES = [
    "patients",
    "therapy_episodes",
    "therapy_sessions",
    "intervention_cases",
    "nurse_patient_assignment",
    "nurses",
]
H3_TABLES = ("h3_care_plans", "h3_care_plan_objectives", "h3_care_plan_tasks")
SESSION_LIMIT = 200
INTERVENTION_LIMIT = 100
PLAN_HISTORY_LIMIT = 20


class PersistenceUnavailable(Exception):
    """Migration 004 has not been applied to the configured database."""


def require_h3_read(actor: dict[str, Any]) -> None:
    if not has_capability(actor, CAP_READ):
        raise HTTPException(status_code=403, detail={"error": "Your role cannot access the H3 Care Planning Agent."})
    require_read(actor, "patients", H3_SOURCE_TABLES)
    require_read(actor, "therapy_episodes", H3_SOURCE_TABLES)


def assert_patient_access(cursor: Any, actor: dict[str, Any], patient_id: str) -> dict[str, Any]:
    require_h3_read(actor)
    columns = "p.patient_id,p.hospital_id,p.discharge_status,p.acuity_level,p.synthetic_record"
    if actor.get("role") == "Nurse":
        nurse_id = str(actor.get("nurseId") or "")
        if not nurse_id:
            raise HTTPException(status_code=403, detail={"error": "This nurse session has no nurse identity."})
        cursor.execute(
            f"""
            SELECT {columns} FROM public.patients p
            WHERE p.patient_id=%s AND (
              p.assigned_nurse_id=%s OR EXISTS (
                SELECT 1 FROM public.nurse_patient_assignment a
                WHERE a.patient_id=p.patient_id AND a.nurse_id=%s AND a.active_status=TRUE
              )
            )
            """,
            (patient_id, nurse_id, nurse_id),
        )
    else:
        cursor.execute(f"SELECT {columns} FROM public.patients p WHERE p.patient_id=%s", (patient_id,))
    patient = cursor.fetchone()
    if not patient:
        # Same response for unknown and out-of-scope patients: no existence leak.
        raise HTTPException(status_code=404, detail={"error": "Patient not found"})
    return patient


def persistence_available(cursor: Any) -> bool:
    cursor.execute(
        "SELECT to_regclass('public.h3_care_plans') IS NOT NULL AND "
        "to_regclass('public.h3_care_plan_objectives') IS NOT NULL AND "
        "to_regclass('public.h3_care_plan_tasks') IS NOT NULL AS ready"
    )
    row = cursor.fetchone()
    return bool(row and row.get("ready"))


def require_persistence(cursor: Any) -> None:
    if not persistence_available(cursor):
        raise PersistenceUnavailable()


def load_episodes(cursor: Any, patient_id: str) -> list[dict[str, Any]]:
    cursor.execute(
        """
        SELECT therapy_episode_id,therapy_type,clinical_focus,care_plan_tier,
               start_datetime_utc,planned_end_datetime_utc,status
        FROM public.therapy_episodes WHERE patient_id=%s
        ORDER BY start_datetime_utc DESC NULLS LAST, therapy_episode_id
        """,
        (patient_id,),
    )
    return cursor.fetchall()


def load_sessions(cursor: Any, patient_id: str) -> list[dict[str, Any]]:
    cursor.execute(
        """
        SELECT session_id,therapy_episode_id,scheduled_datetime_utc,session_status,delivery_mode
        FROM public.therapy_sessions WHERE patient_id=%s
        ORDER BY scheduled_datetime_utc DESC NULLS LAST, session_id
        LIMIT %s
        """,
        (patient_id, SESSION_LIMIT),
    )
    return cursor.fetchall()


def load_interventions(cursor: Any, patient_id: str) -> list[dict[str, Any]]:
    cursor.execute(
        """
        SELECT intervention_id,therapy_episode_id,intervention_type,risk_level,status,
               assigned_nurse_id,created_datetime_utc
        FROM public.intervention_cases WHERE patient_id=%s
        ORDER BY created_datetime_utc DESC NULLS LAST, intervention_id
        LIMIT %s
        """,
        (patient_id, INTERVENTION_LIMIT),
    )
    return cursor.fetchall()


def load_care_team(cursor: Any, patient_id: str) -> list[dict[str, Any]]:
    """Active nurse assignments. nurse_patient_assignment is written only by H6."""
    cursor.execute(
        """
        SELECT a.assignment_id,a.nurse_id,n.full_name AS nurse_name,a.care_role,
               a.visit_frequency,a.start_datetime_utc
        FROM public.nurse_patient_assignment a
        LEFT JOIN public.nurses n ON n.nurse_id=a.nurse_id
        WHERE a.patient_id=%s AND a.active_status=TRUE
        ORDER BY a.start_datetime_utc DESC NULLS LAST, a.assignment_id
        """,
        (patient_id,),
    )
    return cursor.fetchall()


def load_plans(cursor: Any, patient_id: str) -> list[dict[str, Any]]:
    cursor.execute(
        """
        SELECT * FROM public.h3_care_plans WHERE patient_id=%s
        ORDER BY created_at DESC, plan_id LIMIT %s
        """,
        (patient_id, PLAN_HISTORY_LIMIT),
    )
    return cursor.fetchall()


def current_plan(plans: list[dict[str, Any]]) -> dict[str, Any] | None:
    return next((plan for plan in plans if plan["status"] not in TERMINAL_PLAN_STATUSES), None)


def load_objectives(cursor: Any, plan_id: UUID) -> list[dict[str, Any]]:
    cursor.execute(
        "SELECT * FROM public.h3_care_plan_objectives WHERE plan_id=%s ORDER BY created_at, objective_id",
        (plan_id,),
    )
    return cursor.fetchall()


def load_tasks(cursor: Any, plan_id: UUID) -> list[dict[str, Any]]:
    cursor.execute(
        """
        SELECT t.*, n.full_name AS assigned_nurse_name
        FROM public.h3_care_plan_tasks t
        LEFT JOIN public.nurses n ON n.nurse_id=t.assigned_nurse_id
        WHERE t.plan_id=%s ORDER BY t.created_at, t.task_id
        """,
        (plan_id,),
    )
    return cursor.fetchall()


def lock_plan(cursor: Any, actor: dict[str, Any], plan_id: UUID) -> dict[str, Any]:
    """Load a plan FOR UPDATE after proving access to the plan's patient."""
    cursor.execute("SELECT patient_id FROM public.h3_care_plans WHERE plan_id=%s", (plan_id,))
    row = cursor.fetchone()
    if not row:
        raise HTTPException(status_code=404, detail={"error": "Care plan not found"})
    try:
        assert_patient_access(cursor, actor, row["patient_id"])
    except HTTPException as exc:
        if exc.status_code == 404:
            raise HTTPException(status_code=404, detail={"error": "Care plan not found"}) from None
        raise
    cursor.execute("SELECT * FROM public.h3_care_plans WHERE plan_id=%s FOR UPDATE", (plan_id,))
    plan = cursor.fetchone()
    if not plan:
        raise HTTPException(status_code=404, detail={"error": "Care plan not found"})
    return plan


def readable(actor: dict[str, Any]) -> set[str]:
    return set(readable_tables(actor, H3_SOURCE_TABLES))
