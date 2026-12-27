from __future__ import annotations

import json
import os
from contextlib import contextmanager
from decimal import Decimal
from unittest.mock import patch

with patch.dict(os.environ, {
    "DATABASE_URL": "postgresql://local:local@127.0.0.1:55432/care_compass_local",
    "DB_HOST": "127.0.0.1", "DB_PORT": "55432", "DB_NAME": "care_compass_local",
    "DB_USER": "local", "DB_PASSWORD": "local", "PGSSLMODE": "disable",
    "BACKEND_HOST": "127.0.0.1", "BACKEND_PORT": "8000",
    "FRONTEND_HOST": "127.0.0.1", "FRONTEND_PORT": "5173",
    "CARECOMPASS_SESSION_SECRET": "h4-test-session-secret", "CARECOMPASS_LOCAL_DATABASE_ONLY": "true",
    "NODE_ENV": "development",
}):
    import pytest
    from fastapi import HTTPException
    from starlette.requests import Request

    from app.auth import issue_token
    from app.h4 import api
    from app.main import app as host_app


def actor(role="Doctor", **extra):
    return {"role": role, "name": "Test Actor", "employeeId": "TEST-1", **extra}


class Cursor:
    def __init__(self, rows):
        self.rows = list(rows)
        self.calls = []

    def __enter__(self): return self
    def __exit__(self, *_): return False

    def execute(self, query, params=None): self.calls.append((str(query), params))
    def fetchone(self): return self.rows.pop(0) if self.rows else None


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


def request(token=None):
    headers = [] if token is None else [(b"authorization", f"Bearer {token}".encode())]
    return Request({"type": "http", "http_version": "1.1", "method": "POST", "scheme": "http",
                    "path": "/api/v1/agents/h4/eligibility-check", "raw_path": b"/api/v1/agents/h4/eligibility-check",
                    "query_string": b"", "headers": headers, "client": ("127.0.0.1", 1), "server": ("127.0.0.1", 8000)})


def patient():
    return {"patient_id": "PAT-1", "encounter_type": "home-care", "assigned_nurse_id": "N-1",
            "age": 52, "sex_at_birth": "female", "acuity_level": "moderate", "risk_score": Decimal("0.7"),
            "readmission_risk_30d": Decimal("0.2"), "discharge_status": "active"}


def test_endpoint_is_registered_and_requires_bearer_session():
    assert "/api/v1/agents/h4/eligibility-check" in host_app.openapi()["paths"]
    with pytest.raises(HTTPException) as caught:
        api.check_eligibility(api.EligibilityCheckRequest(action_types=["x"]), request())
    assert caught.value.status_code == 401


def test_empty_policy_returns_needs_review_and_audits_result(monkeypatch):
    cursor = Cursor([patient(), {"care_plan_tier": "tier-1"}])
    monkeypatch.setattr(api, "get_db_pool", lambda: Pool(cursor))
    result = api.check_eligibility_for_actor(
        api.EligibilityCheckRequest(patient_id="PAT-1", therapy_episode_id="EP-1", action_types=["schedule"]),
        actor(),
    )
    assert result.decision == "needs_review"
    assert result.permitted_actions == []
    assert result.policy_version is None
    assert "POLICY_REGISTRY_EMPTY" in result.reason_codes
    assert cursor.calls[-1][0].lstrip().startswith("INSERT INTO public.audit_log")
    assert "needs_review" in cursor.calls[-1][1][5]


def test_episode_ownership_is_bound_to_patient_and_mismatch_fails_closed(monkeypatch):
    cursor = Cursor([patient(), None])
    monkeypatch.setattr(api, "get_db_pool", lambda: Pool(cursor))
    result = api.check_eligibility_for_actor(
        api.EligibilityCheckRequest(patient_id="PAT-1", therapy_episode_id="EP-OTHER", action_types=["schedule"]),
        actor(),
    )
    assert result.decision == "needs_review"
    assert "CARE_PLAN_EPISODE_NOT_FOUND" in result.reason_codes
    assert cursor.calls[1][1] == ("EP-OTHER", "PAT-1")


def test_nurse_patient_lookup_is_assignment_scoped_and_parameterized(monkeypatch):
    cursor = Cursor([None])
    monkeypatch.setattr(api, "get_db_pool", lambda: Pool(cursor))
    result = api.check_eligibility_for_actor(
        api.EligibilityCheckRequest(patient_id="PAT-OUTSIDE", therapy_episode_id="EP-1", action_types=["schedule"]),
        actor("Nurse", nurseId="N-1"),
    )
    query, params = cursor.calls[0]
    assert "nurse_patient_assignment" in query and "%s" in query
    assert params == ("PAT-OUTSIDE", "N-1", "N-1")
    assert "PATIENT_NOT_FOUND" in result.reason_codes
    assert result.permitted_actions == []


def test_unapproved_role_is_denied_before_database_access(monkeypatch):
    monkeypatch.setattr(api, "get_db_pool", lambda: pytest.fail("unauthorized role reached database"))
    with pytest.raises(HTTPException) as caught:
        api.check_eligibility_for_actor(api.EligibilityCheckRequest(action_types=["schedule"]), actor("Logistics Manager"))
    assert caught.value.status_code == 403


def test_client_context_cannot_override_database_values(monkeypatch):
    cursor = Cursor([patient(), {"care_plan_tier": "tier-1"}])
    monkeypatch.setattr(api, "get_db_pool", lambda: Pool(cursor))
    result = api.check_eligibility_for_actor(
        api.EligibilityCheckRequest(patient_id="PAT-1", therapy_episode_id="EP-1", action_types=["schedule"], patient_context={"risk_score": 0.99}),
        actor(),
    )
    assert "POLICY_CONTEXT_INVALID" in result.reason_codes
    assert result.permitted_actions == []

