from starlette.requests import Request
from fastapi import HTTPException
from pydantic import ValidationError
import pytest

from app.auth import issue_token
from app.c1.routing.agent_selector import select_agent_chain
from app.c1.routing.routing_decision import build_routing_decision
from app.main import app
from app.routes import c2_supervisor
from app.security.c1_handoff import issue_c1_handoff_token


ACTOR = {"email": "c2.operator@carecompass.test", "role": "Administrator", "name": "C2 Operator"}


def request_context(token=None):
    headers = [] if token is None else [(b"authorization", f"Bearer {token}".encode())]
    return Request({
        "type": "http", "http_version": "1.1", "method": "POST",
        "scheme": "http", "path": "/api/c2/execute", "raw_path": b"/api/c2/execute",
        "query_string": b"", "headers": headers, "client": ("127.0.0.1", 1234),
        "server": ("127.0.0.1", 8000),
    })


def valid_decision():
    return build_routing_decision(
        "SCN3", select_agent_chain("SCN3"),
        {"intent": "test_workflow", "domain": "CARE", "confidence": 1.0},
        request_id="C2-TEST-REQUEST",
    )


def valid_bound_request():
    session = issue_token(ACTOR)
    decision = valid_decision()
    token = issue_c1_handoff_token(decision, ACTOR, request_context(session))
    return request_context(session), c2_supervisor.C2ExecuteRequest(routing_decision=decision, handoff_token=token)


def test_c2_registered_on_existing_app_and_namespaced():
    assert "/api/c2/execute" in app.openapi()["paths"]
    assert c2_supervisor.process_routing_decision


def test_valid_c1_handoff_executes_original_mock_supervisor():
    request, body = valid_bound_request()
    result = c2_supervisor.execute_supervisor(
        request, body,
    )
    assert result["execution_authorized"] is True
    assert result["execution_status"] == "SUCCESS"
    assert result["mock_execution"] is True
    assert result["aggregated_result"]["agent_results"]
    assert all(item["mock_execution"] is True for item in result["aggregated_result"]["agent_results"])


def test_invalid_or_unready_handoff_rejected():
    decision = valid_decision()
    decision["handoff"]["ready"] = False
    session = issue_token(ACTOR)
    handoff_token = issue_c1_handoff_token(decision, ACTOR, request_context(session))
    with pytest.raises(HTTPException) as caught:
        c2_supervisor.execute_supervisor(
            request_context(session),
            c2_supervisor.C2ExecuteRequest(routing_decision=decision, handoff_token=handoff_token),
        )
    assert caught.value.status_code == 422


def test_authentication_required():
    with pytest.raises(HTTPException) as caught:
        c2_supervisor.execute_supervisor(
            request_context(),
            c2_supervisor.C2ExecuteRequest(routing_decision=valid_decision(), handoff_token="x" * 24),
        )
    assert caught.value.status_code == 401


def test_frontend_identity_override_rejected():
    with pytest.raises(ValidationError):
        c2_supervisor.C2ExecuteRequest.model_validate({"routing_decision": valid_decision(), "handoff_token": "x" * 24, "role": "Administrator"})


def test_structurally_valid_unbound_handoff_is_rejected():
    with pytest.raises(ValidationError):
        c2_supervisor.C2ExecuteRequest.model_validate({"routing_decision": valid_decision()})


def test_handoff_cannot_be_replayed_in_another_session():
    request, body = valid_bound_request()
    other_session = issue_token(ACTOR)
    with pytest.raises(HTTPException) as caught:
        c2_supervisor.execute_supervisor(request_context(other_session), body)
    assert caught.value.status_code == 422


def test_handoff_cannot_be_changed_after_c1_issued_it():
    request, body = valid_bound_request()
    body.routing_decision["workflow"]["workflow_id"] = "ALTERED"
    with pytest.raises(HTTPException) as caught:
        c2_supervisor.execute_supervisor(request, body)
    assert caught.value.status_code == 422
