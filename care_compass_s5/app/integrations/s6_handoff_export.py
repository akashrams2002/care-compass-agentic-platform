
import json
import os
import tempfile
from pathlib import Path
from typing import Any


class S6HandoffExportError(Exception):
    """Raised when an S6 handoff cannot be validated or exported."""


class S6HandoffExporter:
    """
    Validates and exports an S5-enriched S6 OperatorRequest.

    This module deliberately does not import the S6 project.
    It validates the public OperatorRequest contract locally,
    avoiding Python package-name conflicts between the projects.
    """

    REQUIRED_FIELDS = (
        "user_query",
        "user_id",
        "user_role",
    )

    DICTIONARY_FIELDS = (
        "request_context",
        "access_context",
        "integration_metadata",
    )

    LIST_FIELDS = (
        "agent_outputs",
    )

    @staticmethod
    def _to_dictionary(operator_request: Any) -> dict[str, Any]:
        """Convert a dictionary or Pydantic model into a dictionary."""

        if isinstance(operator_request, dict):
            data = operator_request

        elif hasattr(operator_request, "model_dump"):
            data = operator_request.model_dump(mode="json")

        else:
            raise S6HandoffExportError(
                "operator_request must be a dictionary "
                "or a Pydantic model."
            )

        try:
            # Ensure that the payload is JSON-compatible and create
            # a detached copy so the caller's object is not modified.
            return json.loads(
                json.dumps(data, ensure_ascii=False)
            )
        except (TypeError, ValueError) as exc:
            raise S6HandoffExportError(
                f"Operator request contains non-JSON-compatible data: {exc}"
            ) from exc

    @classmethod
    def validate(cls, operator_request: Any) -> dict[str, Any]:
        """
        Validate the S6 OperatorRequest contract.

        This mirrors the fields and basic types in the supplied
        S6 OperatorRequest schema. Full Pydantic validation still
        happens inside the actual S6 application.
        """

        data = cls._to_dictionary(operator_request)

        for field in cls.REQUIRED_FIELDS:
            value = data.get(field)

            if not isinstance(value, str) or not value.strip():
                raise S6HandoffExportError(
                    f"Required S6 field '{field}' must be "
                    "a non-empty string."
                )

        if "request_id" in data and data["request_id"] is not None:
            if not isinstance(data["request_id"], str):
                raise S6HandoffExportError(
                    "S6 field 'request_id' must be a string or null."
                )

        if "workflow_id" in data and data["workflow_id"] is not None:
            if not isinstance(data["workflow_id"], str):
                raise S6HandoffExportError(
                    "S6 field 'workflow_id' must be a string or null."
                )

        if "case_id" in data and data["case_id"] is not None:
            if not isinstance(data["case_id"], str):
                raise S6HandoffExportError(
                    "S6 field 'case_id' must be a string or null."
                )

        for field in cls.DICTIONARY_FIELDS:
            if field not in data:
                data[field] = {}

            if not isinstance(data[field], dict):
                raise S6HandoffExportError(
                    f"S6 field '{field}' must be a dictionary."
                )

        for field in cls.LIST_FIELDS:
            if field not in data:
                data[field] = []

            if not isinstance(data[field], list):
                raise S6HandoffExportError(
                    f"S6 field '{field}' must be a list."
                )

        for index, agent_output in enumerate(data["agent_outputs"]):
            if not isinstance(agent_output, dict):
                raise S6HandoffExportError(
                    f"agent_outputs[{index}] must be a dictionary."
                )

        return data

    @classmethod
    def export(
        cls,
        operator_request: Any,
        output_path: str | Path,
    ) -> dict[str, Any]:
        """
        Validate and write an S6-compatible JSON handoff.

        The file is written to a temporary file first and then
        atomically moved to the requested destination.

        Returns export metadata, not the request payload itself.
        """

        data = cls.validate(operator_request)

        destination = Path(output_path).expanduser()

        if destination.exists() and destination.is_dir():
            raise S6HandoffExportError(
                "output_path must be a file path, not a directory."
            )

        try:
            destination.parent.mkdir(
                parents=True,
                exist_ok=True,
            )

            serialized_data = json.dumps(
                data,
                indent=2,
                ensure_ascii=False,
            )

            temporary_path = None

            try:
                with tempfile.NamedTemporaryFile(
                    mode="w",
                    encoding="utf-8",
                    newline="\n",
                    suffix=".tmp",
                    prefix="s5_s6_handoff_",
                    dir=str(destination.parent),
                    delete=False,
                ) as temporary_file:
                    temporary_path = Path(temporary_file.name)
                    temporary_file.write(serialized_data)
                    temporary_file.write("\n")

                os.replace(
                    str(temporary_path),
                    str(destination),
                )

            finally:
                if (
                    temporary_path is not None
                    and temporary_path.exists()
                ):
                    temporary_path.unlink()

        except OSError as exc:
            raise S6HandoffExportError(
                f"Could not export S6 handoff to "
                f"'{destination}': {exc}"
            ) from exc

        return {
            "status": "SUCCESS",
            "output_path": str(destination.resolve()),
            "request_id": data.get("request_id"),
            "workflow_id": data.get("workflow_id"),
            "agent_output_count": len(data["agent_outputs"]),
            "s5_explanation_count": sum(
                1
                for item in data["agent_outputs"]
                if item.get("agent_id") == "S5"
            ),
        }


def export_s6_handoff(
    operator_request: Any,
    output_path: str | Path,
) -> dict[str, Any]:
    """
    Public convenience function for exporting an S6 handoff.
    """

    return S6HandoffExporter.export(
        operator_request=operator_request,
        output_path=output_path,
    )
