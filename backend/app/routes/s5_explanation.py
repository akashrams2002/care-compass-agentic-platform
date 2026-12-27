"""Authenticated API endpoint for the S5 Explanation Agent."""
from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, Body, HTTPException, Request
from pydantic import ValidationError

from app.auth import get_actor
from app.services.s5_service import S5Service


router = APIRouter(prefix="/api/s5", tags=["S5 Explanation Agent"])
log = logging.getLogger("care_compass.s5")
_service = S5Service()


def get_s5_service() -> S5Service:
    return _service


@router.post("/explanations")
def create_explanation(request: Request, body: Any = Body(...)):
    """Explain a complete upstream result supplied by an authenticated caller."""
    actor = get_actor(request)
    try:
        processed = get_s5_service().process_request(body, actor)
    except ValidationError as exc:
        raise HTTPException(
            status_code=422,
            detail={"error": "Invalid ExplanationRequest.", "fields": exc.errors(include_input=False)},
        ) from None
    except ValueError as exc:
        raise HTTPException(status_code=422, detail={"error": str(exc)}) from None
    except PermissionError:
        raise HTTPException(status_code=403, detail={"error": "Authenticated identity and role are required."}) from None
    except Exception as exc:
        log.error("S5 request failed exception=%s", type(exc).__name__)
        raise HTTPException(
            status_code=502,
            detail={"error": "S5 could not complete the explanation request."},
        ) from None

    result = processed["result"]
    if result.get("status") != "SUCCESS":
        log.warning(
            "S5 returned a non-success result request_id=%s generation_status=%s",
            processed["request"].request_id,
            result.get("generation_status", "unavailable"),
        )
        raise HTTPException(
            status_code=502,
            detail={
                "error": "S5 did not produce a validated explanation.",
                "request_id": processed["request"].request_id,
                "explanation_status": (result.get("explanation") or {}).get("explanation_status"),
            },
        )

    return {
        "request_id": processed["request"].request_id,
        "explanation": result["explanation"],
        "source_request": processed["request"].model_dump(mode="json"),
    }
