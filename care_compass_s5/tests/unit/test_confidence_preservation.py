
import json

import pytest

from app.models.input_schema import ExplanationRequest
from app.services.factor_mapping_service import FactorMappingService
from app.services.evidence_validation_service import EvidenceValidationService
from app.services.output_validation_service import OutputValidationService


@pytest.fixture
def sample_request():

    payload = {
        "request_id": "REQ-CONF-001",
        "explanation_id": "EXP-CONF-001",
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
                "description": "Clinical assessment",
                "snippet": "Clinical acuity was assessed as high."
            }
        ],

        "confidence": {
            "score": 0.91,
            "level": "HIGH",
            "explanation": "Original upstream confidence."
        },

        "warnings": [],

        "user_context": {
            "user_role": "operator",
            "language": "en"
        }
    }

    return ExplanationRequest.model_validate(payload)


@pytest.fixture
def valid_output():

    return {
        "request_id": "REQ-CONF-001",
        "explanation_id": "EXP-CONF-001",
        "domain": "CARE",
        "source_agent_id": "H1",
        "explanation_status": "SUCCESS",

        "decision_explanation": {
            "title": "Patient risk explanation",
            "summary": "The supplied assessment indicates high risk.",
            "contributing_factors": [
                {
                    "factor_id": "F001",
                    "explanation": "The supplied clinical acuity assessment was high.",
                    "evidence_ids": ["EV001"]
                }
            ]
        },

        "facts": [],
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

        "metadata": {
            "confidence_score": 0.10,
            "confidence_level": "LOW",
            "confidence_explanation": "Incorrect Gemini confidence.",
            "semantic_support_verified": True,
            "other_metadata": "Preserve this field."
        }
    }


@pytest.fixture
def validation_context(sample_request):

    factor_mapping = FactorMappingService.map_factors(
        sample_request
    )

    evidence_validation = EvidenceValidationService.validate(
        sample_request,
        factor_mapping
    )

    return factor_mapping, evidence_validation


def run_validation(output, request, validation_context):

    factor_mapping, evidence_validation = validation_context

    return OutputValidationService.validate(
        raw_output=json.dumps(output),
        request=request,
        factor_mapping=factor_mapping,
        evidence_validation=evidence_validation
    )


def test_upstream_confidence_overrides_gemini_confidence(
    sample_request,
    valid_output,
    validation_context
):

    result = run_validation(
        valid_output,
        sample_request,
        validation_context
    )

    metadata = result["metadata"]

    assert metadata["confidence_score"] == 0.91
    assert metadata["confidence_level"] == "HIGH"
    assert (
        metadata["confidence_explanation"]
        == "Original upstream confidence."
    )


def test_semantic_support_is_always_unverified(
    sample_request,
    valid_output,
    validation_context
):

    result = run_validation(
        valid_output,
        sample_request,
        validation_context
    )

    assert result["metadata"]["semantic_support_verified"] is False


def test_other_gemini_metadata_is_preserved(
    sample_request,
    valid_output,
    validation_context
):

    result = run_validation(
        valid_output,
        sample_request,
        validation_context
    )

    assert (
        result["metadata"]["other_metadata"]
        == "Preserve this field."
    )


def test_gemini_confidence_is_removed_when_upstream_has_none(
    sample_request,
    valid_output,
    validation_context
):

    payload = sample_request.model_dump(mode="python")
    payload.pop("confidence", None)

    request_without_confidence = ExplanationRequest.model_validate(
        payload
    )

    factor_mapping = FactorMappingService.map_factors(
        request_without_confidence
    )

    evidence_validation = EvidenceValidationService.validate(
        request_without_confidence,
        factor_mapping
    )

    result = OutputValidationService.validate(
        raw_output=json.dumps(valid_output),
        request=request_without_confidence,
        factor_mapping=factor_mapping,
        evidence_validation=evidence_validation
    )

    metadata = result["metadata"]

    assert "confidence_score" not in metadata
    assert "confidence_level" not in metadata
    assert "confidence_explanation" not in metadata
    assert metadata["semantic_support_verified"] is False
