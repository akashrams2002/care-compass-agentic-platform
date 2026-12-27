"""
Care Compass - Geospatial Exposure Agent Helper Tools
Encapsulates entity location resolution, candidate proximity ranking, and regional disruption evaluation.
"""

from typing import Any, Dict, List, Optional, Tuple
from app.s3.tools.map_tools import (
    validate_coordinates,
    haversine_distance_km,
    ControlledMockGisService,
    MapsMcpClient,
    NwsWeatherClient,
    evaluate_hazard_exposure,
)
from app.s3.tools.db_tools import PostgresMcpClient
from app.s3.models.shared_state import AssetLocationContext, CandidateResourceGeo, ExposureContext
from app.s3.utils.async_helpers import resolve_awaitable
from app.s3.utils.logger import StructuredAgentLogger

logger = StructuredAgentLogger(agent_id="S3_GEOSPATIAL", component="agent_geospatial")


class GeospatialContextEngine:
    """
    Core calculation and resolution engine for Geospatial Exposure Agent (S3 / Agent 4).
    """

    def __init__(
        self,
        db_client: PostgresMcpClient,
        maps_client: MapsMcpClient,
        nws_client: Optional[NwsWeatherClient] = None,
    ):
        self.db = db_client
        self.maps = maps_client
        self.nws = nws_client
        self.mock_gis = ControlledMockGisService()

    async def resolve_asset_location(
        self,
        device_id: Optional[str] = None,
        hospital_id: Optional[str] = None
    ) -> Tuple[AssetLocationContext, List[str]]:
        """
        Resolves asset coordinates using strict hierarchical fallback:
          1. Device exact coordinates (if available)
          2. Hospital coordinates (if device is installed at hospital)
          3. City / Regional centroid fallback
          4. Unresolved fallback
        Returns: (AssetLocationContext, list_of_data_quality_flags)
        """
        dq_flags = []
        target_entity_id = device_id or hospital_id or "UNKNOWN_ASSET"
        resolved_lat = None
        resolved_lon = None
        resolved_hospital_id = hospital_id
        resolved_city = None
        resolved_region = None
        resolution_level = "unresolved"

        # Step 1: Check device record
        if device_id:
            dev_res = await resolve_awaitable(self.db.get_entity("medical_devices", device_id))
            if dev_res.get("found"):
                dev_data = dev_res["data"]
                resolved_hospital_id = dev_data.get("hospital_id") or resolved_hospital_id
                lat = dev_data.get("latitude")
                lon = dev_data.get("longitude")
                is_valid, f_lat, f_lon, msg = validate_coordinates(lat, lon)
                if is_valid:
                    resolved_lat, resolved_lon = f_lat, f_lon
                    resolution_level = "exact_coordinates"
                else:
                    dq_flags.append(f"Device {device_id} coordinates missing/invalid ({msg}); checking hospital.")

        # Step 2: Check hospital record (for city, region, and coordinates fallback)
        if resolved_hospital_id:
            hosp_res = await resolve_awaitable(self.db.get_entity("hospitals", resolved_hospital_id))
            if hosp_res.get("found"):
                h_data = hosp_res["data"]
                resolved_city = resolved_city or h_data.get("city")
                resolved_region = resolved_region or h_data.get("region")
                if resolution_level == "unresolved":
                    h_lat = h_data.get("latitude")
                    h_lon = h_data.get("longitude")
                    is_valid, f_lat, f_lon, msg = validate_coordinates(h_lat, h_lon)
                    if is_valid:
                        resolved_lat, resolved_lon = f_lat, f_lon
                        resolution_level = "hospital_fallback" if device_id else "exact_coordinates"
                    else:
                        dq_flags.append(f"Hospital {resolved_hospital_id} coordinates invalid ({msg}).")
            else:
                dq_flags.append(f"Hospital record {resolved_hospital_id} not found in database.")

        # Step 3: City Centroid fallback (e.g. standard known cities)
        if resolution_level == "unresolved" and resolved_city:
            # Deterministic known city centroids
            city_centroids = {
                "tucson": (32.2226, -110.9747, "AZ-South"),
                "phoenix": (33.4484, -112.0740, "AZ-Central"),
                "flagstaff": (35.1983, -111.6513, "AZ-North"),
            }
            city_key = resolved_city.strip().lower()
            if city_key in city_centroids:
                c_lat, c_lon, c_reg = city_centroids[city_key]
                resolved_lat, resolved_lon = c_lat, c_lon
                resolved_region = resolved_region or c_reg
                resolution_level = "city_fallback"
                dq_flags.append(f"Using city-level centroid fallback for {resolved_city}.")

        loc_ctx = AssetLocationContext(
            entity_id=target_entity_id,
            hospital_id=resolved_hospital_id,
            latitude=resolved_lat,
            longitude=resolved_lon,
            city=resolved_city,
            region=resolved_region,
            resolution_level=resolution_level,
        )

        return loc_ctx, dq_flags

    async def perform_proximity_analysis(
        self,
        origin_lat: float,
        origin_lon: float,
        resource_type: str = "technician",
        max_results: int = 5,
        filter_skill: Optional[str] = None
    ) -> List[CandidateResourceGeo]:
        """
        Ranks candidate technicians, service centers, or hospitals by distance and ETA.
        """
        candidates: List[CandidateResourceGeo] = []

        if resource_type == "technician":
            if hasattr(self.db, "find_nearby_technicians_postgis"):
                tech_records = await resolve_awaitable(
                    self.db.find_nearby_technicians_postgis(origin_lat, origin_lon, max_results=max_results * 2)
                )
            else:
                query_res = await resolve_awaitable(self.db.query_readonly("technician_master", {}))
                tech_records = query_res.get("data", [])

            for tech in tech_records:
                if not tech.get("active_status", True):
                    continue

                if filter_skill and filter_skill not in tech.get("skills", []):
                    continue

                t_lat = tech.get("base_latitude")
                t_lon = tech.get("base_longitude")
                val, f_lat, f_lon, _ = validate_coordinates(t_lat, t_lon)
                if not val:
                    continue

                # Query maps client (or mock fallback)
                route_res = await resolve_awaitable(self.maps.call_tool("route", {
                    "origin": {"latitude": f_lat, "longitude": f_lon},
                    "destination": {"latitude": origin_lat, "longitude": origin_lon},
                }))

                if route_res.get("status") == "OK":
                    candidates.append(CandidateResourceGeo(
                        resource_id=tech.get("technician_id"),
                        resource_type="technician",
                        name=tech.get("name", "Unknown Technician"),
                        distance_km=route_res.get("distance_km", 0.0),
                        eta_min=route_res.get("eta_min", 0.0),
                        is_synthetic=route_res.get("is_synthetic", True),
                        routing_provider=route_res.get("routing_provider", "controlled_mock_gis"),
                        route_geometry=route_res.get("route_geometry"),
                    ))

        elif resource_type == "distribution_center":
            query_res = await resolve_awaitable(self.db.query_readonly("distribution_centers", {}))
            for dc in query_res.get("data", []):
                val, f_lat, f_lon, _ = validate_coordinates(dc.get("latitude"), dc.get("longitude"))
                if not val:
                    continue
                calc = self.mock_gis.calculate_distance_and_eta(f_lat, f_lon, origin_lat, origin_lon)
                candidates.append(CandidateResourceGeo(
                    resource_id=dc.get("dc_id"),
                    resource_type="distribution_center",
                    name=dc.get("name", "Distribution Center"),
                    distance_km=calc["distance_km"],
                    eta_min=calc["eta_min"],
                    is_synthetic=True,
                    routing_provider="controlled_mock_gis",
                ))

        # Sort ascending by distance (nearest first)
        candidates.sort(key=lambda c: c.distance_km)
        return candidates[:max_results]

    async def evaluate_regional_exposure(
        self,
        lat: Optional[float],
        lon: Optional[float],
        region: Optional[str] = None
    ) -> ExposureContext:
        """
        Cross-checks entity location against active resilience alerts.
        """
        if lat is None or lon is None:
            return ExposureContext(
                level="NONE",
                impact_summary="Cannot evaluate hazard exposure: missing coordinates."
            )

        if hasattr(self.db, "find_active_alerts_postgis"):
            alerts = await resolve_awaitable(self.db.find_active_alerts_postgis(lat, lon))
        else:
            alerts_res = await resolve_awaitable(self.db.query_readonly("resilience_alerts", {}))
            alerts = alerts_res.get("data", [])

        if self.nws is not None:
            nws_alerts = await resolve_awaitable(self.nws.fetch_active_alerts(lat, lon))
            alerts = list(alerts) + nws_alerts

        exp_dict = evaluate_hazard_exposure(lat, lon, alerts)
        return ExposureContext(
            level=exp_dict["level"],
            disruption_type=exp_dict["disruption_type"],
            active_alert_ids=exp_dict["active_alert_ids"],
            distance_to_hazard_km=exp_dict["distance_to_hazard_km"],
            impact_summary=exp_dict["impact_summary"],
        )
