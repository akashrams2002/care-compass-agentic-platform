
from copy import deepcopy
from typing import Any


class C2IntegrationError(Exception):
    """Raised when a C2 result cannot be accepted by S6."""


class C2HandoffAdapter:
    """
    Converts a completed C2 Supervisor result into
    a structured S6 operator request.

    This adapter does not execute C1 or C2.

    It validates the relationship between the original
    C1 handoff and the completed C2 result, then preserves
    the aggregated specialist-agent outputs for S6.

    Mock-agent provenance is explicitly preserved.
    """

    REQUIRED_C2_STATUS = "EXECUTION_COMPLETED"
    REQUIRED_EXECUTION_STATUS = "SUCCESS"

    # -------------------------------------------------
    # 1. VALIDATE INPUT OBJECTS
    # -------------------------------------------------

    @staticmethod
    def _validate_object(
        value: Any,
        field_name: str,
    ) -> dict[str, Any]:

        if not isinstance(value, dict):
            raise C2IntegrationError(
                f"{field_name} must be a JSON object."
            )

        return value

    # -------------------------------------------------
    # 2. VALIDATE C1 HANDOFF
    # -------------------------------------------------

    def _validate_c1_handoff(
        self,
        c1_handoff: dict[str, Any],
    ) -> dict[str, Any]:

        handoff = self._validate_object(
            c1_handoff,
            "C1 handoff",
        )

        if handoff.get("router") != "C1":
            raise C2IntegrationError(
                "Invalid source. Expected a C1 handoff."
            )

        if handoff.get("status") != "READY_FOR_C2":
            raise C2IntegrationError(
                "C1 handoff is not ready for C2."
            )

        if not handoff.get("routing_ready"):
            raise C2IntegrationError(
                "C1 routing decision is not ready."
            )

        if handoff.get("execution_started"):
            raise C2IntegrationError(
                "C1 must not start agent execution."
            )

        if handoff.get("handoff", {}).get("target") != "C2":
            raise C2IntegrationError(
                "C1 handoff target must be C2."
            )

        if not handoff.get("handoff", {}).get("ready"):
            raise C2IntegrationError(
                "C1 handoff is not marked ready."
            )

        if handoff.get("validation", {}).get(
            "validation_status"
        ) != "SUCCESS":
            raise C2IntegrationError(
                "C1 handoff validation was not successful."
            )

        return handoff

    # -------------------------------------------------
    # 3. VALIDATE C2 RESULT
    # -------------------------------------------------

    def _validate_c2_result(
        self,
        c2_result: dict[str, Any],
        c1_handoff: dict[str, Any],
    ) -> dict[str, Any]:

        result = self._validate_object(
            c2_result,
            "C2 result",
        )

        if result.get("c2_status") != self.REQUIRED_C2_STATUS:
            raise C2IntegrationError(
                "C2 execution has not completed successfully."
            )

        if not result.get("execution_authorized"):
            raise C2IntegrationError(
                "C2 execution was not authorized."
            )

        if result.get("execution_status") != self.REQUIRED_EXECUTION_STATUS:
            raise C2IntegrationError(
                "C2 specialist-agent execution was not successful."
            )

        aggregated = result.get("aggregated_result")

        if not isinstance(aggregated, dict):
            raise C2IntegrationError(
                "C2 aggregated_result is missing or invalid."
            )

        if aggregated.get("status") != self.REQUIRED_EXECUTION_STATUS:
            raise C2IntegrationError(
                "Aggregated agent execution was not successful."
            )

        # ---------------------------------------------
        # Validate request and decision identity
        # ---------------------------------------------

        expected_request_id = c1_handoff.get("request_id")
        expected_decision_id = c1_handoff.get("decision_id")
        expected_workflow_id = (
            c1_handoff.get("workflow", {}).get("workflow_id")
        )

        if aggregated.get("request_id") != expected_request_id:
            raise C2IntegrationError(
                "C2 request_id does not match the C1 handoff."
            )

        if aggregated.get("decision_id") != expected_decision_id:
            raise C2IntegrationError(
                "C2 decision_id does not match the C1 handoff."
            )

        if aggregated.get("workflow_id") != expected_workflow_id:
            raise C2IntegrationError(
                "C2 workflow_id does not match the C1 handoff."
            )

        # ---------------------------------------------
        # Validate individual agent results
        # ---------------------------------------------

        agent_results = aggregated.get("agent_results")

        if not isinstance(agent_results, list) or not agent_results:
            raise C2IntegrationError(
                "C2 contains no aggregated agent results."
            )

        failed_agents = [
            agent
            for agent in agent_results
            if agent.get("status") != "SUCCESS"
        ]

        if failed_agents:
            raise C2IntegrationError(
                "C2 contains failed or incomplete agent results."
            )

        return aggregated

    # -------------------------------------------------
    # 4. BUILD S6 AGENT OUTPUTS
    # -------------------------------------------------

    @staticmethod
    def _build_agent_outputs(
        aggregated_result: dict[str, Any],
    ) -> list[dict[str, Any]]:

        outputs = []

        for agent in aggregated_result["agent_results"]:

            outputs.append({
                "demo": agent.get("demo"),
                "agent_id": agent.get("agent_id"),
                "agent_name": agent.get("agent_name"),
                "group_id": agent.get("group_id"),
                "execution_mode": agent.get("execution_mode"),
                "status": agent.get("status"),
                "output": deepcopy(agent.get("output", {})),
                "provenance": {
                    "mock_execution": agent.get(
                        "mock_execution",
                        False,
                    ),
                    "source_component": "C2",
                    "execution_id": agent.get("execution_id"),
                },
            })

        return outputs

    # -------------------------------------------------
    # 5. CONVERT C1/C2 OUTPUT INTO S6 REQUEST
    # -------------------------------------------------

    def adapt(
        self,
        c1_handoff: dict[str, Any],
        c2_result: dict[str, Any],
        user_query: str,
        user_id: str,
        user_role: str,
        requested_scope: list[str],
        case_id: str | None = None,
        workflow_id: str | None = None,
    ) -> dict[str, Any]:
        """
        Produces an S6-compatible request dictionary.

        The operator's identity and requested scope must
        be explicitly supplied. They are never inferred
        from C1 or C2.
        """

        handoff = self._validate_c1_handoff(c1_handoff)

        aggregated = self._validate_c2_result(
            c2_result=c2_result,
            c1_handoff=handoff,
        )

        # ---------------------------------------------
        # Validate operator context
        # ---------------------------------------------

        if not isinstance(user_query, str) or not user_query.strip():
            raise C2IntegrationError(
                "An operator query is required."
            )

        if not isinstance(user_id, str) or not user_id.strip():
            raise C2IntegrationError(
                "An authenticated user ID is required."
            )

        if not isinstance(user_role, str) or not user_role.strip():
            raise C2IntegrationError(
                "An authenticated user role is required."
            )

        if (
            not isinstance(requested_scope, list)
            or not requested_scope
            or not all(
                isinstance(scope, str) and scope.strip()
                for scope in requested_scope
            )
        ):
            raise C2IntegrationError(
                "A valid requested data scope is required."
            )

        # ---------------------------------------------
        # Preserve scenario identity
        # ---------------------------------------------

        workflow_data = handoff.get("workflow", {})

        scenario_context = {
            "workflow_id": workflow_data.get("workflow_id"),
            "workflow_name": workflow_data.get("workflow_name"),
            "workflow_demo": workflow_data.get("workflow_demo"),
            "classification": deepcopy(
                handoff.get("classification", {})
            ),
        }

        # ---------------------------------------------
        # Preserve C2 aggregated outputs
        # ---------------------------------------------

        agent_outputs = self._build_agent_outputs(
            aggregated
        )

        mock_count = sum(
            1
            for agent in agent_outputs
            if agent["provenance"]["mock_execution"]
        )

        real_count = len(agent_outputs) - mock_count

        return {
            "request_id": aggregated["request_id"],
            "user_query": user_query,
            "user_id": user_id,
            "user_role": user_role,
            "case_id": case_id,
            "workflow_id": workflow_id or aggregated["workflow_id"],
            "request_context": {
                "requested_scope": requested_scope,
                "source_component": "C2",
                "scenario_context": scenario_context,
                "c1_decision_id": aggregated["decision_id"],
                "c2_execution_status": aggregated["status"],
                "c2_total_agents": aggregated.get(
                    "total_agents", len(agent_outputs)
                ),
            },
            "access_context": {},
            "agent_outputs": agent_outputs,
            "integration_metadata": {
                "source": "C1_TO_C2_TO_S6",
                "workflow_id": aggregated["workflow_id"],
                "decision_id": aggregated["decision_id"],
                "request_id": aggregated["request_id"],
                "total_agent_outputs": len(agent_outputs),
                "mock_agent_outputs": mock_count,
                "real_agent_outputs": real_count,
                "contains_mock_data": mock_count > 0,
                "production_data_verified": False,
            },
        }
