import copy

import pytest

from app.integrations.s6_adapter import (
    S6AdapterError,
    invoke_s5_for_s6,
)


class MockExplanationGraph:
    """Mock LangGraph workflow for adapter integration tests."""

    def __init__(self, response_override=None):
        self.response_override = response_override
        self.invocations = []

    def invoke(self, state):
        self.invocations.append(copy.deepcopy(state))

        request = state["request_payload"]

        response = self.response_override or {
            "request_id": request["request_id"],
            "explanation_id": request["explanation_id"],
            "domain": request["domain"],
            "source_agent_id": request["source_agent"]["agent_id"],
            "explanation_status": "SUCCESS",
            "decision_explanation": {
                "title": "Explanation",
                "summary": "The selected agent produced this result.",
                "contributing_factors": [],
            },
            "facts": [],
            "assumptions": [],
            "uncertainties": [],
            "evidence_references": [],
            "limitations": [],
            "validation": {
                "evidence_reference_status": "VALID",
                "factor_mapping_status": "VALID",
                "unsupported_claims": [],
            },
            "metadata": {},
        }

        return {"response": response}


def make_operator_request():
    return {
        "request_id": "REQ-001",
        "user_query": "Explain the selected agent result.",
        "user_id": "USER-001",
        "user_role": "operator",
        "case_id": "CASE-001",
        "workflow_id": "WF-001",
        "request_context": {
            "requested_scope": "CARE",
            "source_component": "C2",
            "c1_decision_id": "DEC-001",
        },
        "access_context": {},
        "agent_outputs": [
            {
                "agent_id": "H1",
                "agent_name": "Clinical Risk Agent",
                "group_id": "G1",
                "status": "SUCCESS",
                "output": {
                    "message": "Mock clinical risk result"
                },
                "provenance": {
                    "source_component": "C2",
                    "execution_id": "EXEC-001",
                    "mock_execution": True,
                },
            }
        ],
        "integration_metadata": {
            "source": "C1_TO_C2_TO_S6",
            "decision_id": "DEC-001",
            "workflow_id": "WF-001",
        },
    }


def make_explanation_request():
    return {
        "request_id": "REQ-001",
        "explanation_id": "EXP-001",
        "domain": "CARE",
        "source_agent": {
            "agent_id": "H1",
            "agent_name": "Clinical Risk Agent",
        },
        "decision": {
            "decision_id": "DEC-001",
            "decision_type": "risk_assessment",
            "decision_label": "Clinical Risk",
            "decision_value": "HIGH",
        },
        "contributing_factors": [
            {
                "factor_id": "F001",
                "description": "Elevated clinical risk",
                "value": "HIGH",
                "evidence_ids": ["EV001"],
            }
        ],
        "evidence": [
            {
                "evidence_id": "EV001",
                "source_id": "SRC001",
                "source_type": "clinical_record",
                "description": "Supporting clinical record",
                "snippet": "Illustrative evidence record",
                "metadata": {},
            }
        ],
        "confidence": {
            "score": 0.91,
            "level": "HIGH",
            "explanation": "Illustrative upstream confidence",
        },
        "warnings": [],
        "user_context": {
            "user_role": "operator",
            "language": "en",
        },
        "additional_metadata": {},
    }


def make_test_inputs():
    operator_request = make_operator_request()

    explanation_requests = {
        "H1": make_explanation_request()
    }

    graph = MockExplanationGraph()

    return operator_request, explanation_requests, graph


def test_s6_adapter_adds_successful_explanation():
    operator_request, explanation_requests, graph = make_test_inputs()

    result = invoke_s5_for_s6(
        operator_request=operator_request,
        selected_agent_ids=["H1"],
        explanation_requests=explanation_requests,
        graph=graph,
    )

    assert len(result["agent_outputs"]) == 2

    s5_output = result["agent_outputs"][1]

    assert s5_output["agent_id"] == "S5"
    assert s5_output["agent_name"] == "Explanation Agent"
    assert s5_output["status"] == "SUCCESS"
    assert s5_output["output"]["explanation_status"] == "SUCCESS"

    assert len(graph.invocations) == 1


def test_s6_adapter_preserves_original_c2_output():
    operator_request, explanation_requests, graph = make_test_inputs()

    original_c2_output = copy.deepcopy(
        operator_request["agent_outputs"][0]
    )

    result = invoke_s5_for_s6(
        operator_request=operator_request,
        selected_agent_ids=["H1"],
        explanation_requests=explanation_requests,
        graph=graph,
    )

    assert result["agent_outputs"][0] == original_c2_output


def test_s6_adapter_does_not_modify_original_request():
    operator_request, explanation_requests, graph = make_test_inputs()

    original_request = copy.deepcopy(operator_request)

    invoke_s5_for_s6(
        operator_request=operator_request,
        selected_agent_ids=["H1"],
        explanation_requests=explanation_requests,
        graph=graph,
    )

    assert operator_request == original_request


def test_s6_adapter_preserves_mock_provenance():
    operator_request, explanation_requests, graph = make_test_inputs()

    result = invoke_s5_for_s6(
        operator_request=operator_request,
        selected_agent_ids=["H1"],
        explanation_requests=explanation_requests,
        graph=graph,
    )

    s5_provenance = result["agent_outputs"][1]["provenance"]

    assert s5_provenance["source_component"] == "S5"
    assert s5_provenance["source_agent_id"] == "H1"
    assert s5_provenance["source_execution_id"] == "EXEC-001"
    assert s5_provenance["mock_execution"] is True


def test_s6_adapter_updates_integration_metadata():
    operator_request, explanation_requests, graph = make_test_inputs()

    result = invoke_s5_for_s6(
        operator_request=operator_request,
        selected_agent_ids=["H1"],
        explanation_requests=explanation_requests,
        graph=graph,
    )

    metadata = result["integration_metadata"]

    assert metadata["s5_explanations_added"] == 1
    assert metadata["s5_selected_source_agents"] == ["H1"]
    assert metadata["s5_integration_source"] == "S5"


def test_s6_adapter_rejects_missing_selected_agent():
    operator_request, explanation_requests, graph = make_test_inputs()

    with pytest.raises(S6AdapterError, match="was not found"):
        invoke_s5_for_s6(
            operator_request=operator_request,
            selected_agent_ids=["H2"],
            explanation_requests={"H2": make_explanation_request()},
            graph=graph,
        )

    assert len(graph.invocations) == 0


def test_s6_adapter_rejects_missing_explanation_request():
    operator_request, _, graph = make_test_inputs()

    with pytest.raises(S6AdapterError, match="Missing ExplanationRequest"):
        invoke_s5_for_s6(
            operator_request=operator_request,
            selected_agent_ids=["H1"],
            explanation_requests={},
            graph=graph,
        )

    assert len(graph.invocations) == 0


def test_s6_adapter_rejects_agent_identity_mismatch():
    operator_request, explanation_requests, graph = make_test_inputs()

    explanation_requests["H1"]["source_agent"]["agent_id"] = "H2"

    with pytest.raises(
        S6AdapterError,
        match="does not match the selected C2 agent",
    ):
        invoke_s5_for_s6(
            operator_request=operator_request,
            selected_agent_ids=["H1"],
            explanation_requests=explanation_requests,
            graph=graph,
        )

    assert len(graph.invocations) == 0


def test_s6_adapter_rejects_decision_id_mismatch():
    operator_request, explanation_requests, graph = make_test_inputs()

    explanation_requests["H1"]["decision"]["decision_id"] = "DEC-999"

    with pytest.raises(
        S6AdapterError,
        match="does not match the S6 request decision_id",
    ):
        invoke_s5_for_s6(
            operator_request=operator_request,
            selected_agent_ids=["H1"],
            explanation_requests=explanation_requests,
            graph=graph,
        )

    assert len(graph.invocations) == 0


def test_s6_adapter_rejects_failed_source_agent():
    operator_request, explanation_requests, graph = make_test_inputs()

    operator_request["agent_outputs"][0]["status"] = "FAILED"

    with pytest.raises(
        S6AdapterError,
        match="did not complete successfully",
    ):
        invoke_s5_for_s6(
            operator_request=operator_request,
            selected_agent_ids=["H1"],
            explanation_requests=explanation_requests,
            graph=graph,
        )

    assert len(graph.invocations) == 0


def test_s6_adapter_rejects_duplicate_selected_agent_ids():
    operator_request, explanation_requests, graph = make_test_inputs()

    with pytest.raises(
        S6AdapterError,
        match="duplicate agent IDs",
    ):
        invoke_s5_for_s6(
            operator_request=operator_request,
            selected_agent_ids=["H1", "H1"],
            explanation_requests=explanation_requests,
            graph=graph,
        )

    assert len(graph.invocations) == 0


def test_s6_adapter_rejects_non_successful_s5_response():
    operator_request, explanation_requests, _ = make_test_inputs()

    invalid_response = {
        "request_id": "REQ-001",
        "explanation_id": "EXP-001",
        "domain": "CARE",
        "source_agent_id": "H1",
        "explanation_status": "VALIDATION_FAILED",
        "decision_explanation": None,
        "facts": [],
        "assumptions": [],
        "uncertainties": [],
        "evidence_references": [],
        "limitations": [],
        "validation": {
            "evidence_reference_status": "INVALID",
            "factor_mapping_status": "INVALID",
            "unsupported_claims": [],
        },
        "metadata": {},
    }

    graph = MockExplanationGraph(response_override=invalid_response)

    with pytest.raises(
        S6AdapterError,
        match="did not produce a successful explanation",
    ):
        invoke_s5_for_s6(
            operator_request=operator_request,
            selected_agent_ids=["H1"],
            explanation_requests=explanation_requests,
            graph=graph,
        )
