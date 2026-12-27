
import json
from typing import Any

from pydantic import ValidationError

from app.s6.models.schemas import OperatorRequest
from app.s6.graph.workflow import execute_s6


class S6Application:
    """
    Main application interface for the
    Care Compass S6 Operations Copilot.
    """

    def process_request(
        self,
        request_data: dict[str, Any],
    ) -> dict[str, Any]:
        """
        Validates and executes an operator request.
        """

        # ---------------------------------------------
        # 1. VALIDATE INPUT
        # ---------------------------------------------

        try:
            request = OperatorRequest.model_validate(
                request_data
            )

        except ValidationError as exc:
            return {
                "status": "validation_error",
                "message": "Invalid operator request.",
                "errors": exc.errors(
                    include_input=False
                ),
            }

        # ---------------------------------------------
        # 2. CONVERT REQUEST TO LANGGRAPH INPUT
        # ---------------------------------------------

        graph_input = request.model_dump()

        # ---------------------------------------------
        # 3. EXECUTE S6 WORKFLOW
        # ---------------------------------------------

        try:
            result = execute_s6(graph_input)

            response = result.get("response", {})

            if not response:
                return {
                    "status": "execution_error",
                    "message": "S6 did not produce a response.",
                }

            return {
                "status": "success",
                "request_id": request.request_id,
                "s6_response": response,
            }

        except Exception as exc:
            return {
                "status": "execution_error",
                "request_id": request.request_id,
                "message": "S6 execution failed.",
                "error": str(exc),
            }


# =====================================================
# DEFAULT APPLICATION INSTANCE
# =====================================================

s6_application = S6Application()


def process_operator_request(
    request_data: dict[str, Any],
) -> dict[str, Any]:
    """
    Public interface for C2 or other application
    components to submit an operator request to S6.
    """

    return s6_application.process_request(request_data)


# =====================================================
# LOCAL EXECUTION
# =====================================================

if __name__ == "__main__":

    sample_request = {
        "user_query": "Prepare an operational briefing.",
        "user_id": "operator_001",
        "user_role": "operator",
        "request_context": {},
        "access_context": {},
    }

    result = process_operator_request(sample_request)

    print(
        json.dumps(
            result,
            indent=4,
            ensure_ascii=False,
            default=str,
        )
    )
