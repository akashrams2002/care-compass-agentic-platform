"""Thin host adapter invoking the original deterministic S3 agent."""
from __future__ import annotations

from uuid import uuid4

from app.s3.adapters import CareCompassAuditAdapter, CareCompassGeoDatabase, configured_maps_client
from app.s3.agents.geospatial.agent import GeospatialExposureAgent
from app.s3.models.shared_state import CaseMeta, CaseState, EntityRefs


async def process_geospatial_context(*, device_id=None, hospital_id=None, case_id=None, scenario_id=None, db=None, maps=None, audit=None):
    database = db or CareCompassGeoDatabase()
    audit_client = audit or CareCompassAuditAdapter(scenario_id=scenario_id)
    maps_client = maps or configured_maps_client()
    state = CaseState(
        meta=CaseMeta(case_id=case_id or str(uuid4()), scenario_id=scenario_id),
        entity_refs=EntityRefs(device_id=device_id, hospital_id=hospital_id),
    )
    agent = GeospatialExposureAgent(
        db_client=database,
        maps_client=maps_client,
        audit_client=audit_client,
        nws_client=None,
    )
    context = await agent.process(state)
    for dataset in sorted(getattr(database, "denied_datasets", ())):
        warning = f"S3 did not query {dataset} because the authenticated role lacks that dataset scope."
        if warning not in context.data_quality_flags:
            context.data_quality_flags.append(warning)
        state.dq_flags.append({"severity": "WARNING", "table": dataset, "record_id": "not-queried", "issue": warning})
    if getattr(database, "used_default_alert_radius", False):
        warning = "Resilience alerts have no stored radius; S3's documented 25 km default was applied."
        if warning not in context.data_quality_flags:
            context.data_quality_flags.append(warning)
        state.dq_flags.append({"severity": "WARNING", "table": "resilience_alerts", "record_id": "multiple", "issue": warning})
    location = context.asset_location
    if location and location.resolution_level == "city_fallback":
        warning = "Asset coordinates use S3's documented city-centroid fallback and are approximate."
        context.data_quality_flags.append(warning)
        state.dq_flags.append({"severity": "WARNING", "table": "hospitals", "record_id": hospital_id or device_id or "UNKNOWN", "issue": warning})
    provider = context.routing_provider
    routing_status = "UNAVAILABLE" if location is None or location.latitude is None or location.longitude is None else ("FALLBACK" if context.is_synthetic else "LIVE")
    return {
        "status": "LOCATION_UNAVAILABLE" if routing_status == "UNAVAILABLE" else "COMPLETE",
        "routing_status": routing_status,
        "routing_provider": provider,
        "is_synthetic": context.is_synthetic,
        "geo_context": context.model_dump(mode="json"),
        "dq_flags": state.dq_flags,
        "audit_recorded": bool(state.audit_trail),
    }
