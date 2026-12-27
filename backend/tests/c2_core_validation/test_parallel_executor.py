from dataclasses import replace

import app.c2.supervisor.parallel_executor as parallel_executor_module
import pytest

from app.c2.supervisor.parallel_executor import (
    ParallelExecutor,
    ParallelExecutionError,
)
from app.c2.config.settings import settings


@pytest.fixture
def executor():

    return ParallelExecutor()


@pytest.fixture
def parallel_group():

    return {
        "group_id": "SCN3_G1",
        "mode": "parallel",
        "agents": [
            {"agent_id": "M1", "demo": "DEVICE"},
            {"agent_id": "M2", "demo": "DEVICE"},
            {"agent_id": "M6", "demo": "DEVICE"},
        ],
    }


def test_parallel_group_executes_successfully(
    executor,
    parallel_group
):

    result = executor.execute(
        group=parallel_group,
        request_id="REQ-001",
        workflow_id="SCN3",
        initial_input={
            "device_id": "DEV-100"
        },
    )

    assert result.status == "SUCCESS"

    assert result.total_agents == 3

    assert result.successful_agents == 3

    assert result.failed_agents == 0


def test_parallel_group_preserves_configuration_order(
    executor,
    parallel_group
):

    result = executor.execute(
        group=parallel_group
    )

    assert result.execution_order == [
        "DEVICE/M1",
        "DEVICE/M2",
        "DEVICE/M6",
    ]


def test_parallel_results_preserve_configuration_order(
    executor,
    parallel_group
):

    result = executor.execute(
        group=parallel_group
    )

    assert [
        f"{agent['demo']}/{agent['agent_id']}"
        for agent in result.agent_results
    ] == [
        "DEVICE/M1",
        "DEVICE/M2",
        "DEVICE/M6",
    ]


def test_parallel_results_are_structured(
    executor,
    parallel_group
):

    result = executor.execute(
        group=parallel_group
    )

    output = result.to_dict()

    assert output["group_id"] == "SCN3_G1"

    assert output["mode"] == "parallel"

    assert output["status"] == "SUCCESS"

    assert len(output["agent_results"]) == 3


def test_initial_input_is_preserved(
    executor,
    parallel_group
):

    initial_input = {
        "device_id": "DEV-200",
        "issue": "HIGH_TEMPERATURE",
    }

    result = executor.execute(
        group=parallel_group,
        initial_input=initial_input,
    )

    for agent_result in result.agent_results:

        assert agent_result["input_data"]["device_id"] == (
            "DEV-200"
        )

        assert agent_result["input_data"]["issue"] == (
            "HIGH_TEMPERATURE"
        )


def test_non_parallel_group_is_rejected(
    executor
):

    group = {
        "group_id": "SCN3_G3",
        "mode": "sequential",
        "agents": [
            {"agent_id": "M5", "demo": "DEVICE"}
        ],
    }

    with pytest.raises(ParallelExecutionError):

        executor.execute(group)


def test_missing_group_id_is_rejected(
    executor
):

    group = {
        "mode": "parallel",
        "agents": [
            {"agent_id": "M1", "demo": "DEVICE"}
        ],
    }

    with pytest.raises(ParallelExecutionError):

        executor.execute(group)


def test_empty_agent_list_is_rejected(
    executor
):

    group = {
        "group_id": "TEST_G1",
        "mode": "parallel",
        "agents": [],
    }

    with pytest.raises(ParallelExecutionError):

        executor.execute(group)


def test_unknown_agent_is_rejected(
    executor
):

    group = {
        "group_id": "TEST_G1",
        "mode": "parallel",
        "agents": [
            {"agent_id": "UNKNOWN", "demo": "DEVICE"}
        ],
    }

    with pytest.raises(ParallelExecutionError):

        executor.execute(group)


def test_parallel_execution_can_be_disabled(
    executor,
    parallel_group,
    monkeypatch
):
    disabled_settings = replace(
        settings,
        enable_parallel_execution=False
    )

    monkeypatch.setattr(
        parallel_executor_module,
        "settings",
        disabled_settings
    )

    with pytest.raises(ParallelExecutionError):
        executor.execute(parallel_group)

