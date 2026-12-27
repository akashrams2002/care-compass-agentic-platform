from datetime import datetime, timezone

from app.h4.eligibility import (
    EligibilityRule,
    PolicyBundle,
    PolicyCondition,
    PolicyOverride,
    PolicyRegistry,
    evaluate_h4,
    load_policy_registry,
)

EVALUATED_AT = datetime(2026, 12, 21, 12, 0, tzinfo=timezone.utc)


def policy_registry(
    *rules,
    effective_from_utc=datetime(2026, 1, 1, tzinfo=timezone.utc),
    effective_to_utc=None,
):
    return PolicyRegistry(policies=[PolicyBundle(
        version="synthetic-test-v1",
        reference="TEST-ONLY-NOT-A-CARE-POLICY",
        effective_from_utc=effective_from_utc,
        effective_to_utc=effective_to_utc,
        rules=list(rules),
    )])


def action_rule(**changes):
    values = {
        "care_plan_tier": "test-tier",
        "encounter_type": "test-encounter",
        "action_type": "test-action",
        "decision": "permitted",
        "reason_code": "TEST_RULE_MATCHED",
        "rationale": "Synthetic rule used only to verify deterministic matching.",
    }
    values.update(changes)
    return EligibilityRule(**values)


def evaluate(registry, *, patient_context=None, action_types=None, evaluated_at_utc=EVALUATED_AT):
    return evaluate_h4(
        patient_id="TEST-PATIENT",
        care_plan_tier="test-tier",
        encounter_type="test-encounter",
        action_types=action_types or ["test-action"],
        patient_context=patient_context,
        policy_registry=registry,
        evaluated_at_utc=evaluated_at_utc,
    )


def test_empty_registry_fails_closed_for_all_actions():
    result = evaluate(PolicyRegistry(policies=[]))

    assert result.decision == "needs_review"
    assert result.permitted_actions == []
    assert "POLICY_REGISTRY_EMPTY" in result.reason_codes
    assert result.escalation_required is True


def test_committed_registry_loads_and_fails_closed():
    registry, error = load_policy_registry()

    assert error is None
    assert registry is not None
    assert registry.policies == []
    result = evaluate(registry)
    assert result.decision == "needs_review"
    assert "POLICY_REGISTRY_EMPTY" in result.reason_codes


def test_exact_active_rule_returns_versioned_permitted_decision():
    result = evaluate(policy_registry(action_rule()))

    assert result.decision == "permitted"
    assert result.permitted_actions == ["test-action"]
    assert result.policy_version == "synthetic-test-v1"
    assert result.policy_reference == "TEST-ONLY-NOT-A-CARE-POLICY"
    assert result.reason_codes == ["TEST_RULE_MATCHED"]


def test_action_without_exact_rule_requires_review():
    result = evaluate(policy_registry(action_rule()), action_types=["unlisted-action"])

    assert result.decision == "needs_review"
    assert "POLICY_RULE_NOT_FOUND" in result.reason_codes
    assert result.permitted_actions == []


def test_matching_context_threshold_override_is_deterministic():
    rule = action_rule(context_overrides=[PolicyOverride(
        conditions=[PolicyCondition(field="risk_score", operator="gte", value=0.8)],
        decision="escalation_required",
        reason_code="TEST_THRESHOLD_ESCALATION",
        rationale="Synthetic threshold override for evaluator testing.",
    )])

    result = evaluate(policy_registry(rule), patient_context={"risk_score": 0.9})

    assert result.decision == "escalation_required"
    assert result.escalation_required_actions == ["test-action"]
    assert result.reason_codes == ["TEST_THRESHOLD_ESCALATION"]


def test_missing_threshold_context_requires_review():
    rule = action_rule(context_overrides=[PolicyOverride(
        conditions=[PolicyCondition(field="risk_score", operator="gte", value=0.8)],
        decision="escalation_required",
        reason_code="TEST_THRESHOLD_ESCALATION",
        rationale="Synthetic threshold override for evaluator testing.",
    )])

    result = evaluate(policy_registry(rule))

    assert result.decision == "needs_review"
    assert "POLICY_CONTEXT_MISSING" in result.reason_codes
    assert result.permitted_actions == []


def test_overlapping_context_overrides_require_review():
    first = PolicyOverride(
        conditions=[PolicyCondition(field="risk_score", operator="gte", value=0.8)],
        decision="escalation_required",
        reason_code="TEST_HIGH_RISK",
        rationale="Synthetic first override.",
    )
    second = PolicyOverride(
        conditions=[PolicyCondition(field="risk_score", operator="gte", value=0.9)],
        decision="restricted",
        reason_code="TEST_VERY_HIGH_RISK",
        rationale="Synthetic overlapping override.",
    )

    result = evaluate(
        policy_registry(action_rule(context_overrides=[first, second])),
        patient_context={"risk_score": 0.95},
    )

    assert result.decision == "needs_review"
    assert "POLICY_OVERRIDE_AMBIGUOUS" in result.reason_codes


def test_expired_policy_version_is_not_applied():
    registry = policy_registry(
        action_rule(),
        effective_from_utc=datetime(2025, 1, 1, tzinfo=timezone.utc),
        effective_to_utc=datetime(2026, 1, 1, tzinfo=timezone.utc),
    )

    result = evaluate(registry)

    assert result.decision == "needs_review"
    assert "POLICY_VERSION_NOT_ACTIVE" in result.reason_codes
    assert result.policy_version is None


def test_effective_date_start_is_inclusive_and_end_is_exclusive():
    start = EVALUATED_AT
    end = datetime(2026, 12, 22, 12, 0, tzinfo=timezone.utc)
    registry = policy_registry(action_rule(), effective_from_utc=start, effective_to_utc=end)
    assert evaluate(registry, evaluated_at_utc=start).decision == "permitted"
    at_end = evaluate(registry, evaluated_at_utc=end)
    assert at_end.decision == "needs_review"
    assert "POLICY_VERSION_NOT_ACTIVE" in at_end.reason_codes


def test_overlapping_active_policy_bundles_require_review():
    first = policy_registry(action_rule()).policies[0]
    second = first.model_copy(update={"version": "synthetic-test-v2", "reference": "TEST-ONLY-V2"})
    result = evaluate(PolicyRegistry(policies=[first, second]))
    assert result.decision == "needs_review"
    assert "POLICY_VERSION_AMBIGUOUS" in result.reason_codes
    assert result.permitted_actions == []
