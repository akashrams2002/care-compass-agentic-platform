
import pytest

from app.models.input_schema import ExplanationRequest
from app.services.factor_mapping_service import FactorMappingService
from app.services.evidence_validation_service import (
    EvidenceValidationService
)


@pytest.fixture
def sample_request():

    payload = {
        "request_id": "REQ-EVIDENCE-001",
        "explanation_id": "EXP-EVIDENCE-001",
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
                "source_type": "clinical_record",
                "description": "Clinical acuity assessment"
            },
            {
                "evidence_id": "EV002",
                "source_id": "SRC002",
                "source_type": "risk_record",
                "description": "Readmission risk assessment"
            }
        ],

        "user_context": {
            "user_role": "operator",
            "language": "en"
        }
    }

    return ExplanationRequest.model_validate(payload)


def test_valid_evidence_records(sample_request):

    mapping = FactorMappingService.map_factors(sample_request)

    result = EvidenceValidationService.validate(
        sample_request,
        mapping
    )

    assert result["overall_status"] == "VALID"
    assert result["reference_status"] == "VALID"
    assert result["total_evidence_records"] == 2


def test_missing_evidence_reference(sample_request):

    sample_request.contributing_factors[0].evidence_ids = [
        "EV999"
    ]

    mapping = FactorMappingService.map_factors(sample_request)

    result = EvidenceValidationService.validate(
        sample_request,
        mapping
    )

    assert result["reference_status"] == "INVALID"
    assert result["overall_status"] == "INVALID"
    assert len(result["missing_references"]) == 1


def test_evidence_without_source_information(sample_request):

    sample_request.evidence[0].source_id = None
    sample_request.evidence[0].source_type = None
    sample_request.evidence[0].description = None

    mapping = FactorMappingService.map_factors(sample_request)

    result = EvidenceValidationService.validate(
        sample_request,
        mapping
    )

    assert result["overall_status"] == "WARNING"
    assert len(result["evidence_warnings"]) == 1


def test_factor_without_evidence(sample_request):

    sample_request.contributing_factors[0].evidence_ids = []

    mapping = FactorMappingService.map_factors(sample_request)

    result = EvidenceValidationService.validate(
        sample_request,
        mapping
    )

    assert result["reference_status"] == "VALID"

    assert "F001" in result["factors_without_evidence"]
