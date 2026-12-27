"""
Care Compass - Automated Tests for Geospatial Exposure Agent (Agent 4 / S3)
Validates coordinate validation, Haversine maths, mock GIS labeling, proximity ranking,
hierarchical fallbacks, hazard disruptions, API failure handling, and state integration.
"""

import pytest
from app.s3.tools.map_tools import (
    validate_coordinates,
    haversine_distance_km,
    ControlledMockGisService,
    evaluate_hazard_exposure,
    MapsMcpClient,
)
from app.s3.agents.geospatial.agent import GeospatialExposureAgent
from app.s3.models.shared_state import CaseState, CaseMeta, EntityRefs


def test_coordinate_validation():
    # Valid
    val, lat, lon, msg = validate_coordinates(32.2226, -110.9747)
    assert val is True
    assert lat == 32.2226
    assert lon == -110.9747

    # Missing / None
    val, _, _, msg = validate_coordinates(None, -110.9747)
    assert val is False
    assert "Missing coordinates" in msg

    # Non-numeric
    val, _, _, msg = validate_coordinates("invalid_lat", -110.9747)
    assert val is False
    assert "not numeric" in msg

    # Out of bounds
    val, _, _, msg = validate_coordinates(95.0, -110.9747)
    assert val is False
    assert "out of bounds" in msg

    val, _, _, msg = validate_coordinates(32.0, 195.0)
    assert val is False
    assert "out of bounds" in msg


def test_haversine_distance():
    # Tucson (32.2226, -110.9747) to Phoenix (33.4484, -112.0740)
    # Expected straight-line distance is ~175 - 185 km
    dist = haversine_distance_km(32.2226, -110.9747, 33.4484, -112.0740)
    assert 170.0 <= dist <= 190.0

    # Same location should be 0.0
    zero_dist = haversine_distance_km(32.2226, -110.9747, 32.2226, -110.9747)
    assert zero_dist == 0.0


def test_controlled_mock_gis_labeling_and_detour():
    mock_gis = ControlledMockGisService(detour_factor=1.25)
    calc = mock_gis.calculate_distance_and_eta(32.2226, -110.9747, 32.2500, -110.9500)

    # Must be explicitly labeled as synthetic
    assert calc["is_synthetic"] is True
    assert calc["routing_provider"] == "controlled_mock_gis"
    assert "SYNTHETIC_ESTIMATE" in calc["label"]

    # Detour factor should make road distance strictly greater than straight line
    assert calc["distance_km"] > calc["straight_line_distance_km"]
    assert calc["distance_km"] == round(calc["straight_line_distance_km"] * 1.25, 2)
    assert calc["eta_min"] > 0


@pytest.mark.anyio
async def test_proximity_analysis_ranking_and_filters(mock_db, mock_maps, audit_client):
    agent = GeospatialExposureAgent(db_client=mock_db, maps_client=mock_maps, audit_client=audit_client)
    
    # Tucson Medical Center: 32.2226, -110.9747
    candidates = await agent.engine.perform_proximity_analysis(
        origin_lat=32.2226,
        origin_lon=-110.9747,
        resource_type="technician",
        max_results=5
    )

    # Inactive technician (TECH-003) must be filtered out
    candidate_ids = [c.resource_id for c in candidates]
    assert "TECH-003" not in candidate_ids
    assert "TECH-001" in candidate_ids
    assert "TECH-002" in candidate_ids

    # Nearest technician (TECH-001 in Tucson, ~4km) must rank before Phoenix (TECH-002, ~180km)
    assert candidates[0].resource_id == "TECH-001"
    assert candidates[0].distance_km < candidates[1].distance_km


@pytest.mark.anyio
async def test_hierarchical_coordinate_fallbacks(mock_db, mock_maps, audit_client):
    agent = GeospatialExposureAgent(db_client=mock_db, maps_client=mock_maps, audit_client=audit_client)

    # 1. Exact device coordinates
    loc1, flags1 = await agent.engine.resolve_asset_location(device_id="MED-DEV-1042")
    assert loc1.resolution_level == "exact_coordinates"
    assert loc1.latitude == 32.2230
    assert len(flags1) == 0

    # 2. Device has no coordinates -> fallback to hospital coordinates
    loc2, flags2 = await agent.engine.resolve_asset_location(device_id="MED-DEV-NO-COORDS")
    assert loc2.resolution_level == "hospital_fallback"
    assert loc2.latitude == 32.2226  # Hospital lat
    assert any("checking hospital" in f for f in flags2)

    # 3. Orphan device -> unknown hospital -> unresolved
    loc3, flags3 = await agent.engine.resolve_asset_location(device_id="MED-DEV-ORPHAN")
    assert loc3.resolution_level == "unresolved"
    assert loc3.latitude is None
    assert any("not found" in f for f in flags3)

    # 4. Hospital entity resolution directly
    loc4, flags4 = await agent.engine.resolve_asset_location(hospital_id="HOSP0035")
    assert loc4.resolution_level == "exact_coordinates"
    assert loc4.latitude == 32.2226
    assert loc4.city == "Tucson"
    assert loc4.region == "AZ-South"


@pytest.mark.anyio
async def test_city_centroid_fallback(mock_db, mock_maps, audit_client):
    # Seed a hospital with null coordinates but a known city
    mock_db.seed_table("hospitals", [{
        "hospital_id": "HOSP-NO-COORDS-TUCSON",
        "name": "Clinic without GPS",
        "latitude": None,
        "longitude": None,
        "city": "Tucson",
        "region": None
    }], "hospital_id")

    agent = GeospatialExposureAgent(db_client=mock_db, maps_client=mock_maps, audit_client=audit_client)
    loc, flags = await agent.engine.resolve_asset_location(hospital_id="HOSP-NO-COORDS-TUCSON")

    assert loc.resolution_level == "city_fallback"
    assert loc.latitude == 32.2226
    assert loc.longitude == -110.9747
    assert loc.region == "AZ-South"
    assert any("city-level centroid fallback" in f for f in flags)


def test_null_island_coordinate_warning():
    val, lat, lon, msg = validate_coordinates(0.0, 0.0)
    assert val is True
    assert lat == 0.0
    assert lon == 0.0
    assert "Null Island" in msg


@pytest.mark.anyio
async def test_unresolved_coordinates_missing_data_behavior(mock_db, mock_maps, audit_client):
    # Case with an entity that cannot be resolved at all
    state = CaseState(
        meta=CaseMeta(case_id="CASE-UNRESOLVED", solution="Health Tech"),
        entity_refs=EntityRefs(device_id="MED-UNKNOWN", hospital_id="HOSP-UNKNOWN")
    )
    agent = GeospatialExposureAgent(db_client=mock_db, maps_client=mock_maps, audit_client=audit_client)
    geo_ctx = await agent.process(state)

    assert geo_ctx.asset_location.resolution_level == "unresolved"
    assert geo_ctx.distance_km is None
    assert geo_ctx.eta_min is None
    assert len(geo_ctx.candidate_resources) == 0
    assert any("Proximity analysis skipped" in f for f in geo_ctx.data_quality_flags)
    # Warnings must be propagated to state.dq_flags
    assert len(state.dq_flags) > 0


def test_hazard_disruption_exposure_evaluation():
    alerts = [
        {
            "alert_id": "ALT-STORM-1",
            "event_type": "WINTER_STORM",
            "severity": "CRITICAL",
            "latitude": 32.2200,
            "longitude": -110.9700,
            "radius_km": 10.0,
            "status": "ACTIVE",
        }
    ]

    # Location inside 10km perimeter (~0.5km away)
    exp_inside = evaluate_hazard_exposure(32.2226, -110.9747, alerts)
    assert exp_inside["level"] == "CRITICAL"
    assert "ALT-STORM-1" in exp_inside["active_alert_ids"]
    assert exp_inside["distance_to_hazard_km"] < 1.0

    # Location in buffer zone (~13km away)
    exp_buffer = evaluate_hazard_exposure(32.3200, -110.9700, alerts)
    assert exp_buffer["level"] == "MODERATE"

    # Location far away (Phoenix, ~175km away)
    exp_far = evaluate_hazard_exposure(33.4484, -112.0740, alerts)
    assert exp_far["level"] == "NONE"
    assert len(exp_far["active_alert_ids"]) == 0


def test_gis_api_failure_graceful_failover():
    # Configure live mode without valid key to force failover
    maps_client = MapsMcpClient(mode="live", api_key="INVALID_KEY")
    res = maps_client.call_tool("route", {
        "origin": {"latitude": 32.2200, "longitude": -110.9700},
        "destination": {"latitude": 32.2500, "longitude": -110.9500},
    })
    
    # Must seamlessly return mock routing with status OK and synthetic flag
    assert res["status"] == "OK"
    assert res["is_synthetic"] is True
    assert res["routing_provider"] == "controlled_mock_gis"
    assert "route_geometry" in res


@pytest.mark.anyio
async def test_geospatial_agent_end_to_end_execution(mock_db, mock_maps, audit_client, sample_case_state):
    agent = GeospatialExposureAgent(db_client=mock_db, maps_client=mock_maps, audit_client=audit_client)
    
    geo_context = await agent.process(sample_case_state)

    # 1. Verify Shared State contract matching workbook:
    # geo_context {distance_km, eta_min, region, exposure}
    assert sample_case_state.geo_context is not None
    assert geo_context.region == "AZ-South"
    assert geo_context.distance_km is not None
    assert geo_context.eta_min is not None
    assert geo_context.is_synthetic is True

    # 2. Verify Hazard Exposure in context
    assert geo_context.exposure.level == "CRITICAL"
    assert "ALT000231" in geo_context.exposure.active_alert_ids

    # 3. Verify Candidate Technicians ranked
    assert len(geo_context.candidate_resources) >= 2
    assert geo_context.candidate_resources[0].resource_id == "TECH-001"

    # 4. Verify Audit Trail updated
    assert len(sample_case_state.audit_trail) >= 1
    audit_id = sample_case_state.audit_trail[0]
    audit_records = audit_client.get_audit_trail(case_id=sample_case_state.meta.case_id)
    assert any(r["audit_id"] == audit_id for r in audit_records)
