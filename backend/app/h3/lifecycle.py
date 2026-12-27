"""Deterministic H3 care-plan and task lifecycle rules.

No model output can reach these functions: every transition is requested by an
authenticated human session and checked here and in the service layer.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.h3.permissions import load_policy


TERMINAL_PLAN_STATUSES = frozenset({"COMPLETED", "CANCELLED"})
EDITABLE_PLAN_STATUSES = frozenset({"DRAFT", "REVIEW_REQUIRED"})
TASK_TRACKING_PLAN_STATUSES = frozenset({"ACTIVE", "REVIEW_REQUIRED"})
OPEN_TASK_STATUSES = frozenset({"OPEN", "IN_PROGRESS"})

CAP_READ = "h3_read"
CAP_EDIT = "h3_plan_edit"
CAP_TASK = "h3_task_update"
CAP_APPROVE = "h3_plan_approve"
CAP_SUMMARY = "h3_review_summary"


@dataclass(frozen=True)
class PlanTransition:
    from_statuses: frozenset[str]
    to_status: str | None  # None: computed (return_for_changes)
    capability: str
    reason_required: bool
    audit_action: str


PLAN_TRANSITIONS: dict[str, PlanTransition] = {
    "submit": PlanTransition(frozenset({"DRAFT", "REVIEW_REQUIRED"}), "PENDING_REVIEW", CAP_EDIT, False, "H3_PLAN_SUBMITTED"),
    "return_for_changes": PlanTransition(frozenset({"PENDING_REVIEW"}), None, CAP_APPROVE, True, "H3_PLAN_RETURNED"),
    "approve": PlanTransition(frozenset({"PENDING_REVIEW"}), "APPROVED", CAP_APPROVE, False, "H3_PLAN_APPROVED"),
    "activate": PlanTransition(frozenset({"APPROVED"}), "ACTIVE", CAP_APPROVE, False, "H3_PLAN_ACTIVATED"),
    "request_review": PlanTransition(frozenset({"ACTIVE"}), "REVIEW_REQUIRED", CAP_EDIT, True, "H3_PLAN_REVIEW_REQUESTED"),
    "complete": PlanTransition(frozenset({"ACTIVE"}), "COMPLETED", CAP_APPROVE, False, "H3_PLAN_COMPLETED"),
    "cancel": PlanTransition(
        frozenset({"DRAFT", "PENDING_REVIEW", "APPROVED", "ACTIVE", "REVIEW_REQUIRED"}),
        "CANCELLED", CAP_APPROVE, True, "H3_PLAN_CANCELLED",
    ),
}

TASK_TRANSITIONS: dict[str, frozenset[str]] = {
    "OPEN": frozenset({"IN_PROGRESS", "COMPLETED", "CANCELLED"}),
    "IN_PROGRESS": frozenset({"COMPLETED", "CANCELLED"}),
    "COMPLETED": frozenset(),
    "CANCELLED": frozenset(),
}


class LifecycleError(Exception):
    """A requested change is not permitted; message is safe to show."""

    def __init__(self, message: str, *, status_code: int = 409, code: str = "h3_invalid_transition"):
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.code = code


def has_capability(actor: dict[str, Any], capability: str) -> bool:
    return actor.get("role") in load_policy().get("capabilities", {}).get(capability, [])


def actor_key(actor: dict[str, Any]) -> str:
    """Stable identity used for separation-of-duties checks."""
    for key in ("employeeId", "nurseId", "email"):
        value = str(actor.get(key) or "").strip().casefold()
        if value:
            return value
    return ""


def transition_target(action: str, plan: dict[str, Any]) -> str:
    rule = PLAN_TRANSITIONS[action]
    if rule.to_status is not None:
        return rule.to_status
    # A plan that was previously approved returns to REVIEW_REQUIRED, not DRAFT,
    # so its approved history and revision context are not lost.
    return "REVIEW_REQUIRED" if plan.get("approved_at") else "DRAFT"


def check_plan_transition(
    action: str,
    plan: dict[str, Any],
    actor: dict[str, Any],
    *,
    reason: str | None,
) -> str:
    """Validate state, role, reason and separation of duties. Returns the target status."""
    rule = PLAN_TRANSITIONS.get(action)
    if rule is None:
        raise LifecycleError("Unknown care-plan action.", status_code=422, code="h3_unknown_action")
    if not has_capability(actor, rule.capability):
        raise LifecycleError("Your role cannot perform this care-plan action.", status_code=403, code="h3_forbidden")
    status = plan.get("status")
    if status not in rule.from_statuses:
        raise LifecycleError(f"The '{action}' action is not available for a care plan in status {status}.")
    if rule.reason_required and not (reason or "").strip():
        raise LifecycleError("A reason is required for this care-plan action.", status_code=422, code="h3_reason_required")
    if action == "approve":
        key = actor_key(actor)
        if not key:
            raise LifecycleError("Approval requires an identifiable authenticated user.", status_code=403, code="h3_forbidden")
        if key == (plan.get("submitted_by_key") or ""):
            raise LifecycleError(
                "The person who submitted a care plan cannot approve it. A second authorised reviewer is required.",
                status_code=403,
                code="h3_separation_of_duties",
            )
    return transition_target(action, plan)


def allowed_transitions(plan: dict[str, Any] | None, actor: dict[str, Any]) -> list[str]:
    if not plan:
        return []
    allowed = []
    for action, rule in PLAN_TRANSITIONS.items():
        if plan.get("status") not in rule.from_statuses or not has_capability(actor, rule.capability):
            continue
        if action == "approve" and actor_key(actor) == (plan.get("submitted_by_key") or ""):
            continue
        allowed.append(action)
    return allowed


def check_task_transition(
    *,
    plan_status: str,
    task: dict[str, Any],
    new_status: str,
    actor: dict[str, Any],
    note: str | None,
) -> None:
    current = task.get("status")
    if new_status not in TASK_TRANSITIONS.get(current, frozenset()):
        raise LifecycleError(f"A task in status {current} cannot move to {new_status}.")
    if new_status == "CANCELLED":
        if not (note or "").strip():
            raise LifecycleError("A note is required to cancel a task.", status_code=422, code="h3_reason_required")
        if plan_status in EDITABLE_PLAN_STATUSES:
            if not has_capability(actor, CAP_EDIT):
                raise LifecycleError("Your role cannot change care-plan content.", status_code=403, code="h3_forbidden")
            return
        if plan_status in TASK_TRACKING_PLAN_STATUSES:
            if not has_capability(actor, CAP_APPROVE):
                raise LifecycleError(
                    "Cancelling a task on an approved plan requires a care-plan approver.",
                    status_code=403, code="h3_forbidden",
                )
            return
        raise LifecycleError(f"Tasks cannot be changed while the plan is {plan_status}.")
    if plan_status not in TASK_TRACKING_PLAN_STATUSES:
        raise LifecycleError("Task progress can be recorded only on an active care plan.")
    if not has_capability(actor, CAP_TASK):
        raise LifecycleError("Your role cannot update care-plan tasks.", status_code=403, code="h3_forbidden")
    if actor.get("role") == "Nurse":
        nurse_id = str(actor.get("nurseId") or "")
        if not nurse_id or task.get("assigned_nurse_id") != nurse_id:
            raise LifecycleError(
                "Nurses can update only tasks assigned to them.", status_code=403, code="h3_forbidden",
            )


def require_editable(plan: dict[str, Any], actor: dict[str, Any]) -> None:
    if not has_capability(actor, CAP_EDIT):
        raise LifecycleError("Your role cannot change care-plan content.", status_code=403, code="h3_forbidden")
    if plan.get("status") not in EDITABLE_PLAN_STATUSES:
        raise LifecycleError(
            f"Care-plan content can be changed only in DRAFT or REVIEW_REQUIRED; this plan is {plan.get('status')}. "
            "Request a review to revise an active plan."
        )


def check_objective_status_change(plan: dict[str, Any], actor: dict[str, Any]) -> None:
    """Objective status may change while editable, or on an active plan by an approver."""
    if plan.get("status") in EDITABLE_PLAN_STATUSES:
        require_editable(plan, actor)
        return
    if plan.get("status") == "ACTIVE" and has_capability(actor, CAP_APPROVE):
        return
    raise LifecycleError(
        "Objective status can be recorded on an active plan only by a care-plan approver.",
        status_code=403 if plan.get("status") == "ACTIVE" else 409,
        code="h3_forbidden" if plan.get("status") == "ACTIVE" else "h3_invalid_transition",
    )
