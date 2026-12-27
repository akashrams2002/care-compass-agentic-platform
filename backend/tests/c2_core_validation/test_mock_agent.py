
import pytest

from app.c2.agents.registry import (
    agent_registry,
    AgentResolutionError,
)

from app.c2.agents.mock_agent import (
    MockAgent,
    MockAgentContext,
    MockAgentError,
    MockAgentFactory,
)


def test_mock_agent_creation():

    definition = agent_registry.resolve_execution_agent(
        "DEVICE",
        "M1"
    )

    agent = MockAgentFactory.create(
        definition
    )

    assert isinstance(agent, MockAgent)


def test_mock_agent_executes_successfully():

    definition = agent_registry.resolve_execution_agent(
        "DEVICE",
        "M1"
    )

    agent = MockAgent(definition)

    result = agent.execute(
        MockAgentContext(
            request_id="REQ-001",
            decision_id="DEC-001",
            workflow_id="SCN3",
            demo="DEVICE",
            input_data={
                "device_id": "DEV-100",
                "event": "DEVICE_FAILURE"
            }
        )
    )

    assert result.status == "SUCCESS"

    assert result.mock_execution is True

    assert result.demo == "DEVICE"

    assert result.agent_id == "M1"

    assert result.agent_name == "Asset Identity Agent"


def test_mock_agent_returns_structured_output():

    definition = agent_registry.resolve_execution_agent(
        "CARE",
        "H1"
    )

    agent = MockAgent(definition)

    result = agent.execute(
        MockAgentContext(
            request_id="REQ-002",
            workflow_id="SCN1",
            demo="CARE",
            input_data={
                "patient_id": "PAT-100"
            }
        )
    )

    output = result.to_dict()

    assert output["status"] == "SUCCESS"

    assert output["mock_execution"] is True

    assert "output" in output

    assert "execution_id" in output

    assert output["output"]["simulated"] is True


def test_mock_agent_preserves_input():

    definition = agent_registry.resolve_execution_agent(
        "DEVICE",
        "M2"
    )

    agent = MockAgent(definition)

    input_data = {
        "device_id": "DEV-200",
        "alarm": "HIGH_TEMPERATURE"
    }

    result = agent.execute(
        MockAgentContext(
            input_data=input_data
        )
    )

    assert result.input_data == input_data

    assert result.output["received_input_keys"] == [
        "alarm",
        "device_id"
    ]


def test_mock_agent_has_execution_id():

    definition = agent_registry.resolve_execution_agent(
        "DEVICE",
        "M1"
    )

    agent = MockAgent(definition)

    result = agent.execute(
        MockAgentContext()
    )

    assert result.execution_id is not None

    assert len(result.execution_id) > 0


def test_mock_agent_has_timestamps():

    definition = agent_registry.resolve_execution_agent(
        "DEVICE",
        "M1"
    )

    agent = MockAgent(definition)

    result = agent.execute(
        MockAgentContext()
    )

    assert result.started_at is not None

    assert result.completed_at is not None


def test_mock_agent_rejects_shared_service():

    service = agent_registry.resolve(
        "SHARED",
        "C3"
    )

    with pytest.raises(MockAgentError):

        MockAgent(service)


def test_mock_factory_rejects_shared_service():

    service = agent_registry.resolve(
        "SHARED",
        "C3"
    )

    with pytest.raises(MockAgentError):

        MockAgentFactory.create(service)


def test_mock_agent_supports_ai_agents():

    definition = agent_registry.resolve_execution_agent(
        "SHARED",
        "S5"
    )

    agent = MockAgentFactory.create(
        definition
    )

    result = agent.execute(
        MockAgentContext(
            demo="SHARED"
        )
    )

    assert result.status == "SUCCESS"


def test_multiple_executions_have_unique_ids():

    definition = agent_registry.resolve_execution_agent(
        "DEVICE",
        "M1"
    )

    agent = MockAgent(definition)

    result1 = agent.execute(
        MockAgentContext()
    )

    result2 = agent.execute(
        MockAgentContext()
    )

    assert result1.execution_id != result2.execution_id

