"""
Care Compass - GIS & Mapping Tools (maps-mcp & Controlled Mock GIS)
Provides deterministic coordinate validation, Haversine distance, proximity analysis,
routing, and hazard disruption exposure.
"""

import math
from typing import Any, Dict, List, Optional, Tuple
import httpx
from app.s3.config.constants import (
    EARTH_RADIUS_KM,
    DEFAULT_DETOUR_FACTOR,
    URBAN_SPEED_KMH,
    HIGHWAY_SPEED_KMH,
    MIN_LATITUDE,
    MAX_LATITUDE,
    MIN_LONGITUDE,
    MAX_LONGITUDE,
    EXPOSURE_LEVEL_CRITICAL,
    EXPOSURE_LEVEL_HIGH,
    EXPOSURE_LEVEL_MODERATE,
    EXPOSURE_LEVEL_LOW,
    EXPOSURE_LEVEL_NONE,
)
from app.s3.utils.logger import StructuredAgentLogger
from app.s3.tools.mcp_client import BaseMcpClient

logger = StructuredAgentLogger(agent_id="maps_tools", component="gis_layer")


def validate_coordinates(lat: Any, lon: Any) -> Tuple[bool, Optional[float], Optional[float], str]:
    """
    Validates WGS-84 coordinates.
    Returns: (is_valid, float_lat, float_lon, error_or_status_message)
    """
    if lat is None or lon is None:
        return False, None, None, "Missing coordinates (null value)"
    try:
        f_lat = float(lat)
        f_lon = float(lon)
    except (ValueError, TypeError):
        return False, None, None, f"Coordinates not numeric: lat={lat}, lon={lon}"

    if math.isnan(f_lat) or math.isnan(f_lon) or math.isinf(f_lat) or math.isinf(f_lon):
        return False, None, None, "Coordinate value is NaN or Inf"

    if not (MIN_LATITUDE <= f_lat <= MAX_LATITUDE):
        return False, None, None, f"Latitude {f_lat} out of bounds [{MIN_LATITUDE}, {MAX_LATITUDE}]"

    if not (MIN_LONGITUDE <= f_lon <= MAX_LONGITUDE):
        return False, None, None, f"Longitude {f_lon} out of bounds [{MIN_LONGITUDE}, {MAX_LONGITUDE}]"

    # Flag exact 0,0 unless explicitly intended
    if abs(f_lat) < 1e-6 and abs(f_lon) < 1e-6:
        return True, 0.0, 0.0, "Warning: Null Island (0.0, 0.0) coordinate"

    return True, f_lat, f_lon, "Valid coordinates"


def haversine_distance_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """
    Calculates great-circle distance between two points on Earth using Haversine formula.
    Returns distance in kilometers.
    """
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    delta_phi = math.radians(lat2 - lat1)
    delta_lambda = math.radians(lon2 - lon1)

    a = (math.sin(delta_phi / 2.0) ** 2 +
         math.cos(phi1) * math.cos(phi2) * math.sin(delta_lambda / 2.0) ** 2)
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))
    return round(EARTH_RADIUS_KM * c, 2)


class ControlledMockGisService:
    """
    Controlled Mock GIS Service.
    Generates realistic, deterministic routing, ETAs, and proximity with explicit synthetic labeling.
    Never presents synthetic distances or mock routes as verified real-world results.
    """

    def __init__(self, detour_factor: float = DEFAULT_DETOUR_FACTOR):
        self.detour_factor = detour_factor
        self.provider_name = "controlled_mock_gis"

    def calculate_distance_and_eta(
        self,
        origin_lat: float,
        origin_lon: float,
        dest_lat: float,
        dest_lon: float,
        urban_context: bool = True
    ) -> Dict[str, Any]:
        """
        Computes synthetic driving distance and estimated travel time (ETA in minutes).
        """
        straight_km = haversine_distance_km(origin_lat, origin_lon, dest_lat, dest_lon)
        # Apply road network winding factor
        road_distance_km = round(straight_km * self.detour_factor, 2)

        # Average speed depends on distance / urban context
        if straight_km < 25.0 or urban_context:
            effective_speed = URBAN_SPEED_KMH
        else:
            effective_speed = HIGHWAY_SPEED_KMH

        eta_minutes = round((road_distance_km / effective_speed) * 60.0, 1)

        return {
            "straight_line_distance_km": straight_km,
            "distance_km": road_distance_km,
            "eta_min": eta_minutes,
            "is_synthetic": True,
            "routing_provider": self.provider_name,
            "effective_speed_kmh": effective_speed,
            "label": "SYNTHETIC_ESTIMATE (Controlled Mock GIS)",
        }

    def generate_mock_route_geometry(
        self,
        origin_lat: float,
        origin_lon: float,
        dest_lat: float,
        dest_lon: float,
        num_waypoints: int = 5
    ) -> List[List[float]]:
        """
        Generates deterministic interpolated waypoints along the geodesic path with slight road jitter.
        """
        waypoints = []
        for i in range(num_waypoints + 1):
            ratio = i / float(num_waypoints)
            lat = origin_lat + ratio * (dest_lat - origin_lat)
            lon = origin_lon + ratio * (dest_lon - origin_lon)
            # Add small deterministic offset except for endpoints
            if 0 < i < num_waypoints:
                jitter = math.sin(i * 1.5) * 0.005
                lat += jitter
                lon += jitter
            waypoints.append([round(lat, 5), round(lon, 5)])
        return waypoints


class MapsMcpClient(BaseMcpClient):
    """
    Client for 'maps-mcp' server.
    Supports 'osrm' (free OpenStreetMap road routing), 'mock' (ControlledMockGisService),
    or 'live' (Google Maps Platform), with automatic failover to ControlledMockGisService.
    """

    def __init__(
        self,
        mode: str = "mock",
        api_key: Optional[str] = None,
        osrm_base_url: str = "https://router.project-osrm.org",
        timeout_seconds: float = 5.0,
        transport: Optional[httpx.AsyncBaseTransport] = None,
    ):
        super().__init__(server_name="maps-mcp")
        self.mode = mode
        self.api_key = api_key
        self.osrm_base_url = osrm_base_url.rstrip("/")
        self.timeout_seconds = timeout_seconds
        self.transport = transport
        self.mock_service = ControlledMockGisService()

    def call_tool(self, tool_name: str, parameters: Dict[str, Any]) -> Any:
        """
        Implements tools: 'distance_matrix' and 'route'.
        Returns an awaitable coroutine when mode == 'osrm', or a dict synchronously for mock.
        """
        if self.mode == "osrm":
            return self._call_osrm_with_failover(tool_name, parameters)
        if self.mode == "live" and self.api_key:
            try:
                return self._call_live_maps(tool_name, parameters)
            except Exception as e:
                logger.warning(
                    f"Live maps-mcp failed: {str(e)}; failing over to ControlledMockGisService",
                    action=tool_name,
                    extra={"error": str(e)}
                )
                return self._call_mock_fallback(tool_name, parameters, reason=str(e))
        return self._call_mock_fallback(tool_name, parameters, reason="Mock mode configured")

    async def _call_osrm_with_failover(self, tool_name: str, parameters: Dict[str, Any]) -> Dict[str, Any]:
        origin = parameters.get("origin", {})
        destination = parameters.get("destination", {})
        val_o, f_o_lat, f_o_lon, msg_o = validate_coordinates(origin.get("latitude"), origin.get("longitude"))
        val_d, f_d_lat, f_d_lon, msg_d = validate_coordinates(destination.get("latitude"), destination.get("longitude"))
        if not val_o or not val_d:
            return {
                "status": "ERROR",
                "error": f"Invalid coordinates. Origin: {msg_o}; Destination: {msg_d}",
                "is_synthetic": True,
                "provider": "controlled_mock_gis",
            }

        overview = "full" if tool_name == "route" else "false"
        url = (
            f"{self.osrm_base_url}/route/v1/driving/"
            f"{f_o_lon},{f_o_lat};{f_d_lon},{f_d_lat}?overview={overview}&geometries=geojson"
        )
        try:
            async with httpx.AsyncClient(timeout=self.timeout_seconds, transport=self.transport) as client:
                resp = await client.get(url)
                resp.raise_for_status()
                data = resp.json()

            if data.get("code") != "Ok" or not data.get("routes"):
                raise ValueError(f"OSRM returned no route: {data.get('code')}")

            route = data["routes"][0]
            result: Dict[str, Any] = {
                "status": "OK",
                "distance_km": round(float(route["distance"]) / 1000.0, 2),
                "eta_min": round(float(route["duration"]) / 60.0, 1),
                "is_synthetic": False,
                "routing_provider": "osrm",
            }
            if tool_name == "route":
                coords = (route.get("geometry") or {}).get("coordinates") or []
                result["route_geometry"] = [[round(c[1], 5), round(c[0], 5)] for c in coords]
            return result
        except Exception as e:
            logger.warning(
                f"OSRM routing failed ({e}); failing over to ControlledMockGisService",
                action=tool_name,
                extra={"error": str(e)},
            )
            return self._call_mock_fallback(tool_name, parameters, reason=f"OSRM failover: {e}")

    def _call_live_maps(self, tool_name: str, parameters: Dict[str, Any]) -> Dict[str, Any]:
        # Live Google Maps Platform integration placeholder
        raise NotImplementedError("Live Google Maps API client not active; defaulting to mock fallback.")

    def _call_mock_fallback(self, tool_name: str, parameters: Dict[str, Any], reason: str) -> Dict[str, Any]:
        origin = parameters.get("origin", {})
        destination = parameters.get("destination", {})

        o_lat, o_lon = origin.get("latitude"), origin.get("longitude")
        d_lat, d_lon = destination.get("latitude"), destination.get("longitude")

        val_o, f_o_lat, f_o_lon, msg_o = validate_coordinates(o_lat, o_lon)
        val_d, f_d_lat, f_d_lon, msg_d = validate_coordinates(d_lat, d_lon)

        if not val_o or not val_d:
            return {
                "status": "ERROR",
                "error": f"Invalid coordinates. Origin: {msg_o}; Destination: {msg_d}",
                "is_synthetic": True,
                "provider": "controlled_mock_gis",
            }

        calc = self.mock_service.calculate_distance_and_eta(f_o_lat, f_o_lon, f_d_lat, f_d_lon)

        if tool_name == "route":
            calc["route_geometry"] = self.mock_service.generate_mock_route_geometry(
                f_o_lat, f_o_lon, f_d_lat, f_d_lon
            )

        calc["status"] = "OK"
        calc["fallback_reason"] = reason
        return calc


def evaluate_hazard_exposure(
    entity_lat: float,
    entity_lon: float,
    alerts: List[Dict[str, Any]]
) -> Dict[str, Any]:
    """
    Evaluates whether an entity coordinate is exposed to active regional disruptions (flood, winter storm, heatwave).
    Returns exposure level and hazard details.
    """
    highest_level = EXPOSURE_LEVEL_NONE
    active_alert_ids = []
    disruption_types = set()
    closest_distance_km = float("inf")
    closest_alert = None

    for alert in alerts:
        a_status = alert.get("status", "ACTIVE")
        if a_status.upper() != "ACTIVE":
            continue

        a_lat = alert.get("latitude")
        a_lon = alert.get("longitude")
        val, f_a_lat, f_a_lon, _ = validate_coordinates(a_lat, a_lon)
        if not val:
            continue

        radius_km = float(alert.get("radius_km", 25.0))
        dist_km = haversine_distance_km(entity_lat, entity_lon, f_a_lat, f_a_lon)

        if dist_km <= radius_km:
            severity = str(alert.get("severity", "HIGH")).upper()
            active_alert_ids.append(alert.get("alert_id"))
            disruption_types.add(alert.get("event_type", "HAZARD"))

            if dist_km < closest_distance_km:
                closest_distance_km = dist_km
                closest_alert = alert

            if severity in ("CRITICAL", "EXTREME"):
                highest_level = EXPOSURE_LEVEL_CRITICAL
            elif severity == "HIGH" and highest_level != EXPOSURE_LEVEL_CRITICAL:
                highest_level = EXPOSURE_LEVEL_HIGH
            elif severity == "MODERATE" and highest_level not in (EXPOSURE_LEVEL_CRITICAL, EXPOSURE_LEVEL_HIGH):
                highest_level = EXPOSURE_LEVEL_MODERATE
            elif highest_level == EXPOSURE_LEVEL_NONE:
                highest_level = EXPOSURE_LEVEL_LOW
        elif dist_km <= radius_km * 1.5:
            # Buffer zone proximity
            if highest_level in (EXPOSURE_LEVEL_NONE, EXPOSURE_LEVEL_LOW):
                highest_level = EXPOSURE_LEVEL_MODERATE
                active_alert_ids.append(alert.get("alert_id"))
                disruption_types.add(alert.get("event_type", "HAZARD"))

    summary = "No active regional disruption detected within facility perimeter"
    if highest_level != EXPOSURE_LEVEL_NONE:
        disruptions_str = ", ".join(sorted(disruption_types))
        summary = (
            f"Asset exposed to active regional disruption [{disruptions_str}] "
            f"at level {highest_level}. Nearest hazard radius center {closest_distance_km:.1f} km away."
        )

    return {
        "level": highest_level,
        "disruption_type": "/".join(sorted(disruption_types)) if disruption_types else None,
        "active_alert_ids": active_alert_ids,
        "distance_to_hazard_km": None if closest_distance_km == float("inf") else closest_distance_km,
        "impact_summary": summary,
    }


class NwsWeatherClient:
    """
    Free US National Weather Service (NWS) active alerts client (no API key required).
    Converts NWS GeoJSON alerts into the Care Compass resilience_alerts record format.
    """

    BASE_URL = "https://api.weather.gov/alerts/active"
    _SEVERITY_MAP = {
        "EXTREME": "CRITICAL",
        "SEVERE": "HIGH",
        "MODERATE": "MODERATE",
        "MINOR": "LOW",
    }

    def __init__(
        self,
        timeout_seconds: float = 5.0,
        user_agent: str = "CareCompassAgents/1.0 (healthtech-ops)",
        transport: Optional[httpx.AsyncBaseTransport] = None,
    ):
        self.timeout_seconds = timeout_seconds
        self.user_agent = user_agent
        self.transport = transport

    async def fetch_active_alerts(self, lat: float, lon: float) -> List[Dict[str, Any]]:
        url = f"{self.BASE_URL}?point={lat:.4f},{lon:.4f}"
        headers = {
            "User-Agent": self.user_agent,
            "Accept": "application/geo+json",
        }
        try:
            async with httpx.AsyncClient(timeout=self.timeout_seconds, transport=self.transport) as client:
                resp = await client.get(url, headers=headers)
                resp.raise_for_status()
                data = resp.json()

            alerts: List[Dict[str, Any]] = []
            for feat in data.get("features") or []:
                props = feat.get("properties") or {}
                raw_sev = str(props.get("severity") or "Moderate").upper()
                alerts.append({
                    "alert_id": props.get("id") or feat.get("id") or "NWS-ALERT",
                    "status": "ACTIVE",
                    "severity": self._SEVERITY_MAP.get(raw_sev, "LOW"),
                    "event_type": props.get("event") or "WEATHER_ALERT",
                    "latitude": lat,
                    "longitude": lon,
                    "radius_km": 25.0,
                    "source": "nws",
                })
            return alerts
        except Exception as e:
            logger.warning(
                f"Live NWS weather alert lookup failed ({e}); continuing with DB alerts only",
                action="nws_fetch_alerts",
                extra={"error": str(e)},
            )
            return []
