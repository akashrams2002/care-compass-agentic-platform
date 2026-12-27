
import json

import pytest

from app.models.input_schema import ExplanationRequest
from app.services.factor_mapping_service import FactorMappingService
from app.services.evidence_validation_service import EvidenceValidationService
from app.services.output_validation_service import (
    OutputValidationError,
    OutputValidationService
)


@pytest.fixture
def sample_request():

    payload = {
        "request_id": "REQ-OUTPUT-001",
        "explanation_id": "EXP-OUTPUT-001",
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
                "description": "Clinical acuity assessment",
                "snippet": "Clinical acuity was assessed as high."
            },
            {
                "evidence_id": "EV002",
                "source_id": "SRC002",
                "source_type": "risk_record",
                "description": "Readmission risk assessment",
                "snippet": "Readmission risk was assessed as elevated."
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

    return ExplanationRequest.model_validate(payload)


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


@pytest.fixture
def valid_output():

    return {
        "request_id": "REQ-OUTPUT-001",
        "explanation_id": "EXP-OUTPUT-001",
        "domain": "CARE",
        "source_agent_id": "H1",
        "explanation_status": "SUCCESS",

        "decision_explanation": {
            "title": "Explanation of patient risk",
            "summary": "The upstream agent classified the risk as high.",

            "contributing_factors": [
                {
                    "factor_id": "F001",
                    "explanation": "The supplied clinical acuity assessment was high.",
                    "evidence_ids": ["EV001"]
                },
                {
                    "factor_id": "F002",
                    "explanation": "The supplied readmission risk assessment was elevated.",
                    "evidence_ids": ["EV002"]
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
            },
            {
                "evidence_id": "EV002",
                "source_id": "SRC002"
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


def validate_output(
    output,
    sample_request,
    validation_context
):

    factor_mapping, evidence_validation = validation_context

    return OutputValidationService.validate(
        raw_output=json.dumps(output),
        request=sample_request,
        factor_mapping=factor_mapping,
        evidence_validation=evidence_validation
    )


def test_valid_output_is_accepted(
    valid_output,
    sample_request,
    validation_context
):

    result = validate_output(
        valid_output,
        sample_request,
        validation_context
    )

    assert result["explanation_status"] == "SUCCESS"
    assert result["request_id"] == "REQ-OUTPUT-001"


def test_valid_output_preserves_factor_explanations(
    valid_output,
    sample_request,
    validation_context
):

    result = validate_output(
        valid_output,
        sample_request,
        validation_context
    )

    factors = result["decision_explanation"]["contributing_factors"]

    assert len(factors) == 2
    assert factors[0]["factor_id"] == "F001"
    assert factors[1]["factor_id"] == "F002"


def test_valid_output_preserves_evidence_references(
    valid_output,
    sample_request,
    validation_context
):

    result = validate_output(
        valid_output,
        sample_request,
        validation_context
    )

    assert len(result["evidence_references"]) == 2


def test_validation_statuses_are_assigned_deterministically(
    valid_output,
    sample_request,
    validation_context
):

    result = validate_output(
        valid_output,
        sample_request,
        validation_context
    )

    assert (
        result["validation"]["evidence_reference_status"]
        == "VALID"
    )

    assert (
        result["validation"]["factor_mapping_status"]
        == "VALID"
    )


def test_markdown_json_fence_is_accepted(
    valid_output,
    sample_request,
    validation_context
):

    factor_mapping, evidence_validation = validation_context

    raw_output = (
        "```json\n"
        + json.dumps(valid_output)
        + "\n```"
    )

    result = OutputValidationService.validate(
        raw_output=raw_output,
        request=sample_request,
        factor_mapping=factor_mapping,
        evidence_validation=evidence_validation
    )

    assert result["explanation_status"] == "SUCCESS"


def test_empty_output_is_rejected(
    sample_request,
    validation_context
):

    factor_mapping, evidence_validation = validation_context

    with pytest.raises(OutputValidationError):

        OutputValidationService.validate(
            raw_output="",
            request=sample_request,
            factor_mapping=factor_mapping,
            evidence_validation=evidence_validation
        )


def test_invalid_json_is_rejected(
    sample_request,
    validation_context
):

    factor_mapping, evidence_validation = validation_context

    with pytest.raises(
        OutputValidationError,
        match="not valid JSON"
    ):

        OutputValidationService.validate(
            raw_output="{invalid json}",
            request=sample_request,
            factor_mapping=factor_mapping,
            evidence_validation=evidence_validation
        )


def test_non_object_json_is_rejected(
    sample_request,
    validation_context
):

    factor_mapping, evidence_validation = validation_context

    with pytest.raises(
        OutputValidationError,
        match="JSON object"
    ):

        OutputValidationService.validate(
            raw_output=json.dumps(["not", "an", "object"]),
            request=sample_request,
            factor_mapping=factor_mapping,
            evidence_validation=evidence_validation
        )


def test_mismatched_request_id_is_rejected(
    valid_output,
    sample_request,
    validation_context
):

    valid_output["request_id"] = "REQ-WRONG"

    with pytest.raises(
        OutputValidationError,
        match="request_id"
    ):

        validate_output(
            valid_output,
            sample_request,
            validation_context
        )


def test_mismatched_explanation_id_is_rejected(
    valid_output,
    sample_request,
    validation_context
):

    valid_output["explanation_id"] = "EXP-WRONG"

    with pytest.raises(
        OutputValidationError,
        match="explanation_id"
    ):

        validate_output(
            valid_output,
            sample_request,
            validation_context
        )


def test_mismatched_domain_is_rejected(
    valid_output,
    sample_request,
    validation_context
):

    valid_output["domain"] = "DEVICE"

    with pytest.raises(
        OutputValidationError,
        match="domain"
    ):

        validate_output(
            valid_output,
            sample_request,
            validation_context
        )


def test_mismatched_source_agent_is_rejected(
    valid_output,
    sample_request,
    validation_context
):

    valid_output["source_agent_id"] = "M4"

    with pytest.raises(
        OutputValidationError,
        match="source_agent_id"
    ):

        validate_output(
            valid_output,
            sample_request,
            validation_context
        )


def test_unknown_factor_id_is_rejected(
    valid_output,
    sample_request,
    validation_context
):

    valid_output["decision_explanation"]["contributing_factors"][0][
        "factor_id"
    ] = "F999"

    with pytest.raises(
        OutputValidationError,
        match="Unknown contributing factor ID"
    ):

        validate_output(
            valid_output,
            sample_request,
            validation_context
        )


def test_unknown_evidence_id_in_factor_is_rejected(
    valid_output,
    sample_request,
    validation_context
):

    valid_output["decision_explanation"]["contributing_factors"][0][
        "evidence_ids"
    ] = ["EV999"]

    with pytest.raises(
        OutputValidationError,
        match="Invalid evidence ID"
    ):

        validate_output(
            valid_output,
            sample_request,
            validation_context
        )


def test_evidence_mapped_to_different_factor_is_rejected(
    valid_output,
    sample_request,
    validation_context
):

    valid_output["decision_explanation"]["contributing_factors"][0][
        "evidence_ids"
    ] = ["EV002"]

    with pytest.raises(
        OutputValidationError,
        match="not mapped to factor"
    ):

        validate_output(
            valid_output,
            sample_request,
            validation_context
        )


def test_unknown_evidence_reference_is_rejected(
    valid_output,
    sample_request,
    validation_context
):

    valid_output["evidence_references"][0]["evidence_id"] = "EV999"

    with pytest.raises(
        OutputValidationError,
        match="Unknown or invalid evidence reference"
    ):

        validate_output(
            valid_output,
            sample_request,
            validation_context
        )


def test_mismatched_source_id_is_rejected(
    valid_output,
    sample_request,
    validation_context
):

    valid_output["evidence_references"][0]["source_id"] = "SRC999"

    with pytest.raises(
        OutputValidationError,
        match="Source ID mismatch"
    ):

        validate_output(
            valid_output,
            sample_request,
            validation_context
        )


def test_duplicate_evidence_reference_is_rejected(
    valid_output,
    sample_request,
    validation_context
):

    valid_output["evidence_references"].append({
        "evidence_id": "EV001",
        "source_id": "SRC001"
    })

    with pytest.raises(
        OutputValidationError,
        match="Duplicate evidence reference"
    ):

        validate_output(
            valid_output,
            sample_request,
            validation_context
        )


def test_duplicate_factor_explanation_is_rejected(
    valid_output,
    sample_request,
    validation_context
):

    valid_output["decision_explanation"]["contributing_factors"].append({
        "factor_id": "F001",
        "explanation": "Duplicate factor explanation.",
        "evidence_ids": ["EV001"]
    })

    with pytest.raises(
        OutputValidationError,
        match="Duplicate contributing factor ID"
    ):

        validate_output(
            valid_output,
            sample_request,
            validation_context
        )
