import importlib.util
import sys
from types import SimpleNamespace
from pathlib import Path

import pytest
from fastapi import HTTPException, Request
from pydantic import ValidationError

from app.auth import issue_token
from app.c1 import main as c1_main
from app.c1.graph import nodes as c1_nodes
from app.main import app
from app.routes import c1_router


ACTOR = {"email": "router.operator@carecompass.test", "role": "Administrator", "name": "Router Operator"}


def request_context(token=None):
    headers = [] if token is None else [(b"authorization", f"Bearer {token}".encode())]
    return Request({
        "type": "http", "http_version": "1.1", "method": "POST",
        "scheme": "http", "path": "/api/c1/route", "raw_path": b"/api/c1/route",
        "query_string": b"", "headers": headers, "client": ("127.0.0.1", 1234),
        "server": ("127.0.0.1", 8000),
    })


class FakeClassifier:
    def __init__(self, intent, domain="medical_devices", confidence=0.95):
        self.result = SimpleNamespace(intent=intent, domain=domain, entities={"device_id": "DEVICE-TEST"}, confidence=confidence)

    def invoke(self, _prompt):
        return self.result


def test_c1_namespace_isolated_and_registered_on_existing_fastapi_app():
    from app.c1.graph import workflow as c1_workflow
    from app.main import app as host_app

    assert c1_main.run_c1
    assert c1_workflow.c1_app
    assert "/api/c1/route" in host_app.openapi()["paths"]
    assert not any(name.startswith("care_compass_c1") for name in sys.modules)


def test_valid_c1_route_uses_source_graph_and_emits_c2_ready_contract(monkeypatch):
    monkeypatch.setattr(c1_nodes, "get_cached_classifier", lambda: FakeClassifier("device_failure"))

    result = c1_router.route_request(
        request_context(issue_token(ACTOR)), c1_router.C1RouteRequest(user_input="A device is failing; route it for service review.")
    )

    decision = result["routing_decision"]
    assert result["route_outcome"] == "READY_FOR_C2"
    assert decision["status"] == "READY_FOR_C2"
    assert decision["router"] == "C1"
    assert decision["request_id"] == result["request_id"]
    assert decision["decision_id"]
    assert decision["handoff"] == {"target": "C2", "ready": True, "execution_permission": False}
    assert decision["execution_started"] is False
    assert isinstance(result.get("handoff_token"), str) and len(result["handoff_token"]) > 20
    assert decision["agent_chain"]["total_agents"] == sum(len(group["agents"]) for group in decision["agent_chain"]["execution_groups"])

    schema_path = Path(__file__).resolve().parents[2] / "care_compass_c2" / "app" / "models" / "schemas.py"
    spec = importlib.util.spec_from_file_location("c1_c2_contract_test_schema", schema_path)
    contract_module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(contract_module)
    contract_module.C1HandoffSchema.model_validate(decision)


def test_unknown_request_returns_c1_fallback_without_c2_handoff(monkeypatch):
    monkeypatch.setattr(c1_nodes, "get_cached_classifier", lambda: FakeClassifier("unconfigured_intent", domain="unknown_domain"))

    result = c1_router.route_request(request_context(issue_token(ACTOR)), c1_router.C1RouteRequest(user_input="Route an unsupported request."))

    assert result["route_outcome"] == "FALLBACK"
    assert result["routing_decision"]["handoff"]["ready"] is False
    assert result["routing_decision"]["execution_started"] is False


def test_authentication_failure_stops_c1(monkeypatch):
    with pytest.raises(HTTPException) as caught:
        c1_router.route_request(request_context(), c1_router.C1RouteRequest(user_input="Route this request."))
    assert caught.value.status_code == 401


def test_missing_user_input_is_rejected_by_strict_request_contract():
    with pytest.raises(ValidationError):
        c1_router.C1RouteRequest.model_validate({})
    with pytest.raises(ValidationError):
        c1_router.C1RouteRequest.model_validate({"user_input": "valid", "role": "Administrator"})


def test_missing_handoff_identifiers_are_rejected():
    with pytest.raises(HTTPException) as caught:
        c1_router._checked_result({
            "route_outcome": "READY_FOR_C2", "request_id": "REQ-1",
            "routing_decision": {"decision_id": "", "request_id": "REQ-1"},
        })
    assert caught.value.status_code == 502
