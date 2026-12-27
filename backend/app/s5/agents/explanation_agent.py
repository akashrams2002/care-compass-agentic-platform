
from typing import Any

from pydantic import ValidationError

from app.s5.graph.workflow import explanation_graph
from app.s5.models.input_schema import ExplanationRequest


class ExplanationAgent:
    """
    Care Compass S5 - Explanation Agent.

    Public interface for processing explanation requests
    through the compiled S5 LangGraph workflow.
    """

    AGENT_ID = "S5"
    AGENT_NAME = "Explanation Agent"

    def __init__(self, graph=None):
        """
        Initialize the Explanation Agent.

        Args:
            graph:
                Optional compiled LangGraph instance.
                Dependency injection is supported for testing.
                If omitted, the application's explanation_graph
                is used.
        """
        self.graph = (
            graph if graph is not None else explanation_graph
        )

    def get_agent_id(self) -> str:
        """Return the S5 agent identifier."""
        return self.AGENT_ID

    def get_agent_name(self) -> str:
        """Return the S5 agent name."""
        return self.AGENT_NAME

    def process_request(
        self,
        payload: dict[str, Any]
    ) -> dict[str, Any]:
        """
        Process an incoming explanation request.

        Processing is delegated to the compiled LangGraph workflow.

        Args:
            payload:
                Dictionary containing a complete ExplanationRequest.

        Returns:
            Complete final LangGraph state, including processing
            results and the structured explanation response.

        Raises:
            TypeError:
                If payload is not a dictionary.

            pydantic.ValidationError:
                If the incoming request does not satisfy the
                ExplanationRequest schema.

            RuntimeError:
                If the LangGraph workflow does not return a
                valid state dictionary.
        """

        if not isinstance(payload, dict):
            raise TypeError(
                "S5 explanation payload must be a dictionary."
            )

        # Validate before invoking the graph.
        # Keep Pydantic ValidationError unchanged so callers
        # can handle schema validation failures correctly.
        request = ExplanationRequest.model_validate(payload)

        # Convert the validated request into JSON-compatible data.
        request_payload = request.model_dump(mode="json")

        # Execute the complete S5 LangGraph workflow.
        result = self.graph.invoke(
            {
                "request_payload": request_payload
            }
        )

        if not isinstance(result, dict):
            raise RuntimeError(
                "S5 LangGraph workflow returned an invalid result."
            )

        return result


# Default application-level agent instance.
explanation_agent = ExplanationAgent()
