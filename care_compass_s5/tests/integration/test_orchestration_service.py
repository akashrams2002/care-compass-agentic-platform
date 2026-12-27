
import copy
import json
from pathlib import Path

import pytest

from app.integrations.orchestration_service import (
    S5OrchestrationError,
    S5OrchestrationService,
)


PROJECT_ROOT = Path(__file__).resolve().parents[2]


def load_care_request():
    path = PROJECT_ROOT / "input" / "sample_care_h1.json"

    with path.open("r", encoding="utf-8") as file:
        return json.load(file)


def make_test_inputs():
    """
    Build matching C2 and S6 payloads using the project's
    actual CARE H1 sample ExplanationRequest.
    """
    explanation_h1 = load_care_request()
    explanation_h2 = copy.deepcopy(explanation_h1)

    explanation_h2["source_agent"]["agent_id"] = "H2"
    explanation_h2["source_agent"]["agent_name"] = "H2 Agent"

    request_id = explanation_h1["request_id"]
    decision_id = explanation_h1["decision"]["decision_id"]
    workflow_id = "WF-ORCH-001"

    c2_agents = [
        {
            "execution_id": "EXEC-H1-001",
            "agent_id": "H1",
            "agent_name": explanation_h1["source_agent"]["agent_name"],
            "status": "SUCCESS",
            "mock_execution": True,
            "output": {
                "result": "Illustrative H1 result"
            },
        },
        {
            "execution_id": "EXEC-H2-001",
            "agent_id": "H2",
            "agent_name": "H2 Agent",
            "status": "SUCCESS",
            "mock_execution": True,
            "output": {
                "result": "Illustrative H2 result"
            },
        },
    ]

    c2_result = {
        "c2_status": "EXECUTION_COMPLETED",
        "execution_authorized": True,
        "execution_status": "SUCCESS",
        "request_id": request_id,
        "decision_id": decision_id,
        "workflow_id": workflow_id,
        "aggregated_result": {
            "request_id": request_id,
            "decision_id": decision_id,
            "workflow_id": workflow_id,
            "status": "SUCCESS",
            "agent_results": copy.deepcopy(c2_agents),
        },
    }

    s6_agent_outputs = [
        {
            "agent_id": agent["agent_id"],
            "agent_name": agent["agent_name"],
            "status": "SUCCESS",
            "output": copy.deepcopy(agent["output"]),
            "provenance": {
                "source_component": "C2",
                "execution_id": agent["execution_id"],
                "mock_execution": agent["mock_execution"],
            },
        }
        for agent in c2_agents
    ]

    operator_request = {
        "request_id": request_id,
        "user_query": "Explain the selected specialist results.",
        "user_id": "TEST-USER",
        "user_role": "operator",
        "case_id": None,
        "workflow_id": workflow_id,
        "request_context": {
            "requested_scope": "selected_agents",
            "source_component": "C2",
            "c1_decision_id": decision_id,
            "c2_execution_status": "SUCCESS",
            "c2_total_agents": 2,
        },
        "access_context": {},
        "agent_outputs": copy.deepcopy(s6_agent_outputs),
        "integration_metadata": {
            "source": "C1_TO_C2_TO_S6",
            "workflow_id": workflow_id,
            "decision_id": decision_id,
            "request_id": request_id,
            "total_agent_outputs": 2,
            "mock_agent_outputs": 2,
            "real_agent_outputs": 0,
            "contains_mock_data": True,
            "production_data_verified": False,
        },
    }

    explanation_requests = {
        "H1": explanation_h1,
        "H2": explanation_h2,
    }

    return (
        c2_result,
        operator_request,
        explanation_requests,
    )


class MockExplanationGraph:
    """
    Mock S5 graph returning a schema-valid ExplanationResponse.
    """

    def __init__(self):
        self.invocation_count = 0
        self.received_requests = []

    def invoke(self, state):
        self.invocation_count += 1

        request = copy.deepcopy(state["request_payload"])
        self.received_requests.append(request)

        return {
            "response": {
                "request_id": request["request_id"],
                "explanation_id": request["explanation_id"],
                "domain": request["domain"],
                "source_agent_id": request["source_agent"]["agent_id"],
                "explanation_status": "SUCCESS",
                "decision_explanation": {
                    "title": "Mock Explanation",
                    "summary": (
                        "Illustrative explanation generated "
                        "for orchestration testing."
                    ),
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
                "metadata": {
                    "semantic_support_verified": False,
                },
            }
        }


@pytest.fixture
def test_inputs():
    return make_test_inputs()


@pytest.fixture
def mock_graph():
    return MockExplanationGraph()


@pytest.fixture
def service():
    return S5OrchestrationService()


def test_orchestration_supports_multiple_selected_agents(
    service,
    test_inputs,
    mock_graph,
):
    c2_result, operator_request, explanation_requests = test_inputs

    result = service.enrich_s6_request(
        c2_result=c2_result,
        operator_request=operator_request,
        selected_agent_ids=["H1", "H2"],
        explanation_requests=explanation_requests,
        graph=mock_graph,
    )

    assert mock_graph.invocation_count == 2

    assert len(result["agent_outputs"]) == 4

    explanation_outputs = [
        item
        for item in result["agent_outputs"]
        if item["agent_id"] == "S5"
    ]

    assert len(explanation_outputs) == 2

    assert {
        item["provenance"]["source_agent_id"]
        for item in explanation_outputs
    } == {"H1", "H2"}


def test_orchestration_supports_one_selected_agent(
    service,
    test_inputs,
    mock_graph,
):
    c2_result, operator_request, explanation_requests = test_inputs

    result = service.enrich_s6_request(
        c2_result=c2_result,
        operator_request=operator_request,
        selected_agent_ids=["H1"],
        explanation_requests=explanation_requests,
        graph=mock_graph,
    )

    assert mock_graph.invocation_count == 1

    assert len(result["agent_outputs"]) == 3

    assert (
        result["integration_metadata"]["s5_explanations_added"]
        == 1
    )


def test_original_c2_outputs_are_preserved(
    service,
    test_inputs,
    mock_graph,
):
    c2_result, operator_request, explanation_requests = test_inputs

    original_outputs = copy.deepcopy(
        operator_request["agent_outputs"]
    )

    result = service.enrich_s6_request(
        c2_result=c2_result,
        operator_request=operator_request,
        selected_agent_ids=["H1"],
        explanation_requests=explanation_requests,
        graph=mock_graph,
    )

    assert result["agent_outputs"][:2] == original_outputs


def test_original_operator_request_is_not_modified(
    service,
    test_inputs,
    mock_graph,
):
    c2_result, operator_request, explanation_requests = test_inputs

    original_request = copy.deepcopy(operator_request)

    service.enrich_s6_request(
        c2_result=c2_result,
        operator_request=operator_request,
        selected_agent_ids=["H1"],
        explanation_requests=explanation_requests,
        graph=mock_graph,
    )

    assert operator_request == original_request


def test_mock_provenance_is_preserved(
    service,
    test_inputs,
    mock_graph,
):
    c2_result, operator_request, explanation_requests = test_inputs

    result = service.enrich_s6_request(
        c2_result=c2_result,
        operator_request=operator_request,
        selected_agent_ids=["H1"],
        explanation_requests=explanation_requests,
        graph=mock_graph,
    )

    s5_output = result["agent_outputs"][-1]

    assert s5_output["provenance"]["mock_execution"] is True

    assert (
        s5_output["provenance"]["source_execution_id"]
        == "EXEC-H1-001"
    )

    assert s5_output["provenance"]["source_agent_id"] == "H1"


def test_outer_and_inner_c2_request_ids_must_match(
    service,
    test_inputs,
    mock_graph,
):
    c2_result, operator_request, explanation_requests = test_inputs

    c2_result["request_id"] = "REQ-MISMATCH"

    with pytest.raises(
        S5OrchestrationError,
        match="request_id values do not match",
    ):
        service.enrich_s6_request(
            c2_result=c2_result,
            operator_request=operator_request,
            selected_agent_ids=["H1"],
            explanation_requests=explanation_requests,
            graph=mock_graph,
        )

    assert mock_graph.invocation_count == 0


def test_s6_workflow_id_must_match_c2(
    service,
    test_inputs,
    mock_graph,
):
    c2_result, operator_request, explanation_requests = test_inputs

    operator_request["workflow_id"] = "WF-WRONG"

    with pytest.raises(
        S5OrchestrationError,
        match="workflow_id does not match C2",
    ):
        service.enrich_s6_request(
            c2_result=c2_result,
            operator_request=operator_request,
            selected_agent_ids=["H1"],
            explanation_requests=explanation_requests,
            graph=mock_graph,
        )

    assert mock_graph.invocation_count == 0


def test_s6_decision_id_must_match_c2(
    service,
    test_inputs,
    mock_graph,
):
    c2_result, operator_request, explanation_requests = test_inputs

    operator_request["integration_metadata"]["decision_id"] = (
        "DECISION-WRONG"
    )

    with pytest.raises(
        S5OrchestrationError,
        match="decision_id does not match C2",
    ):
        service.enrich_s6_request(
            c2_result=c2_result,
            operator_request=operator_request,
            selected_agent_ids=["H1"],
            explanation_requests=explanation_requests,
            graph=mock_graph,
        )

    assert mock_graph.invocation_count == 0


def test_missing_selected_agent_is_rejected(
    service,
    test_inputs,
    mock_graph,
):
    c2_result, operator_request, explanation_requests = test_inputs

    with pytest.raises(
        S5OrchestrationError,
        match="was not found",
    ):
        service.enrich_s6_request(
            c2_result=c2_result,
            operator_request=operator_request,
            selected_agent_ids=["H999"],
            explanation_requests={
                "H999": explanation_requests["H1"]
            },
            graph=mock_graph,
        )

    assert mock_graph.invocation_count == 0


def test_missing_explanation_request_is_rejected(
    service,
    test_inputs,
    mock_graph,
):
    c2_result, operator_request, _ = test_inputs

    with pytest.raises(
        S5OrchestrationError,
        match="Missing ExplanationRequest",
    ):
        service.enrich_s6_request(
            c2_result=c2_result,
            operator_request=operator_request,
            selected_agent_ids=["H1", "H2"],
            explanation_requests={},
            graph=mock_graph,
        )

    assert mock_graph.invocation_count == 0


def test_selected_agent_execution_id_must_match(
    service,
    test_inputs,
    mock_graph,
):
    c2_result, operator_request, explanation_requests = test_inputs

    operator_request["agent_outputs"][0]["provenance"][
        "execution_id"
    ] = "EXEC-WRONG"

    with pytest.raises(
        S5OrchestrationError,
        match="execution_id does not match C2",
    ):
        service.enrich_s6_request(
            c2_result=c2_result,
            operator_request=operator_request,
            selected_agent_ids=["H1"],
            explanation_requests=explanation_requests,
            graph=mock_graph,
        )

    assert mock_graph.invocation_count == 0


def test_selected_agent_mock_provenance_must_match(
    service,
    test_inputs,
    mock_graph,
):
    c2_result, operator_request, explanation_requests = test_inputs

    operator_request["agent_outputs"][0]["provenance"][
        "mock_execution"
    ] = False

    with pytest.raises(
        S5OrchestrationError,
        match="mock provenance does not match C2",
    ):
        service.enrich_s6_request(
            c2_result=c2_result,
            operator_request=operator_request,
            selected_agent_ids=["H1"],
            explanation_requests=explanation_requests,
            graph=mock_graph,
        )

    assert mock_graph.invocation_count == 0


def test_duplicate_selected_agent_ids_are_rejected(
    service,
    test_inputs,
    mock_graph,
):
    c2_result, operator_request, explanation_requests = test_inputs

    with pytest.raises(
        S5OrchestrationError,
        match="Duplicate selected agent IDs",
    ):
        service.enrich_s6_request(
            c2_result=c2_result,
            operator_request=operator_request,
            selected_agent_ids=["H1", "H1"],
            explanation_requests=explanation_requests,
            graph=mock_graph,
        )

    assert mock_graph.invocation_count == 0


def test_s5_metadata_records_selected_agents(
    service,
    test_inputs,
    mock_graph,
):
    c2_result, operator_request, explanation_requests = test_inputs

    result = service.enrich_s6_request(
        c2_result=c2_result,
        operator_request=operator_request,
        selected_agent_ids=["H1", "H2"],
        explanation_requests=explanation_requests,
        graph=mock_graph,
    )

    metadata = result["integration_metadata"]

    assert metadata["s5_explanations_added"] == 2

    assert metadata["s5_selected_source_agents"] == [
        "H1",
        "H2",
    ]

    assert metadata["s5_integration_source"] == "S5"


def test_failed_c2_execution_is_rejected(
    service,
    test_inputs,
    mock_graph,
):
    c2_result, operator_request, explanation_requests = test_inputs

    c2_result["execution_authorized"] = False

    with pytest.raises(
        S5OrchestrationError,
        match="not authorized",
    ):
        service.enrich_s6_request(
            c2_result=c2_result,
            operator_request=operator_request,
            selected_agent_ids=["H1"],
            explanation_requests=explanation_requests,
            graph=mock_graph,
        )

    assert mock_graph.invocation_count == 0
