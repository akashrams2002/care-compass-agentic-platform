
import pytest

from app.c2.supervisor.sequential_executor import (
    SequentialExecutor,
    SequentialExecutionError,
)


@pytest.fixture
def executor():

    return SequentialExecutor()


@pytest.fixture
def sequential_group():

    return {
        "group_id": "SCN2_G2",
        "mode": "sequential",
        "agents": [
            {"agent_id": "H4", "demo": "CARE"},
            {"agent_id": "H6", "demo": "CARE"},
            {"agent_id": "H5", "demo": "CARE"},
        ],
    }


def test_sequential_group_executes_successfully(
    executor,
    sequential_group
):

    result = executor.execute(
        group=sequential_group,
        request_id="REQ-001",
        workflow_id="SCN2",
        initial_input={
            "patient_id": "PAT-100"
        },
    )

    assert result.status == "SUCCESS"

    assert result.total_agents == 3

    assert result.successful_agents == 3

    assert result.failed_agents == 0


def test_execution_order_is_preserved(
    executor,
    sequential_group
):

    result = executor.execute(
        group=sequential_group
    )

    assert result.execution_order == [
        "CARE/H4",
        "CARE/H6",
        "CARE/H5",
    ]


def test_previous_outputs_are_passed_forward(
    executor,
    sequential_group
):

    result = executor.execute(
        group=sequential_group
    )

    second_agent_input = (
        result.agent_results[1]["input_data"]
    )

    third_agent_input = (
        result.agent_results[2]["input_data"]
    )

    assert len(
        second_agent_input["previous_agent_results"]
    ) == 1

    assert len(
        third_agent_input["previous_agent_results"]
    ) == 2


def test_execution_results_are_structured(
    executor,
    sequential_group
):

    result = executor.execute(
        group=sequential_group
    )

    output = result.to_dict()

    assert output["group_id"] == "SCN2_G2"

    assert output["mode"] == "sequential"

    assert output["status"] == "SUCCESS"

    assert len(output["agent_results"]) == 3


def test_non_sequential_group_is_rejected(
    executor
):

    group = {
        "group_id": "SCN3_G1",
        "mode": "parallel",
        "agents": [
            {"agent_id": "M1", "demo": "DEVICE"}
        ],
    }

    with pytest.raises(SequentialExecutionError):

        executor.execute(group)


def test_missing_group_id_is_rejected(
    executor
):

    group = {
        "mode": "sequential",
        "agents": [
            {"agent_id": "H4", "demo": "CARE"}
        ],
    }

    with pytest.raises(SequentialExecutionError):

        executor.execute(group)


def test_empty_agent_list_is_rejected(
    executor
):

    group = {
        "group_id": "TEST_G1",
        "mode": "sequential",
        "agents": [],
    }

    with pytest.raises(SequentialExecutionError):

        executor.execute(group)


def test_missing_agent_reference_is_rejected(
    executor
):

    group = {
        "group_id": "TEST_G1",
        "mode": "sequential",
        "agents": [
            {"agent_id": "UNKNOWN", "demo": "CARE"}
        ],
    }

    with pytest.raises(Exception):

        executor.execute(group)


def test_initial_input_is_preserved(
    executor,
    sequential_group
):

    initial_input = {
        "patient_id": "PAT-200",
        "event": "MISSED_THERAPY",
    }

    result = executor.execute(
        group=sequential_group,
        initial_input=initial_input,
    )

    assert result.agent_results[0]["input_data"][
        "patient_id"
    ] == "PAT-200"

    assert result.agent_results[0]["input_data"][
        "event"
    ] == "MISSED_THERAPY"


def test_result_contains_no_stopped_agent(
    executor,
    sequential_group
):

    result = executor.execute(
        group=sequential_group
    )

    assert result.stopped_at is None

    assert result.successful_agents == 3

