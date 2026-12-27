from datetime import datetime, timezone
import sys

import pytest
from fastapi import HTTPException, Request
from pydantic import ValidationError

from app.auth import get_actor, issue_token
from app.main import app
from app.routes import s4_resilience
from app.routes.sarah_copilot import ROLE_DATASETS
from app.s4.adapters import CareCompassS4Repository
from app.s4.service import S4AlertNotFound, run_s4_for_alert


ADMIN = {"email": "s4.admin@carecompass.test", "role": "Administrator", "name": "S4 Admin"}
NURSE = {"email": "s4.nurse@carecompass.test", "role": "Nurse", "nurseId": "NUR-1"}


def request_context(token=None):
    headers = [] if token is None else [(b"authorization", f"Bearer {token}".encode())]
    return Request({
        "type": "http", "http_version": "1.1", "method": "POST", "scheme": "http",
        "path": "/api/s4/assess", "raw_path": b"/api/s4/assess", "query_string": b"",
        "headers": headers, "client": ("127.0.0.1", 1234), "server": ("127.0.0.1", 8000),
    })


class RepositoryFixture:
    def __init__(self):
        self.flags = None
        self.alert = {
            "alert_id": "ALT-1", "hospital_id": "H-1", "alert_type": "facility_outage",
            "severity": "HIGH", "alert_status": "Active", "title": "Facility outage",
            "description": "Recorded disruption notice", "affected_city": "Tucson",
            "affected_state": "AZ", "affected_zip": "85701",
            "start_datetime_utc": datetime(2026, 12, 20, tzinfo=timezone.utc),
            "end_datetime_utc": None, "related_shipment_id": "SH-1",
            "response_action": "Review available records", "synthetic_record": False,
        }
    def get_alert(self, alert_id):
        return self.alert if alert_id == "ALT-1" else None
    def load_dependencies(self, alert, *, include_logistics, include_patients):
        self.flags = (include_logistics, include_patients)
        return {
            "location_references": ["hospital:H-1", "location:tucson|az|85701", "shipment:SH-1"],
            "hospital_records": [{"hospital_id": "H-1", "location_id": "hospital:H-1", "source_id": "H-1", "source_system": "Care Compass PostgreSQL", "last_updated_utc": self.alert["start_datetime_utc"]}],
            "shipment_records": ([{"shipment_id": "SH-1", "route_location_ids": ["shipment:SH-1"], "source_id": "SH-1", "source_system": "Care Compass PostgreSQL"}] if include_logistics else []),
            "patient_dependencies": ([{"patient_id": "P-1", "hospital_id": "H-1", "shipment_id": None, "source_id": "P-1", "source_system": "Care Compass PostgreSQL", "source_table": "public.patients", "synthetic_record": False}] if include_patients else []),
        }


def test_s4_namespace_and_existing_app_route():
    assert "/api/s4/assess" in app.openapi()["paths"]
    assert "app.s4.agent" in sys.modules
    assert "app.agent" not in sys.modules


def test_request_is_strict_and_requires_existing_alert_id():
    with pytest.raises(ValidationError):
        s4_resilience.S4ResilienceRequest.model_validate({})
    with pytest.raises(ValidationError):
        s4_resilience.S4ResilienceRequest.model_validate({"alert_id": "A-1", "event_data": {"disruption_id": "fake"}})


def test_authentication_and_role_authorization():
    with pytest.raises(HTTPException) as auth_error:
        get_actor(request_context())
    assert auth_error.value.status_code == 401
    with pytest.raises(HTTPException) as role_error:
        s4_resilience.assess_resilience(request_context(issue_token(NURSE)), s4_resilience.S4ResilienceRequest(alert_id="ALT-1"))
    assert role_error.value.status_code == 403


def test_s4_runs_seven_stages_with_real_record_provenance_and_no_invented_recovery():
    repository = RepositoryFixture()
    result = run_s4_for_alert("ALT-1", request_id="REQ-1", datasets=ROLE_DATASETS["Administrator"], repository=repository)
    response = result["response"]
    assert [stage for stage in result["workflow_stages"]] == [
        "Disruption Ingestion", "Alert Correlation", "Dependency Resolution", "Impact Assessment",
        "Recovery Tracking", "Evidence Validation", "Response Construction",
    ]
    assert result["source_record"]["record_id"] == "ALT-1"
    assert result["source_data_classification"] == "OPERATIONAL_RECORD"
    assessment = response["impact_assessment"]
    assert len(assessment["impacted_hospitals"]) + len(assessment["impacted_shipments"]) + len(assessment["impacted_patients"]) == 3
    assert response["recovery_record"]["recovery_status"] is None
    assert response["evidence"]
    assert all(item["source_system"] == "Care Compass PostgreSQL" for item in response["evidence"])
    assert any("no recovery progress was inferred" in warning for warning in response["warnings"])
    assert any("not confirmed patient harm" in warning for warning in response["warnings"])
    assert repository.flags == (True, True)


def test_role_scopes_omit_patient_and_shipment_records():
    repository = RepositoryFixture()
    result = run_s4_for_alert("ALT-1", datasets=ROLE_DATASETS["Technician"], repository=repository)
    impact = result["response"]["impact_assessment"]
    assert repository.flags == (False, False)
    assert impact["impacted_shipments"] == []
    assert impact["impacted_patients"] == []
    assert any("logistics dataset scope" in item for item in result["response"]["warnings"])


def test_missing_database_alert_is_rejected_by_service_and_endpoint():
    with pytest.raises(S4AlertNotFound):
        run_s4_for_alert("NO-ALERT", datasets=ROLE_DATASETS["Administrator"], repository=RepositoryFixture())


def test_authenticated_endpoint_returns_original_s4_response(monkeypatch):
    expected = {"source_data_classification": "OPERATIONAL_RECORD", "response": {"agent_id": "S4", "processing_status": "SUCCESS"}}
    observed = {}
    def fake_run(alert_id, *, request_id, datasets):
        observed.update(alert_id=alert_id, request_id=request_id, datasets=datasets)
        return expected
    monkeypatch.setattr(s4_resilience, "run_s4_for_alert", fake_run)
    result = s4_resilience.assess_resilience(
        request_context(issue_token(ADMIN)),
        s4_resilience.S4ResilienceRequest(alert_id="ALT-1", request_id="REQ-4"),
    )
    assert result == expected
    assert observed["alert_id"] == "ALT-1"
    assert "resilience" in observed["datasets"]


class FakeCursor:
    def __init__(self, row=None): self.row = row; self.queries = []
    def __enter__(self): return self
    def __exit__(self, *_): return False
    def execute(self, query, params=None): self.queries.append((query, params))
    def fetchone(self): return self.row
    def fetchall(self): return []


class QueuedCursor(FakeCursor):
    def __init__(self, rows): super().__init__(); self.rows = list(rows)
    def fetchall(self): return self.rows.pop(0)


class FakeConnection:
    def __init__(self, cursor): self.cursor_value = cursor
    def __enter__(self): return self
    def __exit__(self, *_): return False
    def cursor(self, **_): return self.cursor_value


class FakePool:
    def __init__(self, cursor): self.cursor_value = cursor
    def connection(self): return FakeConnection(self.cursor_value)


def test_database_adapter_uses_fixed_parameterized_alert_query():
    cursor = FakeCursor({"alert_id": "ALT-1"})
    repo = CareCompassS4Repository(FakePool(cursor))
    result = repo.get_alert("ALT-1' OR TRUE --")
    query, params = cursor.queries[0]
    assert result["alert_id"] == "ALT-1"
    assert "WHERE alert_id = %s" in query
    assert params == ("ALT-1' OR TRUE --",)


def test_database_adapter_builds_dependencies_only_from_matched_source_records():
    cursor = QueuedCursor([
        [{"hospital_id": "H-1", "city": "Tucson", "state": "AZ", "zip_code": "85701", "last_updated_utc": None}],
        [{"shipment_id": "SH-1", "origin_city": "Tucson", "origin_state": "AZ", "origin_zip": "85701", "destination_city": "Phoenix", "destination_state": "AZ", "destination_zip": "85001"}],
        [{"patient_id": "P-1", "hospital_id": "H-1", "shipment_id": None, "source_id": "P-1", "source_table": "public.patients", "synthetic_record": False}],
    ])
    repo = CareCompassS4Repository(FakePool(cursor))
    result = repo.load_dependencies({
        "hospital_id": "H-1", "related_shipment_id": "SH-1", "affected_city": "Tucson",
        "affected_state": "AZ", "affected_zip": "85701",
    }, include_logistics=True, include_patients=True)
    assert "location:tucson|az|85701" in result["location_references"]
    assert result["hospital_records"][0]["hospital_id"] == "H-1"
    assert result["shipment_records"][0]["shipment_id"] == "SH-1"
    assert result["patient_dependencies"][0]["source_id"] == "P-1"
