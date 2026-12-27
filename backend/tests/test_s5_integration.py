from __future__ import annotations

from copy import deepcopy
from pathlib import Path

import pytest
from fastapi import HTTPException, Request

from app.auth import issue_token
from app.main import app
from app.routes import s5_explanation
from app.s5.main import S5Application
from app.s5.services.factor_mapping_service import FactorMappingService
from app.services.s5_service import S5Service
from app.services.s5_evidence_verifier import CareCompassS5EvidenceVerifier


ACTOR = {
    "name": "Authenticated Operator",
    "role": "Head Nurse",
    "employeeId": "NUR0001",
    "email": "operator@carecompass.example",
}


def explanation_request() -> dict:
    return {
        "request_id": "REQ-S5-001",
        "explanation_id": "EXP-S5-001",
        "domain": "CARE",
        "source_agent": {"agent_id": "H1", "agent_name": "Patient Risk Agent"},
        "decision": {
            "decision_id": "DEC-001",
            "decision_type": "risk_assessment",
            "decision_label": "Patient risk classification",
            "decision_value": "HIGH",
        },
        "contributing_factors": [{
            "factor_id": "F1",
            "description": "Recorded assessment factor",
            "value": "HIGH",
            "evidence_ids": ["EV1"],
        }],
        "evidence": [{
            "evidence_id": "EV1",
            "source_id": "care-compass:facilities:H-1",
            "source_type": "care_compass_postgresql_record",
            "description": "Verified hospital record reference",
            "metadata": {
                "reference": "facilities/H-1",
                "provenance": {"provider": "Care Compass PostgreSQL", "dataset": "facilities", "record_id": "H-1"},
            },
        }],
        "confidence": {"score": 0.82, "level": "HIGH", "explanation": "Upstream confidence"},
        "warnings": ["Upstream warning"],
        "user_context": {"user_role": "frontend-spoofed-role", "language": "en"},
        "caller": {
            "component_id": "trusted-upstream-agent",
            "request_purpose": "Explain supplied result",
            "authorization_context": {"source_run_id": "RUN-9"},
        },
        "additional_metadata": {"source_provenance": {"execution_id": "EXEC-8", "mock_execution": False}},
    }


def response_for(payload: dict) -> dict:
    return {
        "status": "SUCCESS",
        "request_id": payload["request_id"],
        "explanation": {
            "request_id": payload["request_id"],
            "explanation_id": payload["explanation_id"],
            "domain": payload["domain"],
            "source_agent_id": payload["source_agent"]["agent_id"],
            "explanation_status": "SUCCESS",
            "decision_explanation": {
                "title": "Explanation",
                "summary": "Explains the supplied decision.",
                "contributing_factors": [{"factor_id": "F1", "explanation": "Based on supplied evidence.", "evidence_ids": ["EV1"]}],
            },
            "facts": [],
            "assumptions": [],
            "uncertainties": [],
            "evidence_references": [{"evidence_id": "EV1", "source_id": "SOURCE-1"}],
            "limitations": [],
            "validation": {"evidence_reference_status": "VALID", "factor_mapping_status": "VALID", "unsupported_claims": []},
            "metadata": {"confidence_score": 0.82, "semantic_support_verified": False},
        },
        "processing_status": "RESPONSE_CONSTRUCTED",
        "generation_status": "VALIDATED",
    }


class RecordingApplication:
    def __init__(self, result_factory=response_for):
        self.payload = None
        self.result_factory = result_factory

    def process_request(self, payload):
        self.payload = deepcopy(payload)
        return self.result_factory(payload)


def verified_service(application=None, rows_provider=None):
    verifier = CareCompassS5EvidenceVerifier(
        rows_provider=rows_provider or (lambda dataset, record_id, _actor: [{"hospital_id": record_id}] if dataset == "facilities" else [])
    )
    return S5Service(application=application, evidence_verifier=verifier)


def request_context(token: str | None = None) -> Request:
    return Request({
        "type": "http",
        "http_version": "1.1",
        "method": "POST",
        "scheme": "http",
        "path": "/api/s5/explanations",
        "raw_path": b"/api/s5/explanations",
        "query_string": b"",
        "headers": [] if token is None else [(b"authorization", f"Bearer {token}".encode())],
        "client": ("127.0.0.1", 12345),
        "server": ("127.0.0.1", 8000),
    })


def test_valid_request_uses_s5_public_application_interface_and_authenticated_identity(monkeypatch):
    payload = explanation_request()
    application = RecordingApplication()
    service = verified_service(application)
    monkeypatch.setattr(s5_explanation, "get_actor", lambda _request: ACTOR)
    monkeypatch.setattr(s5_explanation, "get_s5_service", lambda: service)

    result = s5_explanation.create_explanation(request_context(), payload)

    assert result["explanation"]["source_agent_id"] == "H1"
    assert application.payload["user_context"]["user_role"] == ACTOR["role"]
    assert application.payload["caller"]["authorization_context"]["authenticated_user_id"] == ACTOR["email"]
    assert application.payload["caller"]["authorization_context"]["authenticated_user_role"] == ACTOR["role"]
    assert application.payload["decision"] == payload["decision"]
    assert application.payload["confidence"] == payload["confidence"]
    assert application.payload["evidence"][0]["evidence_id"] == payload["evidence"][0]["evidence_id"]
    assert application.payload["evidence"][0]["source_id"] == payload["evidence"][0]["source_id"]
    assert application.payload["evidence"][0]["metadata"] == payload["evidence"][0]["metadata"]
    assert result["source_request"]["additional_metadata"] == payload["additional_metadata"]
    assert result["source_request"]["caller"]["authorization_context"]["source_run_id"] == "RUN-9"


def test_invalid_explanation_request_is_rejected_before_invocation(monkeypatch):
    payload = explanation_request()
    del payload["decision"]
    application = RecordingApplication()
    monkeypatch.setattr(s5_explanation, "get_actor", lambda _request: ACTOR)
    monkeypatch.setattr(s5_explanation, "get_s5_service", lambda: verified_service(application))

    with pytest.raises(HTTPException) as caught:
        s5_explanation.create_explanation(request_context(), payload)

    assert caught.value.status_code == 422
    assert application.payload is None


def test_unrecognized_top_level_input_is_rejected_by_strict_contract(monkeypatch):
    payload = explanation_request()
    payload["user_id"] = "frontend-supplied-user"
    application = RecordingApplication()
    monkeypatch.setattr(s5_explanation, "get_actor", lambda _request: ACTOR)
    monkeypatch.setattr(s5_explanation, "get_s5_service", lambda: verified_service(application))

    with pytest.raises(HTTPException) as caught:
        s5_explanation.create_explanation(request_context(), payload)

    assert caught.value.status_code == 422
    assert application.payload is None


def test_authentication_failure_stops_before_s5_invocation(monkeypatch):
    application = RecordingApplication()
    monkeypatch.setattr(s5_explanation, "get_s5_service", lambda: S5Service(application))

    with pytest.raises(HTTPException) as caught:
        s5_explanation.create_explanation(request_context(), explanation_request())

    assert caught.value.status_code == 401
    assert application.payload is None


def test_signed_backend_session_is_accepted_and_supplies_role(monkeypatch):
    application = RecordingApplication()
    monkeypatch.setattr(s5_explanation, "get_s5_service", lambda: verified_service(application))

    result = s5_explanation.create_explanation(
        request_context(issue_token(ACTOR)), explanation_request()
    )

    assert result["explanation"]["explanation_status"] == "SUCCESS"
    assert application.payload["user_context"]["user_role"] == ACTOR["role"]
    assert application.payload["caller"]["authorization_context"]["authenticated_user_id"] == ACTOR["email"]


def test_principal_without_identity_or_role_is_forbidden():
    with pytest.raises(PermissionError):
        S5Service._validated_request(explanation_request(), {"role": "Head Nurse"})


def test_missing_evidence_reference_is_preserved_and_flagged_by_s5():
    payload = explanation_request()
    payload["evidence"] = []
    request = S5Service._validated_request(payload, ACTOR)

    mapping = FactorMappingService.map_factors(request)

    assert mapping["missing_evidence_references"] == [{"factor_id": "F1", "evidence_id": "EV1"}]
    assert mapping["overall_mapping_status"] == "INVALID"
    assert request.evidence == []


def test_explicit_mock_evidence_is_rejected():
    payload = explanation_request()
    payload["evidence"][0]["metadata"]["provenance"] = {"mock_execution": True}

    with pytest.raises(ValueError, match="Mock evidence"):
        S5Service._validated_request(payload, ACTOR)


def test_unverified_evidence_is_rejected_before_s5_invocation():
    payload = explanation_request()
    payload["evidence"][0]["source_id"] = "user-supplied-reference"
    application = RecordingApplication()
    with pytest.raises(ValueError, match="not a verifiable Care Compass record"):
        verified_service(application).process_request(payload, ACTOR)
    assert application.payload is None


def test_evidence_record_must_exist_in_an_authorized_dataset():
    payload = explanation_request()
    verifier = CareCompassS5EvidenceVerifier(rows_provider=lambda *_args: [])
    with pytest.raises(ValueError, match="did not resolve to an authorized record"):
        S5Service._validated_request(payload, ACTOR, verifier)


def test_evidence_dataset_outside_actor_allowlist_is_rejected():
    payload = explanation_request()
    payload["evidence"][0].update({
        "source_id": "care-compass:logistics:SHIP-1",
        "metadata": {
            "reference": "logistics/SHIP-1",
            "provenance": {"provider": "Care Compass PostgreSQL", "dataset": "logistics", "record_id": "SHIP-1"},
        },
    })
    verifier = CareCompassS5EvidenceVerifier(rows_provider=lambda *_args: pytest.fail("Out-of-scope evidence must not query records."))
    with pytest.raises(ValueError, match="outside the authenticated role scope"):
        S5Service._validated_request(payload, {"role": "Nurse", "nurseId": "NUR-1", "email": "nurse@example.test"}, verifier)


def test_model_failure_returns_safe_gateway_error(monkeypatch):
    def failed_result(payload):
        result = response_for(payload)
        result.update({"status": "ERROR", "generation_status": "FAILED", "error": "provider-secret-detail"})
        result["explanation"]["explanation_status"] = "ERROR"
        return result

    application = RecordingApplication(result_factory=failed_result)
    monkeypatch.setattr(s5_explanation, "get_actor", lambda _request: ACTOR)
    monkeypatch.setattr(s5_explanation, "get_s5_service", lambda: verified_service(application))

    with pytest.raises(HTTPException) as caught:
        s5_explanation.create_explanation(request_context(), explanation_request())

    assert caught.value.status_code == 502
    assert "provider-secret-detail" not in str(caught.value.detail)


def test_s5_namespace_is_distinct_and_registered_on_existing_app():
    import app.s5.main as s5_main
    import app.main as backend_main

    backend_root = Path(backend_main.__file__).resolve().parent
    s5_root = Path(s5_main.__file__).resolve().parent
    assert s5_root == backend_root / "s5"
    assert backend_main.app is app
    assert "/api/s5/explanations" in app.openapi()["paths"]


def test_s5_application_public_interface_delegates_to_existing_agent():
    payload = explanation_request()
    payload["user_context"]["user_role"] = ACTOR["role"]

    class Agent:
        def process_request(self, request_payload):
            return {"response": response_for(request_payload)["explanation"], "processing_status": "RESPONSE_CONSTRUCTED"}

    result = S5Application(explanation_agent=Agent()).process_request(payload)

    assert result["status"] == "SUCCESS"
    assert result["explanation"]["source_agent_id"] == "H1"
