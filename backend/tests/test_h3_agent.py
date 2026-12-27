"""H3 Care Planning Agent unit tests: pure logic, no database and no network.

All identifiers below are synthetic test fixtures, not clinical evidence.
"""
from __future__ import annotations

import json
import os
import unittest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

with patch.dict(os.environ, {
    "DATABASE_URL": "postgresql://local:local@127.0.0.1:55432/care_compass_local",
    "DB_HOST": "127.0.0.1", "DB_PORT": "55432", "DB_NAME": "care_compass_local",
    "DB_USER": "local", "DB_PASSWORD": "local", "PGSSLMODE": "disable",
    "BACKEND_HOST": "127.0.0.1", "BACKEND_PORT": "8000",
    "FRONTEND_HOST": "127.0.0.1", "FRONTEND_PORT": "5173",
    "CARECOMPASS_SESSION_SECRET": "h3-test-session-secret",
    "CARECOMPASS_LOCAL_DATABASE_ONLY": "true",
    "CARECOMPASS_ENABLE_GEMINI": "false", "GEMINI_API_KEY": "", "NODE_ENV": "development",
}):
    from pydantic import ValidationError

    from app.config import Settings
    from app.gemini_provider import GeminiTimedOut
    from app.h3 import lifecycle
    from app.h3.findings import compute_findings, session_state
    from app.h3.lifecycle import (
        LifecycleError,
        allowed_transitions,
        check_plan_transition,
        check_task_transition,
        check_objective_status_change,
        require_editable,
    )
    from app.h3.llm import (
        InvalidGeminiReview,
        _payload,
        gemini_review,
        mock_output,
        mock_review,
        validate_output,
    )
    from app.h3.schemas import (
        CreatePlanRequest,
        ModelReviewOutput,
        ObjectiveCreateRequest,
        TaskCreateRequest,
        TaskUpdateRequest,
        TransitionRequest,
    )
    from app.h3.service import _provider_error_code, sarah_digest


NOW = datetime(2026, 12, 22, 12, 0, tzinfo=timezone.utc)
HEAD_NURSE = {"name": "Emily Carter", "role": "Head Nurse", "employeeId": "NUR0001"}
NURSE = {"name": "Synthetic Nurse", "role": "Nurse", "nurseId": "SYN-N1"}
OTHER_NURSE = {"name": "Other Nurse", "role": "Nurse", "nurseId": "SYN-N2"}
DOCTOR = {"name": "Synthetic Doctor", "role": "Doctor", "employeeId": "SYN-DOC-1"}
LOGISTICS = {"name": "Logistics", "role": "Logistics Manager"}
ALL_SOURCES = {"patients", "therapy_episodes", "therapy_sessions", "intervention_cases", "nurse_patient_assignment", "nurses"}


def context(**overrides):
    base = {
        "patient": {"patient_id": "SYN-P1"},
        "available_sources": set(ALL_SOURCES),
        "episodes": [{"therapy_episode_id": "SYN-E1", "status": "Active",
                      "start_datetime_utc": NOW - timedelta(days=30),
                      "planned_end_datetime_utc": NOW + timedelta(days=30)}],
        "sessions": [],
        "interventions": [],
        "care_team": [{"nurse_id": "SYN-N1"}],
        "plan": None,
        "objectives": [],
        "tasks": [],
        "h1": {"status": "available"},
        "h2": {"assessment_available": False},
    }
    base.update(overrides)
    return base


def plan(status="DRAFT", **extra):
    return {"plan_id": uuid4(), "therapy_episode_id": "SYN-E1", "status": status,
            "updated_at": NOW, "submitted_by_key": None, "approved_at": None, **extra}


class LifecycleTests(unittest.TestCase):
    def test_full_happy_path_targets(self):
        self.assertEqual(check_plan_transition("submit", plan("DRAFT"), NURSE, reason=None), "PENDING_REVIEW")
        self.assertEqual(check_plan_transition("approve", plan("PENDING_REVIEW", submitted_by_key="syn-n1"), HEAD_NURSE, reason=None), "APPROVED")
        self.assertEqual(check_plan_transition("activate", plan("APPROVED"), HEAD_NURSE, reason=None), "ACTIVE")
        self.assertEqual(check_plan_transition("request_review", plan("ACTIVE"), NURSE, reason="New information"), "REVIEW_REQUIRED")
        self.assertEqual(check_plan_transition("complete", plan("ACTIVE"), DOCTOR, reason=None), "COMPLETED")

    def test_return_for_changes_preserves_revision_context(self):
        self.assertEqual(check_plan_transition("return_for_changes", plan("PENDING_REVIEW"), HEAD_NURSE, reason="x"), "DRAFT")
        self.assertEqual(check_plan_transition("return_for_changes", plan("PENDING_REVIEW", approved_at=NOW), HEAD_NURSE, reason="x"),
                         "REVIEW_REQUIRED")

    def test_submitter_cannot_approve_own_plan(self):
        with self.assertRaises(LifecycleError) as caught:
            check_plan_transition("approve", plan("PENDING_REVIEW", submitted_by_key="nur0001"), HEAD_NURSE, reason=None)
        self.assertEqual(caught.exception.code, "h3_separation_of_duties")
        self.assertNotIn("approve", allowed_transitions(plan("PENDING_REVIEW", submitted_by_key="nur0001"), HEAD_NURSE))
        self.assertIn("approve", allowed_transitions(plan("PENDING_REVIEW", submitted_by_key="nur0001"), DOCTOR))

    def test_nurse_and_other_roles_cannot_approve(self):
        for actor in (NURSE, LOGISTICS):
            with self.assertRaises(LifecycleError) as caught:
                check_plan_transition("approve", plan("PENDING_REVIEW", submitted_by_key="x"), actor, reason=None)
            self.assertEqual(caught.exception.status_code, 403)
        with self.assertRaises(LifecycleError):
            check_plan_transition("submit", plan("DRAFT"), LOGISTICS, reason=None)

    def test_actor_without_identity_cannot_approve(self):
        with self.assertRaises(LifecycleError) as caught:
            check_plan_transition("approve", plan("PENDING_REVIEW", submitted_by_key="x"), {"role": "Doctor"}, reason=None)
        self.assertEqual(caught.exception.status_code, 403)

    def test_invalid_state_transitions_are_rejected(self):
        invalid = [("activate", "DRAFT"), ("approve", "DRAFT"), ("submit", "ACTIVE"), ("complete", "DRAFT"),
                   ("cancel", "COMPLETED"), ("submit", "CANCELLED"), ("request_review", "PENDING_REVIEW")]
        for action, status in invalid:
            with self.subTest(action=action, status=status), self.assertRaises(LifecycleError) as caught:
                check_plan_transition(action, plan(status, submitted_by_key="x"), DOCTOR, reason="r")
            self.assertEqual(caught.exception.status_code, 409)

    def test_reason_required_for_consequential_actions(self):
        for action, status in (("cancel", "ACTIVE"), ("request_review", "ACTIVE"), ("return_for_changes", "PENDING_REVIEW")):
            with self.subTest(action=action), self.assertRaises(LifecycleError) as caught:
                check_plan_transition(action, plan(status), HEAD_NURSE, reason="  ")
            self.assertEqual(caught.exception.code, "h3_reason_required")

    def test_content_editable_only_in_draft_or_review_required(self):
        require_editable(plan("DRAFT"), NURSE)
        require_editable(plan("REVIEW_REQUIRED"), DOCTOR)
        for status in ("PENDING_REVIEW", "APPROVED", "ACTIVE", "COMPLETED", "CANCELLED"):
            with self.subTest(status=status), self.assertRaises(LifecycleError):
                require_editable(plan(status), HEAD_NURSE)
        with self.assertRaises(LifecycleError):
            require_editable(plan("DRAFT"), LOGISTICS)

    def test_objective_status_on_active_plan_requires_approver(self):
        check_objective_status_change(plan("ACTIVE"), HEAD_NURSE)
        with self.assertRaises(LifecycleError) as caught:
            check_objective_status_change(plan("ACTIVE"), NURSE)
        self.assertEqual(caught.exception.status_code, 403)

    def test_task_transitions(self):
        task = {"status": "OPEN", "assigned_nurse_id": "SYN-N1"}
        check_task_transition(plan_status="ACTIVE", task=task, new_status="IN_PROGRESS", actor=NURSE, note=None)
        check_task_transition(plan_status="ACTIVE", task={**task, "status": "IN_PROGRESS"}, new_status="COMPLETED", actor=NURSE, note=None)
        with self.assertRaises(LifecycleError):  # terminal
            check_task_transition(plan_status="ACTIVE", task={**task, "status": "COMPLETED"}, new_status="IN_PROGRESS", actor=HEAD_NURSE, note=None)
        with self.assertRaises(LifecycleError) as caught:  # other nurse's task
            check_task_transition(plan_status="ACTIVE", task=task, new_status="COMPLETED", actor=OTHER_NURSE, note=None)
        self.assertEqual(caught.exception.status_code, 403)
        with self.assertRaises(LifecycleError):  # progress only on an active plan
            check_task_transition(plan_status="DRAFT", task=task, new_status="COMPLETED", actor=HEAD_NURSE, note=None)
        with self.assertRaises(LifecycleError) as caught:  # nurse cannot cancel on approved plan
            check_task_transition(plan_status="ACTIVE", task=task, new_status="CANCELLED", actor=NURSE, note="not needed")
        self.assertEqual(caught.exception.status_code, 403)
        check_task_transition(plan_status="ACTIVE", task=task, new_status="CANCELLED", actor=HEAD_NURSE, note="not needed")
        check_task_transition(plan_status="DRAFT", task=task, new_status="CANCELLED", actor=NURSE, note="draft cleanup")
        with self.assertRaises(LifecycleError):
            check_task_transition(plan_status="ACTIVE", task=task, new_status="CANCELLED", actor=HEAD_NURSE, note="")


class FindingsTests(unittest.TestCase):
    def codes(self, ctx):
        findings, missing, _ = compute_findings(ctx, NOW)
        return [f.code for f in findings], [m.code for m in missing], findings

    def test_session_states(self):
        self.assertEqual(session_state({"session_status": "Scheduled", "scheduled_datetime_utc": NOW - timedelta(hours=1)}, NOW), "overdue")
        self.assertEqual(session_state({"session_status": "Scheduled", "scheduled_datetime_utc": NOW + timedelta(hours=1)}, NOW), "upcoming")
        self.assertEqual(session_state({"session_status": "Missed"}, NOW), "missed")
        self.assertEqual(session_state({"session_status": "Completed"}, NOW), "completed")
        self.assertEqual(session_state({"session_status": "Paused"}, NOW), "unrecognized_status")

    def test_no_plan_for_active_episode_is_reported_as_missing_not_negative(self):
        codes, missing, findings = self.codes(context())
        self.assertEqual(codes, ["plan_missing"])
        self.assertIn("care_plan_not_recorded", missing)
        self.assertIn("adherence_evidence_unavailable", missing)
        self.assertIn("no_upcoming_session_recorded", missing)
        self.assertEqual(findings[0].evidence[0].source_table, "therapy_episodes")
        self.assertEqual(findings[0].review_status, "human_review_required")

    def test_overdue_and_missed_sessions(self):
        sessions = [
            {"session_id": "S1", "therapy_episode_id": "SYN-E1", "session_status": "Scheduled", "scheduled_datetime_utc": NOW - timedelta(days=1)},
            {"session_id": "S2", "therapy_episode_id": "SYN-E1", "session_status": "Missed", "scheduled_datetime_utc": NOW - timedelta(days=2)},
            {"session_id": "S3", "therapy_episode_id": "SYN-E1", "session_status": "Scheduled", "scheduled_datetime_utc": NOW + timedelta(days=2)},
        ]
        codes, missing, findings = self.codes(context(sessions=sessions))
        self.assertIn("session_overdue", codes)
        self.assertIn("session_missed_no_follow_up", codes)
        self.assertNotIn("no_upcoming_session_recorded", missing)
        self.assertEqual([f.finding_ref for f in findings], [f"F{i}" for i in range(1, len(findings) + 1)])
        # deterministic ordering: attention before information
        self.assertEqual(findings[-1].code, "plan_missing")

    def test_missed_session_with_open_follow_up_is_not_flagged(self):
        sessions = [{"session_id": "S2", "therapy_episode_id": "SYN-E1", "session_status": "Missed", "scheduled_datetime_utc": NOW}]
        interventions = [{"intervention_id": "I1", "therapy_episode_id": "SYN-E1", "status": "Open", "intervention_type": "Missed therapy follow-up"}]
        codes, _, _ = self.codes(context(sessions=sessions, interventions=interventions))
        self.assertNotIn("session_missed_no_follow_up", codes)
        self.assertIn("intervention_open", codes)
        closed = [{**interventions[0], "status": "Closed"}]
        codes, _, _ = self.codes(context(sessions=sessions, interventions=closed))
        self.assertIn("session_missed_no_follow_up", codes)
        self.assertNotIn("intervention_open", codes)

    def test_missed_session_with_linked_open_task_is_not_flagged(self):
        sessions = [{"session_id": "S2", "therapy_episode_id": "SYN-E1", "session_status": "Missed", "scheduled_datetime_utc": NOW}]
        tasks = [{"task_id": uuid4(), "status": "OPEN", "source_table": "therapy_sessions", "source_record_id": "S2",
                  "assigned_nurse_id": "SYN-N1", "due_at": None, "updated_at": NOW}]
        codes, _, _ = self.codes(context(sessions=sessions, plan=plan("ACTIVE"), objectives=[{"status": "ACTIVE"}], tasks=tasks))
        self.assertNotIn("session_missed_no_follow_up", codes)

    def test_task_findings(self):
        tasks = [
            {"task_id": uuid4(), "status": "OPEN", "assigned_nurse_id": "SYN-N1", "due_at": NOW - timedelta(hours=1), "updated_at": NOW},
            {"task_id": uuid4(), "status": "OPEN", "assigned_nurse_id": None, "due_at": None, "updated_at": NOW},
            {"task_id": uuid4(), "status": "IN_PROGRESS", "assigned_nurse_id": "SYN-GONE", "due_at": None, "updated_at": NOW},
            {"task_id": uuid4(), "status": "COMPLETED", "assigned_nurse_id": None, "due_at": NOW - timedelta(days=9), "updated_at": NOW},
        ]
        codes, _, _ = self.codes(context(plan=plan("ACTIVE"), objectives=[{"status": "ACTIVE"}], tasks=tasks))
        self.assertEqual(sorted(codes), ["task_assignee_not_on_care_team", "task_overdue", "task_unassigned"])

    def test_plan_status_and_objective_findings(self):
        for status, expected in (("PENDING_REVIEW", "plan_awaiting_review"), ("REVIEW_REQUIRED", "plan_review_required"),
                                 ("APPROVED", "plan_approved_not_active")):
            codes, missing, _ = self.codes(context(plan=plan(status)))
            self.assertIn(expected, codes)
            self.assertIn("plan_without_objectives", codes)
            self.assertIn("care_plan_objectives_not_recorded", missing)

    def test_episode_findings(self):
        ended = context(episodes=[{"therapy_episode_id": "SYN-E1", "status": "Active", "planned_end_datetime_utc": NOW - timedelta(days=1)}])
        self.assertIn("episode_planned_end_passed", self.codes(ended)[0])
        completed = context(episodes=[{"therapy_episode_id": "SYN-E1", "status": "Completed"}],
                            plan=plan("ACTIVE"), objectives=[{"status": "ACTIVE"}])
        codes, missing, _ = self.codes(completed)
        self.assertIn("episode_completed_plan_open", codes)
        self.assertIn("no_active_episode", missing)
        none = context(episodes=[])
        codes, missing, _ = self.codes(none)
        self.assertNotIn("plan_missing", codes)
        self.assertIn("no_active_episode", missing)

    def test_care_team_and_role_limited_sources(self):
        self.assertIn("no_active_care_team", self.codes(context(care_team=[]))[0])
        limited = context(available_sources={"patients", "therapy_episodes"}, care_team=[],
                          sessions=[{"session_id": "S1", "session_status": "Missed"}], h1={"status": "not_permitted"})
        codes, missing, _ = self.codes(limited)
        self.assertNotIn("no_active_care_team", codes)
        self.assertNotIn("session_missed_no_follow_up", codes)
        for code in ("therapy_sessions_unavailable_for_role", "interventions_unavailable_for_role",
                     "care_team_unavailable_for_role", "risk_context_unavailable"):
            self.assertIn(code, missing)


class SchemaTests(unittest.TestCase):
    def test_requests_forbid_unknown_fields_and_control_characters(self):
        with self.assertRaises(ValidationError):
            CreatePlanRequest(therapy_episode_id="E1", status="APPROVED")
        with self.assertRaises(ValidationError):
            ObjectiveCreateRequest(description="bad\x00text", expected_row_version=1)
        with self.assertRaises(ValidationError):
            ObjectiveCreateRequest(description="   ", expected_row_version=1)
        with self.assertRaises(ValidationError):
            CreatePlanRequest(therapy_episode_id="E1'; DROP TABLE patients;--")
        with self.assertRaises(ValidationError):
            TaskCreateRequest(title="t", task_type="PRESCRIBE", expected_row_version=1)
        with self.assertRaises(ValidationError):
            TaskCreateRequest(title="t", task_type="FOLLOW_UP", source_table="patients", source_record_id="P1", expected_row_version=1)
        with self.assertRaises(ValidationError):
            TransitionRequest(action="auto_approve", expected_row_version=1)
        self.assertEqual(ObjectiveCreateRequest(description="  Mobilise daily  ", expected_row_version=1).description, "Mobilise daily")

    def test_task_update_distinguishes_omitted_from_cleared(self):
        body = TaskUpdateRequest(assigned_nurse_id=None, expected_row_version=3)
        self.assertEqual(body.model_fields_set, {"assigned_nurse_id", "expected_row_version"})

    def test_h3_mock_mode_is_local_only(self):
        base = {
            "DB_HOST": "127.0.0.1", "DB_PORT": 55432, "DB_NAME": "db", "DB_USER": "u", "DB_PASSWORD": "p",
            "PGSSLMODE": "disable", "BACKEND_HOST": "127.0.0.1", "BACKEND_PORT": 8000,
            "FRONTEND_HOST": "127.0.0.1", "FRONTEND_PORT": 5173, "CARECOMPASS_SESSION_SECRET": "s",
        }
        # database_url is pinned so an environment value from another test module cannot leak in.
        lowered = {**{k.lower(): v for k, v in base.items()}, "database_url": ""}
        self.assertEqual(Settings(_env_file=None, carecompass_h3_mode="mock", **lowered).carecompass_h3_mode, "mock")
        with self.assertRaises(ValidationError):
            Settings(_env_file=None, carecompass_h3_mode="mock", node_env="production", **lowered)


def sample_findings():
    ctx = context(
        sessions=[
            {"session_id": "S1", "therapy_episode_id": "SYN-E1", "session_status": "Scheduled", "scheduled_datetime_utc": NOW - timedelta(days=1)},
            {"session_id": "S2", "therapy_episode_id": "SYN-E1", "session_status": "Missed", "scheduled_datetime_utc": NOW - timedelta(days=2)},
        ],
        interventions=[{"intervention_id": "I9", "therapy_episode_id": "OTHER", "status": "Open", "intervention_type": "Care coordination"}],
    )
    findings, missing, _ = compute_findings(ctx, NOW)
    return findings, [m.code for m in missing]


class LLMValidationTests(unittest.TestCase):
    def setUp(self):
        self.findings, self.missing = sample_findings()
        self.valid = mock_output(self.findings, self.missing)

    def mutated(self, **changes):
        return ModelReviewOutput.model_validate({**self.valid.model_dump(), **changes})

    def test_mock_review_is_valid_and_labelled(self):
        review = mock_review(self.findings, self.missing)
        self.assertEqual(review.provider, "mock")
        self.assertIn("Not approved care-plan content", review.content_label)
        self.assertTrue(all(s.status == "suggestion_requires_human_decision" for s in review.suggestions))
        templates = [s.task_template for s in review.suggestions if s.task_template]
        self.assertTrue(templates and all(t.source_table in {"therapy_sessions", "intervention_cases"} for t in templates))

    def test_rejects_unknown_reference(self):
        themes = [dict(t) for t in self.valid.model_dump()["review_themes"]]
        themes[0]["finding_refs"] = [*themes[0]["finding_refs"], "F99"]
        with self.assertRaises(InvalidGeminiReview):
            validate_output(self.findings, self.missing, self.mutated(review_themes=themes))

    def test_rejects_unsupported_theme_and_incomplete_grouping(self):
        with self.assertRaises(InvalidGeminiReview):
            validate_output(self.findings, self.missing, self.mutated(
                review_themes=[{"theme_code": "plan_governance", "finding_refs": [f.finding_ref for f in self.findings]}]))
        with self.assertRaises(InvalidGeminiReview):
            validate_output(self.findings, self.missing, self.mutated(review_themes=self.valid.model_dump()["review_themes"][:1]))

    def test_rejects_priority_override(self):
        with self.assertRaises(InvalidGeminiReview):
            validate_output(self.findings, self.missing, self.mutated(review_order=list(reversed(self.valid.review_order))))

    def test_rejects_disallowed_or_duplicate_actions(self):
        ref = next(f.finding_ref for f in self.findings if f.code == "session_overdue")
        with self.assertRaises(InvalidGeminiReview):
            validate_output(self.findings, self.missing, self.mutated(
                suggested_actions=[{"finding_ref": ref, "action_code": "activate_approved_plan"}]))
        dup = [{"finding_ref": ref, "action_code": "verify_session_status"}] * 2
        with self.assertRaises(InvalidGeminiReview):
            validate_output(self.findings, self.missing, self.mutated(suggested_actions=dup))

    def test_rejects_invented_or_omitted_missing_information(self):
        with self.assertRaises(InvalidGeminiReview):
            validate_output(self.findings, self.missing, self.mutated(missing_information_codes=self.missing[:-1]))
        with self.assertRaises(InvalidGeminiReview):
            validate_output(self.findings, self.missing, self.mutated(
                missing_information_codes=[*self.missing, "evidence_timestamp_unavailable"]))

    def test_rejects_free_text_and_unknown_codes(self):
        with self.assertRaises(ValidationError):
            ModelReviewOutput.model_validate({**self.valid.model_dump(), "clinical_advice": "start drug X"})
        with self.assertRaises(ValidationError):
            ModelReviewOutput.model_validate({**self.valid.model_dump(),
                                              "suggested_actions": [{"finding_ref": "F1", "action_code": "prescribe_medication"}]})

    def test_payload_contains_codes_only(self):
        payload = json.dumps(_payload(self.findings, self.missing, "DRAFT"))
        for forbidden in ("SYN-P1", "S1", "S2", "I9", "Missed", "Scheduled", "Care coordination", "session S"):
            self.assertNotIn(f'"{forbidden}"', payload)
        self.assertNotIn("label", payload)
        self.assertNotIn("source_record_id", payload)

    def test_gemini_review_accepts_only_valid_structured_output(self):
        settings = SimpleNamespace(gemini_api_key="test-key", gemini_model="gemini-test")
        captured = {}

        def fake_generate(**kwargs):
            captured.update(kwargs)
            return self.valid.model_dump_json()

        with patch("app.h3.llm.generate_structured", side_effect=fake_generate):
            review = gemini_review(self.findings, self.missing, "DRAFT", settings)
        self.assertEqual(review.provider, "developer_api")
        self.assertEqual(captured["system_instruction"].count("Do not diagnose, prescribe"), 1)
        with patch("app.h3.llm.generate_structured", return_value="not json"):
            with self.assertRaises(InvalidGeminiReview):
                gemini_review(self.findings, self.missing, "DRAFT", settings)
        with patch("app.h3.llm.generate_structured", return_value=json.dumps({**self.valid.model_dump(), "review_order": []})):
            with self.assertRaises(InvalidGeminiReview):
                gemini_review(self.findings, self.missing, "DRAFT", settings)

    def test_provider_error_codes(self):
        self.assertEqual(_provider_error_code(GeminiTimedOut("x")), "timeout")
        self.assertEqual(_provider_error_code(InvalidGeminiReview("bad")), "invalid_response")
        self.assertEqual(_provider_error_code(InvalidGeminiReview("H3 review context exceeds its bounded finding limit.")), "context_limit")


class SarahDigestTests(unittest.TestCase):
    def test_digest_excludes_free_text(self):
        objective = SimpleNamespace(status="ACTIVE", description="Patient prefers morning visits")
        task = SimpleNamespace(status="OPEN", is_overdue=True, title="Call daughter about stairs")
        view = SimpleNamespace(
            agent="H3 Care Planning Agent", patient_id="SYN-P1",
            plan=SimpleNamespace(status="ACTIVE", plan_version=2, objectives=[objective], tasks=[task]),
            care_team=[1, 2], findings=[], missing_information=[],
        )
        digest = sarah_digest(view)
        self.assertEqual((digest["plan_status"], digest["open_task_count"], digest["overdue_task_count"]), ("ACTIVE", 1, 1))
        encoded = json.dumps(digest)
        self.assertNotIn("morning visits", encoded)
        self.assertNotIn("daughter", encoded)


class PolicyTests(unittest.TestCase):
    def test_policy_grants(self):
        self.assertTrue(lifecycle.has_capability(NURSE, "h3_plan_edit"))
        self.assertFalse(lifecycle.has_capability(NURSE, "h3_plan_approve"))
        self.assertTrue(lifecycle.has_capability(DOCTOR, "h3_plan_approve"))
        for cap in ("h3_read", "h3_plan_edit", "h3_task_update", "h3_plan_approve", "h3_review_summary"):
            self.assertFalse(lifecycle.has_capability(LOGISTICS, cap))
            self.assertFalse(lifecycle.has_capability({"role": "IoT Device Operator"}, cap))


class VocabularyTests(unittest.TestCase):
    """Every code vocabulary and its lookup tables must stay in sync."""

    def test_code_tables_cover_every_code_exactly(self):
        from typing import get_args

        from app.h3 import findings, llm, schemas

        finding_codes = set(get_args(schemas.FindingCode))
        self.assertEqual(set(findings.FINDING_PRIORITY), finding_codes)
        self.assertEqual(set(llm.THEMES_BY_CODE), finding_codes)
        self.assertEqual(set(llm.ACTIONS_BY_CODE), finding_codes)
        self.assertEqual(set(findings.MISSING_INFORMATION_TEXT), set(get_args(schemas.MissingInformationCode)))
        self.assertEqual(set(llm.THEME_TEXT), set(get_args(schemas.ThemeCode)))
        self.assertEqual(set(llm.ACTION_TEXT), set(get_args(schemas.ActionCode)))
        self.assertTrue(set().union(*llm.THEMES_BY_CODE.values()) <= set(get_args(schemas.ThemeCode)))
        self.assertTrue(set().union(*llm.ACTIONS_BY_CODE.values()) <= set(get_args(schemas.ActionCode)))
        self.assertEqual(set(lifecycle.PLAN_TRANSITIONS), set(get_args(schemas.PlanAction)))


if __name__ == "__main__":
    unittest.main()
