
import json

import pytest

from pathlib import Path

from app.c2.agents.registry import (
    AgentRegistry,
    AgentRegistryError,
    AgentResolutionError,
)


PROJECT_ROOT = Path(__file__).resolve().parents[2]

REGISTRY_FILE = (
    PROJECT_ROOT
    / "app"
    / "c2"
    / "config"
    / "agent_registry.json"
)


@pytest.fixture
def registry():

    return AgentRegistry(REGISTRY_FILE)


def test_registry_loads_successfully(registry):

    assert registry.count() == 23


def test_care_agent_resolution(registry):

    agent = registry.resolve_execution_agent(
        "CARE",
        "H1"
    )

    assert agent.component == "Patient Risk Agent"

    assert agent.component_type == "Function"


def test_device_agent_resolution(registry):

    agent = registry.resolve_execution_agent(
        "DEVICE",
        "M1"
    )

    assert agent.component == "Asset Identity Agent"


def test_shared_agent_resolution(registry):

    agent = registry.resolve_execution_agent(
        "SHARED",
        "S1"
    )

    assert agent.component == "Data Quality Agent"

    assert agent.is_executable_agent is True


def test_same_agent_id_can_exist_in_different_demos(registry):

    care_agent = registry.resolve(
        "CARE",
        "S3"
    )

    device_agent = registry.resolve(
        "DEVICE",
        "S3"
    )

    assert care_agent.demo == "CARE"

    assert device_agent.demo == "DEVICE"

    assert care_agent.key != device_agent.key


def test_shared_service_is_resolved_separately(registry):

    service = registry.resolve_shared_service(
        "SHARED",
        "C3"
    )

    assert service.component_type == "Shared Service"

    assert service.is_shared_service is True


def test_shared_service_cannot_be_resolved_as_execution_agent(registry):

    with pytest.raises(AgentResolutionError):

        registry.resolve_execution_agent(
            "SHARED",
            "C3"
        )


def test_unknown_agent_is_rejected(registry):

    with pytest.raises(AgentResolutionError):

        registry.resolve(
            "DEVICE",
            "UNKNOWN"
        )


def test_demo_matching_is_case_insensitive(registry):

    agent = registry.resolve(
        "device",
        "M1"
    )

    assert agent.demo == "DEVICE"


def test_resolve_many(registry):

    agents = registry.resolve_many([

        {
            "demo": "DEVICE",
            "agent_id": "M1"
        },

        {
            "demo": "DEVICE",
            "agent_id": "M2"
        },

        {
            "demo": "SHARED",
            "agent_id": "S1"
        },

    ])

    assert len(agents) == 3


def test_list_by_demo(registry):

    device_agents = registry.list_by_demo(
        "DEVICE"
    )

    assert len(device_agents) > 0

    assert all(
        agent.demo == "DEVICE"
        for agent in device_agents
    )


def test_registry_metadata(registry):

    metadata = registry.get_registry_metadata()

    assert "CARE" in metadata["demos"]

    assert "DEVICE" in metadata["demos"]

    assert "SHARED" in metadata["demos"]


def test_duplicate_registry_entries_are_rejected(tmp_path):

    registry_data = {

        "agents": [

            {
                "demo": "DEVICE",
                "agent_id": "M1",
                "component": "Agent One",
                "component_type": "Function",
                "responsibility": "Test agent."
            },

            {
                "demo": "DEVICE",
                "agent_id": "M1",
                "component": "Agent Two",
                "component_type": "Function",
                "responsibility": "Duplicate agent."
            }

        ]

    }

    registry_file = tmp_path / "duplicate_registry.json"

    registry_file.write_text(
        json.dumps(registry_data),
        encoding="utf-8"
    )

    with pytest.raises(AgentRegistryError):

        AgentRegistry(registry_file)


def test_missing_registry_file_is_rejected(tmp_path):

    missing_file = tmp_path / "missing.json"

    with pytest.raises(AgentRegistryError):

        AgentRegistry(missing_file)

