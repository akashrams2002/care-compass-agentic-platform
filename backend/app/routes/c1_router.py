"""Authenticated C1 Router endpoint on the existing Care Compass API."""
from __future__ import annotations

import logging
from typing import Annotated, Any

from fastapi import APIRouter, Body, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, StrictStr

from app.auth import get_actor
from app.c1.main import run_c1
from app.security.c1_handoff import issue_c1_handoff_token


router = APIRouter(prefix="/api/c1", tags=["C1 Router"])
log = logging.getLogger("care_compass.c1")


class C1RouteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    user_input: StrictStr = Field(min_length=1, max_length=10000)


def _checked_result(result: Any) -> dict:
    if not isinstance(result, dict):
        raise HTTPException(status_code=502, detail={"error": "C1 returned an invalid routing result."})

    outcome = result.get("route_outcome")
    if outcome == "ERROR":
        raise HTTPException(status_code=503, detail={"error": "C1 routing is temporarily unavailable."})
    if outcome == "REJECTED":
        raise HTTPException(status_code=422, detail={"error": result.get("error_message") or "C1 rejected the request."})

    decision = result.get("routing_decision")
    if not isinstance(decision, dict):
        raise HTTPException(status_code=502, detail={"error": "C1 did not return a routing decision."})
    request_id = result.get("request_id")
    if not isinstance(request_id, str) or not request_id.strip() or not decision.get("decision_id"):
        raise HTTPException(status_code=502, detail={"error": "C1 returned a routing result with missing identifiers."})
    if decision.get("request_id") != request_id:
        raise HTTPException(status_code=502, detail={"error": "C1 routing identifiers do not match."})

    return {
        "request_id": request_id,
        "route_outcome": outcome,
        "status": result.get("status"),
        "error_message": result.get("error_message"),
        "clarification_required": bool(result.get("clarification_required", False)),
        "clarification_message": result.get("clarification_message", ""),
        "fallback_message": result.get("fallback_message", ""),
        "routing_decision": decision,
    }


@router.post("/route")
def route_request(request: Request, body: Annotated[C1RouteRequest, Body(...)]):
    """Classify and route an authenticated operator request; C2 is not invoked."""
    actor = get_actor(request)
    try:
        # FastAPI runs synchronous route handlers in its worker threadpool.
        result = run_c1(body.user_input)
        checked = _checked_result(result)
        decision = checked["routing_decision"]
        if checked["route_outcome"] == "READY_FOR_C2" and decision.get("handoff", {}).get("ready") is True:
            checked["handoff_token"] = issue_c1_handoff_token(decision, actor, request)
        return checked
    except HTTPException:
        raise
    except Exception as exc:
        log.error("C1 request failed exception=%s", type(exc).__name__)
        raise HTTPException(status_code=503, detail={"error": "C1 routing is temporarily unavailable."}) from None
