from __future__ import annotations

import os
import unittest
from contextlib import contextmanager
from types import SimpleNamespace
from unittest.mock import patch

with patch.dict(os.environ, {
    "DATABASE_URL": "postgresql://local:local@127.0.0.1:55432/care_compass_local",
    "DB_HOST": "127.0.0.1", "DB_PORT": "55432", "DB_NAME": "care_compass_local",
    "DB_USER": "local", "DB_PASSWORD": "local", "PGSSLMODE": "disable",
    "BACKEND_HOST": "127.0.0.1", "BACKEND_PORT": "8000",
    "FRONTEND_HOST": "127.0.0.1", "FRONTEND_PORT": "5173",
    "CARECOMPASS_SESSION_SECRET": "h2-test-session-secret",
    "CARECOMPASS_LOCAL_DATABASE_ONLY": "true", "NODE_ENV": "development",
}):
    from fastapi import HTTPException
    from pydantic import ValidationError
    from starlette.requests import Request

    from app.auth import issue_token
    from app.h2 import api as h2_api
    from app.h2.schemas import H2AssessmentRequest
    from app.h2.sources import get_medication_evidence_source
    from app.routes import sarah_h2


def request_for(actor: dict | None = None) -> Request:
    headers = []
    if actor is not None:
        headers = [(b"authorization", f"Bearer {issue_token(actor)}".encode())]
    return Request({
        "type": "http", "http_version": "1.1", "method": "POST", "scheme": "http",
        "path": "/", "raw_path": b"/", "query_string": b"", "headers": headers,
        "client": ("127.0.0.1", 12345), "server": ("127.0.0.1", 8000),
    })


class FakeCursor:
    def __init__(self):
        self.calls = []
        self.closed = False

    def execute(self, query, params=None):
        self.calls.append((str(query), params))

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.closed = True
        return False


class FakeConnection:
    def __init__(self):
        self.cursor_instance = FakeCursor()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def transaction(self):
        return self

    def cursor(self):
        return self.cursor_instance


class FakePool:
    def __init__(self):
        self.connection_instance = FakeConnection()

    @contextmanager
    def connection(self):
        yield self.connection_instance


class H2AgentTests(unittest.TestCase):
    def test_no_approved_medication_evidence_source_is_configured(self):
        self.assertIsNone(get_medication_evidence_source())
        availability = h2_api.get_availability()
        self.assertFalse(availability.assessment_available)
        self.assertIsNone(availability.clinical_conclusion)
        self.assertEqual(availability.reason_code, "medication_evidence_source_not_configured")

    def test_configured_source_without_approved_rules_stays_unavailable(self):
        with patch("app.h2.api.get_medication_evidence_source", return_value=object()):
            availability = h2_api.get_availability()
        self.assertEqual(availability.evidence_source_status, "configured")
        self.assertEqual(availability.reason_code, "h2_assessment_policy_not_approved")
        self.assertFalse(availability.assessment_available)
        self.assertIsNone(availability.clinical_conclusion)

    def test_status_allows_only_head_nurse_nurse_and_doctor(self):
        for role, claims in (
            ("Head Nurse", {"employeeId": "NUR0001"}),
            ("Nurse", {"nurseId": "NUR-TEST"}),
            ("Doctor", {"employeeId": "DOC-TEST"}),
        ):
            with self.subTest(role=role):
                result = h2_api.status(request_for({"role": role, **claims}))
                self.assertEqual(result.status, "unavailable")
                self.assertFalse(result.assessment_available)
                self.assertIsNone(result.clinical_conclusion)

    def test_missing_authentication_and_unknown_roles_are_denied(self):
        with self.assertRaises(HTTPException) as missing:
            h2_api.status(request_for())
        self.assertEqual(missing.exception.status_code, 401)
        with self.assertRaises(HTTPException) as denied:
            h2_api.status(request_for({"role": "Logistics Manager", "employeeId": "LOG-1"}))
        self.assertEqual(denied.exception.status_code, 403)

    def test_request_schema_rejects_client_evidence_and_extra_fields(self):
        with self.assertRaises(ValidationError):
            H2AssessmentRequest.model_validate({"patient_id": "P-1", "evidence": [{"claim": "taken"}]})
        with self.assertRaises(ValidationError):
            H2AssessmentRequest.model_validate({"patient_id": " "})

    def test_assessment_fails_closed_and_audits_no_patient_or_medication_data(self):
        pool = FakePool()
        patient_id = "SYN-UNASSIGNED-PATIENT"
        actor = {"role": "Nurse", "nurseId": "NUR-TEST"}
        with patch("app.h2.api.get_db_pool", return_value=pool):
            with self.assertRaises(HTTPException) as caught:
                h2_api.create_assessment(H2AssessmentRequest(patient_id=patient_id), request_for(actor))

        self.assertEqual(caught.exception.status_code, 503)
        detail = caught.exception.detail
        self.assertEqual(detail["code"], "medication_evidence_source_not_configured")
        self.assertFalse(detail["assessment_performed"])
        self.assertIsNone(detail["adherence_conclusion"])
        cursor = pool.connection_instance.cursor_instance
        self.assertEqual(len(cursor.calls), 1)
        query, params = cursor.calls[0]
        self.assertIn("INSERT INTO public.audit_log", query)
        self.assertNotIn("SELECT", query.upper())
        self.assertNotIn(patient_id, repr(params))
        self.assertIn("H2_ASSESSMENT_BLOCKED", repr(params))
        self.assertTrue(cursor.closed)

    def test_unauthorized_assessment_is_denied_before_database_or_audit(self):
        with patch("app.h2.api.get_db_pool", side_effect=AssertionError("database must not be queried")):
            with self.assertRaises(HTTPException) as caught:
                h2_api.create_assessment(
                    H2AssessmentRequest(patient_id="P-1"),
                    request_for({"role": "Technician", "employeeId": "TECH-1"}),
                )
        self.assertEqual(caught.exception.status_code, 403)

    def test_audit_failure_is_not_reported_as_an_assessment_result(self):
        with patch("app.h2.api.get_db_pool", side_effect=RuntimeError("database unavailable")):
            with self.assertRaises(HTTPException) as caught:
                h2_api.create_assessment(
                    H2AssessmentRequest(patient_id="P-1"),
                    request_for({"role": "Doctor", "employeeId": "DOC-1"}),
                )
        self.assertEqual(caught.exception.status_code, 503)
        self.assertEqual(caught.exception.detail["code"], "h2_audit_unavailable")
        self.assertIsNone(caught.exception.detail["adherence_conclusion"])

    def test_sarah_status_returns_h2_envelope_for_authorized_roles(self):
        result = sarah_h2.status(request_for({"role": "Doctor", "employeeId": "DOC-2"}))
        self.assertEqual(result["orchestrator"], "sarah")
        self.assertEqual(result["routed_agent"], "H2 Adherence Agent")
        self.assertIsNone(result["clinical_conclusion"])
        self.assertFalse(result["assessment_available"])

    def test_sarah_assessment_dispatch_remains_explicitly_unavailable(self):
        pool = FakePool()
        with patch("app.h2.api.get_db_pool", return_value=pool):
            with self.assertRaises(HTTPException) as caught:
                sarah_h2.assessment(
                    H2AssessmentRequest(patient_id="SYN-SARAH-PATIENT"),
                    request_for({"role": "Head Nurse", "employeeId": "NUR0001"}),
                )
        self.assertEqual(caught.exception.status_code, 503)
        self.assertFalse(caught.exception.detail["assessment_performed"])
        self.assertIsNone(caught.exception.detail["adherence_conclusion"])

    def test_sarah_status_and_assessment_are_role_gated(self):
        actor = {"role": "Auditor", "employeeId": "AUD-1"}
        with self.assertRaises(HTTPException) as status_error:
            sarah_h2.status(request_for(actor))
        with self.assertRaises(HTTPException) as assessment_error:
            sarah_h2.assessment(H2AssessmentRequest(patient_id="P-1"), request_for(actor))
        self.assertEqual(status_error.exception.status_code, 403)
        self.assertEqual(assessment_error.exception.status_code, 403)

    def test_existing_application_registers_h2_routes_and_503_contract(self):
        from app.main import app

        paths = app.openapi()["paths"]
        self.assertIn("/api/h2/status", paths)
        self.assertIn("/api/h2/assessments", paths)
        self.assertIn("/api/sarah/copilot/adherence/status", paths)
        self.assertIn("/api/sarah/copilot/adherence/assessments", paths)
        self.assertIn("503", paths["/api/h2/assessments"]["post"]["responses"])
        self.assertNotIn("200", paths["/api/h2/assessments"]["post"]["responses"])


if __name__ == "__main__":
    unittest.main()
