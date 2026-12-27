
import copy
import json

import pytest
from pydantic import ValidationError

from app.agents.explanation_agent import ExplanationAgent


@pytest.fixture
def care_payload():
    with open(
        "input/sample_care_h1.json",
        encoding="utf-8"
    ) as file:
        return json.load(file)


@pytest.fixture
def device_payload():
    with open(
        "input/sample_device_m4.json",
        encoding="utf-8"
    ) as file:
        return json.load(file)


class MockExplanationGraph:
    """
    Mock LangGraph workflow for ExplanationAgent unit tests.

    This mock verifies the agent interface without invoking
    Gemini or performing external API calls.
    """

    def __init__(self):
        self.last_input = None
        self.invocation_count = 0

    def invoke(self, state):
        self.last_input = copy.deepcopy(state)
        self.invocation_count += 1

        payload = state["request_payload"]

        evidence_ids = {
            item["evidence_id"]
            for item in payload.get("evidence", [])
        }

        factor_mapping_valid = all(
            evidence_id in evidence_ids
            for factor in payload.get(
                "contributing_factors", []
            )
            for evidence_id in factor.get(
                "evidence_ids", []
            )
        )

        factor_mapping_status = (
            "VALID" if factor_mapping_valid else "INVALID"
        )

        evidence_validation_status = (
            "VALID" if factor_mapping_valid else "INVALID"
        )

        source_agent = payload["source_agent"]

        explanation_context = {
            "agent_id": "S5",
            "source_agent": {
                "agent_id": source_agent["agent_id"],
                "agent_name": source_agent["agent_name"]
            },
            "domain": payload["domain"],
            "decision": payload["decision"].copy(),
            "contributing_factors": copy.deepcopy(
                payload.get("contributing_factors", [])
            ),
            "evidence": copy.deepcopy(
                payload.get("evidence", [])
            )
        }

        return {
            "request_payload": copy.deepcopy(payload),
            "request": copy.deepcopy(payload),
            "factor_mapping": {
                "overall_mapping_status": (
                    factor_mapping_status
                )
            },
            "evidence_validation": {
                "overall_status": (
                    evidence_validation_status
                )
            },
            "uncertainty_information": {},
            "explanation_context": explanation_context,
            "processing_status": "RESPONSE_CONSTRUCTED",
            "generation_status": "VALIDATED",
            "response": {
                "explanation_status": "SUCCESS"
            },
            "error": None
        }


@pytest.fixture
def mock_graph():
    return MockExplanationGraph()


@pytest.fixture
def agent(mock_graph):
    return ExplanationAgent(graph=mock_graph)


def test_care_request_processing(
    agent,
    care_payload,
    mock_graph
):
    result = agent.process_request(care_payload)

    assert result["request_payload"]["domain"] == "CARE"

    assert (
        result["request_payload"]["source_agent"]["agent_id"]
        == "H1"
    )

    assert result["processing_status"] == "RESPONSE_CONSTRUCTED"

    assert result["response"]["explanation_status"] == "SUCCESS"

    assert mock_graph.invocation_count == 1


def test_device_request_processing(
    agent,
    device_payload,
    mock_graph
):
    result = agent.process_request(device_payload)

    assert result["request_payload"]["domain"] == "DEVICE"

    assert (
        result["request_payload"]["source_agent"]["agent_id"]
        == "M4"
    )

    assert result["processing_status"] == "RESPONSE_CONSTRUCTED"

    assert result["response"]["explanation_status"] == "SUCCESS"

    assert mock_graph.invocation_count == 1


def test_valid_evidence_processing(
    agent,
    care_payload
):
    result = agent.process_request(care_payload)

    assert (
        result["factor_mapping"]["overall_mapping_status"]
        == "VALID"
    )

    assert (
        result["evidence_validation"]["overall_status"]
        == "VALID"
    )


def test_invalid_evidence_reference_detected(
    agent,
    care_payload
):
    payload = copy.deepcopy(care_payload)

    payload["contributing_factors"][0]["evidence_ids"] = [
        "EV999"
    ]

    result = agent.process_request(payload)

    assert (
        result["factor_mapping"]["overall_mapping_status"]
        == "INVALID"
    )

    assert (
        result["evidence_validation"]["overall_status"]
        == "INVALID"
    )


def test_generation_is_validated(
    agent,
    care_payload
):
    result = agent.process_request(care_payload)

    assert result["generation_status"] == "VALIDATED"

    assert result["response"]["explanation_status"] == "SUCCESS"


def test_invalid_input_rejected(
    agent,
    care_payload,
    mock_graph
):
    payload = copy.deepcopy(care_payload)

    del payload["request_id"]

    with pytest.raises(ValidationError):
        agent.process_request(payload)

    # Invalid input must not reach the LangGraph workflow.
    assert mock_graph.invocation_count == 0


def test_explanation_context_preserved(
    agent,
    care_payload
):
    result = agent.process_request(care_payload)

    context = result["explanation_context"]

    assert context["agent_id"] == "S5"

    assert context["source_agent"]["agent_id"] == "H1"

    assert context["domain"] == "CARE"

    assert len(context["contributing_factors"]) == 2


def test_agent_identity():
    agent = ExplanationAgent(
        graph=MockExplanationGraph()
    )

    assert agent.get_agent_id() == "S5"

    assert agent.get_agent_name() == "Explanation Agent"


def test_non_dictionary_payload_rejected(
    agent
):
    with pytest.raises(TypeError):
        agent.process_request("invalid payload")


def test_graph_result_is_returned_unchanged(
    care_payload
):
    class CustomGraph:
        def invoke(self, state):
            return {
                "processing_status": "CUSTOM_STATUS",
                "generation_status": "CUSTOM_GENERATION",
                "response": {
                    "explanation_status": "SUCCESS"
                }
            }

    agent = ExplanationAgent(graph=CustomGraph())

    result = agent.process_request(care_payload)

    assert result["processing_status"] == "CUSTOM_STATUS"

    assert result["generation_status"] == "CUSTOM_GENERATION"
