
from pydantic import ValidationError

from app.c2.models.schemas import C1HandoffSchema


class HandoffValidationError(Exception):
    """Raised when a C1 handoff cannot be accepted by C2."""


def validate_c1_handoff(payload: dict) -> C1HandoffSchema:
    """
    Validate and accept a JSON handoff from C1.

    C1 is responsible for routing and chain selection.

    C2 independently validates the handoff before
    planning agent execution.

    C1's execution_permission must remain False.
    C2 owns its own execution authorization.
    """

    if not isinstance(payload, dict):
        raise HandoffValidationError(
            "C1 handoff must be a JSON object."
        )

    try:
        handoff = C1HandoffSchema.model_validate(payload)

    except ValidationError as exc:
        raise HandoffValidationError(
            f"C1 handoff schema validation failed: {exc}"
        ) from exc

    # -------------------------------------------------
    # Verify the source
    # -------------------------------------------------

    if handoff.router != "C1":
        raise HandoffValidationError(
            "Invalid router. Expected C1."
        )

    if handoff.handoff.target != "C2":
        raise HandoffValidationError(
            "Handoff target must be C2."
        )

    # -------------------------------------------------
    # Verify routing readiness
    # -------------------------------------------------

    if handoff.status != "READY_FOR_C2":
        raise HandoffValidationError(
            f"C1 status is not READY_FOR_C2: {handoff.status}"
        )

    if not handoff.routing_ready:
        raise HandoffValidationError(
            "C1 routing_ready must be True."
        )

    if not handoff.handoff.ready:
        raise HandoffValidationError(
            "C1 handoff.ready must be True."
        )

    # -------------------------------------------------
    # Verify C1 validation
    # -------------------------------------------------

    if handoff.validation.validation_status != "SUCCESS":
        raise HandoffValidationError(
            "C1 validation status must be SUCCESS."
        )

    if handoff.validation.validation_errors:
        raise HandoffValidationError(
            "C1 handoff contains validation errors."
        )

    # -------------------------------------------------
    # C1 must not authorize or execute agents
    # -------------------------------------------------

    if handoff.execution_started:
        raise HandoffValidationError(
            "C1 must not start agent execution."
        )

    if handoff.handoff.execution_permission:
        raise HandoffValidationError(
            "C1 must not authorize execution. "
            "Execution authorization belongs to C2."
        )

    # -------------------------------------------------
    # Validate agent chain consistency
    # -------------------------------------------------

    groups = handoff.agent_chain.execution_groups

    if not groups:
        raise HandoffValidationError(
            "Agent chain must contain at least one execution group."
        )

    actual_agent_count = sum(
        len(group.agents)
        for group in groups
    )

    if actual_agent_count != handoff.agent_chain.total_agents:
        raise HandoffValidationError(
            "Agent count mismatch: "
            f"declared={handoff.agent_chain.total_agents}, "
            f"actual={actual_agent_count}."
        )

    # -------------------------------------------------
    # Validate group identifiers
    # -------------------------------------------------

    group_ids = [
        group.group_id
        for group in groups
    ]

    if len(group_ids) != len(set(group_ids)):
        raise HandoffValidationError(
            "Duplicate execution group IDs found."
        )

    # -------------------------------------------------
    # Handoff accepted
    # -------------------------------------------------

    return handoff

