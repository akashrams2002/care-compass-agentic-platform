
import pytest

from app.models.input_schema import ExplanationRequest
from app.services.uncertainty_service import UncertaintyService


@pytest.fixture
def sample_request():

    payload = {
        "request_id": "REQ-UNCERTAINTY-001",
        "explanation_id": "EXP-UNCERTAINTY-001",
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
                "source_type": "clinical_record"
            }
        ],

        "confidence": {
            "score": 0.85,
            "level": "HIGH",
            "explanation": "Illustrative confidence information"
        },

        "warnings": [],

        "user_context": {
            "user_role": "operator",
            "language": "en"
        }
    }

    return ExplanationRequest.model_validate(payload)


def test_confidence_information_preserved(sample_request):

    result = UncertaintyService.process(sample_request)

    assert result["confidence"]["score"] == 0.85
    assert result["confidence"]["level"] == "HIGH"


def test_low_confidence_detected(sample_request):

    sample_request.confidence.score = 0.30
    sample_request.confidence.level = "LOW"

    result = UncertaintyService.process(sample_request)

    assert result["uncertainty_present"] is True

    assert any(
        "low confidence" in item.lower()
        for item in result["uncertainties"]
    )


def test_missing_confidence_information(sample_request):

    sample_request.confidence = None

    result = UncertaintyService.process(sample_request)

    assert result["confidence"]["score"] is None

    assert any(
        "confidence information was not supplied" in item.lower()
        for item in result["uncertainties"]
    )


def test_upstream_warnings_preserved(sample_request):

    sample_request.warnings = [
        "Insufficient historical records",
        "Assessment requires review"
    ]

    result = UncertaintyService.process(sample_request)

    assert len(result["warnings"]) == 2

    assert "Insufficient historical records" in result["warnings"]


def test_missing_factors_and_evidence_detected(sample_request):

    sample_request.contributing_factors = []
    sample_request.evidence = []

    result = UncertaintyService.process(sample_request)

    assert len(result["limitations"]) >= 2
    assert result["uncertainty_present"] is True
