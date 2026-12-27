
import argparse
import json
import logging
from pathlib import Path

from app.config.settings import settings
from app.supervisor.handoff_validator import (
    validate_c1_handoff,
    HandoffValidationError,
)
from app.graph.workflow import supervisor_graph


PROJECT_ROOT = Path(__file__).resolve().parents[1]


def setup_logging():
    logging.basicConfig(
        level=getattr(logging, settings.log_level.upper(), logging.INFO),
        format="%(asctime)s | %(levelname)s | %(message)s",
    )


def load_json_file(file_path: Path) -> dict:
    if not file_path.exists():
        raise FileNotFoundError(f"Input JSON file not found: {file_path}")

    try:
        with file_path.open("r", encoding="utf-8") as file:
            data = json.load(file)
    except json.JSONDecodeError as exc:
        raise ValueError(f"Invalid JSON file: {exc}") from exc

    if not isinstance(data, dict):
        raise ValueError("Input file must contain a JSON object.")

    return data


def save_result(result: dict, output_path: Path):
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8") as file:
        json.dump(result, file, indent=4, ensure_ascii=False)


def process_handoff(input_path: Path, output_path: Path):
    logging.info("Starting %s", settings.app_name)
    logging.info("Loading C1 handoff: %s", input_path)

    try:
        payload = load_json_file(input_path)
        handoff = validate_c1_handoff(payload)
        logging.info("C1 handoff successfully validated.")

        initial_state = {
            "handoff": handoff.model_dump(mode="json")
        }

        logging.info("Starting C2 LangGraph Supervisor.")
        graph_result = supervisor_graph.invoke(initial_state)
        logging.info("C2 Supervisor completed.")

        result = {
            "c2_status": graph_result.get("final_status", "UNKNOWN"),
            "execution_authorized": graph_result.get("execution_authorized", False),
            "authorization_reason": graph_result.get("authorization_reason", ""),
            "execution_status": graph_result.get("execution_status", "NOT_STARTED"),
            "request_id": graph_result.get("request_id"),
            "decision_id": graph_result.get("decision_id"),
            "workflow_id": graph_result.get("workflow_id"),
            "total_agents": graph_result.get("total_agents", 0),
            "total_groups": graph_result.get("total_groups", 0),
            "execution_plan": graph_result.get("execution_plan", {}),
            "execution_result": graph_result.get("execution_result", {}),
            "aggregated_result": graph_result.get("aggregated_result", {}),
            "errors": graph_result.get("errors", []),
        }

        logging.info("C2 Status: %s", result["c2_status"])
        logging.info("C2 Authorization: %s", result["execution_authorized"])
        logging.info("C2 Execution: %s", result["execution_status"])

    except (HandoffValidationError, FileNotFoundError, ValueError) as exc:
        logging.error("C1 handoff rejected: %s", exc)
        result = {
            "c2_status": "HANDOFF_REJECTED",
            "execution_authorized": False,
            "execution_status": "NOT_STARTED",
            "message": str(exc),
        }

    except Exception:
        logging.exception("Unexpected C2 error.")
        result = {
            "c2_status": "INTERNAL_ERROR",
            "execution_authorized": False,
            "execution_status": "NOT_STARTED",
            "message": "An unexpected error occurred in C2.",
        }

    save_result(result, output_path)
    logging.info("Result saved: %s", output_path)
    return result


def main():
    parser = argparse.ArgumentParser(description="Care Compass C2 Supervisor")
    parser.add_argument(
        "--input",
        default=str(PROJECT_ROOT / "input" / "c1_handoff.json"),
        help="Path to C1 JSON handoff file",
    )
    parser.add_argument("--output", default=None, help="Optional output JSON path")
    args = parser.parse_args()

    input_path = Path(args.input).resolve()
    output_path = (
        Path(args.output).resolve()
        if args.output
        else PROJECT_ROOT / "output" / "handoff_validation.json"
    )

    setup_logging()
    print("\n========================================")
    print("       CARE COMPASS C2 SUPERVISOR")
    print("========================================\n")

    result = process_handoff(input_path, output_path)

    print("\n----------------------------------------")
    print("C2 SUPERVISOR RESULT")
    print("----------------------------------------")
    print(f"Status: {result['c2_status']}")
    print(f"Execution authorized: {result['execution_authorized']}")
    print(f"Execution status: {result['execution_status']}")
    print(f"Total agents: {result.get('total_agents', 0)}")
    print(f"Total groups: {result.get('total_groups', 0)}")
    print("----------------------------------------\n")

    return 0 if result["c2_status"] == "EXECUTION_COMPLETED" else 1


if __name__ == "__main__":
    raise SystemExit(main())
