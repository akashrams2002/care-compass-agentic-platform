
from typing import Any

from pydantic import ValidationError

from app.graph.workflow import explanation_graph
from app.integrations.shared_service_interfaces import (
    S5InvocationEnvelope,
    S5IntegrationError,
    S5IntegrationResponse,
)
from app.models.input_schema import ExplanationRequest
from app.models.output_schema import ExplanationResponse


class C2AdapterError(S5IntegrationError):
    """Raised when a C2 result cannot safely invoke S5."""


class C2Adapter:
    REQUIRED_C2_STATUS = "EXECUTION_COMPLETED"
    REQUIRED_EXECUTION_STATUS = "SUCCESS"

    @staticmethod
    def _validate_object(value: Any, field_name: str) -> dict:
        if not isinstance(value, dict):
            raise C2AdapterError(
                f"{field_name} must be a JSON object."
            )
        return value

    @staticmethod
    def _validate_explanation_request(
        explanation_request: Any,
    ) -> ExplanationRequest:
        try:
            return ExplanationRequest.model_validate(
                explanation_request
            )
        except ValidationError as exc:
            raise C2AdapterError(
                f"Invalid ExplanationRequest: {exc}"
            ) from exc

    def _validate_c2_envelope(
        self,
        c2_result: dict,
    ) -> dict:
        envelope = self._validate_object(
            c2_result,
            "C2 result envelope",
        )

        if envelope.get("c2_status") != self.REQUIRED_C2_STATUS:
            raise C2AdapterError(
                "C2 execution has not completed successfully."
            )

        if envelope.get("execution_authorized") is not True:
            raise C2AdapterError(
                "C2 execution was not authorized."
            )

        if envelope.get("execution_status") != self.REQUIRED_EXECUTION_STATUS:
            raise C2AdapterError(
                "C2 specialist-agent execution was not successful."
            )

        aggregated_result = envelope.get("aggregated_result")

        if not isinstance(aggregated_result, dict):
            raise C2AdapterError(
                "C2 aggregated_result is missing or invalid."
            )

        if aggregated_result.get("status") != self.REQUIRED_EXECUTION_STATUS:
            raise C2AdapterError(
                "C2 aggregated agent execution was not successful."
            )

        agent_results = aggregated_result.get("agent_results")

        if not isinstance(agent_results, list) or not agent_results:
            raise C2AdapterError(
                "C2 contains no aggregated agent results."
            )

        for agent in agent_results:
            if not isinstance(agent, dict):
                raise C2AdapterError(
                    "C2 contains an invalid agent result."
                )

            if agent.get("status") != self.REQUIRED_EXECUTION_STATUS:
                raise C2AdapterError(
                    "C2 contains failed or incomplete agent results."
                )

            required_fields = (
                "agent_id",
                "agent_name",
                "execution_id",
            )

            for field in required_fields:
                if not agent.get(field):
                    raise C2AdapterError(
                        f"C2 agent result is missing {field}."
                    )

            if "mock_execution" not in agent:
                raise C2AdapterError(
                    "C2 agent result is missing mock_execution provenance."
                )

        for field in ("request_id", "decision_id", "workflow_id"):
            if not aggregated_result.get(field):
                raise C2AdapterError(
                    f"C2 aggregated_result is missing {field}."
                )

        return aggregated_result

    @staticmethod
    def _find_selected_agent(
        aggregated_result: dict,
        selected_agent_id: str,
    ) -> dict:
        matches = [
            agent
            for agent in aggregated_result["agent_results"]
            if agent.get("agent_id") == selected_agent_id
        ]

        if not matches:
            raise C2AdapterError(
                f"Selected C2 agent '{selected_agent_id}' was not found."
            )

        if len(matches) > 1:
            raise C2AdapterError(
                f"Selected C2 agent '{selected_agent_id}' is ambiguous."
            )

        selected_agent = matches[0]

        if selected_agent.get("status") != "SUCCESS":
            raise C2AdapterError(
                f"Selected C2 agent '{selected_agent_id}' did not "
                "complete successfully."
            )

        return selected_agent

    def build_c2_invocation_envelope(
        self,
        c2_result: dict,
        selected_agent_id: str,
        explanation_request: Any,
    ) -> S5InvocationEnvelope:
        """
        Build an S5 invocation envelope from the real C2 outer envelope.

        The complete ExplanationRequest must be supplied separately.
        S5 does not infer clinical/device factors or evidence from
        generic C2 agent output.
        """
        if (
            not isinstance(selected_agent_id, str)
            or not selected_agent_id.strip()
        ):
            raise C2AdapterError(
                "A valid selected_agent_id is required."
            )

        aggregated_result = self._validate_c2_envelope(
            c2_result
        )

        selected_agent = self._find_selected_agent(
            aggregated_result,
            selected_agent_id,
        )

        request = self._validate_explanation_request(
            explanation_request
        )

        if request.request_id != aggregated_result["request_id"]:
            raise C2AdapterError(
                "ExplanationRequest request_id does not match "
                "the C2 request_id."
            )

        if request.decision.decision_id != aggregated_result["decision_id"]:
            raise C2AdapterError(
                "ExplanationRequest decision_id does not match "
                "the C2 decision_id."
            )

        if request.source_agent.agent_id != selected_agent["agent_id"]:
            raise C2AdapterError(
                "ExplanationRequest source agent ID does not match "
                "the selected C2 agent."
            )

        if request.source_agent.agent_name != selected_agent["agent_name"]:
            raise C2AdapterError(
                "ExplanationRequest source agent name does not match "
                "the selected C2 agent."
            )

        try:
            return S5InvocationEnvelope.model_validate(
                {
                    "source_component": "C2",
                    "selected_agent_id": selected_agent["agent_id"],
                    "selected_agent_name": selected_agent["agent_name"],
                    "source_request_id": aggregated_result["request_id"],
                    "source_decision_id": aggregated_result["decision_id"],
                    "workflow_id": aggregated_result["workflow_id"],
                    "mock_execution": bool(
                        selected_agent["mock_execution"]
                    ),
                    "explanation_request": request.model_dump(
                        mode="python"
                    ),
                }
            )
        except ValidationError as exc:
            raise C2AdapterError(
                f"Could not construct the S5 invocation envelope: {exc}"
            ) from exc

    def invoke_s5_from_c2(
        self,
        c2_result: dict,
        selected_agent_id: str,
        explanation_request: Any,
        graph: Any | None = None,
    ) -> S5IntegrationResponse:
        """
        Validate a C2 result, invoke S5 LangGraph, and return
        a structured integration response.
        """
        envelope = self.build_c2_invocation_envelope(
            c2_result=c2_result,
            selected_agent_id=selected_agent_id,
            explanation_request=explanation_request,
        )

        active_graph = (
            graph if graph is not None else explanation_graph
        )

        graph_result = active_graph.invoke(
            {
                "request_payload": envelope.explanation_request.model_dump(
                    mode="json"
                )
            }
        )

        if not isinstance(graph_result, dict):
            raise C2AdapterError(
                "S5 graph returned an invalid result."
            )

        response_data = graph_result.get("response")

        if response_data is None:
            raise C2AdapterError(
                "S5 graph did not return an ExplanationResponse."
            )

        try:
            explanation_response = ExplanationResponse.model_validate(
                response_data
            )
        except ValidationError as exc:
            raise C2AdapterError(
                f"S5 returned an invalid ExplanationResponse: {exc}"
            ) from exc

        if explanation_response.explanation_status != "SUCCESS":
            raise C2AdapterError(
                "S5 did not produce a successful explanation. "
                f"Status: {explanation_response.explanation_status}"
            )

        if explanation_response.request_id != envelope.source_request_id:
            raise C2AdapterError(
                "S5 response request_id does not match the C2 request_id."
            )

        if explanation_response.source_agent_id != envelope.selected_agent_id:
            raise C2AdapterError(
                "S5 response source_agent_id does not match "
                "the selected C2 agent."
            )

        try:
            return S5IntegrationResponse.model_validate(
                {
                    "source_component": "C2",
                    "selected_agent_id": envelope.selected_agent_id,
                    "selected_agent_name": envelope.selected_agent_name,
                    "source_request_id": envelope.source_request_id,
                    "source_decision_id": envelope.source_decision_id,
                    "workflow_id": envelope.workflow_id,
                    "mock_execution": envelope.mock_execution,
                    "explanation_response": explanation_response.model_dump(
                        mode="python"
                    ),
                }
            )
        except ValidationError as exc:
            raise C2AdapterError(
                f"Could not construct the S5 integration response: {exc}"
            ) from exc


def build_c2_invocation_envelope(
    c2_result: dict,
    selected_agent_id: str,
    explanation_request: Any,
) -> S5InvocationEnvelope:
    """Public convenience function for building a C2-to-S5 envelope."""
    return C2Adapter().build_c2_invocation_envelope(
        c2_result=c2_result,
        selected_agent_id=selected_agent_id,
        explanation_request=explanation_request,
    )


def invoke_s5_from_c2(
    c2_result: dict,
    selected_agent_id: str,
    explanation_request: Any,
    graph: Any | None = None,
) -> S5IntegrationResponse:
    """Public convenience function for invoking S5 from a C2 result."""
    return C2Adapter().invoke_s5_from_c2(
        c2_result=c2_result,
        selected_agent_id=selected_agent_id,
        explanation_request=explanation_request,
        graph=graph,
    )
