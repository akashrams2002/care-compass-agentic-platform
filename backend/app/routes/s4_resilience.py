"""Authenticated S4 endpoint over an existing Care Compass resilience alert."""
from __future__ import annotations

import logging
from typing import Annotated

from fastapi import APIRouter, Body, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, StrictStr

from app.auth import get_actor
from app.routes.sarah_copilot import ROLE_DATASETS
from app.s4.service import S4AlertNotFound, run_s4_for_alert

router = APIRouter(prefix="/api/s4", tags=["S4 Component Resilience"])
log = logging.getLogger("care_compass.s4")


class S4ResilienceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    alert_id: StrictStr = Field(min_length=1, max_length=64)
    request_id: StrictStr | None = Field(default=None, min_length=1, max_length=100)


@router.post("/assess")
def assess_resilience(request: Request, body: Annotated[S4ResilienceRequest, Body(...)]):
    actor = get_actor(request)
    role = actor.get("role")
    datasets = ROLE_DATASETS.get(role, set())
    if "resilience" not in datasets:
        raise HTTPException(status_code=403, detail={"error": "This role cannot access resilience alert data."})
    try:
        return run_s4_for_alert(body.alert_id, request_id=body.request_id, datasets=set(datasets))
    except S4AlertNotFound:
        raise HTTPException(status_code=404, detail={"error": "Resilience alert was not found."}) from None
    except Exception as exc:
        log.error("S4 assessment failed exception=%s", type(exc).__name__)
        raise HTTPException(status_code=503, detail={"error": "S4 resilience assessment is temporarily unavailable."}) from None
