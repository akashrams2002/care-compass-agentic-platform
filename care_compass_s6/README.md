# Care Compass S6 — Operations Copilot and Briefing Agent

**Component:** S6  
**Role:** Operations Copilot and Briefing Agent  
**Orchestration:** LangGraph  
**Language:** Python  
**LLM:** Google Gemini through `langchain-google-genai`  
**Validation:** Pydantic v2  
**Application interface:** Python function (`process_operator_request`)  
**Backend integration:** Existing Care Compass FastAPI backend

---

## 1. What S6 does

S6 is the shared operator-facing information synthesis component in Care Compass. It accepts an operator's question or briefing request, classifies the request, checks access to the requested operational information, optionally retrieves approved case/workflow memory, retrieves authorized operational records, consumes specialist-agent outputs supplied by C2, synthesizes the available information, validates evidence references and returns a structured response.

S6 supports two input patterns:

1. **Standalone copilot request:** the backend sends an operator request directly to S6. S6 uses the configured authorization, memory and operational-data services.
2. **Scenario briefing:** the backend supplies the original C1 handoff and completed C2 result to `C2HandoffAdapter`. The adapter validates the relationship between those objects and produces the S6 request, including the C2 agent outputs.

S6 interprets information. It does not select or execute specialist-agent chains, and it does not replace C1 or C2.

### Responsibilities and boundaries

| Component | Responsibility |
|---|---|
| C1 Router | Classifies/routes an incoming request and prepares a handoff to C2. |
| C2 Supervisor | Validates the C1 handoff, authorizes and coordinates specialist-agent execution, and aggregates results. |
| S6 | Interprets operator requests and approved information, synthesizes answers/briefings, and validates evidence references. |
| C3 | Shared policy/guardrail service. S6 must use its decision for access to protected operational information. |
| C4 | Shared memory service. S6 retrieves approved case/workflow memory through its memory service interface. |
| FastAPI backend | Owns application routes, authentication, request transport, orchestration and response delivery. |

C2 execution authorization is not the same as S6 data-access authorization. A successful C2 execution does not automatically authorize S6 to retrieve operational records. S6 must still obtain its own C3 access decision.

---

## 2. Repository layout

```text
care_compass_S6/
├── app/
│   ├── agents/
│   │   ├── __init__.py
│   │   └── query_classifier.py
│   ├── config/
│   │   └── __init__.py
│   ├── graph/
│   │   ├── __init__.py
│   │   ├── nodes.py
│   │   ├── state.py
│   │   └── workflow.py
│   ├── integrations/
│   │   ├── __init__.py
│   │   └── c2_adapter.py
│   ├── models/
│   │   ├── __init__.py
│   │   └── schemas.py
│   ├── services/
│   │   ├── __init__.py
│   │   ├── authorization_service.py
│   │   ├── evidence_service.py
│   │   ├── memory_service.py
│   │   ├── retrieval_service.py
│   │   └── synthesis_service.py
│   ├── tools/
│   │   └── __init__.py
│   └── main.py
├── config/
├── tests/
├── .env                 # local only; do not commit
├── .gitignore
├── requirements.txt
└── README.md
```

### Module responsibilities

| File | What it implements | Public integration point / important symbols |
|---|---|---|
| `app/main.py` | Validates an incoming request, invokes the compiled S6 graph and wraps the result. | `S6Application.process_request()`, `process_operator_request()` |
| `app/agents/query_classifier.py` | Uses Gemini to classify the operator query and extract entities. | `QueryClassifier.classify()`, `classify_query()` |
| `app/graph/state.py` | Defines the shared state carried between graph nodes. | `S6State` |
| `app/graph/nodes.py` | Implements validation, classification, authorization, memory, retrieval, synthesis, evidence and response nodes. | Node functions registered by the workflow |
| `app/graph/workflow.py` | Builds and compiles the LangGraph state machine. | `build_s6_graph()`, `get_s6_graph()`, `execute_s6()` |
| `app/integrations/c2_adapter.py` | Validates a C1 handoff against a completed C2 result and maps the aggregated agent outputs into the S6 request format. | `C2HandoffAdapter.adapt()`, `C2IntegrationError` |
| `app/models/schemas.py` | Defines Pydantic request, classification, evidence, briefing and response models. | `OperatorRequest`, `QueryClassification`, `EvidenceSource`, `OperationalBriefing`, `S6Response`, `QueryType` |
| `app/services/authorization_service.py` | Provides the C3 authorization service interface and current development implementation. | `AuthorizationService.authorize()`, `get_authorization_service()` |
| `app/services/memory_service.py` | Provides case/workflow memory storage and retrieval interface and current development implementation. | `MemoryService`, `get_memory_service()` |
| `app/services/retrieval_service.py` | Retrieves records through an operational data provider; current provider is a mock provider. | `RetrievalService.retrieve()`, `OperationalDataProvider`, `MockOperationalDataProvider`, `get_retrieval_service()` |
| `app/services/synthesis_service.py` | Sends authorized context to Gemini, parses structured output and validates cited source IDs against supplied evidence IDs. | `SynthesisService.synthesize()`, `get_synthesis_service()` |
| `app/services/evidence_service.py` | Resolves cited source IDs against the evidence records supplied by retrieval. | `EvidenceService.validate_citations()`, `validate_synthesis()`, `get_evidence_service()` |

The `app/` directory is the S6 Python package. The backend team must avoid placing another unrelated package named `app` on the same Python import path. See [FastAPI integration](#14-integrating-s6-with-the-existing-fastapi-backend).

---

## 3. Runtime workflow

The graph is constructed in `app/graph/workflow.py` and uses the state defined in `app/graph/state.py`.

```mermaid
flowchart TD
    A([START]) --> B[Input validation]
    B --> C{Input valid?}
    C -->|No| X[Error response]
    C -->|Yes| D[Query classification]
    D --> E{Clarification required?}
    E -->|Yes| Y[Clarification response]
    E -->|No| F[C3 authorization]
    F --> G{Authorization ALLOW?}
    G -->|No| R[Final response: denied]
    G -->|Yes| H[C4 memory retrieval]
    H --> I[Operational data retrieval]
    I --> J[Gemini synthesis]
    J --> K{Synthesis successful?}
    K -->|No| R
    K -->|Yes| L[Evidence validation]
    L --> R
    R --> Z([END])
    X --> Z
    Y --> Z
```

The normal execution order is:

1. `input_validation_node`
2. `query_classification_node`
3. `authorization_node`
4. `memory_retrieval_node`
5. `data_retrieval_node`
6. `synthesis_node`
7. `evidence_validation_node`
8. `response_node`

Conditional routing sends invalid input to the error node, requests requiring clarification to the clarification response node, and denied requests directly to the final response node. A synthesis failure does not proceed as a successful evidence-validated answer.

### 3.1 Input validation

`input_validation_node` checks that the query, user ID and user role are non-empty strings; that request context and integration metadata are dictionaries; and that agent outputs are a list of dictionaries. It assigns a request ID when one is absent.

### 3.2 Query classification

`query_classification_node` calls `QueryClassifier.classify()`. The classifier asks Gemini to return a `QueryClassification` object with query type, intent, extracted entities, confidence and clarification fields.

Supported query types are:

| Value | Meaning |
|---|---|
| `operational_question` | General operational question |
| `case_summary` | Request to summarize a case |
| `incident_summary` | Request to summarize an incident |
| `operational_briefing` | Request for an operational briefing or consolidated update |
| `unknown` | The request cannot be reliably classified |

If clarification is required, the graph returns a clarification response without entering authorization or data retrieval.

### 3.3 C3 authorization

`authorization_node` reads `requested_scope` from `request_context` and calls `get_authorization_service().authorize(...)` with the user ID, role, action `read_operational_data` and requested scope. A missing, empty or malformed scope is denied. If the decision is not `ALLOW`, the graph stops before memory and operational-data retrieval.

### 3.4 C4 memory retrieval

`memory_retrieval_node` skips memory when `case_id` or `workflow_id` is absent. When both are present and operational authorization has been granted, it requests a separate C3 authorization decision for `read_case_memory` and scope `case_memory`. Only after that decision is allowed does it call the memory service. This separate decision is important: permission to read general operational data must not be assumed to grant permission to read case memory.

### 3.5 Operational data retrieval

`data_retrieval_node` calls the retrieval service with the query, extracted entities, permitted scope and authorization decision. It applies the protected-field list returned by authorization to the retrieved records and retrieval-source metadata. C2 outputs are carried separately in `agent_outputs`; they are not converted into database records or evidence sources.

When no operational records are found but C2 agent outputs exist, the graph can still proceed to synthesis. If retrieval fails, the retrieval limitation is carried forward so the final answer can disclose it.

### 3.6 Synthesis

`synthesis_node` sends the query, query type, retrieved records, retrieval evidence references, approved memory and (when present) C2 agent outputs to `SynthesisService.synthesize()`.

The synthesis prompt instructs Gemini to distinguish verified records from agent context, separate facts from recommendations, avoid unsupported claims, use only supplied evidence IDs, and disclose mock execution. Agent IDs, group IDs and execution IDs are not evidence citations.

### 3.7 Evidence validation

`evidence_validation_node` passes the IDs returned by synthesis and the retrieval evidence collection to `EvidenceService.validate_synthesis()`. C2 agent outputs are deliberately excluded from the evidence-source collection. If the retrieval collection is empty, a response with no citations is marked as having no evidence rather than inventing citations.

### 3.8 Final response

`response_node` creates the structured response and sets a response status such as `success`, `denied`, `failed`, `insufficient_data`, `evidence_validation_failed` or `clarification_required` according to the graph state.

---

## 4. Request schema

The input model is `OperatorRequest` in `app/models/schemas.py`.

| Field | Type | Required by model | Description |
|---|---|---:|---|
| `request_id` | `str \| None` | No | Correlation ID. A value is generated if absent. |
| `user_query` | `str` | Yes | Operator's question or briefing request; minimum length 1. |
| `user_id` | `str` | Yes | Authenticated operator identifier. |
| `user_role` | `str` | Yes | Authenticated operator role used by the authorization service. |
| `case_id` | `str \| None` | No | Case identifier for case-scoped memory. |
| `workflow_id` | `str \| None` | No | Workflow identifier for workflow-scoped memory. |
| `request_context` | `dict[str, Any]` | No | Request metadata; must include a valid `requested_scope` for operational authorization. |
| `access_context` | `dict[str, Any]` | No | Additional access context. It is not itself an authorization grant. |
| `agent_outputs` | `list[dict[str, Any]]` | No | Specialist-agent outputs received from C2. Defaults to an empty list. |
| `integration_metadata` | `dict[str, Any]` | No | Metadata describing the upstream integration. Defaults to an empty dictionary. |

Standalone request example:

```json
{
  "request_id": "REQ-001",
  "user_query": "Prepare an operational briefing.",
  "user_id": "operator-001",
  "user_role": "operations_manager",
  "case_id": null,
  "workflow_id": null,
  "request_context": {
    "requested_scope": ["operational_data"]
  },
  "access_context": {},
  "agent_outputs": [],
  "integration_metadata": {}
}
```

`user_id` and `user_role` must be populated by the trusted backend from its authenticated principal. A frontend must not be allowed to choose its own identity or role.

---

## 5. C1/C2 integration contract

S6 does not call C1 or C2 internally. The orchestration/backend layer supplies two related JSON objects to the adapter:

- The original C1 handoff that was sent to C2.
- The completed C2 result wrapper returned after C2 execution.

The adapter is implemented in `app/integrations/c2_adapter.py`.

### 5.1 Public adapter interface

```python
from app.integrations.c2_adapter import C2HandoffAdapter

adapter = C2HandoffAdapter()
s6_request = adapter.adapt(
    c1_handoff=c1_handoff,
    c2_result=c2_result,
    user_query=user_query,
    user_id=authenticated_user_id,
    user_role=authenticated_user_role,
    requested_scope=["operational_data"],
    case_id=case_id,
)
```

`adapt()` requires both upstream objects and the trusted operator context. It does not infer user identity, role or requested scope from C1/C2.

### 5.2 C1 handoff validation

The adapter validates these C1 fields/conditions:

- `router` must equal `C1`.
- `status` must equal `READY_FOR_C2`.
- `routing_ready` must be true.
- `execution_started` must be false.
- `handoff.target` must equal `C2`.
- `handoff.ready` must be true.
- `validation.validation_status` must equal `SUCCESS`.

### 5.3 C2 result validation

The adapter validates:

- `c2_status == EXECUTION_COMPLETED`.
- `execution_authorized == true`.
- `execution_status == SUCCESS`.
- `aggregated_result` is an object and its `status == SUCCESS`.
- Aggregated `request_id`, `decision_id` and `workflow_id` match the original C1 handoff.
- `aggregated_result.agent_results` is a non-empty list.
- Every agent result has `status == SUCCESS`.

Invalid input raises `C2IntegrationError`. The backend must catch this exception and must not invoke S6 with a partially validated result.

### 5.4 Adapter output mapping

For every aggregated C2 agent result, the adapter creates an S6 output with:

```json
{
  "demo": "scenario_demo",
  "agent_id": "M1",
  "agent_name": "Specialist Agent",
  "group_id": "GROUP_1",
  "execution_mode": "parallel",
  "status": "SUCCESS",
  "output": {
    "message": "Agent output"
  },
  "provenance": {
    "mock_execution": true,
    "source_component": "C2",
    "execution_id": "EXEC-001"
  }
}
```

The adapter also creates `integration_metadata`, including source `C1_TO_C2_TO_S6`, request/decision/workflow IDs, total output count, mock output count, real output count, `contains_mock_data` and `production_data_verified`.

The adapter currently marks `production_data_verified` as false. A change in that metadata must not be treated as proof of production data quality; the actual upstream provenance must be established by the producing systems and integration controls.

---

## 6. S6 response contract

`S6Application.process_request()` returns an outer wrapper. A successful invocation has this shape:

```json
{
  "status": "success",
  "request_id": "REQ-001",
  "s6_response": {
    "request_id": "REQ-001",
    "response_type": "operational_briefing",
    "response_status": "success",
    "answer": "Briefing text.",
    "key_facts": [],
    "operational_status": "unknown",
    "identified_risks": [],
    "recommendations": [],
    "evidence_sources": [],
    "limitations": [],
    "clarification_required": false,
    "clarification_message": null,
    "error_code": null,
    "error_message": null
  }
}
```

The `s6_response` fields are:

| Field | Description |
|---|---|
| `request_id` | Request correlation ID |
| `response_type` | Classified query type |
| `response_status` | Outcome of S6 processing |
| `answer` | Main answer or briefing text |
| `key_facts` | Facts extracted from supplied information |
| `operational_status` | Status supported by available information; otherwise `unknown` |
| `identified_risks` | Risks supported by available information |
| `recommendations` | Suggested follow-up actions, distinct from confirmed facts |
| `evidence_sources` | Resolved references returned by evidence validation |
| `limitations` | Missing information, mock-data disclosure and other qualifications |
| `clarification_required` | Whether the operator must provide more information |
| `clarification_message` | Clarification request when applicable |
| `error_code`, `error_message` | Structured error details when applicable |

The outer wrapper can return `validation_error` when Pydantic rejects the request or `execution_error` when graph execution fails. The backend should inspect both the outer `status` and the nested `s6_response.response_status`.

---

## 7. Install and configure S6

### 7.1 Prerequisites

Use a Python version supported by the installed project dependencies. The S6 dependency file currently declares LangGraph 1.x, LangChain Google GenAI 4.x, LangChain Core 1.x, Pydantic 2.x, python-dotenv 1.x and pytest 8.x/9.x.

### 7.2 Create and activate a virtual environment

Windows CMD:

```cmd
python -m venv .venv
.venv\Scripts\activate
```

Linux/macOS:

```bash
python -m venv .venv
source .venv/bin/activate
```

### 7.3 Install dependencies

```bash
python -m pip install --upgrade pip
pip install -r requirements.txt
```

When S6 is installed into the existing backend environment, the backend team must reconcile the S6 dependency constraints with the backend's pinned packages. Do not blindly replace the backend's dependency lockfile or upgrade shared libraries without running the backend's regression tests.

### 7.4 Configure Gemini

Create a local `.env` in the S6 project root:

```env
GOOGLE_API_KEY=replace_with_your_gemini_api_key
GEMINI_MODEL=gemini-3.5-flash-lite
```

`GOOGLE_API_KEY` is required by the Gemini classifier and synthesis service. The model defaults to `gemini-3.5-flash-lite` when `GEMINI_MODEL` is not set. Do not commit `.env` or log the key.

### 7.5 Syntax checks

```bash
python -m py_compile app/main.py
python -m py_compile app/graph/nodes.py
python -m py_compile app/graph/workflow.py
```

### 7.6 Run the local entry point

```bash
python -m app.main
```

This invokes the sample request in `app/main.py` and prints the returned JSON. The sample role/scope must be allowed by the configured authorization implementation for it to proceed beyond authorization. The local entry point is a Python runner; this project does not define a FastAPI server of its own.

---

## 8. Calling S6 from Python

The simplest integration interface is `process_operator_request()` in `app/main.py`:

```python
from app.main import process_operator_request

request_data = {
    "user_query": "Prepare an operational briefing.",
    "user_id": authenticated_user_id,
    "user_role": authenticated_user_role,
    "request_context": {
        "requested_scope": ["operational_data"]
    },
    "access_context": {},
    "agent_outputs": [],
    "integration_metadata": {},
}

result = process_operator_request(request_data)
```

Alternatively, instantiate the application class:

```python
from app.main import S6Application

s6 = S6Application()
result = s6.process_request(request_data)
```

`process_operator_request()` uses the module-level `s6_application` instance. `S6Application.process_request()` performs Pydantic validation, converts the model to a dictionary, calls `execute_s6()` and returns the wrapper. It catches request validation errors and graph execution exceptions and returns structured outer statuses.

For scenario requests, first call `C2HandoffAdapter.adapt()` and pass its returned dictionary to `process_operator_request()`.

---

## 9. Integrating S6 with the existing FastAPI backend

The FastAPI backend is maintained by the Care Compass backend team. S6 supplies a Python application interface; the backend team owns the HTTP route, authentication dependency, middleware, API versioning, deployment and connection to the existing application services.

There are two deployment arrangements. Choose one; do not combine their import patterns.

### Arrangement A — S6 imported into the backend process

In this arrangement, the backend deployment installs the S6 package and invokes its Python interface directly. The team must solve the package/import namespace carefully: S6 currently uses absolute imports such as `from app.models.schemas import OperatorRequest`. If the backend already has its own top-level `app` package, simply copying the S6 `app/` directory into the backend can cause import collisions. The team should package S6 under a unique distribution/package namespace or otherwise isolate its import path and test it in the actual backend process. Do not rename folders casually without updating and testing all imports.

A thin backend service can wrap the public interface. The following is a pattern; adjust the import to the package name selected by the backend team:

```python
# backend service module — illustrative import
from care_compass_s6.main import process_operator_request

class S6BackendService:
    def process(self, request_data: dict) -> dict:
        return process_operator_request(request_data)
```

If the backend team chooses a different installed package name, use that package's actual import path. The public function remains `process_operator_request(request_data)`.

### Arrangement B — S6 deployed as a separate internal service

In this arrangement, S6 is deployed independently and the backend communicates with it over an authenticated internal HTTP interface. The S6 project currently exposes a Python interface, not a FastAPI route. The backend/platform team must add a small service wrapper around `process_operator_request()` in the S6 deployment, define its internal request/response schema, protect it with service-to-service authentication and configure timeouts. This keeps the two Python `app` packages isolated.

### 9.1 Backend request construction

Regardless of deployment arrangement, the backend should construct the S6 request from trusted application context. The browser/client should submit the user query and any permitted request parameters. The backend must add the authenticated user's ID and role from its authentication/session layer.

Example backend-side construction:

```python
request_data = {
    "user_query": client_request.user_query,
    "user_id": authenticated_principal.user_id,
    "user_role": authenticated_principal.role,
    "case_id": client_request.case_id,
    "workflow_id": client_request.workflow_id,
    "request_context": {
        "requested_scope": resolved_requested_scope
    },
    "access_context": {},
    "agent_outputs": [],
    "integration_metadata": {},
}
```

`resolved_requested_scope` must be derived/validated by the backend according to its application rules. S6's C3 authorization service remains responsible for the final permission decision. Do not accept arbitrary roles or scopes from the browser as trusted values.

### 9.2 FastAPI route pattern

The following example shows how a route can call a backend service. `get_current_user` and the request model are placeholders for the actual authentication dependency and schema already used in the team's FastAPI project. They must be replaced with the existing implementations. This is not a route already present in the S6 repository.

```python
from typing import Any
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from backend.services.s6_service import S6BackendService
from backend.auth.dependencies import get_current_user

router = APIRouter(prefix="/operations", tags=["Operations Copilot"])
s6_service = S6BackendService()

class CopilotRequest(BaseModel):
    user_query: str = Field(min_length=1)
    case_id: str | None = None
    workflow_id: str | None = None
    requested_scope: list[str] = Field(default_factory=list)

@router.post("/copilot")
def operations_copilot(
    request: CopilotRequest,
    current_user=Depends(get_current_user),
):
    request_data: dict[str, Any] = {
        "user_query": request.user_query,
        "user_id": current_user.user_id,
        "user_role": current_user.role,
        "case_id": request.case_id,
        "workflow_id": request.workflow_id,
        "request_context": {
            "requested_scope": request.requested_scope
        },
        "access_context": {},
        "agent_outputs": [],
        "integration_metadata": {},
    }

    result = s6_service.process(request_data)

    if result.get("status") == "validation_error":
        raise HTTPException(status_code=422, detail=result)

    if result.get("status") == "execution_error":
        raise HTTPException(status_code=502, detail=result)

    return result
```

Register the router using the backend's existing application startup/router registration pattern. The prefix `/operations` and path `/copilot` are illustrative choices, not fixed S6 API requirements. The team should follow the existing API versioning and naming conventions.

### 9.3 Scenario route/service flow

For a C1/C2 scenario, the backend/orchestration layer must retain the original C1 handoff associated with the C2 execution. Once C2 completes, the backend calls the adapter and then S6:

```python
from app.integrations.c2_adapter import C2HandoffAdapter
from app.main import process_operator_request

adapter = C2HandoffAdapter()

s6_request = adapter.adapt(
    c1_handoff=original_c1_handoff,
    c2_result=completed_c2_result,
    user_query=operator_query,
    user_id=authenticated_principal.user_id,
    user_role=authenticated_principal.role,
    requested_scope=resolved_requested_scope,
    case_id=case_id,
)

s6_result = process_operator_request(s6_request)
```

The import paths above are correct when this code runs in the S6 package's current namespace. If called from a separately packaged backend, use the package-qualified paths selected for that deployment. Catch `C2IntegrationError` before calling S6; a failed adapter validation must stop the scenario briefing request.

### 9.4 Response handling in FastAPI

Return the S6 wrapper to the caller or map it into the backend's established response envelope. Preserve at least:

- `request_id`
- outer `status`
- nested `response_status`
- `answer`
- `key_facts`
- `operational_status`
- `identified_risks`
- `recommendations`
- `evidence_sources`
- `limitations`
- clarification fields
- error fields

Do not discard `limitations`. They communicate missing records, mock execution and other qualifications that are important to interpreting the briefing.

The backend should map S6 statuses to HTTP statuses according to its API conventions. A successful HTTP transport does not necessarily mean the nested S6 response is a successful operational answer; inspect `s6_response.response_status`.

---

## 10. C3, C4 and operational-provider integration

The current S6 project contains service implementations/interfaces used by the graph. The C3/C4 and operational data implementations in the development project must not be mistaken for proof that the team's shared production services are already connected.

### 10.1 C3 authorization service

`app/services/authorization_service.py` exposes `AuthorizationService.authorize()` and `get_authorization_service()`. The graph calls the service for `read_operational_data` and separately for `read_case_memory`.

The production C3 integration must preserve the interface expected by the graph or provide a deliberately tested adapter with the same result contract. It must return an authorization result with an `allowed` decision and a `to_dict()` representation containing the decision, permitted scope, redacted fields, reason and policy version as expected by the node.

If the production C3 API is remote, the adapter should handle authentication, timeouts, service errors and deny-by-default behavior. A timeout or malformed response must not be interpreted as `ALLOW`.

### 10.2 C4 memory service

`app/services/memory_service.py` exposes memory operations including `store_memory()`, `retrieve_memory()`, `get_memory_history()` and `cleanup_expired_memory()`. The graph uses `retrieve_memory(case_id=..., workflow_id=..., authorized=True)` after a separate memory authorization decision.

The production C4 adapter should return the structure consumed by the graph, including `memory_context`, `memory_references` and a retrieval `status`. It must enforce case/workflow isolation and use the shared service's retention/version rules. Do not create an independent S6 memory store that bypasses C4's ownership.

### 10.3 Operational data provider

`app/services/retrieval_service.py` defines an `OperationalDataProvider` protocol and a `MockOperationalDataProvider` development implementation. `RetrievalService.retrieve()` calls the provider after checking the authorization decision and permitted scope.

A production provider should implement the provider's `search(query, query_entities, permitted_scope)` contract and return structured records in the format consumed by `RetrievalService`. Preserve stable record identifiers and source metadata so evidence references can be generated and resolved. Restrict SQL/API queries to the permitted scope and return only fields the caller may access.

Do not pass database credentials, unrestricted database connections or raw database query privileges to Gemini. Gemini receives only the records returned by the authorized retrieval layer.

---

## 11. Evidence, provenance and mock-data rules

There are two different kinds of information in the S6 input:

1. **Operational records and their evidence sources:** returned by the authorized retrieval provider. These can be cited if their source IDs resolve through the evidence service.
2. **C2 specialist-agent outputs:** contextual results from upstream agents. These can inform synthesis, but their agent ID, group ID and execution ID are not evidence citations.

The adapter preserves `mock_execution` for every C2 output. The synthesis service is instructed to disclose mock outputs and not present them as verified operational findings. When the input consists only of mock outputs and no operational records, the service/node should not turn simulated messages into verified key facts or a confirmed operational status.

The `production_data_verified` metadata value is currently false. Do not use a manually changed metadata flag as a substitute for validating the real source, execution and audit provenance.

Evidence validation currently checks that cited source IDs exist in the supplied evidence collection. It does not perform independent semantic verification that a source proves a particular sentence. If semantic claim-to-evidence verification is required, that must be designed and tested as a separate capability.

---

## 12. Testing

Run tests from the S6 project root with the S6 virtual environment activated.

### 12.1 Full test suite

```bash
python -m pytest tests/ -v
```

### 12.2 Individual test modules

```bash
python -m pytest tests/test_authorization_service.py -v
python -m pytest tests/test_evidence_service.py -v
python -m pytest tests/test_memory_service.py -v
python -m pytest tests/test_query_classifier.py -v
python -m pytest tests/test_retrieval_service.py -v
python -m pytest tests/test_s6_workflow.py -v
python -m pytest tests/test_synthesis_service.py -v
```

### 12.3 Live Gemini synthesis test

The synthesis test module includes a live integration test controlled by `RUN_GEMINI_INTEGRATION`. In Windows CMD:

```cmd
set RUN_GEMINI_INTEGRATION=1
python -m pytest tests/test_synthesis_service.py -v -s
```

This requires a working Gemini API key and network access. The live synthesis test is distinct from deterministic unit tests.

### 12.4 C1/C2 adapter scenario tests

The development integration test `tests/test_c2_integration.py` uses the five original C1 handoff JSON files and the five completed C2 result JSON files. It validates the adapter conversion and scenario identities. Its fixture paths expect the C2 project to be a sibling of the S6 project, with the C2 handoffs in `care_compass_c2/input/` and results in `care_compass_c2/output/s6_integration/`.

### 12.5 Full S6 scenario execution tests

The development integration test `tests/test_s6_scenario_execution.py` runs the S6 graph for each of the five scenario inputs using controlled test doubles for classification, authorization, retrieval and synthesis. It tests graph orchestration and mock-output handling; it does not call live Gemini for every scenario or prove production C3/C4/database integration.

The reported development regression baseline after adding these integration tests was **53 passing tests**. Re-run the tests on the exact checkout and environment being deployed; a previous test result is not a substitute for a current run.

---

## 13. Running and deploying in the backend environment

For an in-process deployment, the backend team should install the S6 package and its compatible dependencies in the backend environment, provide the Gemini secret through the deployment secret mechanism, and invoke `process_operator_request()` through a thin service wrapper. They must resolve the `app` package namespace collision before deployment and test imports from the actual FastAPI process.

For a separate internal service deployment, package S6 with its own dependencies and runtime, expose a protected internal HTTP wrapper around `process_operator_request()`, and let the FastAPI backend call that internal endpoint. The internal endpoint must authenticate the calling backend service, validate the request, apply request timeouts and avoid exposing the Gemini key or internal stack traces to callers.

In either deployment arrangement:

- Keep Gemini credentials in secret storage/environment variables.
- Do not log API keys, access tokens, protected patient data or full sensitive records.
- Log request IDs, workflow IDs, status codes, latency and safe error metadata for tracing.
- Apply timeouts to remote C3, C4, SQL/API and Gemini calls.
- Keep C3 deny-by-default if the policy service is unavailable.
- Preserve evidence references and limitations in the response.
- Run the backend's own tests alongside the S6 test suite after dependency or packaging changes.

The current repository does not define a production FastAPI application, HTTP route, deployment manifest, database connection or production C3/C4 connector. Those belong to the existing backend/shared-service implementations and must be connected by the relevant team.

---

## 14. Troubleshooting

### `GOOGLE_API_KEY is missing`

Check that `.env` is in the S6 project root for local runs, or that the deployment environment injects `GOOGLE_API_KEY`. Restart the process after changing environment configuration.

### Gemini response cannot be parsed

Check model availability, API credentials and the raw response shape in a safe development environment. The classifier and synthesis service validate structured responses; malformed output should fail rather than be treated as a valid briefing.

### Authorization denied

Inspect the authenticated user context, requested scope and C3 policy result. Do not bypass authorization to make a request succeed. Confirm that operational-data access and case-memory access are evaluated separately.

### C2 adapter raises `C2IntegrationError`

Check that the original C1 handoff is retained and paired with the matching completed C2 result. Verify C1 readiness fields, C2 completion/authorization fields, request ID, decision ID, workflow ID and agent result statuses. Do not call S6 with a result that failed adapter validation.

### No operational records are returned

Check the provider connection, query/entity extraction, permitted scope and available records. If C2 outputs exist, S6 can synthesize from that context, but mock outputs must remain explicitly qualified. If neither records nor agent outputs are available, S6 should report insufficient information.

### Evidence validation fails

Compare the IDs returned by synthesis with the `source_id` values in the retrieval evidence collection. Agent IDs, group IDs and execution IDs cannot be cited unless an actual evidence source with that ID is separately supplied and validated by the retrieval/evidence layer.

### Python imports resolve to the wrong `app` package

This can happen when the backend and S6 both use a top-level package named `app`. Use a uniquely named installed S6 package or deploy S6 separately. Verify imports from the same process that runs FastAPI; do not rely only on a standalone terminal import test.

---

## 15. Current implementation status and limits

The S6 development work includes the LangGraph workflow, query classifier, C2 handoff adapter, request/response schemas, authorization/memory/retrieval/evidence service interfaces and Gemini synthesis service. The C1/C2/S6 mock scenario integration was exercised for SCN1 through SCN5. The reported regression suite reached 53 passing tests.

The following are integration dependencies, not completed production capabilities of this repository:

- Actual specialist-agent implementations and their real outputs from the other agent teams.
- Production C3 policy/guardrail service connection.
- Production C4 memory service connection.
- Approved operational SQL/API provider connection.
- Integration into the team's existing FastAPI backend, including its real authentication dependency, route conventions and deployment packaging.
- End-to-end validation using real specialist-agent outputs and production-approved data.

The C3 authorization, C4 memory and operational retrieval components in the development project must be treated according to their current implementation, not assumed to be production-connected. The FastAPI snippets in this document show the integration pattern; the backend team must adapt the authentication dependency, package import and route registration to the actual backend repository.

---

## 16. Public interfaces quick reference

| Use case | Import / call |
|---|---|
| Submit an operator request | `from app.main import process_operator_request` |
| Use the application class | `from app.main import S6Application` |
| Access the compiled graph | `from app.graph.workflow import get_s6_graph` |
| Execute the graph directly | `from app.graph.workflow import execute_s6` |
| Adapt C1/C2 results | `from app.integrations.c2_adapter import C2HandoffAdapter` |
| Handle adapter validation failure | `from app.integrations.c2_adapter import C2IntegrationError` |
| Classify a query | `from app.agents.query_classifier import QueryClassifier` |
| Retrieve authorization service | `from app.services.authorization_service import get_authorization_service` |
| Retrieve memory service | `from app.services.memory_service import get_memory_service` |
| Retrieve operational data service | `from app.services.retrieval_service import get_retrieval_service` |
| Retrieve synthesis service | `from app.services.synthesis_service import get_synthesis_service` |
| Retrieve evidence service | `from app.services.evidence_service import get_evidence_service` |

For normal application integration, prefer `process_operator_request()` rather than calling individual graph nodes. The graph and node functions are implementation details; the application interface performs request validation and wraps execution results.
