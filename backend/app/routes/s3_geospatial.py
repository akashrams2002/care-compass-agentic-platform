"""Authenticated S3 Geospatial Exposure endpoint on the host API."""
from __future__ import annotations

import logging
from typing import Annotated

from fastapi import APIRouter, Body, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, StrictStr, model_validator

from app.auth import get_actor
from app.routes.sarah_copilot import ROLE_DATASETS
from app.s3.adapters import CareCompassGeoDatabase
from app.s3.service import process_geospatial_context

router = APIRouter(prefix="/api/s3", tags=["S3 Geospatial Exposure"])
log = logging.getLogger("care_compass.s3")


def _required_entity_scopes(body: "S3GeospatialRequest") -> set[str]:
    scopes = set()
    if body.device_id:
        scopes.update({"devices", "facilities"})
    if body.hospital_id:
        scopes.add("facilities")
    return scopes


class S3GeospatialRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    device_id: StrictStr | None = Field(default=None, min_length=1, max_length=64)
    hospital_id: StrictStr | None = Field(default=None, min_length=1, max_length=64)
    case_id: StrictStr | None = Field(default=None, min_length=1, max_length=64)
    scenario_id: StrictStr | None = Field(default=None, min_length=1, max_length=64)

    @model_validator(mode="after")
    def require_location_reference(self):
        if not self.device_id and not self.hospital_id:
            raise ValueError("Provide a device_id or hospital_id.")
        return self


@router.post("/geospatial-context")
async def geospatial_context(request: Request, body: Annotated[S3GeospatialRequest, Body(...)]):
    actor = get_actor(request)
    role = actor.get("role")
    role_scopes = ROLE_DATASETS.get(role) if isinstance(role, str) else None
    required_scopes = _required_entity_scopes(body)
    if not role_scopes or not required_scopes.issubset(role_scopes):
        raise HTTPException(status_code=403, detail={"error": "This role is not authorized for the requested geospatial records."})
    db = CareCompassGeoDatabase(permitted_scopes=role_scopes)
    try:
        linked_hospital = None
        if body.device_id:
            device = await db.get_entity("medical_devices", body.device_id)
            if not device.get("found"):
                raise HTTPException(status_code=404, detail={"error": "The requested device was not found."})
            linked_hospital = (device.get("data") or {}).get("hospital_id")
            if not isinstance(linked_hospital, str) or not linked_hospital.strip():
                raise HTTPException(status_code=403, detail={"error": "The device's authorized hospital context could not be established."})
        if body.hospital_id:
            hospital = await db.get_entity("hospitals", body.hospital_id)
            if not hospital.get("found"):
                raise HTTPException(status_code=404, detail={"error": "The requested hospital was not found."})
        if body.device_id and body.hospital_id and linked_hospital != body.hospital_id:
            raise HTTPException(status_code=422, detail={"error": "Device and hospital references do not match."})
        return await process_geospatial_context(
            device_id=body.device_id,
            hospital_id=body.hospital_id,
            case_id=body.case_id,
            scenario_id=body.scenario_id,
            db=db,
        )
    except HTTPException:
        raise
    except PermissionError:
        raise HTTPException(status_code=403, detail={"error": "The requested geospatial record is outside the authenticated role scope."}) from None
    except Exception as exc:
        log.error("S3 processing failed exception=%s", type(exc).__name__)
        raise HTTPException(status_code=503, detail={"error": "Geospatial context could not be completed."}) from None
