
import json

import pytest

from app.graph.workflow import build_explanation_graph


class MockGeminiService:
    """Mock Gemini service for successful workflow testing."""

    def __init__(self, response):
        self.response = response
        self.received_prompt = None

    def generate_explanation(self, prompt):
        self.received_prompt = prompt
        return self.response


class FailingGeminiService:
    """Mock Gemini service that simulates an API failure."""

    def generate_explanation(self, prompt):
        raise RuntimeError("Simulated Gemini API failure")


@pytest.fixture
def request_payload():
    return {
        "request_id": "REQ-E2E-001",
        "explanation_id": "EXP-E2E-001",
        "domain": "CARE",

        "source_agent": {
            "agent_id": "H1",
            "agent_name": "Patient Risk Agent"
        },

        "decision": {
            "decision_id": "DEC-001",
            "decision_type": "risk_assessment",
            "decision_label": "Patient Risk",
            "decision_value": "HIGH"
        },

        "contributing_factors": [
            {
                "factor_id": "F001",
                "description": "Elevated clinical acuity",
                "value": "HIGH",
                "evidence_ids": ["EV001"]
            }
        ],

        "evidence": [
            {
                "evidence_id": "EV001",
                "source_id": "SRC001",
                "source_type": "clinical_record",
                "description": "Clinical acuity assessment",
                "snippet": "Clinical acuity was assessed as high."
            }
        ],

        "confidence": {
            "score": 0.85,
            "level": "HIGH",
            "explanation": "Upstream confidence information."
        },

        "warnings": [],

        "user_context": {
            "user_role": "operator",
            "language": "en"
        }
    }


@pytest.fixture
def valid_gemini_response():

    return {
        "request_id": "REQ-E2E-001",
        "explanation_id": "EXP-E2E-001",
        "domain": "CARE",
        "source_agent_id": "H1",
        "explanation_status": "SUCCESS",

        "decision_explanation": {
            "title": "Patient risk explanation",
            "summary": (
                "The upstream agent classified the patient's risk as high."
            ),
            "contributing_factors": [
                {
                    "factor_id": "F001",
                    "explanation": (
                        "The supplied clinical acuity assessment "
                        "was high."
                    ),
                    "evidence_ids": ["EV001"]
                }
            ]
        },

        "facts": [
            "The upstream decision value is HIGH."
        ],

        "assumptions": [],
        "uncertainties": [],

        "evidence_references": [
            {
                "evidence_id": "EV001",
                "source_id": "SRC001"
            }
        ],

        "limitations": [],

        "validation": {
            "evidence_reference_status": "UNKNOWN",
            "factor_mapping_status": "UNKNOWN",
            "unsupported_claims": []
        },

        "metadata": {}
    }


def test_complete_workflow_with_mock_gemini(
    request_payload,
    valid_gemini_response
):

    mock_service = MockGeminiService(
        json.dumps(valid_gemini_response)
    )

    graph = build_explanation_graph(
        gemini_service=mock_service
    )

    result = graph.invoke({
        "request_payload": request_payload
    })

    assert result["processing_status"] == "RESPONSE_CONSTRUCTED"

    assert result["generation_status"] == "VALIDATED"

    assert result["response"]["explanation_status"] == "SUCCESS"

    assert (
        result["response"]["request_id"]
        == "REQ-E2E-001"
    )

    assert (
        result["response"]["explanation_id"]
        == "EXP-E2E-001"
    )

    assert result["response"]["source_agent_id"] == "H1"

    assert result["response"]["decision_explanation"] is not None

    assert len(
        result["response"]["decision_explanation"]["contributing_factors"]
    ) == 1

    assert result["response"]["evidence_references"][0][
        "evidence_id"
    ] == "EV001"

    assert mock_service.received_prompt is not None

    assert "REQ-E2E-001" in mock_service.received_prompt

    assert "Clinical acuity was assessed as high." in (
        mock_service.received_prompt
    )


def test_complete_workflow_handles_gemini_failure(
    request_payload
):

    mock_service = FailingGeminiService()

    graph = build_explanation_graph(
        gemini_service=mock_service
    )

    result = graph.invoke({
        "request_payload": request_payload
    })

    assert (
        result["processing_status"]
        == "RESPONSE_CONSTRUCTED"
    )

    assert result["generation_status"] == "FAILED"

    assert result["response"]["explanation_status"] == "ERROR"

    assert result["response"]["decision_explanation"] is None

    assert result["response"]["limitations"]

    assert "Simulated Gemini API failure" in (
        result["response"]["metadata"]["error"]
    )


def test_complete_workflow_rejects_invalid_gemini_output(
    request_payload
):

    mock_service = MockGeminiService(
        '{"invalid": "response"}'
    )

    graph = build_explanation_graph(
        gemini_service=mock_service
    )

    result = graph.invoke({
        "request_payload": request_payload
    })

    assert (
        result["processing_status"]
        == "RESPONSE_CONSTRUCTED"
    )

    assert result["generation_status"] == "VALIDATION_FAILED"

    assert (
        result["response"]["explanation_status"]
        == "VALIDATION_FAILED"
    )

    assert result["response"]["decision_explanation"] is None

    assert result["response"]["limitations"]
