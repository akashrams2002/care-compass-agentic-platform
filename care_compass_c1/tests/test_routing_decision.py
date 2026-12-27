
from copy import deepcopy

from app.routing.agent_selector import select_agent_chain
from app.routing.routing_decision import build_routing_decision


def test_valid_chain_produces_c2_ready_decision():
    """A valid selected chain should produce a routing-ready decision."""

    selected_chain = select_agent_chain("SCN3")

    result = build_routing_decision(
        "SCN3",
        selected_chain,
    )

    assert result["status"] == "READY_FOR_C2"
    assert result["routing_ready"] is True
    assert result["execution_started"] is False
    assert result["handoff"]["target"] == "C2"
    assert result["handoff"]["ready"] is True
    assert result["handoff"]["execution_permission"] is False


def test_routing_decision_preserves_workflow_details():
    """The routing decision should preserve the selected workflow."""

    selected_chain = select_agent_chain("SCN3")

    result = build_routing_decision(
        "SCN3",
        selected_chain,
    )

    assert result["workflow"]["workflow_id"] == "SCN3"
    assert result["workflow"]["workflow_name"] == "Device Failure"


def test_routing_decision_preserves_agent_groups():
    """The selected groups and agent count should be preserved."""

    selected_chain = select_agent_chain("SCN3")

    result = build_routing_decision(
        "SCN3",
        selected_chain,
    )

    assert result["agent_chain"]["total_agents"] == 6
    assert len(result["agent_chain"]["execution_groups"]) == 3


def test_routing_decision_preserves_shared_services():
    """Conditional shared services should be included."""

    selected_chain = select_agent_chain("SCN3")

    result = build_routing_decision(
        "SCN3",
        selected_chain,
    )

    assert result["conditional_shared_services"] == (
        selected_chain["conditional_shared_services"]
    )


def test_classification_details_are_preserved():
    """Classification information should be included when provided."""

    selected_chain = select_agent_chain("SCN3")

    classification = {
        "intent": "device_failure",
        "domain": "medtech",
        "entities": {"device": "example"},
        "confidence": 0.95,
    }

    result = build_routing_decision(
        "SCN3",
        selected_chain,
        classification=classification,
        request_id="test-request-001",
    )

    assert result["request_id"] == "test-request-001"
    assert result["classification"]["intent"] == "device_failure"
    assert result["classification"]["domain"] == "medtech"
    assert result["classification"]["confidence"] == 0.95


def test_modified_chain_fails_routing_readiness():
    """An invalid agent ID must prevent C2 handoff readiness."""

    selected_chain = select_agent_chain("SCN3")
    modified_chain = deepcopy(selected_chain)

    modified_chain["execution_groups"][0]["agents"][0][
        "agent_id"
    ] = "INVALID_AGENT"

    result = build_routing_decision(
        "SCN3",
        modified_chain,
    )

    assert result["status"] == "VALIDATION_FAILED"
    assert result["routing_ready"] is False
    assert result["handoff"]["ready"] is False
    assert result["execution_started"] is False
    assert result["handoff"]["execution_permission"] is False


def test_unknown_workflow_is_not_routing_ready():
    """An unknown workflow must not be handed off to C2."""

    result = build_routing_decision(
        "SCN999",
        {},
    )

    assert result["routing_ready"] is False
    assert result["execution_started"] is False
    assert result["handoff"]["ready"] is False


def test_invalid_chain_input_is_rejected():
    """Invalid chain input must return a failed decision."""

    result = build_routing_decision(
        "SCN3",
        None,
    )

    assert result["status"] == "FAILED"
    assert result["routing_ready"] is False
    assert result["execution_started"] is False
    assert result["validation"]["validation_errors"]
