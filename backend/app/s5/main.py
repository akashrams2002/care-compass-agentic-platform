
import json
import sys
from typing import Any

from pydantic import ValidationError

from app.s5.agents.explanation_agent import ExplanationAgent
from app.s5.models.input_schema import ExplanationRequest
from app.s5.models.output_schema import ExplanationResponse


class S5Application:
    """
    Care Compass S5 application entry point.

    Receives explanation requests, invokes the Explanation Agent,
    extracts the final LangGraph response, and returns a
    JSON-serializable result.
    """

    def __init__(self, explanation_agent: Any | None = None):
        self.explanation_agent = (
            explanation_agent
            if explanation_agent is not None
            else ExplanationAgent()
        )

    def process_request(
        self,
        request_payload: dict[str, Any],
    ) -> dict[str, Any]:
        """
        Process an incoming S5 explanation request.

        Returns a JSON-serializable dictionary containing either
        a validated explanation or structured error information.
        """

        if not isinstance(request_payload, dict):
            return {
                "status": "ERROR",
                "error_type": "INVALID_INPUT",
                "message": "Request payload must be a JSON object.",
            }

        try:
            # Step 1: Validate the incoming request.
            validated_request = ExplanationRequest.model_validate(
                request_payload
            )

            # Step 2: Invoke the Explanation Agent.
            # The agent returns the complete LangGraph state.
            graph_result = self.explanation_agent.process_request(
                validated_request.model_dump(mode="json")
            )

            if not isinstance(graph_result, dict):
                return {
                    "status": "ERROR",
                    "error_type": "INVALID_GRAPH_RESULT",
                    "message": (
                        "S5 LangGraph did not return a valid state."
                    ),
                }

            # Step 3: Extract only the final response.
            response_payload = graph_result.get("response")

            if response_payload is None:
                return {
                    "status": "ERROR",
                    "error_type": "MISSING_RESPONSE",
                    "message": (
                        "S5 LangGraph completed without constructing "
                        "an explanation response."
                    ),
                    "processing_status": graph_result.get(
                        "processing_status"
                    ),
                    "generation_status": graph_result.get(
                        "generation_status"
                    ),
                }

            # Step 4: Validate the final response against its schema.
            response = ExplanationResponse.model_validate(
                response_payload
            )

            # Step 5: Return JSON-compatible response data.
            return {
                "status": (
                    "SUCCESS"
                    if response.explanation_status == "SUCCESS"
                    else "ERROR"
                ),
                "request_id": response.request_id,
                "explanation": response.model_dump(mode="json"),
                "processing_status": graph_result.get(
                    "processing_status"
                ),
                "generation_status": graph_result.get(
                    "generation_status"
                ),
            }

        except ValidationError as exc:
            return {
                "status": "ERROR",
                "error_type": "VALIDATION_ERROR",
                "message": (
                    "The S5 request or response failed validation."
                ),
                "details": str(exc),
            }

        except ValueError as exc:
            return {
                "status": "ERROR",
                "error_type": "PROCESSING_ERROR",
                "message": str(exc),
            }

        except Exception:
            return {
                "status": "ERROR",
                "error_type": "INTERNAL_ERROR",
                "message": (
                    "S5 encountered an unexpected error while "
                    "processing the explanation request."
                ),
            }


# Default application instance.
s5_application = S5Application()


def process_explanation_request(
    request_payload: dict[str, Any],
) -> dict[str, Any]:
    """
    Public application function for processing an S5 request.
    """
    return s5_application.process_request(request_payload)


def main() -> int:
    """
    Command-line entry point.

    Reads one JSON request from standard input and prints
    the structured S5 response as JSON.
    """
    try:
        request_payload = json.load(sys.stdin)

    except json.JSONDecodeError as exc:
        print(
            json.dumps(
                {
                    "status": "ERROR",
                    "error_type": "INVALID_JSON",
                    "message": str(exc),
                },
                indent=2,
            )
        )
        return 1

    result = process_explanation_request(request_payload)

    print(
        json.dumps(
            result,
            indent=2,
            ensure_ascii=False,
        )
    )

    return 0 if result.get("status") == "SUCCESS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
