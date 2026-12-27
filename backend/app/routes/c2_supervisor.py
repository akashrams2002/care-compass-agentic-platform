"""Authenticated C2 Supervisor endpoint using the existing C1 handoff."""
from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, StrictStr

from app.auth import get_actor
from app.c2.service import process_routing_decision
from app.c2.supervisor.handoff_validator import HandoffValidationError
from app.security.c1_handoff import HandoffBindingError, verify_c1_handoff_token

router = APIRouter(prefix="/api/c2", tags=["C2 Supervisor"])
log = logging.getLogger("care_compass.c2")


class C2ExecuteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    routing_decision: dict[str, Any] = Field(min_length=1)
    handoff_token: StrictStr = Field(min_length=20, max_length=4096)


@router.post("/execute")
def execute_supervisor(request: Request, body: C2ExecuteRequest):
    """Validate and execute a ready C1 handoff as the signed-in operator."""
    actor = get_actor(request)
    try:
        verify_c1_handoff_token(body.handoff_token, body.routing_decision, actor, request)
        return process_routing_decision(body.routing_decision)
    except (HandoffValidationError, HandoffBindingError):
        raise HTTPException(
            status_code=422,
            detail={"error": "C1 handoff is invalid or not ready for C2."},
        ) from None
    except Exception as exc:
        log.error("C2 execution failed exception=%s", type(exc).__name__)
        raise HTTPException(
            status_code=502,
            detail={"error": "C2 could not complete supervisor execution."},
        ) from None
