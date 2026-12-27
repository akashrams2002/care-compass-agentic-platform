
import json

import pytest

from app.integrations.s6_handoff_export import (
    S6HandoffExporter,
    S6HandoffExportError,
    export_s6_handoff,
)


@pytest.fixture
def valid_operator_request():
    return {
        "request_id": "REQ-CARE-001",
        "user_query": "Explain the clinical risk assessment.",
        "user_id": "TEST-USER",
        "user_role": "operator",
        "case_id": "CASE-001",
        "workflow_id": "WF-001",
        "request_context": {
            "source_component": "C2",
            "c1_decision_id": "DEC-001",
        },
        "access_context": {
            "authorized": True,
        },
        "agent_outputs": [
            {
                "agent_id": "H1",
                "agent_name": "Clinical Risk Agent",
                "status": "SUCCESS",
                "output": {
                    "message": "Illustrative specialist output"
                },
                "provenance": {
                    "source_component": "C2",
                    "execution_id": "EXEC-H1-001",
                    "mock_execution": True,
                },
            },
            {
                "agent_id": "S5",
                "agent_name": "Explanation Agent",
                "status": "SUCCESS",
                "output": {
                    "explanation_status": "SUCCESS",
                    "source_agent_id": "H1",
                    "decision_explanation": {
                        "summary": "Illustrative explanation."
                    },
                    "evidence_references": [
                        {
                            "evidence_id": "EV001",
                            "source_id": "SRC001",
                        }
                    ],
                },
                "provenance": {
                    "source_component": "S5",
                    "source_agent_id": "H1",
                    "source_execution_id": "EXEC-H1-001",
                    "mock_execution": True,
                },
            },
        ],
        "integration_metadata": {
            "source": "C1_TO_C2_TO_S6",
            "workflow_id": "WF-001",
            "decision_id": "DEC-001",
            "request_id": "REQ-CARE-001",
            "contains_mock_data": True,
            "s5_orchestration": {
                "status": "SUCCESS",
                "selected_agent_ids": ["H1"],
                "explanations_generated": 1,
            },
        },
    }


def test_valid_request_passes_validation(valid_operator_request):
    result = S6HandoffExporter.validate(valid_operator_request)

    assert result["request_id"] == "REQ-CARE-001"
    assert result["workflow_id"] == "WF-001"
    assert len(result["agent_outputs"]) == 2


def test_export_creates_json_file(
    tmp_path,
    valid_operator_request,
):
    output_path = tmp_path / "s6_handoff.json"

    result = export_s6_handoff(
        valid_operator_request,
        output_path,
    )

    assert output_path.exists()
    assert result["status"] == "SUCCESS"
    assert result["output_path"] == str(output_path.resolve())


def test_exported_json_can_be_loaded(
    tmp_path,
    valid_operator_request,
):
    output_path = tmp_path / "s6_handoff.json"

    export_s6_handoff(
        valid_operator_request,
        output_path,
    )

    with output_path.open(encoding="utf-8") as file:
        exported_data = json.load(file)

    assert exported_data["request_id"] == "REQ-CARE-001"
    assert exported_data["user_role"] == "operator"


def test_s5_explanation_is_preserved(
    tmp_path,
    valid_operator_request,
):
    output_path = tmp_path / "s6_handoff.json"

    export_s6_handoff(
        valid_operator_request,
        output_path,
    )

    with output_path.open(encoding="utf-8") as file:
        exported_data = json.load(file)

    s5_outputs = [
        item
        for item in exported_data["agent_outputs"]
        if item.get("agent_id") == "S5"
    ]

    assert len(s5_outputs) == 1

    explanation = s5_outputs[0]["output"]

    assert explanation["explanation_status"] == "SUCCESS"
    assert explanation["source_agent_id"] == "H1"
    assert explanation["evidence_references"][0]["evidence_id"] == "EV001"


def test_original_c2_output_is_preserved(
    tmp_path,
    valid_operator_request,
):
    original_c2_output = valid_operator_request["agent_outputs"][0].copy()

    output_path = tmp_path / "s6_handoff.json"

    export_s6_handoff(
        valid_operator_request,
        output_path,
    )

    with output_path.open(encoding="utf-8") as file:
        exported_data = json.load(file)

    assert original_c2_output in exported_data["agent_outputs"]


def test_mock_provenance_is_preserved(
    tmp_path,
    valid_operator_request,
):
    output_path = tmp_path / "s6_handoff.json"

    export_s6_handoff(
        valid_operator_request,
        output_path,
    )

    with output_path.open(encoding="utf-8") as file:
        exported_data = json.load(file)

    for item in exported_data["agent_outputs"]:
        assert item["provenance"]["mock_execution"] is True


def test_export_does_not_modify_original_request(
    tmp_path,
    valid_operator_request,
):
    import copy

    original_request = copy.deepcopy(valid_operator_request)

    export_s6_handoff(
        valid_operator_request,
        tmp_path / "s6_handoff.json",
    )

    assert valid_operator_request == original_request


def test_missing_user_query_is_rejected():
    request = {
        "user_id": "TEST-USER",
        "user_role": "operator",
    }

    with pytest.raises(
        S6HandoffExportError,
        match="user_query",
    ):
        S6HandoffExporter.validate(request)


def test_empty_user_query_is_rejected(valid_operator_request):
    valid_operator_request["user_query"] = "   "

    with pytest.raises(
        S6HandoffExportError,
        match="user_query",
    ):
        S6HandoffExporter.validate(valid_operator_request)


def test_invalid_request_context_is_rejected(
    valid_operator_request,
):
    valid_operator_request["request_context"] = []

    with pytest.raises(
        S6HandoffExportError,
        match="request_context",
    ):
        S6HandoffExporter.validate(valid_operator_request)


def test_invalid_agent_outputs_type_is_rejected(
    valid_operator_request,
):
    valid_operator_request["agent_outputs"] = {}

    with pytest.raises(
        S6HandoffExportError,
        match="agent_outputs",
    ):
        S6HandoffExporter.validate(valid_operator_request)


def test_invalid_agent_output_item_is_rejected(
    valid_operator_request,
):
    valid_operator_request["agent_outputs"].append("invalid")

    with pytest.raises(
        S6HandoffExportError,
        match="agent_outputs",
    ):
        S6HandoffExporter.validate(valid_operator_request)


def test_non_json_compatible_data_is_rejected(
    valid_operator_request,
):
    valid_operator_request["request_context"]["invalid"] = object()

    with pytest.raises(
        S6HandoffExportError,
        match="JSON-compatible",
    ):
        S6HandoffExporter.validate(valid_operator_request)


def test_nested_output_directory_is_created(
    tmp_path,
    valid_operator_request,
):
    output_path = (
        tmp_path
        / "exports"
        / "s6"
        / "s6_handoff.json"
    )

    result = export_s6_handoff(
        valid_operator_request,
        output_path,
    )

    assert output_path.exists()
    assert result["status"] == "SUCCESS"


def test_export_metadata_counts_s5_explanations(
    tmp_path,
    valid_operator_request,
):
    output_path = tmp_path / "s6_handoff.json"

    result = export_s6_handoff(
        valid_operator_request,
        output_path,
    )

    assert result["agent_output_count"] == 2
    assert result["s5_explanation_count"] == 1
    assert result["request_id"] == "REQ-CARE-001"
    assert result["workflow_id"] == "WF-001"


def test_existing_export_file_can_be_replaced(
    tmp_path,
    valid_operator_request,
):
    output_path = tmp_path / "s6_handoff.json"
    output_path.write_text("old content", encoding="utf-8")

    export_s6_handoff(
        valid_operator_request,
        output_path,
    )

    with output_path.open(encoding="utf-8") as file:
        exported_data = json.load(file)

    assert exported_data["request_id"] == "REQ-CARE-001"
