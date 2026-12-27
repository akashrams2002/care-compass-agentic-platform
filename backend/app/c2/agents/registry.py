
import json

from dataclasses import dataclass
from pathlib import Path
from typing import Any


class AgentRegistryError(Exception):
    """Raised when the agent registry cannot be loaded."""


class AgentResolutionError(Exception):
    """Raised when an agent cannot be resolved."""


@dataclass(frozen=True)
class AgentDefinition:

    demo: str
    agent_id: str
    component: str
    component_type: str
    responsibility: str

    @property
    def key(self) -> tuple[str, str]:

        return (
            self.demo,
            self.agent_id
        )

    @property
    def is_executable_agent(self) -> bool:

        return self.component_type in {
            "Function",
            "AI Agent",
        }

    @property
    def is_shared_service(self) -> bool:

        return self.component_type == "Shared Service"


class AgentRegistry:

    def __init__(
        self,
        registry_path: str | Path | None = None,
    ):

        if registry_path is None:

            registry_path = (
                Path(__file__).resolve().parents[1]
                / "config"
                / "agent_registry.json"
            )

        self.registry_path = Path(
            registry_path
        )

        self._agents: dict[
            tuple[str, str],
            AgentDefinition
        ] = {}

        self._raw_data: dict[str, Any] = {}

        self.load()

    def load(self) -> None:

        if not self.registry_path.exists():

            raise AgentRegistryError(
                f"Agent registry not found: "
                f"{self.registry_path}"
            )

        try:

            with self.registry_path.open(
                "r",
                encoding="utf-8-sig"
            ) as file:

                data = json.load(file)

        except json.JSONDecodeError as exc:

            raise AgentRegistryError(
                f"Invalid agent registry JSON: {exc}"
            ) from exc

        if not isinstance(data, dict):

            raise AgentRegistryError(
                "Agent registry must contain a JSON object."
            )

        agents = data.get("agents")

        if not isinstance(agents, list):

            raise AgentRegistryError(
                "Agent registry must contain an agents list."
            )

        loaded_agents = {}

        for index, item in enumerate(agents):

            if not isinstance(item, dict):

                raise AgentRegistryError(
                    f"Invalid agent entry at index {index}."
                )

            required_fields = [
                "demo",
                "agent_id",
                "component",
                "component_type",
                "responsibility",
            ]

            for field in required_fields:

                value = item.get(field)

                if not isinstance(value, str) or not value.strip():

                    raise AgentRegistryError(
                        f"Missing or invalid '{field}' "
                        f"in agent entry {index}."
                    )

            demo = item["demo"].strip().upper()

            agent_id = item["agent_id"].strip()

            key = (
                demo,
                agent_id
            )

            if key in loaded_agents:

                raise AgentRegistryError(
                    f"Duplicate agent key found: {key}"
                )

            loaded_agents[key] = AgentDefinition(

                demo=demo,

                agent_id=agent_id,

                component=item["component"].strip(),

                component_type=item[
                    "component_type"
                ].strip(),

                responsibility=item[
                    "responsibility"
                ].strip(),

            )

        if not loaded_agents:

            raise AgentRegistryError(
                "Agent registry contains no agents."
            )

        self._agents = loaded_agents

        self._raw_data = data

    def resolve(
        self,
        demo: str,
        agent_id: str,
    ) -> AgentDefinition:

        key = (
            demo.strip().upper(),
            agent_id.strip(),
        )

        agent = self._agents.get(key)

        if agent is None:

            raise AgentResolutionError(
                f"Agent not found in registry: "
                f"{key[0]}/{key[1]}"
            )

        return agent

    def resolve_execution_agent(
        self,
        demo: str,
        agent_id: str,
    ) -> AgentDefinition:

        agent = self.resolve(
            demo,
            agent_id
        )

        if not agent.is_executable_agent:

            raise AgentResolutionError(
                f"{agent.demo}/{agent.agent_id} "
                f"is not an executable agent. "
                f"Component type: {agent.component_type}"
            )

        return agent

    def resolve_shared_service(
        self,
        demo: str,
        agent_id: str,
    ) -> AgentDefinition:

        agent = self.resolve(
            demo,
            agent_id
        )

        if not agent.is_shared_service:

            raise AgentResolutionError(
                f"{agent.demo}/{agent.agent_id} "
                f"is not a shared service."
            )

        return agent

    def resolve_many(
        self,
        agent_references: list[dict[str, str]],
    ) -> list[AgentDefinition]:

        return [

            self.resolve_execution_agent(
                reference["demo"],
                reference["agent_id"]
            )

            for reference in agent_references

        ]

    def list_agents(self) -> list[AgentDefinition]:

        return list(
            self._agents.values()
        )

    def list_by_demo(
        self,
        demo: str,
    ) -> list[AgentDefinition]:

        normalized_demo = demo.strip().upper()

        return [

            agent

            for agent in self._agents.values()

            if agent.demo == normalized_demo

        ]

    def count(self) -> int:

        return len(self._agents)

    def get_registry_metadata(self) -> dict:

        return {

            "total_agents": self.count(),

            "demos": sorted({

                agent.demo

                for agent in self._agents.values()

            }),

            "component_types": sorted({

                agent.component_type

                for agent in self._agents.values()

            }),

        }


# Default registry instance
agent_registry = AgentRegistry()

