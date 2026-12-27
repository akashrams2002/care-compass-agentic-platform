"""
Care Compass - Shared State Schema
Exact mapping of shared case keys defined in sheet 'Shared_State'.
"""

from typing import Any, Dict, List, Optional, Union
from pydantic import BaseModel, Field
from datetime import datetime, timezone


class AssetLocationContext(BaseModel):
    entity_id: str
    hospital_id: Optional[str] = None
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    city: Optional[str] = None
    region: Optional[str] = None
    resolution_level: str = Field(
        default="exact_coordinates",
        description="Resolution achieved: exact_coordinates, hospital_fallback, city_fallback, unresolved"
    )


class ExposureContext(BaseModel):
    level: str = Field(default="NONE", description="CRITICAL, HIGH, MODERATE, LOW, NONE")
    disruption_type: Optional[str] = None
    active_alert_ids: List[str] = Field(default_factory=list)
    distance_to_hazard_km: Optional[float] = None
    impact_summary: str = "No active regional disruption detected"


class CandidateResourceGeo(BaseModel):
    resource_id: str
    resource_type: str = "technician"  # technician, hospital, service_center, device
    name: str
    distance_km: float
    eta_min: float
    is_synthetic: bool = True
    routing_provider: str = "controlled_mock_gis"
    route_geometry: Optional[List[List[float]]] = None


class GeoContext(BaseModel):
    """
    case.geo_context output schema from S3 / Agent 4 Geospatial Exposure Agent
    Workbook spec: geo_context {distance_km, eta_min, region, exposure}
    """
    distance_km: Optional[float] = None
    eta_min: Optional[float] = None
    region: Optional[str] = None
    exposure: ExposureContext = Field(default_factory=ExposureContext)
    asset_location: Optional[AssetLocationContext] = None
    candidate_resources: List[CandidateResourceGeo] = Field(default_factory=list)
    routing_provider: str = "controlled_mock_gis"
    is_synthetic: bool = True
    data_quality_flags: List[str] = Field(default_factory=list)


class SupplyRiskContext(BaseModel):
    """
    case.supply_risk output schema from S2 Supply Continuity Agent
    Workbook spec: supply_risk {days_remaining, run_out_date, eta, stockout_risk, dependent_patients[], alternate_dc[]}
    """
    days_remaining: Optional[float] = None
    run_out_date: Optional[str] = None
    eta: Optional[str] = None
    stockout_risk: Optional[str] = Field(default=None, description="Critical, High, Moderate, Low, None")
    dependent_patients: List[str] = Field(default_factory=list)
    alternate_dc: List[str] = Field(default_factory=list)
    source: str = "S2_Supply_Continuity"
    is_synthetic: bool = True


class CaseMeta(BaseModel):
    case_id: str
    solution: str = "Health Tech"
    trigger_type: str = "device_alarm"
    scenario_id: Optional[str] = None
    created_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


class EntityRefs(BaseModel):
    hospital_id: Optional[str] = None
    patient_id: Optional[str] = None
    device_id: Optional[str] = None
    shipment_id: Optional[str] = None
    alert_id: Optional[str] = None
    technician_id: Optional[str] = None


class CaseState(BaseModel):
    """
    Aggregated Case State across the Care Compass multi-agent lifecycle.
    """
    meta: CaseMeta
    entity_refs: EntityRefs
    chain_plan: Optional[List[str]] = None
    dq_flags: List[Dict[str, Any]] = Field(default_factory=list)
    geo_context: Optional[GeoContext] = None
    resilience_context: Optional[Dict[str, Any]] = None
    asset_profile: Optional[Dict[str, Any]] = None
    health: Optional[Dict[str, Any]] = None
    recall_matches: Optional[List[Dict[str, Any]]] = None
    failure_risk: Optional[Dict[str, Any]] = None
    risk_tier: Optional[str] = None
    policy_check: Optional[Dict[str, Any]] = None
    supply_risk: Optional[Union[SupplyRiskContext, Dict[str, Any]]] = None
    recommendation: Optional[Dict[str, Any]] = None
    approval: Optional[Dict[str, Any]] = None
    outcome: Optional[Dict[str, Any]] = None
    audit_trail: List[str] = Field(default_factory=list)
