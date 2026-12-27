
from pydantic import ValidationError

from app.s5.models.input_schema import ExplanationRequest


class InputValidator:

    @staticmethod
    def validate(payload: dict) -> ExplanationRequest:
        """
        Validate incoming S5 explanation requests.

        Args:
            payload: Incoming JSON-compatible dictionary.

        Returns:
            Validated ExplanationRequest object.

        Raises:
            ValidationError: If the payload does not match
            the S5 input schema.
        """

        return ExplanationRequest.model_validate(payload)

    @staticmethod
    def validate_safely(payload: dict) -> tuple[bool, ExplanationRequest | None, str | None]:
        """
        Validate input without propagating validation errors.
        """

        try:
            validated_request = InputValidator.validate(payload)

            return True, validated_request, None

        except ValidationError as exc:

            return False, None, str(exc)
