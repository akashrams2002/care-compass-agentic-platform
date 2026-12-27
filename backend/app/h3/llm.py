"""Evidence-bound AI organisation of H3 findings via the existing Gemini adapter.

Data minimisation: the provider receives only finding references, finding
codes, coordination priorities, source-table names, timestamp availability,
missing-information codes and the plan status code. Patient identifiers, names,
clinical focus, free-text objectives/tasks/notes and nurse identities are never
sent. The model returns codes and references only; all displayed wording is
rendered from the fixed templates below. Free text written by staff therefore
cannot act as a prompt-injection channel, and the model cannot introduce
history, treatments, medications, completed work or approvals.
"""
from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

from pydantic import ValidationError

from app.h3.gemini import GeminiProviderError, generate_structured
from app.h3.findings import MISSING_INFORMATION_TEXT, PRIORITY_ORDER
from app.h3.schemas import (
    AIReview,
    Finding,
    MissingInformation,
    ModelReviewOutput,
    PROVIDER_RESPONSE_SCHEMA,
    RenderedSuggestion,
    RenderedTheme,
    SuggestedAction,
    TaskTemplate,
    ThemeGroup,
)


class InvalidGeminiReview(GeminiProviderError):
    """Model output failed H3's schema, evidence or policy checks."""


MAX_MODEL_FINDINGS = 60
DATA_SENT_TO_PROVIDER = [
    "finding reference (F1..Fn)", "finding code", "coordination priority",
    "source table name", "timestamp availability flag", "missing-information codes", "plan status code",
]

SYSTEM_INSTRUCTION = (
    "You are the H3 care-plan review organiser. You receive deterministic, source-verified coordination "
    "findings as codes and references. Return exactly the JSON schema. Group every finding into exactly one "
    "permitted theme; give a review order containing every finding exactly once that never moves a finding "
    "ahead of a higher deterministic coordination priority; optionally choose permitted action codes for "
    "findings; and return missing_information_codes exactly equal to the supplied list. Use only supplied "
    "references and codes. Do not diagnose, prescribe, change treatment, approve plans, infer facts or "
    "treat missing data as negative evidence. All output is advisory and requires human decision. There are no tools."
)

THEMES_BY_CODE: dict[str, frozenset[str]] = {
    "session_overdue": frozenset({"activity_follow_through"}),
    "session_missed_no_follow_up": frozenset({"activity_follow_through", "follow_up_coordination"}),
    "intervention_open": frozenset({"follow_up_coordination"}),
    "no_active_care_team": frozenset({"care_team_coverage"}),
    "task_overdue": frozenset({"task_tracking"}),
    "task_unassigned": frozenset({"care_team_coverage", "task_tracking"}),
    "task_assignee_not_on_care_team": frozenset({"care_team_coverage", "task_tracking"}),
    "episode_planned_end_passed": frozenset({"plan_currency"}),
    "episode_completed_plan_open": frozenset({"plan_currency"}),
    "plan_missing": frozenset({"plan_documentation"}),
    "plan_without_objectives": frozenset({"plan_documentation"}),
    "plan_awaiting_review": frozenset({"plan_governance"}),
    "plan_review_required": frozenset({"plan_governance"}),
    "plan_approved_not_active": frozenset({"plan_governance"}),
}
ACTIONS_BY_CODE: dict[str, frozenset[str]] = {
    "session_overdue": frozenset({"verify_session_status", "create_follow_up_task"}),
    "session_missed_no_follow_up": frozenset({"create_follow_up_task", "verify_session_status"}),
    "intervention_open": frozenset({"review_open_intervention"}),
    "no_active_care_team": frozenset({"request_h6_assignment_review"}),
    "task_overdue": frozenset({"review_overdue_task", "reassign_task"}),
    "task_unassigned": frozenset({"assign_task_to_care_team"}),
    "task_assignee_not_on_care_team": frozenset({"reassign_task"}),
    "episode_planned_end_passed": frozenset({"review_episode_end_date"}),
    "episode_completed_plan_open": frozenset({"review_plan_closure"}),
    "plan_missing": frozenset({"draft_care_plan"}),
    "plan_without_objectives": frozenset({"add_documented_objectives"}),
    "plan_awaiting_review": frozenset({"complete_plan_review"}),
    "plan_review_required": frozenset({"update_plan_for_review"}),
    "plan_approved_not_active": frozenset({"activate_approved_plan"}),
}
THEME_TEXT = {
    "activity_follow_through": ("Planned activity follow-through", "Recorded sessions whose status needs verification or follow-up by the care team."),
    "follow_up_coordination": ("Follow-up coordination", "Recorded follow-up cases and missed activities that need a coordinated owner."),
    "care_team_coverage": ("Care-team coverage", "Assignment gaps between plan tasks and the H6-approved care team."),
    "task_tracking": ("Task tracking", "Plan tasks that are overdue or need an owner."),
    "plan_currency": ("Plan currency", "Differences between the plan and the recorded episode dates or status."),
    "plan_documentation": ("Plan documentation", "Care-plan content that has not been recorded by authorised staff."),
    "plan_governance": ("Review and approval", "Plan lifecycle steps waiting for an authorised person."),
}
ACTION_TEXT = {
    "verify_session_status": "Verify the session's current status with the care team and correct the source record if needed.",
    "create_follow_up_task": "Consider adding a follow-up task for this session to the draft plan.",
    "review_open_intervention": "Review the open follow-up case and confirm its owner and next step.",
    "request_h6_assignment_review": "Ask the Head Nurse to review nurse assignment through H6.",
    "review_overdue_task": "Review the overdue task with its assigned nurse.",
    "assign_task_to_care_team": "Assign the task to a nurse on the active care team.",
    "reassign_task": "Reassign the task to a nurse on the current care team.",
    "review_episode_end_date": "Review whether the episode's planned end date or status needs updating in the source system.",
    "review_plan_closure": "Review whether the care plan should be completed or cancelled.",
    "draft_care_plan": "An authorised user may draft a care plan for the active episode.",
    "add_documented_objectives": "Record the care-plan objectives agreed by the clinical team.",
    "complete_plan_review": "A second authorised reviewer should approve or return the plan.",
    "update_plan_for_review": "Revise the plan content and resubmit it for approval.",
    "activate_approved_plan": "An approver may activate the approved plan.",
}


def _payload(findings: list[Finding], missing_codes: list[str], plan_status: str | None) -> dict[str, Any]:
    return {
        "plan_status": plan_status or "none",
        "findings": [
            {
                "ref": f.finding_ref,
                "code": f.code,
                "coordination_priority": f.coordination_priority,
                "source_tables": sorted({e.source_table for e in f.evidence}),
                "timestamp_available": all(e.data_quality == "recorded" for e in f.evidence),
                "permitted_themes": sorted(THEMES_BY_CODE[f.code]),
                "permitted_actions": sorted(ACTIONS_BY_CODE[f.code]),
            }
            for f in findings
        ],
        "missing_information_codes": missing_codes,
    }


def validate_output(findings: list[Finding], missing_codes: list[str], output: ModelReviewOutput) -> None:
    by_ref = {f.finding_ref: f for f in findings}
    refs = set(by_ref)

    seen: list[str] = []
    for theme in output.review_themes:
        for ref in theme.finding_refs:
            if ref not in by_ref:
                raise InvalidGeminiReview("Model referenced an unknown finding.")
            if theme.theme_code not in THEMES_BY_CODE[by_ref[ref].code]:
                raise InvalidGeminiReview("Model placed a finding in an unsupported theme.")
            seen.append(ref)
    if len(seen) != len(set(seen)) or set(seen) != refs:
        raise InvalidGeminiReview("Model did not place every finding in exactly one theme.")
    if len({t.theme_code for t in output.review_themes}) != len(output.review_themes):
        raise InvalidGeminiReview("Model returned a duplicate theme.")

    order = output.review_order
    if len(order) != len(refs) or set(order) != refs:
        raise InvalidGeminiReview("Model returned an invalid review order.")
    ranks = [PRIORITY_ORDER[by_ref[ref].coordination_priority] for ref in order]
    if ranks != sorted(ranks):
        raise InvalidGeminiReview("Model attempted to override deterministic coordination priority.")

    pairs = set()
    for action in output.suggested_actions:
        finding = by_ref.get(action.finding_ref)
        if finding is None:
            raise InvalidGeminiReview("Model suggested an action for an unknown finding.")
        if action.action_code not in ACTIONS_BY_CODE[finding.code]:
            raise InvalidGeminiReview("Model suggested an action that is not permitted for this finding.")
        pair = (action.finding_ref, action.action_code)
        if pair in pairs:
            raise InvalidGeminiReview("Model returned a duplicate suggestion.")
        pairs.add(pair)

    if len(output.missing_information_codes) != len(missing_codes) or set(output.missing_information_codes) != set(missing_codes):
        raise InvalidGeminiReview("Model omitted or invented missing-information findings.")


def _task_template(finding: Finding, action_code: str) -> TaskTemplate | None:
    record = finding.evidence[0]
    if action_code == "create_follow_up_task" and record.source_table == "therapy_sessions":
        return TaskTemplate(
            title=f"Follow up session {record.source_record_id} with the care team",
            task_type="FOLLOW_UP",
            source_table="therapy_sessions",
            source_record_id=record.source_record_id,
        )
    if action_code == "review_open_intervention" and record.source_table == "intervention_cases":
        return TaskTemplate(
            title=f"Coordinate open follow-up case {record.source_record_id}",
            task_type="COORDINATION",
            source_table="intervention_cases",
            source_record_id=record.source_record_id,
        )
    return None


def render(findings: list[Finding], output: ModelReviewOutput, *, provider: str) -> AIReview:
    by_ref = {f.finding_ref: f for f in findings}
    return AIReview(
        provider=provider,  # type: ignore[arg-type]
        themes=[
            RenderedTheme(
                theme_code=theme.theme_code,
                title=THEME_TEXT[theme.theme_code][0],
                explanation=THEME_TEXT[theme.theme_code][1],
                finding_refs=theme.finding_refs,
            )
            for theme in output.review_themes
        ],
        review_order=output.review_order,
        suggestions=[
            RenderedSuggestion(
                finding_ref=item.finding_ref,
                action_code=item.action_code,
                suggestion=ACTION_TEXT[item.action_code],
                task_template=_task_template(by_ref[item.finding_ref], item.action_code),
            )
            for item in output.suggested_actions
        ],
        missing_information=[
            MissingInformation(code=code, explanation=MISSING_INFORMATION_TEXT[code])
            for code in output.missing_information_codes
        ],
    )


def mock_output(findings: list[Finding], missing_codes: list[str]) -> ModelReviewOutput:
    """Deterministic, network-free stand-in used only in explicit local mock mode."""
    themes: dict[str, list[str]] = {}
    for finding in findings:
        themes.setdefault(sorted(THEMES_BY_CODE[finding.code])[0], []).append(finding.finding_ref)
    return ModelReviewOutput(
        review_themes=[ThemeGroup(theme_code=code, finding_refs=refs) for code, refs in themes.items()],  # type: ignore[arg-type]
        review_order=[f.finding_ref for f in findings],
        suggested_actions=[
            SuggestedAction(finding_ref=f.finding_ref, action_code=sorted(ACTIONS_BY_CODE[f.code])[0])  # type: ignore[arg-type]
            for f in findings
        ],
        missing_information_codes=missing_codes,  # type: ignore[arg-type]
    )


def mock_review(findings: list[Finding], missing_codes: list[str]) -> AIReview:
    output = mock_output(findings, missing_codes)
    validate_output(findings, missing_codes, output)
    return render(findings, output, provider="mock")


def gemini_review(
    findings: list[Finding],
    missing_codes: list[str],
    plan_status: str | None,
    settings: Any,
    *,
    on_model_version: Callable[[str], None] | None = None,
) -> AIReview:
    if len(findings) > MAX_MODEL_FINDINGS:
        raise InvalidGeminiReview("H3 review context exceeds its bounded finding limit.")
    raw = generate_structured(
        api_key=settings.gemini_api_key.strip(),
        model=settings.gemini_model.strip(),
        system_instruction=SYSTEM_INSTRUCTION,
        prompt=json.dumps(_payload(findings, missing_codes, plan_status), separators=(",", ":")),
        response_schema=PROVIDER_RESPONSE_SCHEMA,
        request_timeout_ms=30_000,
        max_transient_retries=1,
        max_output_tokens=2000,
        on_model_version=on_model_version,
    )
    try:
        output = ModelReviewOutput.model_validate_json(raw)
    except (ValidationError, ValueError):
        raise InvalidGeminiReview("Gemini returned an invalid structured response.") from None
    validate_output(findings, missing_codes, output)
    return render(findings, output, provider="developer_api")
