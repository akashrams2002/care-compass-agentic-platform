
import copy

import pytest

from app.integrations.c2_adapter import (
    C2AdapterError,
    build_c2_invocation_envelope,
    invoke_s5_from_c2,
)


def make_c2_result():
    return {
        "c2_status": "EXECUTION_COMPLETED",
        "execution_authorized": True,
        "execution_status": "SUCCESS",
        "aggregated_result": {
            "request_id": "REQ-001",
            "decision_id": "DEC-001",
            "workflow_id": "WF-001",
            "status": "SUCCESS",
            "total_agents": 1,
            "agent_results": [
                {
                    "execution_id": "EXEC-001",
                    "agent_id": "H1",
                    "agent_name": "Clinical Risk Agent",
                    "status": "SUCCESS",
                    "mock_execution": True,
                    "output": {
                        "message": "Mock clinical risk result"
                    },
                    "group_id": "G1",
                    "execution_mode": "parallel",
                }
            ],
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


class MockExplanationGraph:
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


def test_build_c2_invocation_envelope_from_outer_envelope():
    envelope = build_c2_invocation_envelope(
        c2_result=make_c2_result(),
        selected_agent_id="H1",
        explanation_request=make_explanation_request(),
    )

    assert envelope.source_component == "C2"
    assert envelope.selected_agent_id == "H1"
    assert envelope.selected_agent_name == "Clinical Risk Agent"
    assert envelope.source_request_id == "REQ-001"
    assert envelope.source_decision_id == "DEC-001"
    assert envelope.workflow_id == "WF-001"
    assert envelope.mock_execution is True


def test_invoke_s5_from_c2_returns_successful_response():
    graph = MockExplanationGraph()

    result = invoke_s5_from_c2(
        c2_result=make_c2_result(),
        selected_agent_id="H1",
        explanation_request=make_explanation_request(),
        graph=graph,
    )

    assert result.source_component == "C2"
    assert result.selected_agent_id == "H1"
    assert result.source_request_id == "REQ-001"
    assert result.source_decision_id == "DEC-001"
    assert result.workflow_id == "WF-001"
    assert result.mock_execution is True
    assert result.explanation_response.explanation_status == "SUCCESS"
    assert len(graph.invocations) == 1


def test_c2_adapter_rejects_incomplete_execution_status():
    c2_result = make_c2_result()
    c2_result["c2_status"] = "EXECUTION_RUNNING"

    with pytest.raises(
        C2AdapterError,
        match="has not completed successfully",
    ):
        build_c2_invocation_envelope(
            c2_result,
            "H1",
            make_explanation_request(),
        )


def test_c2_adapter_rejects_unauthorized_execution():
    c2_result = make_c2_result()
    c2_result["execution_authorized"] = False

    with pytest.raises(
        C2AdapterError,
        match="was not authorized",
    ):
        build_c2_invocation_envelope(
            c2_result,
            "H1",
            make_explanation_request(),
        )


def test_c2_adapter_rejects_missing_selected_agent():
    with pytest.raises(
        C2AdapterError,
        match="was not found",
    ):
        build_c2_invocation_envelope(
            make_c2_result(),
            "H2",
            make_explanation_request(),
        )


def test_c2_adapter_rejects_failed_agent_execution():
    c2_result = make_c2_result()
    c2_result["aggregated_result"]["agent_results"][0]["status"] = "FAILED"

    with pytest.raises(
        C2AdapterError,
        match="failed or incomplete",
    ):
        build_c2_invocation_envelope(
            c2_result,
            "H1",
            make_explanation_request(),
        )


def test_c2_adapter_rejects_decision_id_mismatch():
    explanation_request = make_explanation_request()
    explanation_request["decision"]["decision_id"] = "DEC-999"

    with pytest.raises(
        C2AdapterError,
        match="decision_id does not match",
    ):
        build_c2_invocation_envelope(
            make_c2_result(),
            "H1",
            explanation_request,
        )


def test_c2_adapter_rejects_unsuccessful_s5_response():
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

    graph = MockExplanationGraph(
        response_override=invalid_response
    )

    with pytest.raises(
        C2AdapterError,
        match="did not produce a successful explanation",
    ):
        invoke_s5_from_c2(
            c2_result=make_c2_result(),
            selected_agent_id="H1",
            explanation_request=make_explanation_request(),
            graph=graph,
        )
