
from copy import deepcopy
from typing import Any

from app.c1.routing.agent_selector import select_agent_chain


REQUIRED_FIELDS = [
    "workflow_id",
    "workflow_name",
    "workflow_demo",
    "description",
    "execution_groups",
    "total_agents",
    "conditional_shared_services",
    "configuration_status",
]


def _failed_result(errors: list[str]) -> dict[str, Any]:
    """Return a consistent failed-validation response."""

    return {
        "validation_status": "FAILED",
        "routing_ready": False,
        "execution_started": False,
        "validation_errors": errors,
        "workflow_id": None,
        "workflow_name": None,
        "workflow_demo": None,
        "description": None,
        "execution_groups": [],
        "total_agents": 0,
        "conditional_shared_services": {},
        "configuration_status": None,
    }


def validate_agent_chain(
    workflow_id: str,
    selected_chain: Any,
) -> dict[str, Any]:
    """
    Validate a selected agent chain against the trusted registry.

    C1 validates the routing configuration only.
    Agent execution remains the responsibility of C2.
    """

    # --------------------------------------------------
    # 1. Validate input
    # --------------------------------------------------

    if not isinstance(workflow_id, str) or not workflow_id.strip():
        return _failed_result(
            ["Workflow ID must be a non-empty string."]
        )

    if not isinstance(selected_chain, dict):
        return _failed_result(
            ["Selected agent chain must be a dictionary."]
        )

    workflow_id = workflow_id.strip()

    # --------------------------------------------------
    # 2. Load trusted configuration
    # --------------------------------------------------

    try:
        expected_chain = select_agent_chain(workflow_id)

    except Exception as error:
        return _failed_result(
            [f"Unable to load workflow configuration: {error}"]
        )

    if not isinstance(expected_chain, dict):
        return _failed_result(
            ["Trusted agent-chain configuration is invalid."]
        )

    # --------------------------------------------------
    # 3. Validate trusted configuration structure
    # --------------------------------------------------

    missing_expected = [
        field
        for field in REQUIRED_FIELDS
        if field not in expected_chain
    ]

    if missing_expected:
        return _failed_result(
            [
                "Trusted configuration is missing fields: "
                + ", ".join(missing_expected)
            ]
        )

    # --------------------------------------------------
    # 4. Validate selected chain structure
    # --------------------------------------------------

    missing_selected = [
        field
        for field in REQUIRED_FIELDS
        if field not in selected_chain
    ]

    if missing_selected:
        return _failed_result(
            [
                "Selected chain is missing fields: "
                + ", ".join(missing_selected)
            ]
        )

    unexpected_fields = [
        field
        for field in selected_chain
        if field not in REQUIRED_FIELDS
    ]

    if unexpected_fields:
        return _failed_result(
            [
                "Selected chain contains unexpected fields: "
                + ", ".join(unexpected_fields)
            ]
        )

    # --------------------------------------------------
    # 5. Validate workflow identity
    # --------------------------------------------------

    if expected_chain["workflow_id"] != workflow_id:
        return _failed_result(
            ["Trusted workflow ID does not match the requested workflow."]
        )

    if selected_chain["workflow_id"] != workflow_id:
        return _failed_result(
            ["Selected chain workflow ID does not match the requested workflow."]
        )

    # --------------------------------------------------
    # 6. Compare every field with trusted configuration
    # --------------------------------------------------

    errors = []

    for field in REQUIRED_FIELDS:
        if selected_chain[field] != expected_chain[field]:
            errors.append(
                f"Selected chain field '{field}' does not match "
                "the trusted configuration."
            )

    if errors:
        return _failed_result(errors)

    # --------------------------------------------------
    # 7. Validate execution groups
    # --------------------------------------------------

    execution_groups = selected_chain["execution_groups"]

    if not isinstance(execution_groups, list) or not execution_groups:
        return _failed_result(
            ["Execution groups must be a non-empty list."]
        )

    actual_agent_count = 0

    for group in execution_groups:

        if not isinstance(group, dict):
            return _failed_result(
                ["Every execution group must be a dictionary."]
            )

        if not group.get("group_id"):
            return _failed_result(
                ["Every execution group must have a group ID."]
            )

        if group.get("mode") not in ("parallel", "sequential"):
            return _failed_result(
                [
                    f"Invalid execution mode in group "
                    f"'{group.get('group_id')}'."
                ]
            )

        agents = group.get("agents")

        if not isinstance(agents, list) or not agents:
            return _failed_result(
                [
                    f"Group '{group.get('group_id')}' "
                    "must contain at least one agent."
                ]
            )

        for agent in agents:

            if not isinstance(agent, dict):
                return _failed_result(
                    [
                        f"Group '{group.get('group_id')}' "
                        "contains an invalid agent entry."
                    ]
                )

            required_agent_fields = [
                "demo",
                "agent_id",
                "component",
                "component_type",
                "responsibility",
            ]

            missing_agent_fields = [
                field
                for field in required_agent_fields
                if field not in agent
            ]

            if missing_agent_fields:
                return _failed_result(
                    [
                        f"Agent in group '{group.get('group_id')}' "
                        "is missing fields: "
                        + ", ".join(missing_agent_fields)
                    ]
                )

            actual_agent_count += 1

    # --------------------------------------------------
    # 8. Validate total agent count
    # --------------------------------------------------

    configured_agent_count = selected_chain["total_agents"]

    if (
        not isinstance(configured_agent_count, int)
        or isinstance(configured_agent_count, bool)
        or configured_agent_count != actual_agent_count
    ):
        return _failed_result(
            [
                "Total agent count does not match the number "
                "of agents in execution groups."
            ]
        )

    # --------------------------------------------------
    # 9. Validate shared services
    # --------------------------------------------------

    shared_services = selected_chain["conditional_shared_services"]

    if not isinstance(shared_services, dict):
        return _failed_result(
            ["Conditional shared services must be a dictionary."]
        )

    # --------------------------------------------------
    # 10. Return successful validation
    # --------------------------------------------------

    return {
        "validation_status": "SUCCESS",
        "routing_ready": True,
        "execution_started": False,
        "validation_errors": [],
        "workflow_id": selected_chain["workflow_id"],
        "workflow_name": selected_chain["workflow_name"],
        "workflow_demo": selected_chain["workflow_demo"],
        "description": selected_chain["description"],
        "execution_groups": deepcopy(execution_groups),
        "total_agents": actual_agent_count,
        "conditional_shared_services": deepcopy(shared_services),
        "configuration_status": selected_chain["configuration_status"],
    }

