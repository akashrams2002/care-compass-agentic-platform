from __future__ import annotations

import os
from unittest.mock import patch

with patch.dict(os.environ, {
    "DATABASE_URL": "postgresql://local:local@127.0.0.1:55432/care_compass_local",
    "DB_HOST": "127.0.0.1", "DB_PORT": "55432", "DB_NAME": "care_compass_local",
    "DB_USER": "local", "DB_PASSWORD": "local", "PGSSLMODE": "disable",
    "BACKEND_HOST": "127.0.0.1", "BACKEND_PORT": "8000",
    "FRONTEND_HOST": "127.0.0.1", "FRONTEND_PORT": "5173",
    "CARECOMPASS_SESSION_SECRET": "h3-integration-test-session-secret",
    "CARECOMPASS_LOCAL_DATABASE_ONLY": "true", "NODE_ENV": "development",
}):
    import pytest
    from fastapi import HTTPException
    from starlette.requests import Request

    from app.auth import issue_token
    from app.h3.context import assert_patient_access
    from app.h3.lifecycle import CAP_APPROVE, CAP_EDIT, has_capability
    from app.h3.permissions import readable_tables
    from app.routes.sarah_h3 import router as sarah_router
    from app.h3.api import router as h3_router, status_route


def request(actor=None):
    headers = [] if actor is None else [(b"authorization", f"Bearer {issue_token(actor)}".encode())]
    return Request({"type": "http", "http_version": "1.1", "method": "GET", "scheme": "http",
                    "path": "/api/h3/status", "raw_path": b"/api/h3/status", "query_string": b"",
                    "headers": headers, "client": ("127.0.0.1", 1), "server": ("127.0.0.1", 8000)})


class Cursor:
    def __init__(self, result=None):
        self.result = result
        self.queries = []

    def execute(self, query, params=None):
        self.queries.append((str(query), params))

    def fetchone(self):
        return self.result


def test_h3_routers_are_registered_under_existing_prefixes():
    assert any(route.path == "/api/h3/patients/{patient_id}/care-plans" for route in h3_router.routes)
    assert any(route.path == "/api/sarah/copilot/care-planning/patients/{patient_id}" for route in sarah_router.routes)


def test_h3_authentication_and_role_capabilities_fail_closed():
    with pytest.raises(HTTPException) as unauthenticated:
        status_route(request())
    assert unauthenticated.value.status_code == 401
    unknown = {"role": "Logistics Manager", "employeeId": "L1"}
    assert not has_capability(unknown, "h3_read")
    assert readable_tables(unknown, ["patients", "therapy_episodes"]) == []
    assert has_capability({"role": "Doctor"}, CAP_APPROVE)
    assert has_capability({"role": "Nurse"}, CAP_EDIT)
    assert not has_capability({"role": "Nurse"}, CAP_APPROVE)


def test_nurse_patient_scope_is_parameterized_and_assignment_bound():
    actor = {"role": "Nurse", "nurseId": "N-42"}
    cursor = Cursor()
    with pytest.raises(HTTPException) as denied:
        assert_patient_access(cursor, actor, "PAT-9")
    assert denied.value.status_code == 404
    query, params = cursor.queries[-1]
    assert "EXISTS" in query and "nurse_patient_assignment" in query
    assert params == ("PAT-9", "N-42", "N-42")
    assert "%s" in query


def test_nurse_without_authenticated_nurse_identity_is_denied_before_query():
    cursor = Cursor()
    with pytest.raises(HTTPException) as denied:
        assert_patient_access(cursor, {"role": "Nurse"}, "PAT-9")
    assert denied.value.status_code == 403
    assert cursor.queries == []
