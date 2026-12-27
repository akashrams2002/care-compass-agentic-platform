"""Deterministic H3 coordination findings and missing-information detection.

Findings are operational review prompts derived only from recorded statuses and
timestamps. They are not clinical severity, triage or treatment advice, and an
absent record is reported as missing information, never as negative evidence.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from app.h3.lifecycle import OPEN_TASK_STATUSES, TERMINAL_PLAN_STATUSES
from app.h3.schemas import (
    Activity,
    Evidence,
    Finding,
    FollowUp,
    MissingInformation,
)


MAX_FINDINGS = 60
PRIORITY_ORDER = {"attention": 0, "review": 1, "information": 2}
FINDING_PRIORITY = {
    "session_missed_no_follow_up": "attention",
    "session_overdue": "attention",
    "task_overdue": "attention",
    "no_active_care_team": "attention",
    "task_assignee_not_on_care_team": "attention",
    "intervention_open": "review",
    "task_unassigned": "review",
    "episode_planned_end_passed": "review",
    "episode_completed_plan_open": "review",
    "plan_awaiting_review": "review",
    "plan_review_required": "review",
    "plan_approved_not_active": "review",
    "plan_missing": "information",
    "plan_without_objectives": "information",
}
MISSING_INFORMATION_TEXT = {
    "care_plan_not_recorded": "No H3 care plan is recorded for the active episode. A plan must be drafted and approved by authorised staff.",
    "care_plan_objectives_not_recorded": "The care plan has no active objectives recorded. H3 does not generate objectives; they must be entered by authorised staff.",
    "no_active_episode": "No active therapy episode is recorded for this patient, so H3 cannot anchor a new care plan.",
    "no_upcoming_session_recorded": "No future scheduled session is recorded for the active episode. This does not show that none is needed or planned.",
    "adherence_evidence_unavailable": "Medication-adherence evidence is unavailable: H2 has no approved evidence source. Missing adherence data is not interpreted as non-adherence.",
    "risk_context_unavailable": "H1 patient-risk context is not available to this session; risk signals were not considered.",
    "therapy_sessions_unavailable_for_role": "Therapy-session records are not available under this role's read policy.",
    "interventions_unavailable_for_role": "Intervention (follow-up) records are not available under this role's read policy.",
    "care_team_unavailable_for_role": "Nurse-assignment records are not available under this role's read policy.",
    "evidence_timestamp_unavailable": "At least one source record has no usable timestamp.",
}
TERMINAL_SESSION_STATUSES = {"completed", "cancelled", "canceled"}
OPEN_INTERVENTION_STATUSES = {"open", "assigned", "in progress", "in_progress"}
CLOSED_INTERVENTION_STATUSES = {"completed", "closed", "resolved", "cancelled", "canceled"}


def _text(value: Any) -> str:
    return str(value).strip() if value is not None else ""


def as_datetime(value: Any) -> datetime | None:
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, str) and value.strip():
        try:
            parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
        except ValueError:
            return None
    else:
        return None
    return parsed.replace(tzinfo=timezone.utc) if parsed.tzinfo is None else parsed


def evidence(table: str, record_id: Any, field: str, value: Any, observed_at: Any) -> Evidence:
    timestamp = as_datetime(observed_at)
    return Evidence(
        source_table=table,
        source_record_id=_text(record_id) or "record_id_unavailable",
        field=field,
        value=_text(value) or "not recorded",
        observed_at=timestamp,
        data_quality="recorded" if timestamp else "timestamp_unavailable",
    )


def session_state(session: dict[str, Any], now: datetime) -> str:
    status = _text(session.get("session_status")).casefold()
    if status == "completed":
        return "completed"
    if status in {"cancelled", "canceled"}:
        return "cancelled"
    if status == "missed":
        return "missed"
    if status == "scheduled":
        scheduled = as_datetime(session.get("scheduled_datetime_utc"))
        return "overdue" if scheduled and scheduled < now else "upcoming"
    return "unrecognized_status"


def intervention_is_open(row: dict[str, Any]) -> bool:
    status = _text(row.get("status")).casefold()
    if status in OPEN_INTERVENTION_STATUSES:
        return True
    # Unknown statuses are surfaced as open so they are not silently dropped.
    return status not in CLOSED_INTERVENTION_STATUSES


def activities(sessions: list[dict[str, Any]], now: datetime) -> list[Activity]:
    return [
        Activity(
            session_id=_text(row.get("session_id")),
            therapy_episode_id=row.get("therapy_episode_id"),
            scheduled_datetime_utc=as_datetime(row.get("scheduled_datetime_utc")),
            session_status=row.get("session_status"),
            delivery_mode=row.get("delivery_mode"),
            derived_state=session_state(row, now),
        )
        for row in sessions
    ]


def follow_ups(interventions: list[dict[str, Any]]) -> list[FollowUp]:
    return [
        FollowUp(
            intervention_id=_text(row.get("intervention_id")),
            therapy_episode_id=row.get("therapy_episode_id"),
            intervention_type=row.get("intervention_type"),
            risk_level=row.get("risk_level"),
            status=row.get("status"),
            assigned_nurse_id=row.get("assigned_nurse_id"),
            created_datetime_utc=as_datetime(row.get("created_datetime_utc")),
            is_open=intervention_is_open(row),
        )
        for row in interventions
    ]


def active_episode(episodes: list[dict[str, Any]]) -> dict[str, Any] | None:
    return next((e for e in episodes if _text(e.get("status")).casefold() == "active"), None)


def compute_findings(context: dict[str, Any], now: datetime) -> tuple[list[Finding], list[MissingInformation], list[str]]:
    """Return (findings, missing_information, data_quality_warnings) from retrieved context."""
    episodes = context.get("episodes") or []
    sessions = context.get("sessions") or []
    interventions = context.get("interventions") or []
    care_team = context.get("care_team") or []
    plan = context.get("plan")
    objectives = context.get("objectives") or []
    tasks = context.get("tasks") or []
    available = context.get("available_sources") or set()
    warnings: list[str] = []
    raw: list[tuple[str, str, list[Evidence]]] = []

    episode = active_episode(episodes)
    plan_open = plan is not None and plan.get("status") not in TERMINAL_PLAN_STATUSES
    team_ids = {row.get("nurse_id") for row in care_team}

    if "therapy_sessions" in available:
        open_follow_up_episodes = {
            row.get("therapy_episode_id") for row in interventions if intervention_is_open(row)
        }
        linked_open_task_sessions = {
            task.get("source_record_id") for task in tasks
            if task.get("source_table") == "therapy_sessions" and task.get("status") in OPEN_TASK_STATUSES
        }
        for session in sessions:
            state = session_state(session, now)
            sid = session.get("session_id")
            if state == "overdue":
                raw.append((
                    "session_overdue",
                    f"Session {sid} was scheduled for a time that has passed and is still recorded as Scheduled.",
                    [evidence("therapy_sessions", sid, "session_status", session.get("session_status"), session.get("scheduled_datetime_utc"))],
                ))
            elif state == "missed":
                has_follow_up = (
                    "intervention_cases" in available
                    and session.get("therapy_episode_id") in open_follow_up_episodes
                ) or sid in linked_open_task_sessions
                if not has_follow_up:
                    raw.append((
                        "session_missed_no_follow_up",
                        f"Session {sid} is recorded as Missed and no open follow-up is recorded for it or its episode.",
                        [evidence("therapy_sessions", sid, "session_status", session.get("session_status"), session.get("scheduled_datetime_utc"))],
                    ))

    if "intervention_cases" in available:
        for row in interventions:
            if intervention_is_open(row):
                iid = row.get("intervention_id")
                raw.append((
                    "intervention_open",
                    f"Follow-up {iid} ({_text(row.get('intervention_type')) or 'type not recorded'}) is recorded as {_text(row.get('status')) or 'status not recorded'}.",
                    [evidence("intervention_cases", iid, "status", row.get("status"), row.get("created_datetime_utc"))],
                ))

    if "nurse_patient_assignment" in available and not care_team:
        raw.append((
            "no_active_care_team",
            "No active nurse assignment is recorded for this patient. Assignment changes are made through H6 with Head Nurse approval.",
            [evidence("nurse_patient_assignment", context["patient"].get("patient_id"), "active_status", "no active row", None)],
        ))

    if episode:
        planned_end = as_datetime(episode.get("planned_end_datetime_utc"))
        if planned_end and planned_end < now:
            raw.append((
                "episode_planned_end_passed",
                f"Episode {episode.get('therapy_episode_id')} is still Active after its planned end date.",
                [evidence("therapy_episodes", episode.get("therapy_episode_id"), "planned_end_datetime_utc", episode.get("planned_end_datetime_utc"), episode.get("planned_end_datetime_utc"))],
            ))

    if plan_open:
        plan_episode = next((e for e in episodes if e.get("therapy_episode_id") == plan.get("therapy_episode_id")), None)
        if plan_episode and _text(plan_episode.get("status")).casefold() != "active":
            raw.append((
                "episode_completed_plan_open",
                f"Care plan is {plan['status']} but its episode {plan_episode.get('therapy_episode_id')} is recorded as {plan_episode.get('status')}.",
                [evidence("therapy_episodes", plan_episode.get("therapy_episode_id"), "status", plan_episode.get("status"), plan_episode.get("start_datetime_utc"))],
            ))
        plan_ev = [evidence("h3_care_plans", plan.get("plan_id"), "status", plan.get("status"), plan.get("updated_at"))]
        status_codes = {
            "PENDING_REVIEW": ("plan_awaiting_review", "The care plan is awaiting review by a second authorised approver."),
            "REVIEW_REQUIRED": ("plan_review_required", "The care plan has been flagged for review and revision."),
            "APPROVED": ("plan_approved_not_active", "The care plan is approved but has not been activated."),
        }
        if plan["status"] in status_codes:
            code, label = status_codes[plan["status"]]
            raw.append((code, label, plan_ev))
        if not any(o.get("status") == "ACTIVE" for o in objectives):
            raw.append(("plan_without_objectives", "The care plan has no active objectives recorded.", plan_ev))
        for task in tasks:
            if task.get("status") not in OPEN_TASK_STATUSES:
                continue
            tid = task.get("task_id")
            due = as_datetime(task.get("due_at"))
            task_ev = [evidence("h3_care_plan_tasks", tid, "status", task.get("status"), task.get("updated_at"))]
            if due and due < now:
                raw.append(("task_overdue", f"Task {str(tid)[:8]} is {task.get('status')} past its due time.",
                            [evidence("h3_care_plan_tasks", tid, "due_at", task.get("due_at"), task.get("due_at"))]))
            if not task.get("assigned_nurse_id"):
                raw.append(("task_unassigned", f"Task {str(tid)[:8]} has no assigned nurse.", task_ev))
            elif "nurse_patient_assignment" in available and task.get("assigned_nurse_id") not in team_ids:
                raw.append((
                    "task_assignee_not_on_care_team",
                    f"Task {str(tid)[:8]} is assigned to {task.get('assigned_nurse_id')}, who no longer has an active assignment for this patient.",
                    task_ev,
                ))
    elif episode:
        raw.append((
            "plan_missing",
            f"No open H3 care plan is recorded for active episode {episode.get('therapy_episode_id')}.",
            [evidence("therapy_episodes", episode.get("therapy_episode_id"), "status", episode.get("status"), episode.get("start_datetime_utc"))],
        ))

    raw.sort(key=lambda item: (PRIORITY_ORDER[FINDING_PRIORITY[item[0]]], item[0], item[2][0].source_record_id))
    if len(raw) > MAX_FINDINGS:
        warnings.append(f"{len(raw) - MAX_FINDINGS} additional findings were not shown; review the source records directly.")
        raw = raw[:MAX_FINDINGS]
    findings = [
        Finding(
            finding_ref=f"F{index}",
            code=code,  # type: ignore[arg-type]
            coordination_priority=FINDING_PRIORITY[code],  # type: ignore[arg-type]
            label=label,
            evidence=ev,
        )
        for index, (code, label, ev) in enumerate(raw, start=1)
    ]

    missing: list[str] = []
    if not episode:
        missing.append("no_active_episode")
    elif not plan_open:
        missing.append("care_plan_not_recorded")
    if plan_open and not any(o.get("status") == "ACTIVE" for o in objectives):
        missing.append("care_plan_objectives_not_recorded")
    if episode and "therapy_sessions" in available and not any(
        session_state(s, now) == "upcoming" and s.get("therapy_episode_id") == episode.get("therapy_episode_id")
        for s in sessions
    ):
        missing.append("no_upcoming_session_recorded")
    if not (context.get("h2") or {}).get("assessment_available"):
        missing.append("adherence_evidence_unavailable")
    if (context.get("h1") or {}).get("status") != "available":
        missing.append("risk_context_unavailable")
    for table, code in (
        ("therapy_sessions", "therapy_sessions_unavailable_for_role"),
        ("intervention_cases", "interventions_unavailable_for_role"),
        ("nurse_patient_assignment", "care_team_unavailable_for_role"),
    ):
        if table not in available:
            missing.append(code)
    if any(ev.data_quality == "timestamp_unavailable" for f in findings for ev in f.evidence if ev.field != "active_status"):
        missing.append("evidence_timestamp_unavailable")

    missing_information = [
        MissingInformation(code=code, explanation=MISSING_INFORMATION_TEXT[code])  # type: ignore[arg-type]
        for code in missing
    ]
    return findings, missing_information, warnings
