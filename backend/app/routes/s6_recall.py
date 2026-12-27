"""Authenticated S6 Recall and Knowledge Agent endpoint."""
from __future__ import annotations

import logging
from typing import Annotated

from fastapi import APIRouter, Body, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, StrictStr

from app.auth import get_actor
from app.routes.sarah_copilot import ROLE_DATASETS
from app.s6.host_adapters import get_authorization_service
from app.s6.main import S6Application

router = APIRouter(prefix="/api/s6", tags=["S6 Recall and Knowledge Agent"])
log = logging.getLogger("care_compass.s6")


class S6RecallRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    user_query: StrictStr = Field(min_length=1, max_length=5000)
    requested_scope: list[StrictStr] = Field(min_length=1, max_length=15)


_application = S6Application()


def get_s6_application() -> S6Application:
    return _application


@router.get("/scopes")
def recall_scopes(request: Request):
    """Return only the authenticated actor's configured S6 datasets."""
    actor = get_actor(request)
    role = actor.get("role")
    scopes = ROLE_DATASETS.get(role) if isinstance(role, str) else None
    if not scopes:
        raise HTTPException(status_code=403, detail={"error": "No S6 datasets are authorized for this account."})
    if role == "Nurse" and not actor.get("nurseId"):
        raise HTTPException(status_code=403, detail={"error": "Authenticated nurse identity is required."})
    return {"scopes": sorted(scopes)}


def _principal_id(actor: dict) -> str:
    return str(actor.get("email") or actor.get("employeeId") or actor.get("nurseId") or "").strip()


@router.post("/recall")
def recall(request: Request, body: Annotated[S6RecallRequest, Body(...)]):
    actor = get_actor(request)
    user_id = _principal_id(actor)
    user_role = actor.get("role")
    if not user_id or not isinstance(user_role, str) or not user_role:
        raise HTTPException(status_code=403, detail={"error": "Authenticated identity and role are required."})
    if user_role == "Nurse" and not actor.get("nurseId"):
        raise HTTPException(status_code=403, detail={"error": "Authenticated nurse identity is required."})
    if len(set(body.requested_scope)) != len(body.requested_scope):
        raise HTTPException(status_code=422, detail={"error": "Requested dataset scope must not contain duplicates."})

    authorization = get_authorization_service().authorize(
        user_id=user_id,
        user_role=user_role,
        action="read_operational_data",
        requested_scope=body.requested_scope,
    )
    if not authorization.allowed:
        raise HTTPException(status_code=403, detail={"error": "Requested dataset scope is not authorized."})

    trusted_actor = {"role": user_role}
    if actor.get("nurseId"):
        trusted_actor["nurseId"] = actor["nurseId"]
    request_data = {
        "user_query": body.user_query,
        "user_id": user_id,
        "user_role": user_role,
        "request_context": {"requested_scope": list(authorization.permitted_scope)},
        "access_context": {"actor": trusted_actor},
        "agent_outputs": [],
        "integration_metadata": {},
    }
    try:
        result = get_s6_application().process_request(request_data)
    except Exception as exc:
        log.error("S6 execution failed exception=%s", type(exc).__name__)
        raise HTTPException(status_code=502, detail={"error": "S6 could not complete this request."}) from None

    if result.get("status") != "success":
        if result.get("status") == "validation_error":
            raise HTTPException(status_code=422, detail={"error": "Invalid S6 request."})
        raise HTTPException(status_code=502, detail={"error": "S6 could not complete this request."})
    response = result.get("s6_response") or {}
    if response.get("response_status") in {"failed", "evidence_validation_failed"}:
        raise HTTPException(status_code=502, detail={"error": "S6 could not produce a validated response."})
    return {"request_id": result.get("request_id"), "s6_response": response}
