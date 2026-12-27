
from copy import deepcopy
from typing import Any

from app.integrations.s6_adapter import (
    S6AdapterError,
    invoke_s5_for_s6,
)


class S5OrchestrationError(Exception):
    """Raised when the complete C2-to-S5-to-S6 handoff is invalid."""


class S5OrchestrationService:
    """
    Coordinates the integration between C2, S5 and S6.

    Responsibilities:
    1. Validate the completed C2 execution envelope.
    2. Validate request, decision and workflow identity.
    3. Validate selected agent execution provenance.
    4. Invoke the existing S5-to-S6 adapter.
    5. Return an enriched S6-compatible request.

    This service does not execute C1, C2 or S6.
    It does not construct clinical or device evidence.
    """

    REQUIRED_C2_STATUS = "EXECUTION_COMPLETED"
    REQUIRED_EXECUTION_STATUS = "SUCCESS"

    @staticmethod
    def _require_object(
        value: Any,
        field_name: str,
    ) -> dict[str, Any]:
        if not isinstance(value, dict):
            raise S5OrchestrationError(
                f"{field_name} must be a JSON object."
            )

        return value

    @staticmethod
    def _require_identifier(
        value: Any,
        field_name: str,
    ) -> str:
        if not isinstance(value, str) or not value.strip():
            raise S5OrchestrationError(
                f"{field_name} must be a non-empty string."
            )

        return value

    def _validate_c2_result(
        self,
        c2_result: dict[str, Any],
    ) -> dict[str, Any]:
        envelope = self._require_object(
            c2_result,
            "C2 result",
        )

        if envelope.get("c2_status") != self.REQUIRED_C2_STATUS:
            raise S5OrchestrationError(
                "C2 execution has not completed successfully."
            )

        if envelope.get("execution_authorized") is not True:
            raise S5OrchestrationError(
                "C2 execution was not authorized."
            )

        if (
            envelope.get("execution_status")
            != self.REQUIRED_EXECUTION_STATUS
        ):
            raise S5OrchestrationError(
                "C2 specialist-agent execution was not successful."
            )

        aggregated = self._require_object(
            envelope.get("aggregated_result"),
            "C2 aggregated_result",
        )

        if aggregated.get("status") != self.REQUIRED_EXECUTION_STATUS:
            raise S5OrchestrationError(
                "C2 aggregated agent execution was not successful."
            )

        for field in ("request_id", "decision_id", "workflow_id"):
            outer_value = self._require_identifier(
                envelope.get(field),
                f"C2 envelope {field}",
            )

            inner_value = self._require_identifier(
                aggregated.get(field),
                f"C2 aggregated_result {field}",
            )

            if outer_value != inner_value:
                raise S5OrchestrationError(
                    f"C2 outer and aggregated {field} values do not match."
                )

        agent_results = aggregated.get("agent_results")

        if not isinstance(agent_results, list) or not agent_results:
            raise S5OrchestrationError(
                "C2 aggregated_result contains no agent results."
            )

        seen_agent_ids = set()

        for index, agent in enumerate(agent_results):
            agent = self._require_object(
                agent,
                f"C2 agent_results[{index}]",
            )

            if agent.get("status") != self.REQUIRED_EXECUTION_STATUS:
                raise S5OrchestrationError(
                    "C2 contains a failed or incomplete agent result."
                )

            for field in (
                "agent_id",
                "agent_name",
                "execution_id",
            ):
                self._require_identifier(
                    agent.get(field),
                    f"C2 agent_results[{index}].{field}",
                )

            if agent["agent_id"] in seen_agent_ids:
                raise S5OrchestrationError(
                    f"C2 contains duplicate agent ID '{agent['agent_id']}'."
                )

            seen_agent_ids.add(agent["agent_id"])

            if not isinstance(agent.get("mock_execution"), bool):
                raise S5OrchestrationError(
                    "C2 agent mock_execution provenance must be boolean."
                )

        return aggregated

    def _validate_s6_request(
        self,
        operator_request: Any,
        aggregated_result: dict[str, Any],
    ) -> dict[str, Any]:
        request = self._require_object(
            operator_request,
            "S6 operator request",
        )

        metadata = self._require_object(
            request.get("integration_metadata"),
            "S6 integration_metadata",
        )

        request_context = self._require_object(
            request.get("request_context"),
            "S6 request_context",
        )

        expected_values = {
            "request_id": aggregated_result["request_id"],
            "workflow_id": aggregated_result["workflow_id"],
        }

        for field, expected in expected_values.items():
            actual = self._require_identifier(
                request.get(field),
                f"S6 operator request {field}",
            )

            if actual != expected:
                raise S5OrchestrationError(
                    f"S6 operator request {field} does not match C2."
                )

        decision_id = self._require_identifier(
            metadata.get("decision_id"),
            "S6 integration_metadata decision_id",
        )

        if decision_id != aggregated_result["decision_id"]:
            raise S5OrchestrationError(
                "S6 decision_id does not match C2."
            )

        metadata_request_id = self._require_identifier(
            metadata.get("request_id"),
            "S6 integration_metadata request_id",
        )

        if metadata_request_id != aggregated_result["request_id"]:
            raise S5OrchestrationError(
                "S6 metadata request_id does not match C2."
            )

        metadata_workflow_id = self._require_identifier(
            metadata.get("workflow_id"),
            "S6 integration_metadata workflow_id",
        )

        if metadata_workflow_id != aggregated_result["workflow_id"]:
            raise S5OrchestrationError(
                "S6 metadata workflow_id does not match C2."
            )

        context_decision_id = request_context.get("c1_decision_id")

        if (
            context_decision_id is not None
            and context_decision_id != aggregated_result["decision_id"]
        ):
            raise S5OrchestrationError(
                "S6 request_context decision_id does not match C2."
            )

        return request

    def _validate_selected_agent_outputs(
        self,
        operator_request: dict[str, Any],
        aggregated_result: dict[str, Any],
        selected_agent_ids: list[str],
    ) -> None:
        if (
            not isinstance(selected_agent_ids, list)
            or not selected_agent_ids
        ):
            raise S5OrchestrationError(
                "At least one selected agent ID is required."
            )

        if not all(
            isinstance(agent_id, str) and agent_id.strip()
            for agent_id in selected_agent_ids
        ):
            raise S5OrchestrationError(
                "Every selected agent ID must be a non-empty string."
            )

        if len(selected_agent_ids) != len(set(selected_agent_ids)):
            raise S5OrchestrationError(
                "Duplicate selected agent IDs are not allowed."
            )

        c2_agents = {
            agent["agent_id"]: agent
            for agent in aggregated_result["agent_results"]
        }

        operator_outputs = operator_request.get("agent_outputs")

        if not isinstance(operator_outputs, list):
            raise S5OrchestrationError(
                "S6 agent_outputs must be a list."
            )

        s6_agents = {}

        for output in operator_outputs:
            if not isinstance(output, dict):
                raise S5OrchestrationError(
                    "Every S6 agent output must be a JSON object."
                )

            agent_id = output.get("agent_id")

            if agent_id in s6_agents:
                raise S5OrchestrationError(
                    f"S6 contains duplicate agent output '{agent_id}'."
                )

            s6_agents[agent_id] = output

        for agent_id in selected_agent_ids:
            if agent_id not in c2_agents:
                raise S5OrchestrationError(
                    f"Selected agent '{agent_id}' was not found in C2."
                )

            if agent_id not in s6_agents:
                raise S5OrchestrationError(
                    f"Selected agent '{agent_id}' was not found in S6."
                )

            c2_agent = c2_agents[agent_id]
            s6_agent = s6_agents[agent_id]

            if s6_agent.get("status") != "SUCCESS":
                raise S5OrchestrationError(
                    f"Selected S6 agent '{agent_id}' is not successful."
                )

            if s6_agent.get("agent_name") != c2_agent["agent_name"]:
                raise S5OrchestrationError(
                    f"Selected agent '{agent_id}' name does not match C2."
                )

            provenance = self._require_object(
                s6_agent.get("provenance"),
                f"S6 agent '{agent_id}' provenance",
            )

            if provenance.get("source_component") != "C2":
                raise S5OrchestrationError(
                    f"Selected agent '{agent_id}' does not have C2 provenance."
                )

            if provenance.get("execution_id") != c2_agent["execution_id"]:
                raise S5OrchestrationError(
                    f"Selected agent '{agent_id}' execution_id does not match C2."
                )

            if (
                provenance.get("mock_execution")
                is not c2_agent["mock_execution"]
            ):
                raise S5OrchestrationError(
                    f"Selected agent '{agent_id}' mock provenance does not match C2."
                )

    def enrich_s6_request(
        self,
        c2_result: dict[str, Any],
        operator_request: Any,
        selected_agent_ids: list[str],
        explanation_requests: dict[str, Any],
        graph: Any | None = None,
    ) -> dict[str, Any]:
        """
        Validate C2 and S6 identity, then invoke S5 for selected agents.

        explanation_requests maps each selected C2 agent ID
        to its complete ExplanationRequest.

        Returns a new S6-compatible request with S5 explanations.
        """

        try:
            aggregated_result = self._validate_c2_result(
                c2_result
            )

            validated_s6_request = self._validate_s6_request(
                operator_request,
                aggregated_result,
            )

            self._validate_selected_agent_outputs(
                validated_s6_request,
                aggregated_result,
                selected_agent_ids,
            )

            if not isinstance(explanation_requests, dict):
                raise S5OrchestrationError(
                    "explanation_requests must be a dictionary."
                )

            missing_requests = [
                agent_id
                for agent_id in selected_agent_ids
                if agent_id not in explanation_requests
            ]

            if missing_requests:
                raise S5OrchestrationError(
                    "Missing ExplanationRequest for selected agents: "
                    + ", ".join(missing_requests)
                )

            return invoke_s5_for_s6(
                operator_request=deepcopy(validated_s6_request),
                selected_agent_ids=selected_agent_ids,
                explanation_requests=explanation_requests,
                graph=graph,
            )

        except S6AdapterError as exc:
            raise S5OrchestrationError(
                f"S5-to-S6 integration failed: {exc}"
            ) from exc


s5_orchestration_service = S5OrchestrationService()


def enrich_s6_request_with_s5(
    c2_result: dict[str, Any],
    operator_request: Any,
    selected_agent_ids: list[str],
    explanation_requests: dict[str, Any],
    graph: Any | None = None,
) -> dict[str, Any]:
    """Public convenience function for the complete C2-to-S5-to-S6 handoff."""

    return s5_orchestration_service.enrich_s6_request(
        c2_result=c2_result,
        operator_request=operator_request,
        selected_agent_ids=selected_agent_ids,
        explanation_requests=explanation_requests,
        graph=graph,
    )
