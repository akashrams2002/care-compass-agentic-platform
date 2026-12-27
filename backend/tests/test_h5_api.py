from __future__ import annotations

import os
from contextlib import contextmanager
from datetime import datetime, timezone
from unittest.mock import patch

with patch.dict(os.environ, {
    "DATABASE_URL": "postgresql://local:local@127.0.0.1:55432/care_compass_local",
    "DB_HOST": "127.0.0.1", "DB_PORT": "55432", "DB_NAME": "care_compass_local",
    "DB_USER": "local", "DB_PASSWORD": "local", "PGSSLMODE": "disable",
    "BACKEND_HOST": "127.0.0.1", "BACKEND_PORT": "8000", "FRONTEND_HOST": "127.0.0.1",
    "FRONTEND_PORT": "5173", "CARECOMPASS_SESSION_SECRET": "h5-api-test-session-secret",
    "CARECOMPASS_LOCAL_DATABASE_ONLY": "true", "NODE_ENV": "development",
}):
    import pytest
    from fastapi import HTTPException
    from starlette.requests import Request

    from app.auth import issue_token
    from app.h4.eligibility import EligibilityAssessment
    from app.h5 import api
    from app.main import app as host_app


ACTOR = {"role": "Doctor", "name": "Test Doctor", "employeeId": "DOC-1"}


def eligibility(decision="needs_review", permitted=None, reasons=None):
    actions = permitted or []
    return EligibilityAssessment(
        evaluation_id="EVAL-1", evaluated_at_utc=datetime(2026, 12, 22, tzinfo=timezone.utc),
        patient_id="PAT-1", care_plan_tier="tier-1", encounter_type="home-care", decision=decision,
        permitted_actions=actions, restricted_actions=[], escalation_required_actions=[],
        action_results=[], reason_codes=reasons or [], policy_reference=None, policy_version=None,
        escalation_required=decision in {"needs_review", "escalation_required"},
    )


def care_view(context=None):
    context = context or {
        "h1_risk": {"status": "available", "source": "H1"},
        "h2_adherence": {"status": "unavailable", "assessment_available": False, "message": "No source"},
        "h6_care_team": {"status": "available", "active_assignment_count": 1},
    }
    return type("View", (), {"patient_id": "PAT-1", "persistence_available": False,
                              "agent_context": type("Context", (), context)()})()


class Cursor:
    def __init__(self, rows=None): self.rows = list(rows or []); self.calls = []
    def __enter__(self): return self
    def __exit__(self, *_): return False
    def execute(self, query, params=None): self.calls.append((str(query), params))
    def fetchall(self): return self.rows


class Connection:
    def __init__(self, cursor): self.cur = cursor
    def __enter__(self): return self
    def __exit__(self, *_): return False
    def transaction(self): return self
    def cursor(self, **_): return self.cur


class Pool:
    def __init__(self, cursor): self.conn = Connection(cursor)
    @contextmanager
    def connection(self): yield self.conn


def body(**overrides):
    return api.CoordinationRequest(patient_id="PAT-1", therapy_episode_id="EP-1",
        candidate_action_types=["schedule_follow_up"], rationale="Coordinate recorded follow-up.", **overrides)


def request(token=None):
    headers = [] if token is None else [(b"authorization", f"Bearer {token}".encode())]
    return Request({"type": "http", "http_version": "1.1", "method": "POST", "scheme": "http",
                    "path": "/api/v1/agents/h5/coordinate", "raw_path": b"/api/v1/agents/h5/coordinate",
                    "query_string": b"", "headers": headers, "client": ("127.0.0.1", 1), "server": ("127.0.0.1", 8000)})


def setup(monkeypatch, assessment, *, rows=None, view=None):
    cursor = Cursor(rows)
    monkeypatch.setattr(api, "get_care_plan", lambda actor, patient_id: view or care_view())
    monkeypatch.setattr(api, "check_eligibility_for_actor", lambda request, actor: assessment)
    monkeypatch.setattr(api, "get_db_pool", lambda: Pool(cursor))
    return cursor


def test_h5_endpoint_registered_and_authentication_required():
    assert "/api/v1/agents/h5/coordinate" in host_app.openapi()["paths"]
    with pytest.raises(HTTPException) as caught:
        api.coordinate_care(body(), request())
    assert caught.value.status_code == 401


def test_needs_review_from_h4_blocks_proposal_and_preserves_context(monkeypatch):
    cursor = setup(monkeypatch, eligibility(reasons=["POLICY_REGISTRY_EMPTY"]))
    result = api.coordinate_for_actor(body(evidence_ids=["EV-1"]), ACTOR)
    assert result.status == "needs_review"
    assert result.recommended_action_type is None
    assert result.task_created is False
    assert result.evidence_status == "caller_supplied_unverified"
    assert result.context_status["h1"] == "available"
    assert result.context_status["h2"] == "unavailable"
    assert result.context_status["h6_active_assignment_count"] == 1
    assert len(cursor.calls) == 1 and "INSERT INTO public.audit_log" in cursor.calls[0][0]


def test_h4_restricted_and_escalation_decisions_are_not_overridden(monkeypatch):
    restricted = setup(monkeypatch, eligibility("restricted", reasons=["RULE_RESTRICTED"]))
    result = api.coordinate_for_actor(body(), ACTOR)
    assert result.status == "no_permitted_action"
    assert result.recommended_action_type is None and result.task_created is False
    escalated = setup(monkeypatch, eligibility("escalation_required", reasons=["RULE_ESCALATION"]))
    result = api.coordinate_for_actor(body(), ACTOR)
    assert result.status == "escalation_required"
    assert result.recommended_action_type is None and result.task_created is False


def test_existing_open_intervention_prevents_duplicate_and_is_audited(monkeypatch):
    cursor = setup(monkeypatch, eligibility("permitted", ["schedule_follow_up"]),
                   rows=[{"intervention_id": "INT-1", "intervention_type": "Schedule_Follow_Up", "status": "ACTIVE"}])
    result = api.coordinate_for_actor(body(), ACTOR)
    assert result.status == "existing_intervention"
    assert result.existing_intervention_id == "INT-1"
    assert result.task_created is False
    assert "WHERE patient_id=%s AND therapy_episode_id=%s" in cursor.calls[0][0]
    assert cursor.calls[0][1] == ("PAT-1", "EP-1")
    assert "INSERT INTO public.audit_log" in cursor.calls[-1][0]
    assert all("INSERT INTO public.intervention_cases" not in query for query, _ in cursor.calls)


def test_no_duplicate_returns_proposal_only_without_c5_gateway(monkeypatch):
    cursor = setup(monkeypatch, eligibility("permitted", ["schedule_follow_up"]))
    result = api.coordinate_for_actor(body(), ACTOR)
    assert result.status == "authorization_pending"
    assert result.approval_status == "unavailable"
    assert result.task_created is False
    assert "no C5 approval/task-creation gateway is configured" in result.next_step
    assert all("INSERT INTO public.intervention_cases" not in query for query, _ in cursor.calls)


def test_missing_h3_context_blocks_before_h4(monkeypatch):
    cursor = Cursor()
    monkeypatch.setattr(api, "get_db_pool", lambda: Pool(cursor))
    monkeypatch.setattr(api, "get_care_plan", lambda actor, patient_id: type("View", (), {"patient_id": patient_id, "agent_context": None})())
    monkeypatch.setattr(api, "check_eligibility_for_actor", lambda *_: pytest.fail("H4 must not run without H3 context"))
    with pytest.raises(HTTPException) as caught:
        api.coordinate_for_actor(body(), ACTOR)
    assert caught.value.status_code == 503


def test_missing_h6_assignment_contract_blocks_before_h4(monkeypatch):
    cursor = Cursor()
    monkeypatch.setattr(api, "get_db_pool", lambda: Pool(cursor))
    incomplete_view = care_view({
        "h1_risk": {"status": "available"},
        "h2_adherence": {"status": "unavailable", "assessment_available": False},
    })
    monkeypatch.setattr(api, "get_care_plan", lambda actor, patient_id: incomplete_view)
    monkeypatch.setattr(api, "check_eligibility_for_actor", lambda *_: pytest.fail("H4 must not run without H6 context contract"))
    with pytest.raises(HTTPException) as caught:
        api.coordinate_for_actor(body(), ACTOR)
    assert caught.value.status_code == 503


def test_role_denied_before_h3_or_h4(monkeypatch):
    monkeypatch.setattr(api, "get_care_plan", lambda *_: pytest.fail("H3 must not run for unauthorized role"))
    monkeypatch.setattr(api, "check_eligibility_for_actor", lambda *_: pytest.fail("H4 must not run for unauthorized role"))
    with pytest.raises(HTTPException) as caught:
        api.coordinate_for_actor(body(), {"role": "Unknown"})
    assert caught.value.status_code == 403

