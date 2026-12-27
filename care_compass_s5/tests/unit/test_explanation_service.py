
import pytest

from app.models.input_schema import ExplanationRequest
from app.services.factor_mapping_service import FactorMappingService
from app.services.evidence_validation_service import EvidenceValidationService
from app.services.uncertainty_service import UncertaintyService
from app.services.explanation_service import ExplanationService


@pytest.fixture
def sample_request():

    payload = {
        "request_id": "REQ-EXPLAIN-001",
        "explanation_id": "EXP-EXPLAIN-001",
        "domain": "CARE",

        "source_agent": {
            "agent_id": "H1",
            "agent_name": "Patient Risk Agent"
        },

        "decision": {
            "decision_id": "DEC-001",
            "decision_type": "risk_assessment",
            "decision_label": "Patient Risk Classification",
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
                "snippet": "The patient's clinical acuity was assessed as high.",
                "metadata": {
                    "record_type": "clinical_assessment",
                    "source_system": "care_compass"
                }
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


@pytest.fixture
def prepared_context(sample_request):

    mapping = FactorMappingService.map_factors(sample_request)

    evidence_validation = EvidenceValidationService.validate(
        sample_request,
        mapping
    )

    uncertainty = UncertaintyService.process(sample_request)

    return ExplanationService.prepare_explanation_context(
        request=sample_request,
        factor_mapping=mapping,
        evidence_validation=evidence_validation,
        uncertainty_information=uncertainty
    )


def test_explanation_context_contains_source_agent(prepared_context):

    assert prepared_context["source_agent"]["agent_id"] == "H1"


def test_explanation_context_contains_decision(prepared_context):

    assert prepared_context["decision"]["decision_value"] == "HIGH"

    assert (
        prepared_context["decision"]["decision_type"]
        == "risk_assessment"
    )


def test_explanation_context_contains_contributing_factors(
    prepared_context
):

    factors = prepared_context["contributing_factors"]

    assert len(factors) == 1
    assert factors[0]["factor_id"] == "F001"
    assert factors[0]["description"] == "Elevated clinical acuity"
    assert factors[0]["evidence_ids"] == ["EV001"]


def test_explanation_context_contains_evidence_mapping(
    prepared_context
):

    assert (
        prepared_context["factor_mapping"]["overall_mapping_status"]
        == "VALID"
    )

    assert (
        prepared_context["evidence_validation"]["overall_status"]
        == "VALID"
    )


def test_explanation_context_contains_generation_rules(
    prepared_context
):

    rules = prepared_context["generation_rules"]

    assert any(
        "Do not invent reasons" in rule
        for rule in rules
    )

    assert any(
        "evidence IDs" in rule
        for rule in rules
    )


def test_explanation_context_preserves_user_role(prepared_context):

    assert prepared_context["user_role"] == "operator"
    assert prepared_context["language"] == "en"


def test_explanation_context_preserves_domain(prepared_context):

    assert prepared_context["domain"] == "CARE"
    assert prepared_context["agent_id"] == "S5"


def test_explanation_context_contains_complete_evidence_record(
    prepared_context
):

    evidence_records = prepared_context["evidence_records"]

    assert len(evidence_records) == 1

    evidence = evidence_records[0]

    assert evidence["evidence_id"] == "EV001"
    assert evidence["source_id"] == "SRC001"
    assert evidence["source_type"] == "clinical_record"
    assert evidence["description"] == "Clinical acuity assessment"


def test_explanation_context_preserves_evidence_snippet(
    prepared_context
):

    evidence = prepared_context["evidence_records"][0]

    assert (
        evidence["snippet"]
        == "The patient's clinical acuity was assessed as high."
    )


def test_explanation_context_preserves_evidence_metadata(
    prepared_context
):

    evidence = prepared_context["evidence_records"][0]

    assert evidence["metadata"] == {
        "record_type": "clinical_assessment",
        "source_system": "care_compass"
    }


def test_explanation_context_preserves_request_identifiers(
    prepared_context
):

    assert prepared_context["request_id"] == "REQ-EXPLAIN-001"
    assert prepared_context["explanation_id"] == "EXP-EXPLAIN-001"


def test_explanation_context_preserves_caller_as_none(
    prepared_context
):

    assert prepared_context["caller"] is None


def test_explanation_context_preserves_confidence_information(
    prepared_context
):

    uncertainty = prepared_context["uncertainty_information"]

    assert uncertainty is not None
    assert isinstance(uncertainty, dict)
