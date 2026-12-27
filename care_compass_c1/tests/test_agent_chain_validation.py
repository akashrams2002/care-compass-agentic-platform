
from copy import deepcopy

from app.routing.agent_selector import select_agent_chain
from app.validation.agent_chain_validator import validate_agent_chain


SCENARIOS = ["SCN1", "SCN2", "SCN3", "SCN4", "SCN5"]


def test_all_scenarios_pass_validation():
    """Every configured scenario should pass chain validation."""

    for scenario in SCENARIOS:
        selected_chain = select_agent_chain(scenario)

        result = validate_agent_chain(
            scenario,
            selected_chain
        )

        assert result["validation_status"] == "SUCCESS"
        assert result["routing_ready"] is True
        assert result["execution_started"] is False
        assert result["validation_errors"] == []


def test_scn3_agent_count():
    """SCN3 should contain six agents."""

    selected_chain = select_agent_chain("SCN3")

    result = validate_agent_chain(
        "SCN3",
        selected_chain
    )

    assert result["total_agents"] == 6


def test_scn3_execution_groups():
    """SCN3 should contain three execution groups."""

    selected_chain = select_agent_chain("SCN3")

    result = validate_agent_chain(
        "SCN3",
        selected_chain
    )

    assert len(result["execution_groups"]) == 3


def test_modified_agent_chain_fails_validation():
    """A modified agent ID must not pass validation."""

    selected_chain = select_agent_chain("SCN3")
    modified_chain = deepcopy(selected_chain)

    modified_chain["execution_groups"][0]["agents"][0][
        "agent_id"
    ] = "INVALID_AGENT"

    result = validate_agent_chain(
        "SCN3",
        modified_chain
    )

    assert result["validation_status"] == "FAILED"
    assert result["routing_ready"] is False
    assert result["execution_started"] is False


def test_modified_execution_mode_fails_validation():
    """An unsupported execution mode must fail validation."""

    selected_chain = select_agent_chain("SCN3")
    modified_chain = deepcopy(selected_chain)

    modified_chain["execution_groups"][0]["mode"] = "random"

    result = validate_agent_chain(
        "SCN3",
        modified_chain
    )

    assert result["validation_status"] == "FAILED"


def test_modified_agent_count_fails_validation():
    """An incorrect total agent count must fail validation."""

    selected_chain = select_agent_chain("SCN3")
    modified_chain = deepcopy(selected_chain)

    modified_chain["total_agents"] = 100

    result = validate_agent_chain(
        "SCN3",
        modified_chain
    )

    assert result["validation_status"] == "FAILED"


def test_unknown_workflow_fails_validation():
    """An unknown workflow must not be accepted."""

    result = validate_agent_chain(
        "SCN999",
        {}
    )

    assert result["validation_status"] == "FAILED"
    assert result["routing_ready"] is not True


def test_invalid_input_fails_validation():
    """Invalid input types must be rejected."""

    result = validate_agent_chain(
        "SCN3",
        None
    )

    assert result["validation_status"] == "FAILED"
