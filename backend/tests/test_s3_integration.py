import sys

import pytest
from fastapi import HTTPException, Request
from pydantic import ValidationError

from app.auth import get_actor, issue_token
from app.main import app
from app.routes import s3_geospatial
from app.routes.sarah_copilot import ROLE_DATASETS
from app.s3.adapters import CareCompassGeoDatabase, configured_maps_client
from app.s3.service import process_geospatial_context
from app.s3.tools.audit_tools import AuditMcpClient
from app.s3.tools.map_tools import MapsMcpClient


ADMIN = {"email": "s3.operator@carecompass.test", "role": "Administrator", "name": "S3 Operator"}
NURSE = {"email": "s3.nurse@carecompass.test", "role": "Nurse", "nurseId": "NUR-1"}


def request_context(token=None):
    headers = [] if token is None else [(b"authorization", f"Bearer {token}".encode())]
    return Request({
        "type": "http", "http_version": "1.1", "method": "POST",
        "scheme": "http", "path": "/api/s3/geospatial-context", "raw_path": b"/api/s3/geospatial-context",
        "query_string": b"", "headers": headers, "client": ("127.0.0.1", 1234), "server": ("127.0.0.1", 8000),
    })


def test_s3_is_namespaced_and_registered_on_existing_app():
    assert "/api/s3/geospatial-context" in app.openapi()["paths"]
    assert "models.shared_state" not in sys.modules
    assert "tools.map_tools" not in sys.modules


def test_input_requires_device_or_hospital_and_rejects_frontend_coordinates():
    with pytest.raises(ValidationError):
        s3_geospatial.S3GeospatialRequest.model_validate({})
    with pytest.raises(ValidationError):
        s3_geospatial.S3GeospatialRequest.model_validate({"hospital_id": "H-1", "latitude": 32.0, "longitude": -110.0})


def test_authentication_required():
    with pytest.raises(HTTPException) as caught:
        get_actor(request_context())
    assert caught.value.status_code == 401


class ScopedRouteDb:
    def __init__(self, permitted_scopes=None, device_hospital="H-1", device_found=True, hospital_found=True):
        self.permitted_scopes = set(permitted_scopes or ())
        self.device_hospital = device_hospital
        self.device_found = device_found
        self.hospital_found = hospital_found
        self.denied_datasets = set()

    async def get_entity(self, table, entity_id):
        if table == "medical_devices":
            return {"found": self.device_found, "data": {"device_id": entity_id, "hospital_id": self.device_hospital}}
        return {"found": self.hospital_found, "data": {"hospital_id": entity_id}}


def principal_for(role):
    actor = {"email": f"{role.lower().replace(' ', '.')}@carecompass.test", "role": role}
    if role == "Nurse":
        actor["nurseId"] = "NUR-1"
    return actor


@pytest.mark.anyio
@pytest.mark.parametrize("role", sorted(ROLE_DATASETS))
async def test_hospital_access_follows_existing_facilities_allowlist(monkeypatch, role):
    processed = []
    monkeypatch.setattr(s3_geospatial, "CareCompassGeoDatabase", lambda **kwargs: ScopedRouteDb(kwargs.get("permitted_scopes")))
    async def process(**kwargs):
        processed.append(kwargs)
        return {"status": "COMPLETE", "is_synthetic": True}
    monkeypatch.setattr(s3_geospatial, "process_geospatial_context", process)
    allowed = "facilities" in ROLE_DATASETS[role]
    request = request_context(issue_token(principal_for(role)))
    body = s3_geospatial.S3GeospatialRequest(hospital_id="H-1")
    if allowed:
        result = await s3_geospatial.geospatial_context(request, body)
        assert result["status"] == "COMPLETE"
        assert processed[-1]["db"].permitted_scopes == ROLE_DATASETS[role]
    else:
        with pytest.raises(HTTPException) as caught:
            await s3_geospatial.geospatial_context(request, body)
        assert caught.value.status_code == 403
        assert not processed


@pytest.mark.anyio
@pytest.mark.parametrize("role", sorted(ROLE_DATASETS))
async def test_device_access_requires_existing_devices_and_facilities_scopes(monkeypatch, role):
    processed = []
    monkeypatch.setattr(s3_geospatial, "CareCompassGeoDatabase", lambda **kwargs: ScopedRouteDb(kwargs.get("permitted_scopes")))
    async def process(**kwargs):
        processed.append(kwargs)
        return {"status": "COMPLETE", "is_synthetic": True}
    monkeypatch.setattr(s3_geospatial, "process_geospatial_context", process)
    allowed = {"devices", "facilities"}.issubset(ROLE_DATASETS[role])
    request = request_context(issue_token(principal_for(role)))
    body = s3_geospatial.S3GeospatialRequest(device_id="D-1")
    if allowed:
        result = await s3_geospatial.geospatial_context(request, body)
        assert result["status"] == "COMPLETE"
        assert processed[-1]["db"].permitted_scopes == ROLE_DATASETS[role]
    else:
        with pytest.raises(HTTPException) as caught:
            await s3_geospatial.geospatial_context(request, body)
        assert caught.value.status_code == 403
        assert not processed


@pytest.mark.anyio
async def test_valid_request_uses_authenticated_route_and_real_service_contract(monkeypatch):
    monkeypatch.setattr(s3_geospatial, "CareCompassGeoDatabase", lambda **kwargs: ScopedRouteDb(kwargs.get("permitted_scopes")))
    async def fake_process(**kwargs):
        assert kwargs["device_id"] == "D-1"
        return {"status": "COMPLETE", "routing_status": "FALLBACK", "routing_provider": "controlled_mock_gis", "is_synthetic": True, "geo_context": {"distance_km": 8.2, "eta_min": 14.1, "data_quality_flags": []}}
    monkeypatch.setattr(s3_geospatial, "process_geospatial_context", fake_process)
    result = await s3_geospatial.geospatial_context(
        request_context(issue_token(ADMIN)), s3_geospatial.S3GeospatialRequest(device_id="D-1"),
    )
    assert result["routing_status"] == "FALLBACK"
    assert result["is_synthetic"] is True


@pytest.mark.anyio
async def test_mismatched_device_and_hospital_are_rejected_without_processing(monkeypatch):
    class Db(ScopedRouteDb):
        async def get_entity(self, table, entity_id):
            return {"found": True, "data": {"hospital_id": "H-1"}}
    async def should_not_process(**_kwargs):
        pytest.fail("Mismatched context must not run S3.")
    monkeypatch.setattr(s3_geospatial, "CareCompassGeoDatabase", lambda **kwargs: Db(kwargs.get("permitted_scopes")))
    monkeypatch.setattr(s3_geospatial, "process_geospatial_context", should_not_process)
    with pytest.raises(HTTPException) as caught:
        await s3_geospatial.geospatial_context(
            request_context(issue_token(ADMIN)),
            s3_geospatial.S3GeospatialRequest(device_id="D-1", hospital_id="H-2"),
        )
    assert caught.value.status_code == 422


@pytest.mark.anyio
async def test_missing_device_hospital_ownership_fails_closed(monkeypatch):
    monkeypatch.setattr(s3_geospatial, "CareCompassGeoDatabase", lambda **kwargs: ScopedRouteDb(kwargs.get("permitted_scopes"), device_hospital=None))
    async def should_not_process(**_kwargs):
        pytest.fail("S3 must not run without an established hospital association.")
    monkeypatch.setattr(s3_geospatial, "process_geospatial_context", should_not_process)
    with pytest.raises(HTTPException) as caught:
        await s3_geospatial.geospatial_context(request_context(issue_token(ADMIN)), s3_geospatial.S3GeospatialRequest(device_id="D-1"))
    assert caught.value.status_code == 403


@pytest.mark.anyio
@pytest.mark.parametrize("body", [
    s3_geospatial.S3GeospatialRequest(device_id="D-MISSING"),
    s3_geospatial.S3GeospatialRequest(hospital_id="H-MISSING"),
])
async def test_missing_requested_record_is_not_processed(monkeypatch, body):
    monkeypatch.setattr(s3_geospatial, "CareCompassGeoDatabase", lambda **kwargs: ScopedRouteDb(kwargs.get("permitted_scopes"), device_found=False, hospital_found=False))
    async def should_not_process(**_kwargs):
        pytest.fail("S3 must not run when the requested record is absent.")
    monkeypatch.setattr(s3_geospatial, "process_geospatial_context", should_not_process)
    with pytest.raises(HTTPException) as caught:
        await s3_geospatial.geospatial_context(request_context(issue_token(ADMIN)), body)
    assert caught.value.status_code == 404


def test_source_agent_uses_db_location_ranks_resources_and_returns_exposure():
    class Db:
        used_default_alert_radius = False
        async def get_entity(self, table, entity_id):
            if table == "medical_devices":
                return {"found": True, "data": {"device_id": entity_id, "hospital_id": "H-1", "latitude": None, "longitude": None}}
            return {"found": True, "data": {"hospital_id": entity_id, "latitude": 32.2226, "longitude": -110.9747, "city": "Tucson", "region": "AZ-South"}}
        async def query_readonly(self, table, filters):
            if table == "technician_master":
                return {"data": [
                    {"technician_id": "T-FAR", "name": "Far Tech", "skills": [], "active_status": True, "base_latitude": 33.4484, "base_longitude": -112.0740},
                    {"technician_id": "T-NEAR", "name": "Near Tech", "skills": [], "active_status": True, "base_latitude": 32.2500, "base_longitude": -110.9500},
                ]}
            if table == "resilience_alerts":
                return {"data": [{"alert_id": "A-1", "status": "ACTIVE", "severity": "HIGH", "event_type": "STORM", "latitude": 32.2200, "longitude": -110.9700}]}
            return {"data": []}
    result = pytest.importorskip("asyncio").run(process_geospatial_context(
        device_id="D-1", db=Db(), maps=MapsMcpClient(mode="mock"), audit=AuditMcpClient(),
    ))
    geo = result["geo_context"]
    assert geo["asset_location"]["resolution_level"] == "hospital_fallback"
    assert geo["candidate_resources"][0]["resource_id"] == "T-NEAR"
    assert geo["candidate_resources"][0]["is_synthetic"] is True
    assert geo["exposure"]["level"] == "HIGH"
    assert any("checking hospital" in flag for flag in geo["data_quality_flags"])


class FakeCursor:
    def __init__(self, row): self.row = row; self.query = None; self.params = None
    def __enter__(self): return self
    def __exit__(self, *_): return False
    def execute(self, query, params=None): self.query, self.params = query, params
    def fetchone(self): return self.row
    def fetchall(self): return [self.row] if self.row else []


class FakeConnection:
    def __init__(self, cursor): self._cursor = cursor
    def __enter__(self): return self
    def __exit__(self, *_): return False
    def cursor(self, **_): return self._cursor


class FakePool:
    def __init__(self, cursor): self._cursor = cursor
    def connection(self): return FakeConnection(self._cursor)


def test_host_database_adapter_uses_fixed_parameterized_read():
    cursor = FakeCursor({"hospital_id": "H-1", "latitude": 32.0, "longitude": -110.0})
    db = CareCompassGeoDatabase(FakePool(cursor), permitted_scopes={"facilities"})
    import asyncio
    result = asyncio.run(db.get_entity("hospitals", "H-1' OR TRUE --"))
    assert result["found"] is True
    assert "WHERE hospital_id = %s" in cursor.query
    assert cursor.params == ("H-1' OR TRUE --",)


def test_host_database_adapter_maps_actual_technician_and_alert_fields():
    import asyncio
    tech_db = CareCompassGeoDatabase(FakePool(FakeCursor({
        "technician_id": "T-1", "name": "Tech", "specialization": "Ventilator", "availability": "Available",
    })), permitted_scopes={"maintenance"})
    tech = asyncio.run(tech_db.query_readonly("technician_master", {}))["data"][0]
    assert tech["active_status"] is True
    assert tech["skills"] == ["Ventilator"]
    alert_db = CareCompassGeoDatabase(FakePool(FakeCursor({
        "alert_id": "A-1", "alert_status": "Active", "latitude": 32.0, "longitude": -110.0,
    })), permitted_scopes={"resilience"})
    alert = asyncio.run(alert_db.query_readonly("resilience_alerts", {}))["data"][0]
    assert alert["status"] == "ACTIVE"
    assert alert_db.used_default_alert_radius is True


def test_host_adapter_denies_unscoped_reads_without_running_query():
    cursor = FakeCursor({"technician_id": "T-1"})
    db = CareCompassGeoDatabase(FakePool(cursor), permitted_scopes={"facilities"})
    import asyncio
    result = asyncio.run(db.query_readonly("technician_master", {}))
    assert result == {"status": "DENIED", "count": 0, "data": []}
    assert cursor.query is None
    assert db.denied_datasets == {"maintenance"}


def test_host_adapter_denies_unscoped_entity_reads():
    import asyncio
    db = CareCompassGeoDatabase(FakePool(FakeCursor({"hospital_id": "H-1"})))
    with pytest.raises(PermissionError):
        asyncio.run(db.get_entity("hospitals", "H-1"))


def test_maps_default_is_source_documented_synthetic_fallback(monkeypatch):
    monkeypatch.delenv("CARECOMPASS_S3_ROUTING_MODE", raising=False)
    client = configured_maps_client()
    assert client.mode == "mock"
