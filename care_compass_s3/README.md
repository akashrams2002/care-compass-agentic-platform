# Care Compass — S3 Geospatial Agent

## Purpose

S3 is the deterministic Geospatial Agent shared by the Care and Device workflows. It supplies geographic context for operational decisions without requiring an LLM.

## Responsibilities

- Resolve the location of a device or hospital from available records.
- Validate latitude and longitude values and report missing or invalid coordinates.
- Use the existing location-resolution fallback path when device coordinates are unavailable.
- Identify and rank nearby technicians or distribution centres using the available location and routing services.
- Calculate distance and estimated travel time through the injected maps client.
- Evaluate regional exposure against available resilience alerts and optional weather alerts.
- Return the resulting geographic context in the existing `GeoContext` shared-state model.
- Add data-quality warnings and an audit record when processing a case.

## Project structure

```text
Care_Compass_S3/
├── agents/
│   └── geospatial/
│       ├── agent.py
│       └── tools.py
├── config/
│   └── constants.py
├── models/
│   └── shared_state.py
├── tools/
│   ├── audit_tools.py
│   ├── db_tools.py
│   ├── map_tools.py
│   └── mcp_client.py
├── utils/
│   ├── async_helpers.py
│   └── logger.py
├── tests/
│   ├── conftest.py
│   └── test_geospatial_agent.py
├── requirements.txt
└── README.md
```

The `models`, `tools`, `utils`, and `config` files included here are the S3 project's existing runtime dependencies copied from the supplied Care Compass codebase. They are not a new backend or API layer.

## Agent entry point

The agent entry point is:

```python
from agents.geospatial.agent import GeospatialExposureAgent
```

The agent is instantiated with the project's existing data, maps, and optional audit clients:

```python
agent = GeospatialExposureAgent(
    db_client=db_client,
    maps_client=maps_client,
    audit_client=audit_client,
    nws_client=nws_client,
)
```

Process a case using the existing shared state:

```python
geo_context = await agent.process(case_state)
```

`process()` updates `case_state.geo_context` and returns the populated `GeoContext` object. The shared-state model and injected client interfaces are retained from the supplied source code.

## Inputs and outputs

### Inputs

- `CaseState.meta.case_id`
- `CaseState.entity_refs.device_id`
- `CaseState.entity_refs.hospital_id`
- Location records returned by the injected database client
- Technician and distribution-centre records returned by the injected database client
- Routing results returned by the injected maps client
- Active resilience alerts and, when supplied, weather alerts

### Output

The agent populates `CaseState.geo_context` using the existing `GeoContext` model, including:

- `distance_km`
- `eta_min`
- `region`
- `exposure`
- `asset_location`
- `candidate_resources`
- routing source and synthetic-result metadata
- `data_quality_flags`

Data-quality warnings are also propagated to `CaseState.dq_flags`, and the evaluation is recorded through the injected audit client.

## Running tests

Python 3.10 or later is recommended.

Create and activate a virtual environment, then install dependencies:

```bash
python -m venv .venv
```

Windows PowerShell:

```powershell
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m pytest tests/test_geospatial_agent.py -v
```

Linux/macOS:

```bash
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m pytest tests/test_geospatial_agent.py -v
```

The tests use isolated in-memory data, mock routing, and an in-memory audit client. They do not require a live database or external maps service.

## Scope boundary

This folder contains the S3 agent and the shared Python modules it directly imports. It does not contain a FastAPI application, API routes, server startup code, or backend integration implementation. Integration into the existing Care Compass backend remains the responsibility of the platform team.
