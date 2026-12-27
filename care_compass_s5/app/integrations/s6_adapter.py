
from copy import deepcopy
from typing import Any

from pydantic import ValidationError

from app.graph.workflow import explanation_graph
from app.integrations.shared_service_interfaces import S5IntegrationError
from app.models.input_schema import ExplanationRequest
from app.models.output_schema import ExplanationResponse


class S6AdapterError(S5IntegrationError):
    """Raised when S5 cannot safely integrate with an S6 request."""


def _as_dict(value: Any, field_name: str) -> dict[str, Any]:
    """
    Convert a Pydantic model or dictionary into a dictionary.
    """
    if isinstance(value, dict):
        return deepcopy(value)

    if hasattr(value, "model_dump"):
        return value.model_dump(mode="python")

    raise S6AdapterError(
        f"{field_name} must be a dictionary or a Pydantic model."
    )


def _get_decision_id(operator_request: dict[str, Any]) -> str:
    """
    Obtain the decision ID from S6 integration metadata or request context.
    """
    integration_metadata = operator_request.get(
        "integration_metadata", {}
    )
    request_context = operator_request.get("request_context", {})

    decision_id = (
        integration_metadata.get("decision_id")
        or request_context.get("c1_decision_id")
    )

    if not decision_id:
        raise S6AdapterError(
            "The S6 request does not contain a decision ID."
        )

    return str(decision_id)


def _get_workflow_id(operator_request: dict[str, Any]) -> str:
    """
    Obtain the workflow ID from the S6 request.
    """
    integration_metadata = operator_request.get(
        "integration_metadata", {}
    )

    workflow_id = (
        operator_request.get("workflow_id")
        or integration_metadata.get("workflow_id")
    )

    if not workflow_id:
        raise S6AdapterError(
            "The S6 request does not contain a workflow ID."
        )

    return str(workflow_id)


def _find_selected_agent(
    agent_outputs: list[dict[str, Any]],
    selected_agent_id: str,
) -> dict[str, Any]:
    """
    Find exactly one successful C2 agent output by agent ID.
    """
    matches = [
        item
        for item in agent_outputs
        if item.get("agent_id") == selected_agent_id
    ]

    if not matches:
        raise S6AdapterError(
            f"Selected agent '{selected_agent_id}' was not found "
            "in the S6 agent_outputs list."
        )

    if len(matches) > 1:
        raise S6AdapterError(
            f"Selected agent '{selected_agent_id}' appears more than "
            "once in the S6 agent_outputs list. Selection is ambiguous."
        )

    selected_agent = matches[0]

    if selected_agent.get("status") != "SUCCESS":
        raise S6AdapterError(
            f"Selected agent '{selected_agent_id}' did not complete "
            "successfully."
        )

    provenance = selected_agent.get("provenance")

    if not isinstance(provenance, dict):
        raise S6AdapterError(
            f"Selected agent '{selected_agent_id}' has no valid "
            "provenance information."
        )

    if not provenance.get("execution_id"):
        raise S6AdapterError(
            f"Selected agent '{selected_agent_id}' is missing "
            "its execution ID."
        )

    if "mock_execution" not in provenance:
        raise S6AdapterError(
            f"Selected agent '{selected_agent_id}' is missing "
            "its mock_execution provenance flag."
        )

    return selected_agent


def _validate_explanation_request(
    payload: Any,
    selected_agent: dict[str, Any],
    expected_decision_id: str,
) -> ExplanationRequest:
    """
    Validate the complete S5 request and ensure it matches the selected
    C2 agent and the decision being processed by S6.
    """
    try:
        request = ExplanationRequest.model_validate(payload)
    except ValidationError as exc:
        raise S6AdapterError(
            "The ExplanationRequest for the selected agent is invalid: "
            f"{exc}"
        ) from exc

    if request.source_agent.agent_id != selected_agent.get("agent_id"):
        raise S6AdapterError(
            "ExplanationRequest source_agent.agent_id does not match "
            "the selected C2 agent."
        )

    if request.source_agent.agent_name != selected_agent.get("agent_name"):
        raise S6AdapterError(
            "ExplanationRequest source_agent.agent_name does not match "
            "the selected C2 agent."
        )

    if request.decision.decision_id != expected_decision_id:
        raise S6AdapterError(
            "ExplanationRequest decision_id does not match the "
            "S6 request decision_id."
        )

    return request


def _invoke_explanation_graph(
    request: ExplanationRequest,
    graph: Any,
) -> ExplanationResponse:
    """
    Invoke the S5 LangGraph workflow and validate its response.
    """
    graph_result = graph.invoke(
        {
            "request_payload": request.model_dump(mode="json")
        }
    )

    if not isinstance(graph_result, dict):
        raise S6AdapterError(
            "The S5 graph returned an invalid result."
        )

    response_data = graph_result.get("response")

    if response_data is None:
        raise S6AdapterError(
            "The S5 graph did not return a response."
        )

    try:
        response = ExplanationResponse.model_validate(response_data)
    except ValidationError as exc:
        raise S6AdapterError(
            f"The S5 graph returned an invalid ExplanationResponse: {exc}"
        ) from exc

    if response.explanation_status != "SUCCESS":
        raise S6AdapterError(
            "S5 did not produce a successful explanation. "
            f"Status: {response.explanation_status}"
        )

    if response.request_id != request.request_id:
        raise S6AdapterError(
            "The S5 response request_id does not match the "
            "submitted ExplanationRequest."
        )

    if response.explanation_id != request.explanation_id:
        raise S6AdapterError(
            "The S5 response explanation_id does not match the "
            "submitted ExplanationRequest."
        )

    if response.source_agent_id != request.source_agent.agent_id:
        raise S6AdapterError(
            "The S5 response source_agent_id does not match "
            "the selected source agent."
        )

    return response


def invoke_s5_for_s6(
    operator_request: Any,
    selected_agent_ids: list[str],
    explanation_requests: dict[str, Any],
    graph: Any | None = None,
) -> dict[str, Any]:
    """
    Enrich an S6-compatible OperatorRequest with S5 explanations.

    Args:
        operator_request:
            S6-compatible request dictionary or Pydantic model.

        selected_agent_ids:
            Explicit list of C2 agent IDs that require explanations.

        explanation_requests:
            Mapping of C2 agent ID to a complete S5 ExplanationRequest
            dictionary or Pydantic model.

        graph:
            Optional LangGraph instance for testing. When omitted,
            the configured S5 explanation graph is used.

    Returns:
        A new S6-compatible request containing the original C2 outputs
        plus the successful S5 explanation outputs.

    Important:
        The original request is not modified.
        Only explicitly selected agents are processed.
        Original C2 outputs and provenance are preserved.
        S5 explanations are added as separate agent_outputs entries.
    """
    enriched_request = _as_dict(
        operator_request,
        "operator_request",
    )

    if not isinstance(selected_agent_ids, list) or not selected_agent_ids:
        raise S6AdapterError(
            "selected_agent_ids must be a non-empty list."
        )

    if any(
        not isinstance(agent_id, str) or not agent_id.strip()
        for agent_id in selected_agent_ids
    ):
        raise S6AdapterError(
            "Every selected agent ID must be a non-empty string."
        )

    if len(selected_agent_ids) != len(set(selected_agent_ids)):
        raise S6AdapterError(
            "selected_agent_ids contains duplicate agent IDs."
        )

    if not isinstance(explanation_requests, dict):
        raise S6AdapterError(
            "explanation_requests must be a dictionary keyed by agent ID."
        )

    agent_outputs = enriched_request.get("agent_outputs")

    if not isinstance(agent_outputs, list):
        raise S6AdapterError(
            "The S6 request must contain an agent_outputs list."
        )

    request_id = enriched_request.get("request_id")

    if not request_id:
        raise S6AdapterError(
            "The S6 request does not contain a request_id."
        )

    decision_id = _get_decision_id(enriched_request)
    workflow_id = _get_workflow_id(enriched_request)

    missing_requests = [
        agent_id
        for agent_id in selected_agent_ids
        if agent_id not in explanation_requests
    ]

    if missing_requests:
        raise S6AdapterError(
            "Missing ExplanationRequest payloads for selected agents: "
            + ", ".join(missing_requests)
        )

    active_graph = graph if graph is not None else explanation_graph

    new_explanation_outputs = []

    for selected_agent_id in selected_agent_ids:
        selected_agent = _find_selected_agent(
            agent_outputs,
            selected_agent_id,
        )

        explanation_request = _validate_explanation_request(
            explanation_requests[selected_agent_id],
            selected_agent,
            decision_id,
        )

        if explanation_request.domain not in ("CARE", "DEVICE"):
            raise S6AdapterError(
                f"Unsupported explanation domain for agent "
                f"'{selected_agent_id}'."
            )

        explanation_response = _invoke_explanation_graph(
            explanation_request,
            active_graph,
        )

        source_provenance = selected_agent["provenance"]

        new_explanation_outputs.append(
            {
                "agent_id": "S5",
                "agent_name": "Explanation Agent",
                "status": "SUCCESS",
                "output": explanation_response.model_dump(mode="json"),
                "provenance": {
                    "source_component": "S5",
                    "source_agent_id": selected_agent["agent_id"],
                    "source_agent_name": selected_agent["agent_name"],
                    "source_execution_id": source_provenance["execution_id"],
                    "mock_execution": bool(
                        source_provenance["mock_execution"]
                    ),
                },
            }
        )

    enriched_request["agent_outputs"].extend(
        new_explanation_outputs
    )

    integration_metadata = enriched_request.setdefault(
        "integration_metadata",
        {},
    )

    if not isinstance(integration_metadata, dict):
        raise S6AdapterError(
            "The S6 integration_metadata field must be a dictionary."
        )

    existing_count = integration_metadata.get(
        "s5_explanations_added",
        0,
    )

    if not isinstance(existing_count, int):
        raise S6AdapterError(
            "The existing s5_explanations_added metadata value "
            "must be an integer."
        )

    integration_metadata["s5_explanations_added"] = (
        existing_count + len(new_explanation_outputs)
    )

    integration_metadata["s5_selected_source_agents"] = (
        selected_agent_ids.copy()
    )

    integration_metadata["s5_integration_source"] = "S5"

    return enriched_request


def build_s6_enriched_request(
    operator_request: Any,
    selected_agent_ids: list[str],
    explanation_requests: dict[str, Any],
    graph: Any | None = None,
) -> dict[str, Any]:
    """
    Descriptive alias for invoke_s5_for_s6.
    """
    return invoke_s5_for_s6(
        operator_request=operator_request,
        selected_agent_ids=selected_agent_ids,
        explanation_requests=explanation_requests,
        graph=graph,
    )
