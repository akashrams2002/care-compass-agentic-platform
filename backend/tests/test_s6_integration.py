from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import HTTPException, Request
from pydantic import ValidationError

from app.main import app
from app.routes import s6_recall
from app.routes import sarah_copilot
from app.s6 import host_adapters
from app.s6.graph import nodes
from app.s6.services.retrieval_service import RetrievalService


ACTOR = {"email": "nurse@example.test", "role": "Nurse", "nurseId": "NUR-17"}


def request_context() -> Request:
    return Request({
        "type": "http", "http_version": "1.1", "method": "POST",
        "scheme": "http", "path": "/api/s6/recall", "raw_path": b"/api/s6/recall",
        "query_string": b"", "headers": [], "client": ("127.0.0.1", 1),
        "server": ("127.0.0.1", 8000),
    })


def valid_body(**overrides):
    return s6_recall.S6RecallRequest(
        user_query="Summarize my assigned patient alerts.",
        requested_scope=["patient_alerts"],
        **overrides,
    )


def test_route_registration_and_namespace_isolation():
    import app.s6.main as s6_main
    import app.main as backend_main

    assert s6_main.__file__ == str(Path(backend_main.__file__).parent / "s6" / "main.py")
    assert backend_main.app is app
    assert "/api/s6/recall" in app.openapi()["paths"]
    assert not (Path(s6_main.__file__).parent / "integrations").exists()


def test_authenticated_route_builds_identity_and_actor_server_side(monkeypatch):
    class RecordingApplication:
        request_data = None

        def process_request(self, request_data):
            self.request_data = request_data
            return {"status": "success", "request_id": "S6-1", "s6_response": {"response_status": "insufficient_data", "answer": "No matching authorized records."}}

    application = RecordingApplication()
    monkeypatch.setattr(s6_recall, "get_actor", lambda _request: ACTOR)
    monkeypatch.setattr(s6_recall, "get_s6_application", lambda: application)
    monkeypatch.setattr(host_adapters, "_dataset_rows", lambda *_args: [])

    result = s6_recall.recall(request_context(), valid_body())

    assert result["s6_response"]["response_status"] == "insufficient_data"
    assert application.request_data["user_id"] == ACTOR["email"]
    assert application.request_data["user_role"] == ACTOR["role"]
    assert application.request_data["access_context"]["actor"] == {"role": "Nurse", "nurseId": "NUR-17"}
    assert application.request_data["agent_outputs"] == []
    assert application.request_data["integration_metadata"] == {}


def test_authentication_failure_stops_before_s6(monkeypatch):
    def fail_auth(_request):
        raise HTTPException(status_code=401, detail="Sign in required")

    monkeypatch.setattr(s6_recall, "get_actor", fail_auth)
    with pytest.raises(HTTPException) as caught:
        s6_recall.recall(request_context(), valid_body())
    assert caught.value.status_code == 401


@pytest.mark.parametrize("field,value", [("user_id", "spoof"), ("user_role", "Administrator"), ("nurse_id", "NUR-1"), ("agent_outputs", [{}]), ("integration_metadata", {})])
def test_frontend_identity_and_upstream_overrides_are_rejected(field, value):
    with pytest.raises(ValidationError):
        s6_recall.S6RecallRequest.model_validate({"user_query": "question", "requested_scope": ["patients"], field: value})


@pytest.mark.parametrize("actor,scope", [
    ({"email": "unknown@example.test", "role": "Unknown"}, ["patients"]),
    (ACTOR, ["patients"]),
    (ACTOR, ["patient_alerts", "not_a_dataset"]),
])
def test_unknown_roles_and_any_unauthorized_scope_are_denied(monkeypatch, actor, scope):
    monkeypatch.setattr(s6_recall, "get_actor", lambda _request: actor)
    with pytest.raises(HTTPException) as caught:
        s6_recall.recall(request_context(), s6_recall.S6RecallRequest(user_query="question", requested_scope=scope))
    assert caught.value.status_code == 403


def test_nurse_assignment_filter_is_preserved_in_real_dataset_helper(monkeypatch):
    observed = {}

    class Cursor:
        def __enter__(self): return self
        def __exit__(self, *_args): return False
        def execute(self, query, params):
            observed["query"] = query
            observed["params"] = params
        def fetchall(self):
            return [{"risk_id": "RISK-8", "patient_id": "PAT-8", "severity": "HIGH"}]

    class Connection:
        def __enter__(self): return self
        def __exit__(self, *_args): return False
        def cursor(self, **_kwargs): return Cursor()

    class Pool:
        def connection(self): return Connection()

    monkeypatch.setattr(sarah_copilot, "get_db_pool", lambda: Pool())
    provider = host_adapters.CareCompassOperationalDataProvider()
    records = provider.search("PAT-8", {}, ["patient_alerts"], {"actor": ACTOR})

    assert "p.assigned_nurse_id=%s" in observed["query"]
    assert "nurse_patient_assignment" in observed["query"]
    assert ACTOR["nurseId"] in observed["params"]
    assert records[0]["record_id"] == "RISK-8"
    assert records[0]["domain"] == "patient_alerts"


def test_retrieval_preserves_evidence_id_dataset_and_record_provenance(monkeypatch):
    monkeypatch.setattr(host_adapters, "_dataset_rows", lambda *_args: [{"device_id": "DEV-10", "operational_status": "active"}])
    service = RetrievalService(provider=host_adapters.CareCompassOperationalDataProvider())
    result = service.retrieve("device", {}, ["devices"], "ALLOW", {"actor": {"role": "Technician"}})

    assert result["retrieved_records"][0]["record_id"] == "DEV-10"
    assert result["retrieved_records"][0]["domain"] == "devices"
    assert result["retrieved_records"][0]["provenance"] == {"provider": "Care Compass PostgreSQL", "dataset": "devices", "record_id": "DEV-10"}
    assert result["retrieval_sources"][0]["source_id"] == "care-compass:devices:DEV-10"
    assert result["retrieval_sources"][0]["record_id"] == "DEV-10"


def test_empty_retrieval_is_not_presented_as_real_data(monkeypatch):
    monkeypatch.setattr(host_adapters, "_dataset_rows", lambda *_args: [])
    service = RetrievalService(provider=host_adapters.CareCompassOperationalDataProvider())
    result = service.retrieve("devices", {}, ["devices"], "ALLOW", {"actor": {"role": "Technician"}})
    assert result["status"] == "not_found"
    assert result["retrieved_records"] == []
    assert result["retrieval_sources"] == []


def test_gemini_client_uses_backend_settings_without_environment_alias(monkeypatch):
    passed = {}

    class FakeGemini:
        def __init__(self, **kwargs): passed.update(kwargs)

    settings = SimpleNamespace(gemini_enabled_for_local=True, gemini_model="configured-model", gemini_api_key="configured-key")
    monkeypatch.setattr(host_adapters, "get_settings", lambda: settings)
    import langchain_google_genai
    monkeypatch.setattr(langchain_google_genai, "ChatGoogleGenerativeAI", FakeGemini)
    host_adapters._gemini_client()
    assert passed == {"model": "configured-model", "google_api_key": "configured-key"}


def test_model_failure_is_reported_and_memory_is_unavailable(monkeypatch):
    class FailedSynthesis:
        def synthesize(self, **_kwargs): raise RuntimeError("provider error")

    monkeypatch.setattr(nodes, "get_synthesis_service", lambda: FailedSynthesis())
    state = {"authorization_decision": "ALLOW", "user_query": "question", "retrieved_records": [{"record_id": "D1"}], "retrieval_sources": [], "access_context": {}}
    assert nodes.synthesis_node(state)["synthesis_status"] == "error"
    memory = nodes.memory_retrieval_node({"case_id": "C1", "workflow_id": "W1", "authorization_decision": "ALLOW"})
    assert memory["memory_retrieval_status"] == "unavailable"
    response = nodes.response_node({"authorization_decision": "ALLOW", "memory_retrieval_status": "unavailable"})["response"]
    assert any("memory is unavailable" in item for item in response["limitations"])
