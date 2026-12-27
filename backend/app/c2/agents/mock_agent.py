
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4


class MockAgentError(Exception):
    """Raised when mock agent execution fails."""


@dataclass
class MockAgentContext:
    """Context passed to a mock agent during execution."""

    request_id: str | None = None
    decision_id: str | None = None
    workflow_id: str | None = None
    demo: str | None = None
    input_data: dict[str, Any] = field(default_factory=dict)


@dataclass
class MockAgentResult:
    """Standardized result returned by a mock agent."""

    execution_id: str
    demo: str
    agent_id: str
    agent_name: str
    status: str
    mock_execution: bool
    started_at: str
    completed_at: str
    input_data: dict[str, Any]
    output: dict[str, Any]
    error: str | None = None
    retryable: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "execution_id": self.execution_id,
            "demo": self.demo,
            "agent_id": self.agent_id,
            "agent_name": self.agent_name,
            "status": self.status,
            "mock_execution": self.mock_execution,
            "started_at": self.started_at,
            "completed_at": self.completed_at,
            "input_data": self.input_data,
            "output": self.output,
            "error": self.error,
            "retryable": self.retryable,
        }


class MockAgent:
    """Simulates execution of a registered Care Compass agent."""

    def __init__(self, definition):

        required_attributes = (
            "demo",
            "agent_id",
            "component",
            "component_type",
            "responsibility",
        )

        for attribute in required_attributes:
            if not hasattr(definition, attribute):
                raise MockAgentError(
                    f"Invalid agent definition: missing {attribute}."
                )

        if definition.component_type not in {
            "Function",
            "AI Agent",
        }:
            raise MockAgentError(
                f"{definition.demo}/{definition.agent_id} "
                "is not an executable agent."
            )

        self.definition = definition

    def execute(
        self,
        context: MockAgentContext | None = None,
        request_id: str | None = None,
        decision_id: str | None = None,
        workflow_id: str | None = None,
        initial_input: dict[str, Any] | None = None,
    ) -> MockAgentResult:

        if context is None:
            context = MockAgentContext(
                request_id=request_id,
                decision_id=decision_id,
                workflow_id=workflow_id,
                demo=self.definition.demo,
                input_data=initial_input or {},
            )

        if not isinstance(context, MockAgentContext):
            raise MockAgentError(
                "Agent execution requires a valid MockAgentContext."
            )

        if not isinstance(context.input_data, dict):
            raise MockAgentError(
                "Agent input_data must be a dictionary."
            )

        started_at = datetime.now(timezone.utc).isoformat()

        demo = self.definition.demo
        agent_id = self.definition.agent_id
        agent_name = self.definition.component
        responsibility = self.definition.responsibility

        # Preserve the caller's original input dictionary.
        input_data = dict(context.input_data)

        output = {
            "message": (
                f"Mock execution completed for {agent_name}."
            ),
            "responsibility": responsibility,
            "simulated": True,
            "received_input_keys": sorted(input_data.keys()),
            "request_id": context.request_id,
            "decision_id": context.decision_id,
            "workflow_id": context.workflow_id,
        }

        completed_at = datetime.now(timezone.utc).isoformat()

        return MockAgentResult(
            execution_id=str(uuid4()),
            demo=demo,
            agent_id=agent_id,
            agent_name=agent_name,
            status="SUCCESS",
            mock_execution=True,
            started_at=started_at,
            completed_at=completed_at,
            input_data=input_data,
            output=output,
            error=None,
            retryable=False,
        )


class MockAgentFactory:
    """Creates mock agents from registered agent definitions."""

    @staticmethod
    def create(definition) -> MockAgent:
        # MockAgent performs the executable-agent validation.
        return MockAgent(definition)
