
import json
from pathlib import Path
from typing import Any


APP_DIR = Path(__file__).resolve().parents[1]
CONFIG_DIR = APP_DIR / "config"

WORKFLOWS_PATH = CONFIG_DIR / "workflows.json"
AGENT_CHAINS_PATH = CONFIG_DIR / "agent_chains.json"
AGENT_REGISTRY_PATH = CONFIG_DIR / "agent_registry.json"


def _load_json(path: Path) -> dict[str, Any]:
    """Load a JSON configuration file."""

    if not path.exists():
        raise FileNotFoundError(
            f"Configuration file not found: {path}"
        )

    with path.open("r", encoding="utf-8") as file:
        data = json.load(file)

    if not isinstance(data, dict):
        raise ValueError(
            f"{path.name} must contain a JSON object."
        )

    return data


def validate_routing_output(state: dict) -> list[str]:
    """
    Validate the complete C1 routing decision.

    Checks:
    1. Required classification fields.
    2. Confidence range.
    3. Selected workflow against workflows.json.
    4. Workflow resources.
    5. Agent groups and execution modes.
    6. Agent IDs against agent_chains.json.
    7. Agent IDs against agent_registry.json.
    8. Total agent count.
    9. Conditional shared-service IDs.

    Returns a list of validation errors.
    An empty list means validation passed.
    """

    errors = []

    # -----------------------------------------
    # LOAD APPROVED CONFIGURATIONS
    # -----------------------------------------

    try:
        workflows_config = _load_json(WORKFLOWS_PATH)
        chains_config = _load_json(AGENT_CHAINS_PATH)
        registry_config = _load_json(AGENT_REGISTRY_PATH)

    except (
        FileNotFoundError,
        ValueError,
        json.JSONDecodeError
    ) as error:
        return [str(error)]

    workflows = workflows_config.get("workflows", [])
    configured_chains = chains_config.get("workflows", {})
    registry_agents = registry_config.get("agents", [])

    if not isinstance(workflows, list):
        return ["workflows.json must contain a workflows list."]

    if not isinstance(configured_chains, dict):
        return ["agent_chains.json must contain a workflows object."]

    if not isinstance(registry_agents, list):
        return ["agent_registry.json must contain an agents list."]

    # -----------------------------------------
    # CLASSIFICATION VALIDATION
    # -----------------------------------------

    intent = state.get("intent")
    domain = state.get("domain")
    confidence = state.get("confidence")

    if not isinstance(intent, str) or not intent.strip():
        errors.append("Classification intent is missing.")

    if not isinstance(domain, str) or not domain.strip():
        errors.append("Classification domain is missing.")

    if (
        not isinstance(confidence, (int, float))
        or isinstance(confidence, bool)
        or not 0.0 <= confidence <= 1.0
    ):
        errors.append(
            "Classification confidence must be between 0 and 1."
        )

    # -----------------------------------------
    # WORKFLOW VALIDATION
    # -----------------------------------------

    workflow_id = state.get("selected_workflow")

    if not isinstance(workflow_id, str) or not workflow_id.strip():
        errors.append("Selected workflow ID is missing.")
        return errors

    workflow = next(
        (
            item for item in workflows
            if isinstance(item, dict)
            and item.get("workflow_id") == workflow_id
        ),
        None
    )

    if workflow is None:
        errors.append(
            f"{workflow_id} is not an approved workflow."
        )
        return errors

    if state.get("workflow_name") != workflow.get("workflow_name"):
        errors.append(
            "Selected workflow name does not match workflows.json."
        )

    expected_resources = workflow.get("resources", [])
    actual_resources = state.get("workflow_resources", [])

    if actual_resources != expected_resources:
        errors.append(
            "Workflow resources do not match the approved configuration."
        )

    # -----------------------------------------
    # AGENT CHAIN CONFIGURATION VALIDATION
    # -----------------------------------------

    chain_config = configured_chains.get(workflow_id)

    if chain_config is None:
        errors.append(
            f"No agent chain is configured for {workflow_id}."
        )
        return errors

    expected_groups = chain_config.get("execution_groups", [])
    actual_groups = state.get("selected_agent_chain", [])

    if not isinstance(expected_groups, list):
        errors.append(
            f"Configured execution groups for {workflow_id} must be a list."
        )
        return errors

    if not isinstance(actual_groups, list) or not actual_groups:
        errors.append("Selected agent chain is empty.")
        return errors

    if len(actual_groups) != len(expected_groups):
        errors.append(
            "Selected agent-chain group count does not match configuration."
        )

    # -----------------------------------------
    # BUILD AGENT REGISTRY INDEX
    # -----------------------------------------

    registry_index = {}

    for agent in registry_agents:

        if not isinstance(agent, dict):
            errors.append(
                "Agent registry contains an invalid entry."
            )
            continue

        key = (
            agent.get("demo"),
            agent.get("agent_id")
        )

        registry_index[key] = agent

    # -----------------------------------------
    # VALIDATE EXECUTION GROUPS
    # -----------------------------------------

    actual_agent_count = 0
    seen_agents = set()

    for index, actual_group in enumerate(actual_groups):

        if not isinstance(actual_group, dict):
            errors.append(
                f"Execution group {index + 1} is invalid."
            )
            continue

        if index >= len(expected_groups):
            errors.append(
                f"Unexpected execution group at position {index + 1}."
            )
            continue

        expected_group = expected_groups[index]

        if actual_group.get("group_id") != expected_group.get("group_id"):
            errors.append(
                f"Group ID mismatch at position {index + 1}."
            )

        if actual_group.get("mode") != expected_group.get("mode"):
            errors.append(
                f"Execution mode mismatch in "
                f"{expected_group.get('group_id')}."
            )

        actual_agents = actual_group.get("agents", [])
        expected_agents = expected_group.get("agents", [])

        if not isinstance(actual_agents, list):
            errors.append(
                f"Agents list is invalid in "
                f"{expected_group.get('group_id')}."
            )
            continue

        if len(actual_agents) != len(expected_agents):
            errors.append(
                f"Agent count mismatch in "
                f"{expected_group.get('group_id')}."
            )

        for agent_index, actual_agent in enumerate(actual_agents):

            if not isinstance(actual_agent, dict):
                errors.append("An agent entry is invalid.")
                continue

            actual_id = actual_agent.get("agent_id")
            actual_demo = actual_agent.get("demo")

            if agent_index < len(expected_agents):

                expected_agent = expected_agents[agent_index]

                if (
                    actual_id != expected_agent.get("agent_id")
                    or actual_demo != expected_agent.get("demo")
                ):
                    errors.append(
                        f"Agent sequence mismatch in "
                        f"{expected_group.get('group_id')}."
                    )

            registry_entry = registry_index.get(
                (actual_demo, actual_id)
            )

            if registry_entry is None:
                errors.append(
                    f"Agent {actual_demo}/{actual_id} "
                    "does not exist in agent_registry.json."
                )

            agent_key = (actual_demo, actual_id)

            if agent_key in seen_agents:
                errors.append(
                    f"Agent {actual_demo}/{actual_id} "
                    "appears more than once in the selected chain."
                )

            seen_agents.add(agent_key)
            actual_agent_count += 1

    # -----------------------------------------
    # TOTAL AGENT COUNT VALIDATION
    # -----------------------------------------

    if state.get("total_agents") != actual_agent_count:
        errors.append(
            "Total agent count does not match the selected chain."
        )

    # -----------------------------------------
    # CONDITIONAL SHARED SERVICES VALIDATION
    # -----------------------------------------

    expected_services = chains_config.get(
        "conditional_shared_services", {}
    )

    actual_services = state.get(
        "conditional_shared_services", {}
    )

    if not isinstance(expected_services, dict):
        errors.append(
            "Configured conditional shared services must be an object."
        )
        return errors

    # Normalize the selected services.
    # The selector normally returns a dictionary:
    # {
    #     "C3": {...},
    #     "C4": {...}
    # }
    #
    # A list format is also accepted for compatibility.

    normalized_services = []

    if isinstance(actual_services, dict):

        for service_id, service_data in actual_services.items():

            if not isinstance(service_data, dict):
                errors.append(
                    f"Invalid configuration for shared service {service_id}."
                )
                continue

            normalized_services.append(
                {
                    "agent_id": service_id,
                    "demo": service_data.get("demo", "SHARED")
                }
            )

    elif isinstance(actual_services, list):

        normalized_services = actual_services

    else:
        errors.append(
            "Conditional shared services must be a dictionary or list."
        )

    # Validate every selected shared service.

    for service in normalized_services:

        if not isinstance(service, dict):
            errors.append(
                "An invalid conditional shared service was selected."
            )
            continue

        service_id = service.get("agent_id")
        service_demo = service.get("demo", "SHARED")

        if service_id not in expected_services:
            errors.append(
                f"Unapproved conditional service: {service_id}."
            )
            continue

        if (service_demo, service_id) not in registry_index:
            errors.append(
                f"Conditional service {service_demo}/{service_id} "
                "does not exist in the agent registry."
            )

    return errors

