
import pytest

from app.models.input_schema import ExplanationRequest
from app.services.factor_mapping_service import FactorMappingService


@pytest.fixture
def sample_request():

    payload = {
        "request_id": "REQ-TEST-001",
        "explanation_id": "EXP-TEST-001",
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
            },
            {
                "factor_id": "F002",
                "description": "Readmission risk",
                "value": "ELEVATED",
                "evidence_ids": ["EV002"]
            }
        ],

        "evidence": [
            {
                "evidence_id": "EV001",
                "source_id": "SRC001",
                "source_type": "clinical_record"
            },
            {
                "evidence_id": "EV002",
                "source_id": "SRC002",
                "source_type": "risk_record"
            }
        ],

        "user_context": {
            "user_role": "operator",
            "language": "en"
        }
    }

    return ExplanationRequest.model_validate(payload)


def test_all_factors_have_valid_evidence(sample_request):

    result = FactorMappingService.map_factors(sample_request)

    assert result["overall_mapping_status"] == "VALID"
    assert result["total_factors"] == 2
    assert len(result["missing_evidence_references"]) == 0


def test_factor_evidence_mapping(sample_request):

    result = FactorMappingService.map_factors(sample_request)

    first_factor = result["mapped_factors"][0]

    assert first_factor["factor_id"] == "F001"
    assert first_factor["valid_evidence_ids"] == ["EV001"]
    assert first_factor["mapping_status"] == "VALID"


def test_missing_evidence_reference(sample_request):

    sample_request.contributing_factors[0].evidence_ids = [
        "EV999"
    ]

    result = FactorMappingService.map_factors(sample_request)

    assert result["overall_mapping_status"] == "INVALID"

    assert {
        "factor_id": "F001",
        "evidence_id": "EV999"
    } in result["missing_evidence_references"]


def test_factor_without_evidence(sample_request):

    sample_request.contributing_factors[0].evidence_ids = []

    result = FactorMappingService.map_factors(sample_request)

    first_factor = result["mapped_factors"][0]

    assert first_factor["valid_evidence_ids"] == []
    assert first_factor["mapping_status"] == "VALID"
