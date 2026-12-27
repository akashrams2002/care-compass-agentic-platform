"""Deterministic H4 eligibility evaluation and versioned policy loading."""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

ActionDecision = Literal["permitted", "restricted", "escalation_required", "needs_review"]
OverallDecision = Literal[
    "permitted", "restricted", "escalation_required", "needs_review", "mixed"
]


def _clean(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = " ".join(value.strip().split())
    return cleaned or None


def _key(value: str) -> str:
    return " ".join(value.strip().split()).casefold()


def _unique(values: list[str]) -> list[str]:
    result: list[str] = []
    seen: set[str] = set()
    for value in values:
        if value and value not in seen:
            seen.add(value)
            result.append(value)
    return result


class PolicyCondition(BaseModel):
    model_config = ConfigDict(extra="forbid")

    field: str = Field(min_length=1, max_length=128)
    operator: Literal["eq", "ne", "lt", "lte", "gt", "gte"]
    value: str | float | int | bool

    @field_validator("field")
    @classmethod
    def trim_field(cls, value: str) -> str:
        cleaned = " ".join(value.strip().split())
        if not cleaned:
            raise ValueError("field must contain non-whitespace text")
        return cleaned


class PolicyOverride(BaseModel):
    model_config = ConfigDict(extra="forbid")

    conditions: list[PolicyCondition] = Field(min_length=1, max_length=20)
    decision: Literal["permitted", "restricted", "escalation_required"]
    reason_code: str = Field(pattern=r"^[A-Z][A-Z0-9_.-]{0,63}$")
    rationale: str = Field(min_length=1, max_length=1000)

    @field_validator("rationale")
    @classmethod
    def trim_rationale(cls, value: str) -> str:
        cleaned = " ".join(value.strip().split())
        if not cleaned:
            raise ValueError("rationale must contain non-whitespace text")
        return cleaned


class EligibilityRule(BaseModel):
    model_config = ConfigDict(extra="forbid")

    care_plan_tier: str = Field(min_length=1, max_length=128)
    encounter_type: str = Field(min_length=1, max_length=128)
    action_type: str = Field(min_length=1, max_length=128)
    decision: Literal["permitted", "restricted", "escalation_required"]
    reason_code: str = Field(pattern=r"^[A-Z][A-Z0-9_.-]{0,63}$")
    rationale: str = Field(min_length=1, max_length=1000)
    context_overrides: list[PolicyOverride] = Field(default_factory=list)

    @field_validator("care_plan_tier", "encounter_type", "action_type", "rationale")
    @classmethod
    def trim_rule_text(cls, value: str) -> str:
        cleaned = " ".join(value.strip().split())
        if not cleaned:
            raise ValueError("value must contain non-whitespace text")
        return cleaned


class PolicyBundle(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: str = Field(min_length=1, max_length=128)
    reference: str = Field(min_length=1, max_length=256)
    effective_from_utc: datetime
    effective_to_utc: datetime | None = None
    rules: list[EligibilityRule] = Field(default_factory=list)

    @field_validator("version", "reference")
    @classmethod
    def trim_identity(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("value must contain non-whitespace text")
        return cleaned

    @field_validator("effective_from_utc", "effective_to_utc")
    @classmethod
    def require_aware_utc_datetimes(cls, value: datetime | None) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("policy effective dates must include a timezone")
        return value.astimezone(timezone.utc)

    @model_validator(mode="after")
    def validate_effective_window(self) -> "PolicyBundle":
        if self.effective_to_utc and self.effective_to_utc <= self.effective_from_utc:
            raise ValueError("effective_to_utc must be later than effective_from_utc")
        return self


class PolicyRegistry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    policies: list[PolicyBundle] = Field(default_factory=list)

    @model_validator(mode="after")
    def versions_are_unique(self) -> "PolicyRegistry":
        versions = [policy.version.casefold() for policy in self.policies]
        if len(versions) != len(set(versions)):
            raise ValueError("policy versions must be unique")
        return self


class ActionEligibility(BaseModel):
    action_type: str
    decision: ActionDecision
    reason_codes: list[str]
    rationale: str


class EligibilityAssessment(BaseModel):
    evaluation_id: str
    evaluated_at_utc: datetime
    patient_id: str | None
    care_plan_tier: str | None
    encounter_type: str | None
    decision: OverallDecision
    permitted_actions: list[str]
    restricted_actions: list[str]
    escalation_required_actions: list[str]
    action_results: list[ActionEligibility]
    reason_codes: list[str]
    policy_reference: str | None
    policy_version: str | None
    escalation_required: bool


def load_policy_registry(path: str | Path | None = None) -> tuple[PolicyRegistry | None, str | None]:
    """Load configured policy bundles. Missing or invalid policy data fails closed."""
    configured_path = path or os.environ.get("H4_POLICY_REGISTRY_PATH")
    registry_path = (
        Path(configured_path).expanduser()
        if configured_path
        else Path(__file__).resolve().parents[1] / "config" / "h4_eligibility_policies.json"
    )
    try:
        payload = json.loads(registry_path.read_text(encoding="utf-8"))
        return PolicyRegistry.model_validate(payload), None
    except FileNotFoundError:
        return None, "POLICY_REGISTRY_UNAVAILABLE"
    except (OSError, json.JSONDecodeError, ValidationError):
        return None, "POLICY_REGISTRY_INVALID"


def _active_policy(
    registry: PolicyRegistry, evaluated_at_utc: datetime
) -> tuple[PolicyBundle | None, str | None]:
    if not registry.policies:
        return None, "POLICY_REGISTRY_EMPTY"
    active = [
        policy
        for policy in registry.policies
        if policy.effective_from_utc <= evaluated_at_utc
        and (policy.effective_to_utc is None or evaluated_at_utc < policy.effective_to_utc)
    ]
    if not active:
        return None, "POLICY_VERSION_NOT_ACTIVE"
    if len(active) != 1:
        return None, "POLICY_VERSION_AMBIGUOUS"
    return active[0], None


def _context_override_matches(
    rule: EligibilityRule, patient_context: dict[str, str | int | float | bool]
) -> tuple[list[PolicyOverride], str | None]:
    normalized_context: dict[str, str | int | float | bool] = {}
    for field, value in patient_context.items():
        field_key = _key(field)
        if field_key in normalized_context:
            return [], "POLICY_CONTEXT_AMBIGUOUS"
        normalized_context[field_key] = value

    matching: list[PolicyOverride] = []
    missing_context = False
    invalid_context = False
    for override in rule.context_overrides:
        conditions_match = True
        for condition in override.conditions:
            field_key = _key(condition.field)
            if field_key not in normalized_context:
                missing_context = True
                conditions_match = False
                continue

            actual = normalized_context[field_key]
            expected = condition.value
            operator = condition.operator
            try:
                if operator in {"lt", "lte", "gt", "gte"}:
                    if (
                        isinstance(actual, bool)
                        or isinstance(expected, bool)
                        or not isinstance(actual, (int, float))
                        or not isinstance(expected, (int, float))
                    ):
                        raise TypeError
                    comparisons = {
                        "lt": actual < expected,
                        "lte": actual <= expected,
                        "gt": actual > expected,
                        "gte": actual >= expected,
                    }
                    condition_matches = comparisons[operator]
                elif isinstance(actual, str) and isinstance(expected, str):
                    equal = _key(actual) == _key(expected)
                    condition_matches = equal if operator == "eq" else not equal
                elif isinstance(actual, bool) and isinstance(expected, bool):
                    equal = actual is expected
                    condition_matches = equal if operator == "eq" else not equal
                elif (
                    isinstance(actual, (int, float))
                    and not isinstance(actual, bool)
                    and isinstance(expected, (int, float))
                    and not isinstance(expected, bool)
                ):
                    equal = actual == expected
                    condition_matches = equal if operator == "eq" else not equal
                else:
                    raise TypeError
            except (TypeError, ValueError):
                invalid_context = True
                conditions_match = False
                continue

            if not condition_matches:
                conditions_match = False
        if conditions_match:
            matching.append(override)

    if missing_context:
        return [], "POLICY_CONTEXT_MISSING"
    if invalid_context:
        return [], "POLICY_CONTEXT_INVALID"
    if len(matching) > 1:
        return [], "POLICY_OVERRIDE_AMBIGUOUS"
    return matching, None


def evaluate_h4(
    *,
    patient_id: str | None,
    care_plan_tier: str | None,
    encounter_type: str | None,
    action_types: list[str] | None,
    patient_context: dict[str, str | int | float | bool] | None = None,
    policy_registry: PolicyRegistry | None,
    policy_registry_error: str | None = None,
    context_reason_codes: list[str] | None = None,
    evaluated_at_utc: datetime | None = None,
    evaluation_id: str | None = None,
) -> EligibilityAssessment:
    """Evaluate each action using one active, exact-match policy version."""
    evaluated_at = evaluated_at_utc or datetime.now(timezone.utc)
    if evaluated_at.tzinfo is None or evaluated_at.utcoffset() is None:
        raise ValueError("evaluated_at_utc must include a timezone")
    evaluated_at = evaluated_at.astimezone(timezone.utc)

    patient_value = _clean(patient_id)
    tier_value = _clean(care_plan_tier)
    encounter_value = _clean(encounter_type)

    raw_actions = action_types or []
    actions: list[str] = []
    seen_actions: set[str] = set()
    invalid_action = False
    for raw_action in raw_actions:
        action = _clean(raw_action)
        if action is None:
            invalid_action = True
            continue
        action_key = _key(action)
        if action_key not in seen_actions:
            seen_actions.add(action_key)
            actions.append(action)

    global_reasons = list(context_reason_codes or [])
    if patient_value is None:
        global_reasons.append("MISSING_PATIENT_ID")
    if tier_value is None:
        global_reasons.append("MISSING_CARE_PLAN_TIER")
    if encounter_value is None:
        global_reasons.append("MISSING_ENCOUNTER_TYPE")
    if not actions:
        global_reasons.append("MISSING_PROPOSED_ACTION")
    if invalid_action:
        global_reasons.append("INVALID_PROPOSED_ACTION")
    if policy_registry_error:
        global_reasons.append(policy_registry_error)
    if policy_registry is None and not policy_registry_error:
        global_reasons.append("POLICY_REGISTRY_UNAVAILABLE")

    active_policy: PolicyBundle | None = None
    if not global_reasons:
        assert policy_registry is not None
        active_policy, policy_error = _active_policy(policy_registry, evaluated_at)
        if policy_error:
            global_reasons.append(policy_error)

    policy_reference = active_policy.reference if active_policy else None
    policy_version = active_policy.version if active_policy else None
    action_results: list[ActionEligibility] = []

    for action in actions:
        if global_reasons:
            action_results.append(ActionEligibility(
                action_type=action,
                decision="needs_review",
                reason_codes=_unique(global_reasons),
                rationale="Required context or an active authoritative policy is unavailable; no eligibility decision was made.",
            ))
            continue

        assert active_policy is not None
        matches = [
            rule
            for rule in active_policy.rules
            if _key(rule.care_plan_tier) == _key(tier_value or "")
            and _key(rule.encounter_type) == _key(encounter_value or "")
            and _key(rule.action_type) == _key(action)
        ]
        if len(matches) == 0:
            action_results.append(ActionEligibility(
                action_type=action,
                decision="needs_review",
                reason_codes=["POLICY_RULE_NOT_FOUND"],
                rationale="No exact rule exists for this care-plan tier, encounter type and action.",
            ))
        elif len(matches) > 1:
            action_results.append(ActionEligibility(
                action_type=action,
                decision="needs_review",
                reason_codes=["POLICY_RULE_AMBIGUOUS"],
                rationale="More than one exact policy rule matched; human review is required.",
            ))
        else:
            rule = matches[0]
            overrides, override_error = _context_override_matches(
                rule, patient_context or {}
            )
            if override_error:
                action_results.append(ActionEligibility(
                    action_type=action,
                    decision="needs_review",
                    reason_codes=[override_error],
                    rationale="A policy threshold could not be evaluated from the supplied context.",
                ))
                continue
            selected = overrides[0] if overrides else rule
            action_results.append(ActionEligibility(
                action_type=action,
                decision=selected.decision,
                reason_codes=[selected.reason_code],
                rationale=selected.rationale,
            ))

    decisions = [result.decision for result in action_results]
    if not decisions or "needs_review" in decisions:
        overall: OverallDecision = "needs_review"
    elif "escalation_required" in decisions:
        overall = "escalation_required"
    elif all(decision == "permitted" for decision in decisions):
        overall = "permitted"
    elif all(decision == "restricted" for decision in decisions):
        overall = "restricted"
    else:
        overall = "mixed"

    permitted = [r.action_type for r in action_results if r.decision == "permitted"]
    restricted = [r.action_type for r in action_results if r.decision == "restricted"]
    escalation_actions = [
        r.action_type for r in action_results if r.decision == "escalation_required"
    ]
    reason_codes = _unique(
        global_reasons + [code for result in action_results for code in result.reason_codes]
    )

    return EligibilityAssessment(
        evaluation_id=evaluation_id or str(uuid4()),
        evaluated_at_utc=evaluated_at,
        patient_id=patient_value,
        care_plan_tier=tier_value,
        encounter_type=encounter_value,
        decision=overall,
        permitted_actions=permitted,
        restricted_actions=restricted,
        escalation_required_actions=escalation_actions,
        action_results=action_results,
        reason_codes=reason_codes,
        policy_reference=policy_reference,
        policy_version=policy_version,
        escalation_required=overall in {"escalation_required", "needs_review"},
    )
