"""
Care Compass - Cloud-Ready Structured Logger
Formats log records as structured JSON compliant with Google Cloud Logging / Cloud Run / Cloud Trace.
"""

import sys
import json
import logging
from datetime import datetime, timezone
from typing import Any, Dict, Optional


class GoogleCloudJsonFormatter(logging.Formatter):
    """
    Formats log records into JSON recognized natively by Google Cloud Logging.
    Special GCP fields:
      - 'severity' maps to GCP log level
      - 'time' in RFC 3339 UTC format
      - 'logging.googleapis.com/trace' for distributed tracing
      - 'logging.googleapis.com/spanId' for Cloud Trace
    """

    def format(self, record: logging.LogRecord) -> str:
        # Standard GCP log severities: DEFAULT, DEBUG, INFO, NOTICE, WARNING, ERROR, CRITICAL, ALERT, EMERGENCY
        level_map = {
            "DEBUG": "DEBUG",
            "INFO": "INFO",
            "WARNING": "WARNING",
            "ERROR": "ERROR",
            "CRITICAL": "CRITICAL",
        }
        severity = level_map.get(record.levelname, "INFO")

        log_payload: Dict[str, Any] = {
            "severity": severity,
            "time": datetime.now(timezone.utc).isoformat(),
            "message": record.getMessage(),
            "logger": record.name,
            "component": getattr(record, "component", "care_compass_core"),
        }

        # Contextual tracing & agent execution metadata
        if hasattr(record, "agent_id"):
            log_payload["agent_id"] = record.agent_id
        if hasattr(record, "case_id"):
            log_payload["case_id"] = record.case_id
        if hasattr(record, "action"):
            log_payload["action"] = record.action
        if hasattr(record, "duration_ms"):
            log_payload["duration_ms"] = record.duration_ms
        if hasattr(record, "is_synthetic"):
            log_payload["is_synthetic"] = record.is_synthetic
        if hasattr(record, "trace_id"):
            log_payload["logging.googleapis.com/trace"] = record.trace_id
        if hasattr(record, "span_id"):
            log_payload["logging.googleapis.com/spanId"] = record.span_id

        # Attach any extra structured payload
        if hasattr(record, "extra_payload") and isinstance(record.extra_payload, dict):
            log_payload["payload"] = record.extra_payload

        if record.exc_info:
            log_payload["exception"] = self.formatException(record.exc_info)

        return json.dumps(log_payload)


def get_logger(name: str = "care_compass", component: str = "core") -> logging.Logger:
    """
    Returns a configured logger with the Google Cloud JSON formatter attached to stdout.
    """
    logger = logging.getLogger(name)
    logger.setLevel(logging.INFO)

    # Avoid duplicate handlers if logger was already created
    if not logger.handlers:
        handler = logging.StreamHandler(sys.stdout)
        handler.setFormatter(GoogleCloudJsonFormatter())
        logger.addHandler(handler)
        logger.propagate = False

    return logger


class StructuredAgentLogger:
    """
    Convenience wrapper for agents to emit structured logs with case and agent context.
    """

    def __init__(self, agent_id: str, component: str = "agent"):
        self.agent_id = agent_id
        self.component = component
        self._logger = get_logger(name=f"agent.{agent_id}", component=component)

    def log(
        self,
        level: int,
        message: str,
        case_id: Optional[str] = None,
        action: Optional[str] = None,
        duration_ms: Optional[float] = None,
        is_synthetic: Optional[bool] = None,
        extra: Optional[Dict[str, Any]] = None,
    ):
        record_extra = {
            "component": self.component,
            "agent_id": self.agent_id,
            "case_id": case_id,
            "action": action,
            "duration_ms": duration_ms,
            "is_synthetic": is_synthetic,
            "extra_payload": extra or {},
        }
        self._logger.log(level, message, extra=record_extra)

    def info(self, message: str, **kwargs):
        self.log(logging.INFO, message, **kwargs)

    def warning(self, message: str, **kwargs):
        self.log(logging.WARNING, message, **kwargs)

    def error(self, message: str, **kwargs):
        self.log(logging.ERROR, message, **kwargs)
