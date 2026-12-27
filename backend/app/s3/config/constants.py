"""
Care Compass - System Constants
"""

# Earth radius in kilometers (WGS-84 mean radius)
EARTH_RADIUS_KM = 6371.0088

# Default detour factor for road distance over Haversine distance
DEFAULT_DETOUR_FACTOR = 1.25

# Average vehicle speeds (km/h) for ETA estimation
URBAN_SPEED_KMH = 35.0
HIGHWAY_SPEED_KMH = 75.0
RURAL_SPEED_KMH = 55.0

# Coordinate validation bounds (WGS-84)
MIN_LATITUDE = -90.0
MAX_LATITUDE = 90.0
MIN_LONGITUDE = -180.0
MAX_LONGITUDE = 180.0

# Geographic exposure threshold levels
EXPOSURE_LEVEL_CRITICAL = "CRITICAL"
EXPOSURE_LEVEL_HIGH = "HIGH"
EXPOSURE_LEVEL_MODERATE = "MODERATE"
EXPOSURE_LEVEL_LOW = "LOW"
EXPOSURE_LEVEL_NONE = "NONE"

# Shared State Keys (aligned with Care Compass Workbook)
STATE_KEY_META = "case.meta"
STATE_KEY_ENTITY_REFS = "case.entity_refs"
STATE_KEY_CHAIN_PLAN = "case.chain_plan"
STATE_KEY_DQ_FLAGS = "case.dq_flags"
STATE_KEY_SUPPLY_RISK = "case.supply_risk"
STATE_KEY_GEO_CONTEXT = "case.geo_context"
STATE_KEY_RESILIENCE_CONTEXT = "case.resilience_context"
STATE_KEY_ASSET_PROFILE = "case.asset_profile"
STATE_KEY_HEALTH = "case.health"
STATE_KEY_RECALL_MATCHES = "case.recall_matches"
STATE_KEY_FAILURE_RISK = "case.failure_risk"
STATE_KEY_RISK_TIER = "case.risk_tier"
STATE_KEY_RECOMMENDATION = "case.recommendation"
STATE_KEY_POLICY_CHECK = "case.policy_check"
STATE_KEY_APPROVAL = "case.approval"
STATE_KEY_OUTCOME = "case.outcome"
STATE_KEY_AUDIT_TRAIL = "case.audit_trail"
