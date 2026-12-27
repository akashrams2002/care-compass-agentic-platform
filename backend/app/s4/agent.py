
from typing import Any

from app.s4.graph.workflow import s4_graph
from app.s4.schemas.disruption import DisruptionEvent
from app.s4.schemas.evidence import EvidenceRecord
from app.s4.schemas.recovery import RecoveryRecord, RecoveryUpdate
from app.s4.schemas.response import S4AgentResponse


class S4Agent:
    """
    S4 Component Resilience Agent.

    Validates incoming workflow data and executes the
    disruption assessment and recovery tracking workflow.
    """

    def __init__(self):
        self.graph = s4_graph

    @staticmethod
    def _validate_record_list(
        input_data: dict[str, Any],
        field_name: str,
    ) -> list[dict[str, Any]]:
        """Validate a collection of dependency records."""

        records = input_data.get(field_name, [])

        if not isinstance(records, list):
            raise TypeError(
                f"{field_name} must be a list."
            )

        for index, record in enumerate(records):
            if not isinstance(record, dict):
                raise TypeError(
                    f"Each item in {field_name} must be a dictionary. "
                    f"Invalid item at index {index}."
                )

        return records

    @staticmethod
    def _validate_event_input(
        input_data: dict[str, Any],
    ) -> None:
        """Ensure exactly one valid disruption input is supplied."""

        event_data = input_data.get("event_data")
        disruption_events = input_data.get("disruption_events")

        if event_data is not None and disruption_events is not None:
            raise ValueError(
                "Provide either event_data or disruption_events, "
                "not both."
            )

        if event_data is not None:
            if not isinstance(event_data, (dict, DisruptionEvent)):
                raise TypeError(
                    "event_data must be a dictionary or DisruptionEvent."
                )

            return

        if disruption_events is not None:
            if not isinstance(disruption_events, list):
                raise TypeError(
                    "disruption_events must be a list."
                )

            if not disruption_events:
                raise ValueError(
                    "disruption_events cannot be empty."
                )

            for index, event in enumerate(disruption_events):
                if not isinstance(event, (dict, DisruptionEvent)):
                    raise TypeError(
                        "Each disruption event must be a dictionary "
                        "or DisruptionEvent. "
                        f"Invalid item at index {index}."
                    )

            return

        raise ValueError(
            "S4 requires event_data or disruption_events."
        )

    @staticmethod
    def _normalize_optional_models(
        input_data: dict[str, Any],
    ) -> None:
        """Validate and convert optional model inputs."""

        evidence_records = input_data.get("evidence_records", [])

        if not isinstance(evidence_records, list):
            raise TypeError(
                "evidence_records must be a list."
            )

        normalized_evidence = []

        for index, evidence in enumerate(evidence_records):
            if isinstance(evidence, EvidenceRecord):
                normalized_evidence.append(evidence)

            elif isinstance(evidence, dict):
                normalized_evidence.append(
                    EvidenceRecord.model_validate(evidence)
                )

            else:
                raise TypeError(
                    "Each evidence record must be a dictionary "
                    "or EvidenceRecord. "
                    f"Invalid item at index {index}."
                )

        input_data["evidence_records"] = normalized_evidence

        recovery_record = input_data.get("recovery_record")

        if recovery_record is not None:
            if isinstance(recovery_record, dict):
                input_data["recovery_record"] = (
                    RecoveryRecord.model_validate(recovery_record)
                )

            elif not isinstance(recovery_record, RecoveryRecord):
                raise TypeError(
                    "recovery_record must be a dictionary "
                    "or RecoveryRecord."
                )

        recovery_update = input_data.get("recovery_update")

        if recovery_update is not None:
            if isinstance(recovery_update, dict):
                input_data["recovery_update"] = (
                    RecoveryUpdate.model_validate(recovery_update)
                )

            elif not isinstance(recovery_update, RecoveryUpdate):
                raise TypeError(
                    "recovery_update must be a dictionary "
                    "or RecoveryUpdate."
                )

    def invoke(self, input_data: dict[str, Any]) -> S4AgentResponse:
        """
        Validate and execute the S4 workflow.

        Returns:
            S4AgentResponse: Final standardized agent response.

        Raises:
            TypeError: If an input has an unsupported type.
            ValueError: If required input information is missing.
            ValidationError: If a Pydantic model is invalid.
            RuntimeError: If the workflow does not produce a response.
        """

        if not isinstance(input_data, dict):
            raise TypeError(
                "S4 input must be a dictionary."
            )

        # Work on a copy so validation does not modify the
        # dictionary supplied by the caller.
        validated_input = dict(input_data)

        request_id = validated_input.get("request_id")

        if not isinstance(request_id, str) or not request_id.strip():
            raise ValueError(
                "request_id must be a non-empty string."
            )

        validated_input["request_id"] = request_id.strip()

        # Validate disruption input.
        self._validate_event_input(validated_input)

        # Validate dependency collections.
        self._validate_record_list(
            validated_input,
            "hospital_records",
        )

        self._validate_record_list(
            validated_input,
            "shipment_records",
        )

        self._validate_record_list(
            validated_input,
            "patient_dependencies",
        )

        # Validate optional evidence and recovery models.
        self._normalize_optional_models(validated_input)

        warnings = validated_input.get("warnings", [])

        if not isinstance(warnings, list):
            raise TypeError(
                "warnings must be a list."
            )

        if any(not isinstance(warning, str) for warning in warnings):
            raise TypeError(
                "Every warning must be a string."
            )

        result = self.graph.invoke(validated_input)

        response = result.get("response")

        if response is None:
            raise RuntimeError(
                "S4 workflow completed without producing a response."
            )

        if not isinstance(response, S4AgentResponse):
            raise TypeError(
                "S4 workflow returned an invalid response type."
            )

        return response


# Default S4 agent instance
s4_agent = S4Agent()
