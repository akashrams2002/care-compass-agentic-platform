"""Pydantic contracts for the H3 Care Planning Agent."""
from __future__ import annotations

import re
from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator


AGENT_NAME = "H3 Care Planning Agent"

PlanStatus = Literal[
    "DRAFT", "PENDING_REVIEW", "APPROVED", "ACTIVE", "REVIEW_REQUIRED", "COMPLETED", "CANCELLED",
]
PlanAction = Literal[
    "submit", "return_for_changes", "approve", "activate", "request_review", "complete", "cancel",
]
ObjectiveStatus = Literal["ACTIVE", "ACHIEVED", "DISCONTINUED"]
TaskType = Literal["CARE_ACTIVITY", "FOLLOW_UP", "COORDINATION", "DOCUMENTATION"]
TaskStatus = Literal["OPEN", "IN_PROGRESS", "COMPLETED", "CANCELLED"]
TaskOrigin = Literal["clinician_entered", "ai_suggestion_accepted"]
TaskSourceTable = Literal["therapy_sessions", "intervention_cases", "risk_register"]
CoordinationPriority = Literal["attention", "review", "information"]

FindingCode = Literal[
    "session_overdue",
    "session_missed_no_follow_up",
    "intervention_open",
    "no_active_care_team",
    "task_overdue",
    "task_unassigned",
    "task_assignee_not_on_care_team",
    "episode_planned_end_passed",
    "episode_completed_plan_open",
    "plan_missing",
    "plan_without_objectives",
    "plan_awaiting_review",
    "plan_review_required",
    "plan_approved_not_active",
]
MissingInformationCode = Literal[
    "care_plan_not_recorded",
    "care_plan_objectives_not_recorded",
    "no_active_episode",
    "no_upcoming_session_recorded",
    "adherence_evidence_unavailable",
    "risk_context_unavailable",
    "therapy_sessions_unavailable_for_role",
    "interventions_unavailable_for_role",
    "care_team_unavailable_for_role",
    "evidence_timestamp_unavailable",
]
ThemeCode = Literal[
    "activity_follow_through",
    "follow_up_coordination",
    "care_team_coverage",
    "task_tracking",
    "plan_currency",
    "plan_documentation",
    "plan_governance",
]
ActionCode = Literal[
    "verify_session_status",
    "create_follow_up_task",
    "review_open_intervention",
    "request_h6_assignment_review",
    "review_overdue_task",
    "assign_task_to_care_team",
    "reassign_task",
    "review_episode_end_date",
    "review_plan_closure",
    "draft_care_plan",
    "add_documented_objectives",
    "complete_plan_review",
    "update_plan_for_review",
    "activate_approved_plan",
]

_CONTROL_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_IDENTIFIER = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,79}$")


def clean_text(value: str | None) -> str | None:
    """Reject control characters; keep human text exactly as entered otherwise."""
    if value is None:
        return None
    if _CONTROL_CHARS.search(value):
        raise ValueError("Text must not contain control characters.")
    return value.strip()


def clean_identifier(value: str | None) -> str | None:
    if value is None:
        return None
    value = value.strip()
    if not _IDENTIFIER.match(value):
        raise ValueError("Identifier contains unsupported characters.")
    return value


class _Request(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class CreatePlanRequest(_Request):
    therapy_episode_id: str = Field(min_length=1, max_length=64)

    _ids = field_validator("therapy_episode_id")(clean_identifier)


class ObjectiveCreateRequest(_Request):
    description: str = Field(min_length=1, max_length=500)
    expected_row_version: int = Field(ge=1)

    _text = field_validator("description")(clean_text)


class ObjectiveUpdateRequest(_Request):
    description: str | None = Field(default=None, min_length=1, max_length=500)
    status: ObjectiveStatus | None = None
    expected_row_version: int = Field(ge=1)

    _text = field_validator("description")(clean_text)


class TaskCreateRequest(_Request):
    title: str = Field(min_length=1, max_length=200)
    task_type: TaskType
    objective_id: UUID | None = None
    assigned_nurse_id: str | None = Field(default=None, min_length=1, max_length=64)
    due_at: datetime | None = None
    source_table: TaskSourceTable | None = None
    source_record_id: str | None = Field(default=None, min_length=1, max_length=64)
    origin: TaskOrigin = "clinician_entered"
    expected_row_version: int = Field(ge=1)

    _text = field_validator("title")(clean_text)
    _ids = field_validator("assigned_nurse_id", "source_record_id")(clean_identifier)


class TaskUpdateRequest(_Request):
    """Content edit. Fields omitted are unchanged; explicit null clears a nullable field."""
    title: str | None = Field(default=None, min_length=1, max_length=200)
    task_type: TaskType | None = None
    objective_id: UUID | None = None
    assigned_nurse_id: str | None = Field(default=None, min_length=1, max_length=64)
    due_at: datetime | None = None
    expected_row_version: int = Field(ge=1)

    _text = field_validator("title")(clean_text)
    _ids = field_validator("assigned_nurse_id")(clean_identifier)


class TaskStatusRequest(_Request):
    status: Literal["IN_PROGRESS", "COMPLETED", "CANCELLED"]
    note: str | None = Field(default=None, max_length=1000)
    expected_row_version: int = Field(ge=1)

    _text = field_validator("note")(clean_text)


class TransitionRequest(_Request):
    action: PlanAction
    reason: str | None = Field(default=None, max_length=1000)
    expected_row_version: int = Field(ge=1)

    _text = field_validator("reason")(clean_text)


class Evidence(BaseModel):
    source_table: str
    source_record_id: str
    field: str
    value: str
    observed_at: datetime | None = None
    data_quality: Literal["recorded", "timestamp_unavailable"]


class Finding(BaseModel):
    finding_ref: str
    code: FindingCode
    coordination_priority: CoordinationPriority
    label: str
    evidence: list[Evidence]
    review_status: Literal["human_review_required"] = "human_review_required"


class MissingInformation(BaseModel):
    code: MissingInformationCode
    explanation: str


class PatientContext(BaseModel):
    patient_id: str
    hospital_id: str | None = None
    discharge_status: str | None = None
    acuity_level: str | None = None
    synthetic_record: bool | None = None


class EpisodeContext(BaseModel):
    therapy_episode_id: str
    therapy_type: str | None = None
    clinical_focus: str | None = None
    care_plan_tier: str | None = None
    start_datetime_utc: datetime | None = None
    planned_end_datetime_utc: datetime | None = None
    status: str | None = None
    evidence: Evidence


class CareTeamMember(BaseModel):
    assignment_id: str
    nurse_id: str
    nurse_name: str | None = None
    care_role: str | None = None
    visit_frequency: str | None = None
    start_datetime_utc: datetime | None = None


class Activity(BaseModel):
    session_id: str
    therapy_episode_id: str | None = None
    scheduled_datetime_utc: datetime | None = None
    session_status: str | None = None
    delivery_mode: str | None = None
    derived_state: Literal["completed", "missed", "overdue", "upcoming", "cancelled", "unrecognized_status"]


class FollowUp(BaseModel):
    intervention_id: str
    therapy_episode_id: str | None = None
    intervention_type: str | None = None
    risk_level: str | None = None
    status: str | None = None
    assigned_nurse_id: str | None = None
    created_datetime_utc: datetime | None = None
    is_open: bool


class Objective(BaseModel):
    objective_id: UUID
    description: str
    status: ObjectiveStatus
    content_origin: Literal["human_entered"] = "human_entered"
    created_by: str
    created_at: datetime
    updated_by: str
    updated_at: datetime


class Task(BaseModel):
    task_id: UUID
    objective_id: UUID | None = None
    title: str
    task_type: TaskType
    assigned_nurse_id: str | None = None
    assigned_nurse_name: str | None = None
    due_at: datetime | None = None
    status: TaskStatus
    origin: TaskOrigin
    source_table: TaskSourceTable | None = None
    source_record_id: str | None = None
    status_note: str | None = None
    row_version: int
    is_overdue: bool
    created_by: str
    created_at: datetime
    updated_by: str
    updated_at: datetime
    completed_by: str | None = None
    completed_at: datetime | None = None


class CarePlan(BaseModel):
    plan_id: UUID
    therapy_episode_id: str
    status: PlanStatus
    plan_version: int
    row_version: int
    created_by: str
    created_by_role: str
    created_at: datetime
    updated_by: str
    updated_at: datetime
    submitted_by: str | None = None
    submitted_at: datetime | None = None
    approved_by: str | None = None
    approved_at: datetime | None = None
    status_reason: str | None = None
    objectives: list[Objective] = Field(default_factory=list)
    tasks: list[Task] = Field(default_factory=list)


class PlanSummary(BaseModel):
    plan_id: UUID
    therapy_episode_id: str
    status: PlanStatus
    plan_version: int
    created_at: datetime
    updated_at: datetime


class Permissions(BaseModel):
    can_create_plan: bool = False
    can_edit_content: bool = False
    can_record_objective_status: bool = False
    can_update_tasks: bool = False
    can_cancel_tasks: bool = False
    can_request_review_summary: bool = False
    allowed_transitions: list[PlanAction] = Field(default_factory=list)
    blocked_reasons: list[str] = Field(default_factory=list)


class AgentContext(BaseModel):
    h1_risk: dict
    h2_adherence: dict
    h6_care_team: dict


class CarePlanView(BaseModel):
    agent: Literal["H3 Care Planning Agent"] = AGENT_NAME
    patient_id: str
    generated_at: datetime
    persistence_available: bool
    patient: PatientContext
    episodes: list[EpisodeContext]
    care_team: list[CareTeamMember]
    activities: list[Activity]
    follow_ups: list[FollowUp]
    plan: CarePlan | None = None
    plan_history: list[PlanSummary] = Field(default_factory=list)
    findings: list[Finding]
    missing_information: list[MissingInformation]
    agent_context: AgentContext
    permissions: Permissions
    limitations: list[str]
    data_quality_warnings: list[str]
    clinical_decision_made: Literal[False] = False
    human_review_required: Literal[True] = True


class AuditEntry(BaseModel):
    audit_id: str
    event_datetime_utc: datetime | None = None
    entity_type: str
    action: str
    performed_by: str
    details: dict


class AuditHistory(BaseModel):
    plan_id: UUID
    patient_id: str
    entries: list[AuditEntry]


# ---------------------------------------------------------------- AI contracts

class ThemeGroup(BaseModel):
    model_config = ConfigDict(extra="forbid")
    theme_code: ThemeCode
    finding_refs: list[str] = Field(min_length=1, max_length=60)


class SuggestedAction(BaseModel):
    model_config = ConfigDict(extra="forbid")
    finding_ref: str = Field(min_length=1, max_length=8)
    action_code: ActionCode


class ModelReviewOutput(BaseModel):
    """The only shape accepted from the model: codes and references, never prose."""
    model_config = ConfigDict(extra="forbid")
    review_themes: list[ThemeGroup] = Field(max_length=14)
    review_order: list[str] = Field(max_length=60)
    suggested_actions: list[SuggestedAction] = Field(max_length=120)
    missing_information_codes: list[MissingInformationCode] = Field(max_length=10)


class TaskTemplate(BaseModel):
    title: str
    task_type: TaskType
    source_table: TaskSourceTable | None = None
    source_record_id: str | None = None


class RenderedTheme(BaseModel):
    theme_code: ThemeCode
    title: str
    explanation: str
    finding_refs: list[str]


class RenderedSuggestion(BaseModel):
    finding_ref: str
    action_code: ActionCode
    suggestion: str
    task_template: TaskTemplate | None = None
    status: Literal["suggestion_requires_human_decision"] = "suggestion_requires_human_decision"


class AIReview(BaseModel):
    provider: Literal["developer_api", "mock"]
    content_label: Literal["AI-assisted organisation of verified findings. Not approved care-plan content."] = (
        "AI-assisted organisation of verified findings. Not approved care-plan content."
    )
    themes: list[RenderedTheme]
    review_order: list[str]
    suggestions: list[RenderedSuggestion]
    missing_information: list[MissingInformation]


class AgentCapabilityMetadata(BaseModel):
    provider: Literal["developer_api", "mock", "unavailable"]
    model: str | None = None
    configured_model: str | None = None
    data_sent_to_provider: list[str] = Field(default_factory=list)
    tools: list[str] = Field(default_factory=list)


class ReviewSummaryResponse(BaseModel):
    summary_id: UUID
    patient_id: str
    generated_at: datetime
    mode: Literal["mock", "gemini_ai", "gemini_unavailable"]
    provider_status: Literal["mock_mode", "available", "not_configured", "unavailable"]
    agent_status: Literal["test_only", "complete", "degraded"]
    provider_error_code: Literal[
        "configuration_incomplete", "authentication_failed", "quota_exhausted",
        "timeout", "provider_unavailable", "invalid_response", "context_limit",
    ] | None = None
    plan_status: PlanStatus | None = None
    findings: list[Finding]
    missing_information: list[MissingInformation]
    ai_review: AIReview | None = None
    agent_capabilities: AgentCapabilityMetadata
    limitations: list[str]
    data_quality_warnings: list[str]
    clinical_decision_made: Literal[False] = False
    human_review_required: Literal[True] = True


class AgentStatus(BaseModel):
    agent: Literal["H3 Care Planning Agent"] = AGENT_NAME
    persistence_available: bool
    ai_mode: Literal["mock", "developer_api"]
    ai_provider_configured: bool
    capabilities: dict[str, bool]


PROVIDER_RESPONSE_SCHEMA = {
    "type": "object",
    "properties": {
        "review_themes": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "theme_code": {"type": "string", "enum": list(ThemeCode.__args__)},
                    "finding_refs": {"type": "array", "items": {"type": "string"}},
                },
                "required": ["theme_code", "finding_refs"],
                "additionalProperties": False,
            },
        },
        "review_order": {"type": "array", "items": {"type": "string"}},
        "suggested_actions": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "finding_ref": {"type": "string"},
                    "action_code": {"type": "string", "enum": list(ActionCode.__args__)},
                },
                "required": ["finding_ref", "action_code"],
                "additionalProperties": False,
            },
        },
        "missing_information_codes": {
            "type": "array",
            "items": {"type": "string", "enum": list(MissingInformationCode.__args__)},
        },
    },
    "required": ["review_themes", "review_order", "suggested_actions", "missing_information_codes"],
    "additionalProperties": False,
}
