"""
Care Compass - Geospatial Exposure Agent (Agent 4 / S3)
Solution: Shared / Health Tech
Stage: Context
Type: Pipeline + routing API (Deterministic, No LLM Call)

Responsibilities:
  - Resolves asset coordinates and geographical context
  - Proximity analysis for technicians, hospitals, and distribution centers
  - Route and estimated travel-time retrieval via maps-mcp / ControlledMockGisService
  - Evaluates regional and geographic disruptions (exposure)
  - Updates case.geo_context adhering strictly to the Care Compass Shared_State schema
"""

import time
from typing import Optional
from app.s3.models.shared_state import CaseState, GeoContext
from app.s3.agents.geospatial.tools import GeospatialContextEngine
from app.s3.tools.db_tools import PostgresMcpClient
from app.s3.tools.map_tools import MapsMcpClient, NwsWeatherClient
from app.s3.tools.audit_tools import AuditMcpClient
from app.s3.utils.async_helpers import resolve_awaitable
from app.s3.utils.logger import StructuredAgentLogger

logger = StructuredAgentLogger(agent_id="S3_GEOSPATIAL", component="agent_4_geospatial")


class GeospatialExposureAgent:
    """
    Agent 4 / S3: Geospatial Exposure Agent.
    Executes deterministically without LLM hallucination risk.
    """

    def __init__(
        self,
        db_client: PostgresMcpClient,
        maps_client: MapsMcpClient,
        audit_client: Optional[AuditMcpClient] = None,
        nws_client: Optional[NwsWeatherClient] = None,
    ):
        self.agent_id = "S3"
        self.alias = "Agent 4: Geospatial Exposure Agent"
        self.db = db_client
        self.maps = maps_client
        self.audit = audit_client or AuditMcpClient()
        self.engine = GeospatialContextEngine(
            db_client=self.db,
            maps_client=self.maps,
            nws_client=nws_client,
        )

    async def process(self, state: CaseState) -> GeoContext:
        """
        Executes geospatial context evaluation for the incoming case state.
        Updates state.geo_context and returns the populated GeoContext.
        """
        start_time = time.perf_counter()
        case_id = state.meta.case_id
        entity_refs = state.entity_refs

        logger.info(
            f"Starting geospatial context evaluation for case {case_id}",
            case_id=case_id,
            action="start_geospatial_evaluation",
            extra={
                "device_id": entity_refs.device_id,
                "hospital_id": entity_refs.hospital_id,
            }
        )

        # 1. Resolve Asset Coordinates & Geographic Context
        asset_loc, dq_flags = await self.engine.resolve_asset_location(
            device_id=entity_refs.device_id,
            hospital_id=entity_refs.hospital_id
        )

        # 2. Evaluate Regional Hazard Exposure
        exposure = await self.engine.evaluate_regional_exposure(
            lat=asset_loc.latitude,
            lon=asset_loc.longitude,
            region=asset_loc.region
        )

        # 3. Proximity Analysis for Technicians & Resources
        candidate_resources = []
        primary_distance_km = None
        primary_eta_min = None
        is_synthetic = True
        routing_provider = "controlled_mock_gis"

        if asset_loc.latitude is not None and asset_loc.longitude is not None:
            candidate_resources = await self.engine.perform_proximity_analysis(
                origin_lat=asset_loc.latitude,
                origin_lon=asset_loc.longitude,
                resource_type="technician",
                max_results=5
            )

            if candidate_resources:
                nearest = candidate_resources[0]
                primary_distance_km = nearest.distance_km
                primary_eta_min = nearest.eta_min
                is_synthetic = nearest.is_synthetic
                routing_provider = nearest.routing_provider
        else:
            dq_flags.append("Proximity analysis skipped: asset coordinates could not be resolved.")

        # 4. Assemble GeoContext (workbook contract: distance_km, eta_min, region, exposure)
        geo_context = GeoContext(
            distance_km=primary_distance_km,
            eta_min=primary_eta_min,
            region=asset_loc.region or "UNKNOWN_REGION",
            exposure=exposure,
            asset_location=asset_loc,
            candidate_resources=candidate_resources,
            routing_provider=routing_provider,
            is_synthetic=is_synthetic,
            data_quality_flags=dq_flags,
        )

        # Update Shared State
        state.geo_context = geo_context
        if dq_flags:
            for flag in dq_flags:
                state.dq_flags.append({
                    "severity": "WARNING",
                    "table": "medical_devices" if entity_refs.device_id else "hospitals",
                    "record_id": entity_refs.device_id or entity_refs.hospital_id or "UNKNOWN",
                    "issue": flag,
                })

        duration_ms = round((time.perf_counter() - start_time) * 1000, 2)

        # Record in Audit Trail
        audit_res = await resolve_awaitable(self.audit.append_audit(
            entity_type="geo_context",
            entity_id=asset_loc.entity_id,
            action="GEOSPATIAL_CONTEXT_EVALUATION",
            performed_by=self.agent_id,
            new_value={
                "region": geo_context.region,
                "exposure_level": exposure.level,
                "nearest_tech_distance_km": primary_distance_km,
                "nearest_tech_eta_min": primary_eta_min,
                "is_synthetic": is_synthetic,
            },
            case_id=case_id,
        ))
        state.audit_trail.append(audit_res["audit_id"])

        logger.info(
            f"Geospatial evaluation complete for case {case_id} in {duration_ms}ms",
            case_id=case_id,
            action="complete_geospatial_evaluation",
            duration_ms=duration_ms,
            is_synthetic=is_synthetic,
            extra={
                "region": geo_context.region,
                "exposure_level": exposure.level,
                "candidate_count": len(candidate_resources),
            }
        )

        return geo_context
