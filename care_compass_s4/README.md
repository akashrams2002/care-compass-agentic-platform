# S4 – Component Resilience Agent

## 1. Overview

The S4 Component Resilience Agent is responsible for processing operational disruptions, identifying affected entities, assessing their impact, tracking recovery progress and producing a structured response.

S4 is implemented using Python and LangGraph. It is designed as an independent agent component that can be integrated into the Care Compass platform by the backend team.

S4 does not implement a standalone FastAPI application.

## 2. Objectives

The main objectives of S4 are:

- Ingest and validate operational disruption events.
- Identify and remove duplicate disruption alerts.
- Identify affected hospitals, shipments and patients.
- Assess the overall impact of a disruption.
- Track response and recovery updates.
- Validate supporting evidence for impacted entities.
- Generate a standardized response containing the assessment and recovery information.

## 3. Technology Stack

| Technology | Purpose |
|---|---|
| Python | Core implementation |
| LangGraph | Workflow orchestration |
| Pydantic | Data models and validation |
| Pytest | Unit and integration testing |

## 4. Project Structure

```text
care_compass_s4/
│
├── app/
│   ├── __init__.py
│   ├── agent.py
│   ├── config.py
│   ├── main.py
│   │
│   ├── adapters/
│   │   └── __init__.py
│   │
│   ├── repositories/
│   │   └── __init__.py
│   │
│   ├── graph/
│   │   ├── __init__.py
│   │   ├── state.py
│   │   ├── nodes.py
│   │   └── workflow.py
│   │
│   ├── schemas/
│   │   ├── __init__.py
│   │   ├── disruption.py
│   │   ├── evidence.py
│   │   ├── impact.py
│   │   ├── recovery.py
│   │   └── response.py
│   │
│   └── services/
│       ├── __init__.py
│       ├── event_ingestion_service.py
│       ├── alert_correlation_service.py
│       ├── dependency_resolution_service.py
│       ├── impact_assessment_service.py
│       ├── recovery_tracking_service.py
│       ├── evidence_service.py
│       └── response_builder_service.py
│
├── tests/
│   ├── unit/
│   ├── integration/
│   └── conftest.py
│
├── .env.example
├── .gitignore
├── requirements.txt
└── README.md
```

## 5. Architecture

S4 follows a service-oriented structure with LangGraph coordinating the execution of its processing stages.

The main components are:

### Agent Entry Point

**File:** `app/agent.py`

The `S4Agent` class provides the main invocation interface.

Responsibilities:

- Accept incoming workflow data.
- Validate the basic request information.
- Invoke the compiled LangGraph workflow.
- Retrieve and return the standardized `S4AgentResponse`.

A default agent instance is also exposed as `s4_agent`.

### Graph State

**File:** `app/graph/state.py`

`S4State` defines the shared state passed between LangGraph nodes.

It carries:

- Request information.
- Disruption event information.
- Hospital, shipment and patient dependency records.
- Impact assessment.
- Recovery updates and records.
- Evidence records.
- Processing status, warnings and final response.

### Graph Nodes

**File:** `app/graph/nodes.py`

Contains the seven processing nodes used by the workflow.

### Workflow

**File:** `app/graph/workflow.py`

Registers the graph nodes, defines their execution order and compiles the S4 LangGraph workflow.

## 6. Processing Workflow

The S4 workflow executes the following stages:

1. **Disruption Ingestion** – Validates incoming disruption information.
2. **Alert Correlation** – Removes duplicate alerts and ensures that one distinct disruption is processed per execution.
3. **Dependency Resolution** – Identifies affected hospitals, shipments and patients.
4. **Impact Assessment** – Produces the overall impact assessment and summary.
5. **Recovery Tracking** – Creates or updates the recovery record.
6. **Evidence Validation** – Collects recovery evidence and identifies impacted entities without supporting evidence.
7. **Response Construction** – Builds the final standardized agent response.

### Workflow Sequence

```text
START
  |
  v
Ingest Disruption
  |
  v
Cor