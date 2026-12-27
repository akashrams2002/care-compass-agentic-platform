# Care Compass C1 Router

**Technical README, implementation reference, and FastAPI integration
guide**\
**Source baseline:** `care_compass_c1(6).zip` uploaded on 8 December
2026\
**C1 framework:** LangGraph\
**Classifier:** Google Gemini through `langchain-google-genai`\
**Primary responsibility:** classify a Care Compass request, select a
configured workflow and agent chain, validate the routing result, and
prepare a structured handoff for C2.

------------------------------------------------------------------------

## 1. Source baseline and accuracy boundary

This README was written after reopening and inspecting the uploaded
`care_compass_c1(6).zip` archive. The source package contains the `app/`
modules and JSON configuration files documented below.

The FastAPI integration section is aligned with the previously
documented Care Compass Build 20 backend layout:

-   `app/main.py` creates the FastAPI application and mounts API
    routers.
-   `app/api/` contains the existing authentication, users, data,
    platform, domain, workflows, and reporting routers.
-   `app/core/config.py`, `app/core/database.py`, and `app/core/auth.py`
    hold backend configuration, database access, and authentication.
-   The backend uses PostgreSQL through SQLAlchemy and reflects the
    operational `care_compass` schema.

**Important integration limitation:** the C1 ZIP is available and was
inspected. The exact current FastAPI backend source archive was not
attached alongside it for this README. Therefore, the integration
pattern below preserves the documented Build 20 folder conventions, but
the authentication dependency import must be matched to the exact
callable used by the current backend's existing protected routes. Do not
invent a new authentication implementation or bypass the backend's
current authentication and role checks.

The README distinguishes: - **Existing C1 implementation:** behavior and
paths present in the inspected C1 ZIP. - **Host-backend integration:**
the recommended way to expose C1 through the existing FastAPI
application. - **Proposed integration code:** new adapter code to add to
the backend; it is not already present in either project.

------------------------------------------------------------------------

## 2. What C1 is responsible for

C1 is the routing/decision component in the Care Compass multi-agent
architecture.

For an incoming natural-language request, C1 performs the following
work:

1.  Accepts the request text from its caller.
2.  Creates a request identifier and initial LangGraph state.
3.  Classifies the request using the Gemini structured-output
    classifier.
4.  Extracts:
    -   `intent`
    -   `domain`
    -   `entities`
    -   `confidence`
5.  Checks the configured minimum confidence threshold.
6.  Maps the classified intent to one of the configured Care Compass
    workflows.
7.  Loads the configured agent chain for the selected workflow.
8.  Resolves each configured agent against the agent registry.
9.  Adds the registry metadata for each selected agent.
10. Includes the conditional shared-service definitions for downstream
    consideration.
11. Validates the selected chain and complete routing output against the
    JSON configuration.
12. Builds a structured routing decision.
13. Marks the handoff as ready for C2 only when the required validation
    succeeds.
14. Returns the final state and routing decision to the caller.

### 2.1 What C1 deliberately does not do

C1 is not the agent execution engine.

C1 does **not**: - call or execute H1, H2, H3, H4, H5, H6, M1, M2, M3,
M4, M5, M6, S1, S2, S3, S4, S5, S6, C3, C4, C5, or C6; - execute the
parallel or sequential groups; - query the Care Compass PostgreSQL
database; - create or update patient, device, shipment, therapy, ticket,
work-order, recall, or firmware records; - invoke the C2 Supervisor; -
grant permission to execute a business action.

The execution-group `mode` values (`parallel` and `sequential`) are
routing metadata selected from configuration. C1 does not implement
their execution. C2 is responsible for interpreting the selected groups
and coordinating the agents.

The code explicitly sets: -
`routing_decision.execution_started = false` -
`routing_decision.handoff.execution_permission = false`

A successful result means the routing decision is prepared and validated
for C2. It does not mean that C2 has run.

------------------------------------------------------------------------

## 3. C1 source folder structure

The following is the application structure found in the inspected C1
ZIP. The archive also contained a Windows `.venv` and `.pytest_cache`;
those are local environment/cache folders and must not be copied into
the FastAPI application or committed to source control.

``` text
care_compass_c1/
│
├── app/
│   ├── main.py
│   │
│   ├── classification/
│   │   ├── intent_classifier.py
│   │   ├── prompts.py
│   │   └── schemas.py
│   │
│   ├── config/
│   │   ├── settings.py
│   │   ├── workflows.json
│   │   ├── agent_chains.json
│   │   └── agent_registry.json
│   │
│   ├── graph/
│   │   ├── nodes.py
│   │   ├── state.py
│   │   └── workflow.py
│   │
│   ├── routing/
│   │   ├── workflow_selector.py
│   │   ├── agent_selector.py
│   │   └── routing_decision.py
│   │
│   └── validation/
│       ├── agent_chain_validator.py
│       └── output_validator.py
│
├── agent_registry_output.txt
├── requirements.txt
│
├── test_agent_chain_validation.py
├── test_error_handling.py
├── test_gemini.py
├── test_node.py
├── test_routing_decision.py
├── test_workflow_selector.py
└── test_workflows.py
```

### 3.1 Folder responsibilities

  -----------------------------------------------------------------------
  Folder                              Responsibility
  ----------------------------------- -----------------------------------
  `app/classification/`               Gemini classifier, classification
                                      prompt, and structured Pydantic
                                      response model.

  `app/config/`                       Runtime settings and the three JSON
                                      configuration sources used by
                                      routing and validation.

  `app/graph/`                        LangGraph state, node
                                      implementations, graph
                                      construction, and compiled C1
                                      application.

  `app/routing/`                      Intent-to-workflow mapping,
                                      agent-chain loading/selection, and
                                      routing-decision construction.

  `app/validation/`                   Deterministic validation of the
                                      selected agent chain and final
                                      routing output.

  Project-root tests                  Unit/integration tests for the C1
                                      components.

  `app/main.py`                       Python entry point, `run_c1()`
                                      callable, and terminal display
                                      functions.
  -----------------------------------------------------------------------

### 3.2 Python package note

The inspected ZIP does not list explicit `__init__.py` files in these
directories. Python can treat these directories as namespace packages in
supported environments. When embedding C1 in the FastAPI repository, add
empty `__init__.py` files to the new namespaced package directories so
imports are explicit and predictable.

------------------------------------------------------------------------

## 4. Runtime dependencies and environment configuration

### 4.1 Dependencies visible from the C1 imports

The C1 source imports the following external packages:

  -----------------------------------------------------------------------
  Package                             Used for
  ----------------------------------- -----------------------------------
  `langgraph`                         `StateGraph`, `START`, and `END`;
                                      graph construction and invocation.

  `langchain-google-genai`            `ChatGoogleGenerativeAI`, the
                                      Gemini chat-model integration.

  `pydantic`                          `BaseModel`, `Field`, and
                                      `ConfigDict` for structured
                                      classification.

  `python-dotenv`                     `load_dotenv()` for loading `.env`
                                      settings.
  -----------------------------------------------------------------------

The C1 ZIP's `requirements.txt` is empty. It therefore does not provide
pinned dependency versions. Do not treat the empty file as a complete
dependency specification. Add compatible versions to the FastAPI
backend's dependency management after checking its existing versions and
running regression tests. Avoid blindly replacing the backend's
`requirements.txt` or upgrading shared FastAPI, Pydantic, LangChain, or
other dependencies.

A starting installation command for a dedicated development environment
is:

``` bash
python -m pip install langgraph langchain-google-genai pydantic python-dotenv
```

This command is a dependency starting point, not a lockfile. For the
integrated backend, merge dependencies into the backend's own dependency
process and pin tested versions according to the team's policy.

### 4.2 Environment variables

C1 reads these variables in `app/config/settings.py`:

  -----------------------------------------------------------------------------------------------
  Variable                             Required? Default              Purpose
  ------------------------ --------------------- -------------------- ---------------------------
  `GOOGLE_API_KEY`                           Yes None                 Gemini API credential. C1
                                                                      raises `ValueError` during
                                                                      settings import if it is
                                                                      missing.

  `GEMINI_MODEL`                              No `gemini-2.5-flash`   Gemini model passed to
                                                                      `ChatGoogleGenerativeAI`.

  `CONFIDENCE_THRESHOLD`                      No `0.70`               Minimum classification
                                                                      confidence required before
                                                                      workflow selection.
  -----------------------------------------------------------------------------------------------

Example local `.env`:

``` env
GOOGLE_API_KEY=replace_with_your_google_ai_studio_api_key
GEMINI_MODEL=gemini-2.5-flash
CONFIDENCE_THRESHOLD=0.70
```

Rules: - Keep `.env` out of Git. - Never return or log `GOOGLE_API_KEY`
in an API response. - In deployment, use the backend's approved secret
manager/environment configuration. - `CONFIDENCE_THRESHOLD` must parse
as a float between `0.0` and `1.0`; otherwise C1 raises an error during
import. - `load_dotenv()` loads the environment from the process working
directory/environment search behavior. Make sure the deployed FastAPI
process receives the variables before importing the C1 package. -
Because `settings.py` checks the key at import time, a missing key can
prevent the FastAPI application from starting if the C1 router/package
is imported during application startup.

### 4.3 Model initialization and caching

`app/classification/intent_classifier.py` creates a
`ChatGoogleGenerativeAI` instance using `GEMINI_MODEL` and
`GOOGLE_API_KEY`, then enables structured output using
`ClassificationResult`.

`app/graph/nodes.py` wraps `get_classifier()` in:

``` python
@lru_cache(maxsize=1)
def get_cached_classifier():
    return get_classifier()
```

This reuses one classifier object per Python process after the first
call. The graph itself is compiled once in `app/graph/workflow.py` as
the module-level `c1_app`.

------------------------------------------------------------------------

## 5. Classification implementation

### 5.1 Prompt

`app/classification/prompts.py` defines `CLASSIFICATION_PROMPT`.

The prompt instructs the classifier to identify: - the user's intended
action (`intent`); - the relevant Care Compass domain (`domain`); -
important identifiers, dates, and values (`entities`); - a confidence
score between zero and one (`confidence`).

The prompt also instructs the model: - not to invent patient
information; - not to invent identifiers; - to use only information
present in the request; - to use an appropriate intent and low
confidence for ambiguous requests; - not to select workflows or
agents; - not to execute actions.

The incoming request is inserted into the prompt using `{user_input}`.

### 5.2 Structured result schema

`app/classification/schemas.py` defines `ClassificationResult`:

``` python
class ClassificationResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    intent: str
    domain: str
    entities: dict[str, Any] = Field(default_factory=dict)
    confidence: float = Field(ge=0.0, le=1.0)
```

`extra="forbid"` rejects unexpected fields in the structured model
response. The confidence field is constrained to the inclusive range
`0.0` to `1.0`.

### 5.3 Classification call

`classification_node()` in `app/graph/nodes.py`: 1. Reads `user_input`
from `C1State`. 2. Rejects empty or non-string input. 3. Formats the
classification prompt. 4. Gets the cached classifier. 5. Calls
`classifier.invoke(prompt)`. 6. Reads `intent`, `domain`, `entities`,
and `confidence`. 7. Checks the returned values again before writing
them to graph state.

A successful classification sets: - `status = "classified"` -
`route_outcome = "PENDING"` - `clarification_required = False`

A classifier/API exception returns a controlled error state. The
internal exception text is kept in `internal_error`; the user-facing
`error_message` is generic.

### 5.4 Confidence gate

`CONFIDENCE_THRESHOLD` defaults to `0.70`.

After classification, `route_after_classification()` checks: - if
classification status is not `classified`, route directly to
`routing_decision`; - if confidence is below the threshold, route
directly to `routing_decision`; - otherwise, continue to
`workflow_selection`.

The workflow-selection node also checks the threshold and returns
`CLARIFICATION_REQUIRED` if it is below the configured value.

------------------------------------------------------------------------

## 6. Workflow selection

### 6.1 Configuration file

`app/config/workflows.json` contains a top-level `workflows` array. Each
workflow record contains:

-   `workflow_id`
-   `workflow_name`
-   `intents`
-   `start_point`
-   `patient_or_device_link`
-   `relationship_chain`
-   `expected_business_flow`
-   `resources`

The current file defines five workflows:

  -------------------------------------------------------------------------------------------
  Workflow ID       Name              Domain scenario        Configured resource set
  ----------------- ----------------- ---------------------- --------------------------------
  `SCN1`            Storm Disruption  Supply/logistics       `patient_supply_plan`,
                                      disruption             `shipment_patient_allocation`,
                                                             `logistics_shipments`,
                                                             `distribution_centers`,
                                                             `resilience_alerts`,
                                                             `shipment_events`

  `SCN2`            Missed Therapy    Therapy                `therapy_sessions`,
                                      attendance/adherence   `therapy_episodes`,
                                                             `nurse_patient_assignment`,
                                                             `nurses`, `intervention_cases`

  `SCN3`            Device Failure    Device health, alarms, `medical_devices`,
                                      and service            `device_alarms`,
                                                             `service_tickets`,
                                                             `technician_master`,
                                                             `work_orders`

  `SCN4`            Device Recall     Recall exposure and    `recall_cases`,
                                      corrective action      `device_patient_assignment`,
                                                             `patients`, `risk_register`,
                                                             `intervention_cases`,
                                                             `work_orders`

  `SCN5`            Firmware Update   Firmware campaign      `firmware_campaigns`,
                    Campaign          coordination           `firmware_execution`,
                                                             `medical_devices`, `audit_log`
  -------------------------------------------------------------------------------------------

These resource names are routing metadata. C1 does not query these
tables.

### 6.2 Intent mapping

`app/routing/workflow_selector.py` defines `INTENT_WORKFLOW_MAP`, a
Python dictionary mapping classifier intent strings to workflow IDs.

The current mapping includes aliases for the five scenarios. The map,
rather than the `intents` array alone in `workflows.json`, is what
`select_workflow()` uses to choose the workflow.

`select_workflow(domain, intent)`: 1. returns `None` for an empty
intent; 2. normalizes the intent with lowercase and whitespace trimming;
3. looks up the normalized intent in `INTENT_WORKFLOW_MAP`; 4. loads
`workflows.json`; 5. returns the workflow whose `workflow_id` matches
the mapped ID; 6. returns `None` if there is no mapping or matching
workflow.

The `domain` argument is accepted but is currently retained for future
domain-based validation/routing; the selector's actual lookup is by
intent.

### 6.3 Unmatched intent

If no configured workflow matches: - C1 does not invent a workflow; -
`selected_workflow` remains empty; - `route_outcome` becomes
`FALLBACK`; - the final routing decision is not ready for C2.

### 6.4 Workflow selection errors

An error while loading or selecting workflow configuration is treated as
`ERROR`, not as a normal no-match fallback.

------------------------------------------------------------------------

## 7. Agent registry and agent-chain selection

### 7.1 Agent registry

`app/config/agent_registry.json` contains: - `agents`: the 23 current
agent/shared-agent registry records; - `future_scope`: reserved future
functionality; - `orchestration_components`: C1 and C2 orchestration
descriptions for CARE and DEVICE demos.

Each registered agent includes: - `demo` - `agent_id` - `component` -
`component_type` - `responsibility`

The registry is the source used to resolve the configured
`demo/agent_id` pair into descriptive metadata.

The registry currently includes the CARE, DEVICE, and SHARED agent
entries. The `future_scope` item has a null `agent_id` and is not a
selectable workflow agent. `orchestration_components` documents C1/C2;
it is not the list of scenario execution agents.

### 7.2 Agent-chain configuration

`app/config/agent_chains.json` contains: - `workflows`:
workflow-specific execution groups and their configured agent
references; - `conditional_shared_services`: separately maintained
shared-service definitions; - `configuration_status`: currently
`PROPOSED_PENDING_TEAM_VALIDATION`.

Each workflow entry contains: - `demo` - `workflow_name` -
`description` - `execution_groups`

Each execution group contains: - `group_id` - `mode` (`parallel` or
`sequential`) - `agents`, each with `agent_id` and `demo`.

### 7.3 Current configured execution groups

  -------------------------------------------------------------------------
  Scenario                      Groups Agents across groups Group modes
  --------------- -------------------- -------------------- ---------------
  SCN1 -- Storm                      2                    5 parallel,
  Disruption                                                sequential

  SCN2 -- Missed                     2                    5 parallel,
  Therapy                                                   sequential

  SCN3 -- Device                     3                    6 parallel,
  Failure                                                   parallel,
                                                            sequential

  SCN4 -- Device                     3                    8 parallel,
  Recall                                                    parallel,
                                                            sequential

  SCN5 --                            3                    8 parallel,
  Firmware Update                                           parallel,
  Campaign                                                  sequential
  -------------------------------------------------------------------------

The counts above are calculated from the uploaded `agent_chains.json`.
They count configured entries across execution groups. They do not
indicate that C1 executed those agents.

### 7.4 How `select_agent_chain()` works

`app/routing/agent_selector.py` performs the chain selection.

The module: 1. loads `agent_registry.json`; 2. validates the registry
structure and creates a lookup keyed by uppercase `(demo, agent_id)`; 3.
rejects invalid registry entries and duplicate registry keys; 4. loads
`agent_chains.json`; 5. checks that the top-level `workflows` and
`conditional_shared_services` values have the expected object structure;
6. checks that the requested workflow has a configured chain; 7.
validates that execution groups are non-empty; 8. validates group IDs
and rejects duplicates; 9. validates each group mode against `parallel`
and `sequential`; 10. validates that each group has a non-empty agent
list; 11. validates every agent reference; 12. checks each
`(demo, agent_id)` reference exists in the registry; 13. rejects
duplicate agents within the same group; 14. enriches each selected agent
with registry metadata; 15. calculates `total_agents`; 16. returns the
selected chain, conditional shared services, and configuration status.

The enriched agent record returned to the graph contains:

``` json
{
  "demo": "DEVICE",
  "agent_id": "M1",
  "component": "Asset Identity Agent",
  "component_type": "Function",
  "responsibility": "Resolves device identity, model, hospital, status and maintenance details into an asset profile."
}
```

The actual values depend on the configured agent.

### 7.5 Conditional shared services

The JSON configuration defines these separately from each workflow's
execution groups:

  -----------------------------------------------------------------------
  ID                      Component               Configured invocation
                                                  condition
  ----------------------- ----------------------- -----------------------
  `C3`                    Policy / Guardrail      Safety, policy,
                                                  permission,
                                                  protected-field, or
                                                  restricted-operation
                                                  checks.

  `C4`                    Memory                  Relevant prior case
                                                  state/outcomes are
                                                  needed or repeated work
                                                  should be avoided.

  `C5`                    Human-in-the-loop       Policy requires human
                          Gateway                 approval or a human
                                                  must review, reject, or
                                                  edit an action.

  `C6`                    Audit                   An agent decision,
                                                  approval, rejection, or
                                                  data change must be
                                                  recorded.

  `S5`                    Explanation Agent       A plain-language
                                                  explanation of a flag
                                                  or recommendation is
                                                  requested.

  `S6`                    Operations Copilot and  The request is an
                          Briefing Agent          operational question or
                                                  briefing rather than
                                                  one of the five
                                                  configured scenario
                                                  workflows.
  -----------------------------------------------------------------------

`get_conditional_shared_services()` validates and returns this mapping.
These services are not automatically appended to a scenario's execution
groups. The terminal output explicitly labels them as conditional and
not invoked by C1.

------------------------------------------------------------------------

## 8. LangGraph state and node-by-node execution

### 8.1 Shared state

`app/graph/state.py` defines `C1State` as a `TypedDict` with
`total=False`. It carries the following fields between graph nodes:

  -----------------------------------------------------------------------
  State group                         Fields
  ----------------------------------- -----------------------------------
  Incoming request                    `request_id`, `user_input`,
                                      `request_context`

  Classification                      `intent`, `domain`, `entities`,
                                      `confidence`

  Workflow selection                  `selected_workflow`,
                                      `workflow_name`,
                                      `workflow_resources`

  Agent-chain selection               `available_agents`,
                                      `selected_agent_chain`,
                                      `total_agents`,
                                      `agent_selection_status`,
                                      `agent_selection_error`,
                                      `conditional_shared_services`

  Routing output                      `routing_output`

  Validation                          `validation_status`,
                                      `validation_errors`

  Final decision                      `routing_decision`,
                                      `routing_decision_status`

  Processing state                    `status`, `error_message`,
                                      `clarification_required`

  Controlled outcome                  `route_outcome`,
                                      `clarification_message`,
                                      `fallback_message`
  -----------------------------------------------------------------------

Because `total=False`, the state fields are not all required to exist at
the start. Nodes add the fields they produce.

### 8.2 Graph construction

`app/graph/workflow.py` builds a LangGraph `StateGraph(C1State)`.

It registers these nodes: 1. `classification` 2. `workflow_selection` 3.
`agent_chain_selection` 4. `output_validation` 5. `routing_decision`

It then defines the graph edges: - `START` → `classification` -
`classification` → conditional branch: - `workflow_selection` when
classification status is `classified`; - `routing_decision` otherwise. -
`workflow_selection` → conditional branch: - `agent_chain_selection`
when a workflow ID exists; - `routing_decision` otherwise. -
`agent_chain_selection` → `output_validation` - `output_validation` →
`routing_decision` - `routing_decision` → `END`

The module compiles the graph once:

``` python
c1_app = build_c1_graph()
```

### 8.3 Node 1 --- `classification_node`

File: `app/graph/nodes.py`

Responsibilities: - validate the incoming request text; - invoke the
cached Gemini structured-output classifier; - validate the classifier
response; - populate `intent`, `domain`, `entities`, and `confidence`; -
set controlled error/clarification outcomes when required.

Possible controlled outcomes include: - `REJECTED` for empty/invalid
input; - `ERROR` for classifier/API failures or invalid structured
response; - `CLARIFICATION_REQUIRED` for missing intent/domain; -
`PENDING` after successful classification.

### 8.4 Classification conditional route

Function: `route_after_classification()`

-   A status other than `classified` goes to `routing_decision`.
-   Confidence below `CONFIDENCE_THRESHOLD` goes to `routing_decision`.
-   Otherwise the graph continues to `workflow_selection`.

### 8.5 Node 2 --- `workflow_selection_node`

File: `app/graph/nodes.py`

Responsibilities: - check confidence against the configured threshold; -
call `select_workflow(domain, intent)`; - confirm the returned workflow
has the expected basic fields; - store workflow ID, name, and resources.

Possible outcomes: - `CLARIFICATION_REQUIRED` for low confidence; -
`FALLBACK` when no configured workflow matches; - `ERROR` for
configuration/selection errors or invalid workflow data; - `PENDING`
when a workflow is selected and the graph can continue.

### 8.6 Workflow conditional route

Function: `route_after_workflow_selection()`

-   If `selected_workflow` is present, continue to
    `agent_chain_selection`.
-   Otherwise, go to `routing_decision`.

### 8.7 Node 3 --- `agent_chain_selection_node`

File: `app/graph/nodes.py`

Responsibilities: - read the selected workflow ID; - call
`select_agent_chain(workflow_id)`; - store the enriched execution
groups; - store the total configured agent count; - store conditional
shared-service definitions; - build the intermediate `routing_output`.

The intermediate routing output contains request/classification data,
workflow details, execution groups, agent count, conditional shared
services, configuration status, and initial validation/execution flags.

If chain selection fails: - selection status becomes failed; - selected
groups are cleared; - C1 records an error; - the request is not eligible
for C2 handoff.

### 8.8 Node 4 --- `output_validation_node`

File: `app/graph/nodes.py`

Responsibilities: - ensure agent-chain selection succeeded; - call
`validate_routing_output(state)`; - collect validation errors; - set the
routing output's readiness flags.

On success: - `validation_status = "success"` in graph state; -
`routing_output.routing_ready = true`; -
`routing_output.validation_status = "SUCCESS"`; -
`routing_output.execution_started = false`; -
`route_outcome = "READY_FOR_C2"`.

On failure: - `routing_ready = false`; - validation errors are
preserved; - the route outcome is `ERROR`; - the routing output is not
ready for C2.

### 8.9 Node 5 --- `routing_decision_node`

File: `app/graph/nodes.py`

Responsibilities: - assemble classification data; - extract the selected
chain from the intermediate routing output; - call
`build_routing_decision()`; - preserve validation errors; - enforce the
C1 execution boundary; - return a final `routing_decision` and
`routing_decision_status`.

The node runs for both successful and unsuccessful requests so the
caller receives a controlled routing outcome. A successful handoff
requires the graph's independent output-validation status to be
successful and the decision's own validation/readiness check to pass.

C1 then explicitly enforces: - `execution_started = false`; -
`handoff.execution_permission = false`.

The node returns: - `READY_FOR_C2` when routing is ready; - otherwise
`NOT_READY` as the routing-decision status, with the relevant controlled
`route_outcome` retained.

------------------------------------------------------------------------

## 9. Validation implementation

C1 has two validation layers.

### 9.1 Agent-chain validation

File: `app/validation/agent_chain_validator.py`

Function: `validate_agent_chain(workflow_id, selected_chain)`

It validates the selected chain against the trusted chain produced by
`select_agent_chain(workflow_id)`.

It checks: - workflow ID is valid; - selected chain is a dictionary; -
trusted configuration can be loaded; - all required top-level fields
exist; - no unexpected top-level fields are present; - selected and
trusted workflow IDs match; - all required fields match the trusted
configuration; - execution groups are a non-empty list; - every group is
a dictionary with an ID; - group mode is `parallel` or `sequential`; -
every group has a non-empty agent list; - every agent has `demo`,
`agent_id`, `component`, `component_type`, and `responsibility`; - total
agent count matches the number of agents in the groups; - conditional
shared services are a dictionary.

The successful result includes: - `validation_status = "SUCCESS"` -
`routing_ready = true` - `execution_started = false` -
`validation_errors = []`

A failed result includes the validation errors and keeps routing
readiness false.

### 9.2 Complete routing-output validation

File: `app/validation/output_validator.py`

Function: `validate_routing_output(state)`

This validator loads the workflow, chain, and registry JSON
configuration and checks the complete intermediate routing output
against those configuration sources.

It is an independent validation gate after agent-chain selection. The
routing decision is not considered ready solely because the selector
returned a chain.

### 9.3 Routing-decision validation

File: `app/routing/routing_decision.py`

Function: `build_routing_decision(...)`

This function calls `validate_agent_chain()` again before marking the
decision ready. It creates the decision ID and timestamp, adds the
classification and workflow information, copies the agent groups and
conditional shared services, and sets handoff metadata.

The decision is `READY_FOR_C2` only when the validator explicitly
returns success, `routing_ready` is true, and there are no validation
errors.

### 9.4 Why validation is repeated

The graph validates the complete routing output before the final
decision. The routing-decision builder also validates the selected chain
before marking its own handoff ready. This creates independent checks at
the routing-output and decision-construction boundaries.

Do not remove or bypass these validation calls as a shortcut during API
integration.

------------------------------------------------------------------------

## 10. Routing decision and C2 handoff contract

The canonical handoff object is the `routing_decision` returned by
`run_c1()`.

A successful decision has this general structure:

``` json
{
  "decision_id": "generated-uuid",
  "request_id": "request-uuid",
  "created_at": "UTC ISO-8601 timestamp",
  "router": "C1",
  "status": "READY_FOR_C2",
  "routing_ready": true,
  "execution_started": false,
  "workflow": {
    "workflow_id": "SCN3",
    "workflow_name": "Device Failure",
    "workflow_demo": "DEVICE",
    "description": "Configured workflow description"
  },
  "classification": {
    "intent": "classifier-produced-intent",
    "domain": "classifier-produced-domain",
    "entities": {},
    "confidence": 0.9
  },
  "agent_chain": {
    "total_agents": 6,
    "execution_groups": []
  },
  "conditional_shared_services": {},
  "validation": {
    "validation_status": "SUCCESS",
    "validation_errors": []
  },
  "handoff": {
    "target": "C2",
    "ready": true,
    "execution_permission": false
  }
}
```

This is an illustrative shape. The actual group and agent values come
from the JSON configuration and should not be hard-coded by the API.

### 10.1 Important handoff fields

  -----------------------------------------------------------------------
  Field                               Meaning
  ----------------------------------- -----------------------------------
  `decision_id`                       Unique ID for this routing
                                      decision.

  `request_id`                        ID created for the original request
                                      and preserved in the decision.

  `created_at`                        UTC timestamp generated by the
                                      routing-decision builder.

  `router`                            Identifies the producer as `C1`.

  `status`                            `READY_FOR_C2`,
                                      `VALIDATION_FAILED`, or `FAILED`
                                      depending on the decision path.

  `routing_ready`                     Whether the selected workflow/chain
                                      passed the readiness checks.

  `execution_started`                 Always false in C1.

  `workflow`                          Selected workflow identity and
                                      descriptive information.

  `classification`                    Intent, domain, extracted entities,
                                      and confidence.

  `agent_chain`                       Total configured agents and
                                      enriched execution groups.

  `conditional_shared_services`       Shared-service definitions and
                                      invocation conditions.

  `validation`                        Validation result and error list.

  `handoff.target`                    `C2`.

  `handoff.ready`                     Whether the routing decision can be
                                      handed to C2.

  `handoff.execution_permission`      Always false in C1; C1 does not
                                      authorize execution.
  -----------------------------------------------------------------------

### 10.2 Do not send the entire LangGraph state to C2 by default

For the C1-to-C2 contract, use `routing_decision` as the canonical
handoff payload. The outer API response may also include useful
diagnostics such as `route_outcome`, `clarification_required`, and a
user-facing message. Keep those separate from the execution contract
unless the C2 schema explicitly accepts them.

Before C2 is connected, agree and test the exact schema between the two
projects. Do not let the FastAPI route silently reshape agent groups,
rename IDs, or remove metadata that C2 needs.

------------------------------------------------------------------------

## 11. C1 result and controlled outcomes

`run_c1(user_input)` returns the final LangGraph state dictionary. The
most important top-level fields are:

-   `request_id`
-   `user_input`
-   `intent`
-   `domain`
-   `entities`
-   `confidence`
-   `selected_workflow`
-   `workflow_name`
-   `workflow_resources`
-   `selected_agent_chain`
-   `total_agents`
-   `agent_selection_status`
-   `conditional_shared_services`
-   `routing_output`
-   `validation_status`
-   `validation_errors`
-   `routing_decision`
-   `routing_decision_status`
-   `status`
-   `error_message`
-   `clarification_required`
-   `route_outcome`
-   `clarification_message`
-   `fallback_message`

The principal `route_outcome` values are:

  ------------------------------------------------------------------------------
  Outcome                    Meaning                              Handoff ready?
  -------------------------- ---------------------- ----------------------------
  `READY_FOR_C2`             Workflow and chain                              Yes
                             selected and           
                             validation succeeded.  

  `CLARIFICATION_REQUIRED`   Classification is                                No
                             incomplete/ambiguous   
                             or confidence is below 
                             threshold.             

  `FALLBACK`                 No configured scenario                           No
                             workflow matches the   
                             intent.                

  `REJECTED`                 Incoming input is                                No
                             invalid, such as empty 
                             input.                 

  `ERROR`                    A classifier,                                    No
                             configuration,         
                             selection, or          
                             validation processing  
                             error occurred.        
  ------------------------------------------------------------------------------

A caller must check the outcome and handoff flags. It must not infer
readiness from the presence of a workflow name or agent list alone.

------------------------------------------------------------------------

## 12. Running C1 independently

Run these commands from the C1 project root.

### 12.1 Create and activate a virtual environment

Windows PowerShell:

``` powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
```

Windows Command Prompt:

``` bat
python -m venv .venv
.venv\Scripts\activate.bat
```

Linux/macOS:

``` bash
python -m venv .venv
source .venv/bin/activate
```

### 12.2 Install the required packages

``` bash
python -m pip install --upgrade pip
python -m pip install langgraph langchain-google-genai pydantic python-dotenv
```

### 12.3 Configure `.env`

Create `.env` in the C1 project root:

``` env
GOOGLE_API_KEY=your_key
GEMINI_MODEL=gemini-2.5-flash
CONFIDENCE_THRESHOLD=0.70
```

### 12.4 Start the terminal demonstration

``` bash
python -m app.main
```

The program prompts:

``` text
Enter your Care Compass request:
```

Enter one natural-language request. C1 prints the request ID,
classification, workflow selection, agent-chain selection, conditional
shared services, routing decision/C2 handoff, final outcome, and
execution status.

### 12.5 Python callable interface

The reusable Python entry point is:

``` python
from app.main import run_c1

result = run_c1(
    "Your Care Compass request goes here."
)
```

`run_c1()`: 1. creates a UUID request ID; 2. stores the user input; 3.
initializes `request_context` to `{}`; 4. initializes status and
clarification/outcome flags; 5. invokes the compiled `c1_app`; 6.
returns the final LangGraph state dictionary.

This is the callable that the FastAPI adapter should use after the
package namespace has been made safe.

------------------------------------------------------------------------

## 13. Integrating C1 into the existing FastAPI backend

This section describes the recommended same-process integration into the
existing Care Compass Build 20 FastAPI application.

### 13.1 Existing backend structure to preserve

The documented Build 20 backend follows this structure:

``` text
care_compass_backend/
│
├── app/
│   ├── main.py
│   │
│   ├── core/
│   │   ├── config.py
│   │   ├── database.py
│   │   ├── schema.py
│   │   └── auth.py
│   │
│   ├── api/
│   │   ├── auth.py
│   │   ├── data.py
│   │   ├── platform.py
│   │   ├── domain.py
│   │   ├── workflows.py
│   │   └── reporting.py
│   │
│   └── services/
│       ├── audit.py
│       └── serialize.py
│
├── requirements.txt
└── .env
```

The existing application is started from the backend project root using:

``` bash
uvicorn app.main:app --reload
```

Do not replace the backend's `app/main.py`, existing routers, database
setup, authentication, or middleware with C1 code.

### 13.2 Critical Python package-name collision

Both projects currently use a top-level package named `app`.

-   The FastAPI backend imports modules such as `app.core.config`,
    `app.api.*`, and `app.main`.
-   The standalone C1 project imports modules such as
    `app.graph.workflow`, `app.config.settings`, and `app.routing.*`.

Copying C1's `app/` directory directly into the backend root would
create a package-name collision. Python could import the backend's `app`
when C1 expects its own `app`, or the reverse. This can cause import
errors or load the wrong module.

**Do not copy C1's `app/` folder over the backend's existing `app/`
folder. Do not add two different `app` directories to `PYTHONPATH`.**

For same-process integration, give C1 a unique package name.

### 13.3 Recommended integrated folder layout

Create a new top-level package named `care_compass_c1` in the FastAPI
backend root. Copy the *contents* of the C1 source `app/` directory into
it, preserving the subfolder structure.

The integrated backend will look like this:

``` text
care_compass_backend/
│
├── app/                              # Existing FastAPI application - preserve
│   ├── main.py
│   ├── core/
│   ├── api/
│   │   ├── auth.py
│   │   ├── data.py
│   │   ├── platform.py
│   │   ├── domain.py
│   │   ├── workflows.py
│   │   ├── reporting.py
│   │   └── c1.py                     # NEW FastAPI adapter
│   └── services/
│
├── care_compass_c1/                  # NEW isolated C1 Python package
│   ├── __init__.py
│   ├── main.py
│   ├── classification/
│   │   ├── __init__.py
│   │   ├── intent_classifier.py
│   │   ├── prompts.py
│   │   └── schemas.py
│   ├── config/
│   │   ├── __init__.py
│   │   ├── settings.py
│   │   ├── workflows.json
│   │   ├── agent_chains.json
│   │   └── agent_registry.json
│   ├── graph/
│   │   ├── __init__.py
│   │   ├── nodes.py
│   │   ├── state.py
│   │   └── workflow.py
│   ├── routing/
│   │   ├── __init__.py
│   │   ├── workflow_selector.py
│   │   ├── agent_selector.py
│   │   └── routing_decision.py
│   └── validation/
│       ├── __init__.py
│       ├── agent_chain_validator.py
│       └── output_validator.py
│
├── requirements.txt                 # Existing backend dependency file
└── .env                              # Existing backend environment configuration
```

The C1 root-level tests and terminal-only registry output file do not
need to be copied into the runtime package. Keep the original C1
repository unchanged as the standalone source project.

### 13.4 Namespace import conversion

After copying the C1 `app/` contents into `care_compass_c1/`, change
only the internal C1 imports from the old top-level prefix `app.` to
`care_compass_c1.`.

Examples:

  -----------------------------------------------------------------------------------------------------------------------------------------------------------
  Standalone C1 import                                                    Integrated C1 import
  ----------------------------------------------------------------------- -----------------------------------------------------------------------------------
  `from app.graph.workflow import c1_app`                                 `from care_compass_c1.graph.workflow import c1_app`

  `from app.graph.state import C1State`                                   `from care_compass_c1.graph.state import C1State`

  `from app.config.settings import CONFIDENCE_THRESHOLD`                  `from care_compass_c1.config.settings import CONFIDENCE_THRESHOLD`

  `from app.classification.intent_classifier import get_classifier`       `from care_compass_c1.classification.intent_classifier import get_classifier`

  `from app.routing.workflow_selector import select_workflow`             `from care_compass_c1.routing.workflow_selector import select_workflow`

  `from app.routing.agent_selector import select_agent_chain`             `from care_compass_c1.routing.agent_selector import select_agent_chain`

  `from app.validation.output_validator import validate_routing_output`   `from care_compass_c1.validation.output_validator import validate_routing_output`
  -----------------------------------------------------------------------------------------------------------------------------------------------------------

Apply this conversion to the C1 package files only. Never run a global
replacement over the whole FastAPI backend because that would corrupt
the backend's own `app.*` imports.

The C1 `main.py` integrated import becomes:

``` python
from care_compass_c1.graph.workflow import c1_app
```

The configuration paths in `care_compass_c1/config/` and the
selector/validator paths are resolved relative to each module's
`__file__`. Keeping the `config/` folder in the same relative position
preserves those paths.

Add empty `__init__.py` files in the package and subpackage directories
shown above.

### 13.5 Dependency merge

Do not replace the backend `requirements.txt` with the C1
`requirements.txt` (the C1 file is empty in the inspected ZIP).

Add the C1 dependencies to the backend's dependency management: -
`langgraph` - `langchain-google-genai` - `pydantic` (already likely
present in the FastAPI backend; verify before adding/upgrading) -
`python-dotenv` (verify whether the backend already has it)

The Gemini/LangChain dependency tree can introduce version constraints.
Install into a development environment, inspect the resolved packages,
and run the backend's existing tests. Keep the backend's
FastAPI/Pydantic/SQLAlchemy dependencies stable unless a reviewed
compatibility change is required.

### 13.6 Environment merge

The backend already has a `.env` for database and application settings.
Add the C1 values to that environment file or to the deployment secret
configuration:

``` env
GOOGLE_API_KEY=your_key
GEMINI_MODEL=gemini-2.5-flash
CONFIDENCE_THRESHOLD=0.70
```

Do not delete or rename existing backend variables such as database URL,
schema, CORS, or authentication settings.

Because C1 checks `GOOGLE_API_KEY` while importing
`care_compass_c1.config.settings`, the key must exist in the process
environment before the FastAPI app imports the C1 router.

### 13.7 FastAPI request and response schemas

Create the adapter file:

`app/api/c1.py`

The HTTP request should contain the natural-language request text. A
minimal Pydantic request model is:

``` python
from pydantic import BaseModel, Field, ConfigDict


class C1RouteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    user_input: str = Field(
        min_length=1,
        description="Natural-language Care Compass request."
    )
```

The adapter should reject whitespace-only input even though
`min_length=1` accepts a string containing spaces. C1 itself also checks
for empty/invalid input.

The adapter should return a structured response containing: -
`request_id` - `route_outcome` - `status` - `error_message` -
`clarification_required` - `clarification_message` -
`fallback_message` - `routing_decision`

It may also return classification and routing diagnostics if the API
contract requires them. Do not return internal exception details such as
`internal_error` to ordinary clients. Log those details securely on the
server with the request ID.

### 13.8 FastAPI route adapter

The following is the adapter pattern to add in `app/api/c1.py`. It calls
the synchronous C1 graph through Starlette's thread pool so that a
synchronous Gemini/LangGraph call does not block the async event loop.

**Authentication dependency:** the `require_existing_care_compass_user`
name below is a deliberate integration placeholder. Replace it with the
actual current-user/authentication dependency already used by the
existing protected endpoints in the current backend's `app/api/`
modules. The exact backend source archive was not attached with the C1
ZIP, so this README does not guess the name or signature of that
function. Preserve the existing role/permission policy and do not create
a weaker parallel authentication path.

``` python
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from starlette.concurrency import run_in_threadpool

from care_compass_c1.main import run_c1

# Replace this import/dependency with the exact dependency used by
# the existing protected routes in the current backend.
# It must validate the existing Care Compass bearer token and return
# the authenticated user/principal.
from app.core.auth import require_existing_care_compass_user


router = APIRouter(
    prefix="/api/v1/c1",
    tags=["C1 Router"],
)


class C1RouteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    user_input: str = Field(
        min_length=1,
        description="Natural-language Care Compass request."
    )


@router.post("/route")
async def route_care_compass_request(
    payload: C1RouteRequest,
    current_user: Any = Depends(require_existing_care_compass_user),
):
    user_input = payload.user_input.strip()

    if not user_input:
        raise HTTPException(
            status_code=422,
            detail="user_input must not be empty or whitespace."
        )

    try:
        result = await run_in_threadpool(run_c1, user_input)

    except Exception:
        # Do not expose API keys, prompts, stack traces, or provider
        # exception details to the caller. Log the traceback on the
        # server using the backend's configured logger.
        raise HTTPException(
            status_code=503,
            detail="C1 routing is temporarily unavailable."
        )

    decision = result.get("routing_decision") or {}

    return {
        "request_id": result.get("request_id"),
        "route_outcome": result.get("route_outcome", "ERROR"),
        "status": result.get("status", "unknown"),
        "error_message": result.get("error_message"),
        "clarification_required": result.get(
            "clarification_required", False
        ),
        "clarification_message": result.get(
            "clarification_message", ""
        ),
        "fallback_message": result.get("fallback_message", ""),
        "routing_decision": decision,
    }
```

Notes about this example: - The endpoint is `POST /api/v1/c1/route`. -
It accepts JSON with one field: `user_input`. - It uses the existing
backend authentication dependency; the placeholder must be replaced with
the real callable before running. - It uses `run_in_threadpool()`
because `run_c1()` calls the synchronous `c1_app.invoke()` and
synchronous classifier interface. - It returns the canonical
`routing_decision`. - It does not call C2. - It does not run SQL
statements or change the database. - It does not return `internal_error`
to the client. - The endpoint is a proposed adapter; it is not part of
the inspected C1 ZIP.

### 13.9 Mount the router in the existing FastAPI application

In the existing backend `app/main.py`, import and mount the new router
without removing existing routers.

Add an import alongside the existing API router imports:

``` python
from app.api.c1 import router as c1_router
```

Then include it alongside the existing `include_router()` calls:

``` python
app.include_router(c1_router)
```

Do not replace the existing FastAPI app creation, lifespan, CORS setup,
health endpoint, metadata endpoint, or existing router registrations.
Insert only the C1 import and router registration in the appropriate
locations.

### 13.10 Request flow after integration

The request path becomes:

``` text
Client / Frontend / Postman
          |
          | POST /api/v1/c1/route
          | Authorization: Bearer <existing Care Compass token>
          v
Existing FastAPI application
          |
          v
Existing authentication dependency
          |
          v
app/api/c1.py
          |
          | run_in_threadpool(run_c1, user_input)
          v
care_compass_c1.main.run_c1()
          |
          v
Compiled LangGraph c1_app
          |
          +--> classification
          |
          +--> workflow_selection
          |
          +--> agent_chain_selection
          |
          +--> output_validation
          |
          +--> routing_decision
          |
          v
Structured C1 result
          |
          v
FastAPI response
          |
          v
Client / caller
```

C2 is not called in this request flow. A later integration step will
pass the validated `routing_decision` to the C2 Supervisor using the
agreed C1-to-C2 contract.

### 13.11 Example API request

``` http
POST /api/v1/c1/route
Content-Type: application/json
Authorization: Bearer <existing-care-compass-token>
```

``` json
{
  "user_input": "A storm has disrupted the distribution centre supplying a hospital. Assess the affected patient supply and identify the appropriate continuity workflow."
}
```

The exact classifier intent and confidence are model-generated. Do not
hard-code the expected intent in the API request.

### 13.12 Example successful response shape

The following is illustrative; IDs, intent, confidence, agent details,
and timestamps are generated or loaded at runtime.

``` json
{
  "request_id": "request-uuid",
  "route_outcome": "READY_FOR_C2",
  "status": "routing_decision_ready",
  "error_message": null,
  "clarification_required": false,
  "clarification_message": "",
  "fallback_message": "",
  "routing_decision": {
    "decision_id": "decision-uuid",
    "request_id": "request-uuid",
    "created_at": "2026-12-14T10:00:00+00:00",
    "router": "C1",
    "status": "READY_FOR_C2",
    "routing_ready": true,
    "execution_started": false,
    "workflow": {
      "workflow_id": "SCN1",
      "workflow_name": "Storm Disruption",
      "workflow_demo": "CARE",
      "description": "Configured workflow description"
    },
    "classification": {
      "intent": "classifier-produced-intent",
      "domain": "classifier-produced-domain",
      "entities": {},
      "confidence": 0.91
    },
    "agent_chain": {
      "total_agents": 5,
      "execution_groups": []
    },
    "conditional_shared_services": {},
    "validation": {
      "validation_status": "SUCCESS",
      "validation_errors": []
    },
    "handoff": {
      "target": "C2",
      "ready": true,
      "execution_permission": false
    }
  }
}
```

The `execution_groups` and `conditional_shared_services` arrays/objects
in a real response are populated from the configuration. They are shown
empty above only to keep this response-shape illustration short.

### 13.13 Outcome-to-HTTP status policy

The C1 graph deliberately returns controlled outcomes as data. A
practical API policy is:

  ------------------------------------------------------------------------------------
  Situation                                Suggested HTTP status Response handling
  --------------------------------- ---------------------------- ---------------------
  `READY_FOR_C2`                                             200 Return validated
                                                                 decision.

  `CLARIFICATION_REQUIRED`                                   200 Return the
                                                                 clarification
                                                                 message; do not call
                                                                 C2.

  `FALLBACK`                                                 200 Return fallback
                                                                 information; do not
                                                                 call C2.

  `REJECTED` due to invalid request                          422 Prefer FastAPI
                                                                 request validation
                                                                 for empty input.

  C1                                                  503 or 500 Return a generic
  internal/provider/configuration                                message and log
  error                                                          details securely.

  Authentication failure               Existing backend behavior Keep the current
                                                                 401/403 policy.
  ------------------------------------------------------------------------------------

This is an API adapter policy, not a behavior built into `run_c1()`. Do
not return HTTP 200 with `handoff.ready=true` unless the decision
actually passed validation.

### 13.14 Prevent duplicate or unintended execution

The C1 route must be treated as a routing endpoint, not an execution
endpoint.

The backend must: - call C1 once for the incoming routing request; -
inspect `route_outcome`; - inspect `routing_decision.status`; - inspect
`routing_decision.routing_ready`; - inspect
`routing_decision.handoff.ready`; - forward to C2 only when the agreed
C2 integration is enabled and all readiness conditions are true; - never
infer execution authorization from `READY_FOR_C2`; - never change
`execution_permission` from false to true inside the C1 adapter.

If C2 is not integrated yet, return the C1 decision to the caller and
stop there.

------------------------------------------------------------------------

## 14. FastAPI integration and backend security considerations

### 14.1 Authentication and authorization

The existing backend owns user authentication and role authorization.
The C1 route must reuse the same authentication dependency and
access-control policy as the existing Care Compass APIs.

Do not: - create a second bearer-token implementation for C1; - accept
an unauthenticated request because C1 only classifies text; - trust a
`user_id` or `role` sent in the request body; - expose the Gemini API
key; - bypass backend audit/security middleware.

The backend's existing user-token validation and role checks must remain
in force. If the organization requires a particular role to submit C1
requests, enforce that using the backend's existing role
dependency/policy.

### 14.2 Database boundary

The C1 code in the inspected ZIP does not import SQLAlchemy, a database
session, or the FastAPI backend's database module. It does not query the
operational tables listed in the workflow resources.

The `workflow_resources` value describes the resources associated with
the selected scenario. It is not a database result.

If later versions of C1 need live database context, add that as a
separately designed input/context contract and validate authorization at
the backend. Do not make C1 connect directly to PostgreSQL by adding an
unreviewed database connection.

### 14.3 Logging

Log, at minimum: - request ID; - authenticated principal identifier
according to backend logging policy; - request start/end; - route
outcome; - selected workflow ID, if any; - validation status; -
latency; - sanitized error category.

Avoid logging: - API keys; - full bearer tokens; - passwords; -
sensitive patient data not required for diagnostics; - raw provider
exceptions in client responses.

The current standalone C1 code stores `internal_error` in its returned
graph state for certain error paths. The FastAPI adapter should not
expose that field to ordinary clients. If logging the internal error,
use the backend's secure logger and apply the project's data-handling
policy.

### 14.4 Timeouts and worker capacity

Gemini inference introduces network latency. The FastAPI endpoint
should: - call the synchronous C1 function in a thread pool; - use
server/proxy timeouts appropriate for an LLM-backed operation; - return
a controlled service-unavailable response when the provider is
unavailable; - avoid spawning unbounded background tasks; - monitor
latency and provider errors.

Do not add automatic retries around the entire `run_c1()` call without
considering duplicate cost and latency. The current C1 graph does not
implement a dedicated retry policy for Gemini calls.

### 14.5 Concurrency

The compiled `c1_app` and cached classifier are module-level objects.
Each request supplies a new initial state and `run_c1()` invokes the
graph with that state. Do not store request-specific values in global
mutable variables. Keep request IDs and user inputs inside each
invocation's state.

### 14.6 CORS

CORS is already configured by the FastAPI application. Do not create a
second FastAPI instance for C1. The new router is mounted into the
existing application and inherits its middleware configuration.

------------------------------------------------------------------------

## 15. Testing after integration

Run tests in a development/staging backend before merging.

### 15.1 Import and syntax checks

From the backend root:

``` bash
python -m py_compile care_compass_c1/main.py
python -m py_compile care_compass_c1/graph/nodes.py
python -m py_compile care_compass_c1/graph/workflow.py
python -m py_compile app/api/c1.py
```

If any import fails, check the namespaced imports and confirm the C1
package has not been placed under the backend's existing `app/` package.

### 15.2 Application startup

Start the backend using its existing command:

``` bash
uvicorn app.main:app --reload
```

Confirm: - the application starts; - existing routers still load; -
existing `/health` behavior is unchanged; - existing `/api/v1/metadata`
behavior is unchanged; - Swagger loads at `/docs`; - the new
`/api/v1/c1/route` endpoint appears.

If startup fails before serving requests, check: - `GOOGLE_API_KEY`
exists before the C1 package import; - all C1 dependencies are
installed; - package imports use `care_compass_c1.*`; - JSON config
files are present in `care_compass_c1/config/`; - the environment's
Pydantic/LangChain dependency versions are compatible.

### 15.3 API test with Postman or Swagger

Request:

``` json
{
  "user_input": "A patient has missed a scheduled therapy session. Review the missed session and determine the appropriate care follow-up workflow."
}
```

Verify the response contains: - a request ID; - classification fields
inside `routing_decision.classification`; - selected workflow
information; - agent-chain execution groups; - validation status; -
`handoff.target = "C2"`; - `handoff.ready = true` only for a successful
validation; - `execution_started = false`; -
`execution_permission = false`.

### 15.4 Test all five configured scenarios

Use representative natural-language prompts for: 1. SCN1 -- Storm
Disruption 2. SCN2 -- Missed Therapy 3. SCN3 -- Device Failure 4. SCN4
-- Device Recall 5. SCN5 -- Firmware Update Campaign

For every test, verify the workflow ID and chain match the JSON
configuration. Do not only check that the endpoint returned HTTP 200.

The classifier is model-based. The actual intent string may vary among
the aliases supported by `INTENT_WORKFLOW_MAP`. The final workflow must
still be one of the configured scenario IDs.

### 15.5 Negative-path tests

Test at least: - empty input; - whitespace-only input; - ambiguous
request / low confidence; - request outside the five configured
workflows; - invalid/missing Gemini key in an isolated test
environment; - Gemini/provider unavailable; - malformed workflow JSON; -
missing agent-chain workflow; - agent ID absent from registry; - invalid
execution mode; - altered selected chain that should fail validation.

Do not damage the production configuration to run negative tests. Use a
test copy or isolated test environment.

### 15.6 Regression checks

After adding C1, rerun the existing backend test suite. Confirm the
existing API routes, authentication, database access, and workflows
continue to behave as before.

Also run the C1 tests from the original C1 source repository. The
standalone C1 project should remain a separate working baseline; the
backend integration should not require modifying that original project.

------------------------------------------------------------------------

## 16. Configuration maintenance

### 16.1 Adding or changing a workflow

A new scenario requires coordinated updates to: 1.
`care_compass_c1/config/workflows.json`; 2.
`care_compass_c1/config/agent_chains.json`; 3.
`care_compass_c1/config/agent_registry.json` if new agents are
referenced; 4. `care_compass_c1/routing/workflow_selector.py` to add
supported intent-to-workflow aliases; 5. tests covering workflow
selection, chain selection, validation, and end-to-end graph behavior.

The selector currently uses the Python `INTENT_WORKFLOW_MAP`. Adding an
intent only to the JSON `intents` array does not automatically update
that Python mapping.

### 16.2 Adding an agent

Before referencing a new agent in a chain: 1. Add its registry record
with `demo`, `agent_id`, `component`, `component_type`, and
`responsibility`. 2. Add the matching `(demo, agent_id)` reference to
the appropriate execution group. 3. Confirm the group mode is `parallel`
or `sequential`. 4. Confirm there are no duplicate agent references
within the same group. 5. Recalculate/verify `total_agents` through the
selector. 6. Run agent-chain and output-validation tests. 7. Confirm the
C2 team understands the agent input/output contract.

C1 only validates the registry/configuration reference. It does not
verify that a teammate's agent service is running or that its
implementation is complete.

### 16.3 Shared-service changes

Shared services are maintained in the top-level
`conditional_shared_services` object in `agent_chains.json`. Each
service requires: - a `demo`; - a `component`; - a non-empty
`invoke_when` list.

They remain separate from scenario execution groups. Any change to the
conditions must be reviewed with the C2 Supervisor design because C2 is
responsible for deciding whether a conditional service is invoked.

### 16.4 Configuration status

The uploaded `agent_chains.json` contains:

``` json
{
  "configuration_status": "PROPOSED_PENDING_TEAM_VALIDATION"
}
```

This is a configuration metadata value. It does not, by itself, mean
that C1's runtime validation failed. The runtime validation result is
reported separately under the routing output and routing decision
validation fields.

------------------------------------------------------------------------

## 17. Troubleshooting

  -------------------------------------------------------------------------------------
  Symptom                             Check
  ----------------------------------- -------------------------------------------------
  FastAPI fails during startup with   Set `GOOGLE_API_KEY` in the backend process
  `GOOGLE_API_KEY not found`          environment before importing the C1 package.

  `ModuleNotFoundError: app...` from  Convert C1 internal imports to
  integrated C1                       `care_compass_c1.*`; do not use the backend's
                                      `app` namespace for C1.

  C1 imports the wrong module         Check package layout and import prefixes; remove
                                      duplicate `app` package path manipulation.

  Gemini call fails                   Verify key, model availability, outbound network
                                      access, provider status, and installed
                                      `langchain-google-genai` compatibility.

  Confidence below threshold          C1 routes to clarification rather than selecting
                                      a workflow. Review prompt/input clarity and
                                      threshold configuration; do not simply force a
                                      workflow.

  No workflow selected                Inspect returned `intent` and compare it with
                                      `INTENT_WORKFLOW_MAP` in
                                      `care_compass_c1/routing/workflow_selector.py`.

  Workflow exists in JSON but         Confirm the classifier intent is present in the
  selector returns no match           Python intent map and maps to the correct
                                      workflow ID.

  Agent-chain selection fails         Check `agent_chains.json`, `agent_registry.json`,
                                      workflow ID, group modes, and agent
                                      `(demo, agent_id)` references.

  Validation fails                    Read `validation.validation_errors`; compare
                                      selected chain and intermediate output with the
                                      trusted JSON files.

  C1 says READY but no agents ran     This is expected. C1 prepares a C2 handoff; it
                                      does not execute agents.

  API hangs or blocks other requests  Confirm the synchronous `run_c1()` call is
                                      executed using `run_in_threadpool()`, and review
                                      provider latency/timeouts.

  Existing backend routes stop        Check that the backend's original `app/` package
  importing                           was not overwritten and its `app.*` imports were
                                      not globally renamed.
  -------------------------------------------------------------------------------------

------------------------------------------------------------------------

## 18. Deployment considerations

C1 can run inside the existing FastAPI process after namespace isolation
and dependency reconciliation. The same environment must provide the
Gemini API key and model configuration.

For container deployment: - copy the namespaced `care_compass_c1/`
package into the backend image; - install the reconciled backend
dependency set; - provide `GOOGLE_API_KEY` through the deployment secret
mechanism; - retain the existing FastAPI startup command and application
entry point; - do not copy the standalone C1 `.venv`; - include the
three JSON configuration files in the image; - verify that the runtime
user can read the configuration files; - use production worker/timeouts
appropriate for the LLM-backed endpoint; - ensure logs do not expose
credentials or sensitive request data.

The existing FastAPI backend remains the service that owns PostgreSQL,
authentication, API routing, and domain endpoints. C1 is a routing
module imported by that application; it is not a replacement for the
backend.

------------------------------------------------------------------------

## 19. C1 and C2 responsibility boundary

  ---------------------------------------------------------------------------------------
  Responsibility                                      C1 Router             C2 Supervisor
  ----------------------------------- ------------------------- -------------------------
  Understand the incoming                                   Yes      Receives C1's result
  natural-language request                                      

  Classify                                                  Yes                        No
  intent/domain/entities/confidence                             

  Select configured workflow                                Yes                        No

  Select configured agent chain                             Yes                        No

  Validate selected workflow and                            Yes      May validate handoff
  chain                                                                          contract

  Prepare structured routing decision                       Yes               Consumes it

  Execute agents                                             No                       Yes

  Run parallel execution groups                              No                       Yes

  Run sequential execution groups                            No                       Yes

  Manage execution state                                     No                       Yes

  Handle agent execution                                     No                       Yes
  retries/errors                                                

  Merge agent results                                        No                       Yes

  Decide/coordinate conditional             Supplies configured                       Yes
  service invocation during execution    definitions/conditions 

  Return consolidated execution                              No                       Yes
  result                                                        
  ---------------------------------------------------------------------------------------

The C1-to-C2 interface should use the `routing_decision` object as its
starting contract. C2 should reject a handoff that is not ready or does
not pass the agreed schema/validation. `handoff.ready` means routing is
ready to be received; `execution_permission` remains false in the C1
output and must not be treated as an authorization grant.

------------------------------------------------------------------------

## 20. Known implementation boundaries and items not supplied by C1

The inspected C1 code does not include: - a FastAPI application of its
own; - an HTTP route; - database access; - a C2 HTTP client or direct C2
invocation; - agent execution adapters; - agent-specific credentials; -
execution retry orchestration; - a persistent C1 request/decision
database table; - a dedicated production logging configuration; - a
pinned dependency lockfile.

Those responsibilities must be provided by the host FastAPI backend, the
C2 project, or a separately approved integration component. They should
not be described as already implemented in C1.

The current C1 source also uses a classifier intent map in Python. The
workflow JSON includes an `intents` field, but the selector does not
dynamically build its map from that field. Keep both sources
synchronized when adding intent aliases.

------------------------------------------------------------------------

## 21. Final integration contract

The FastAPI backend should call:

``` python
result = run_c1(user_input)
```

The adapter should then read:

``` python
route_outcome = result.get("route_outcome")
routing_decision = result.get("routing_decision") or {}
```

Before any downstream handoff, check all of the following:

``` python
is_ready = (
    route_outcome == "READY_FOR_C2"
    and routing_decision.get("status") == "READY_FOR_C2"
    and routing_decision.get("routing_ready") is True
    and routing_decision.get("handoff", {}).get("target") == "C2"
    and routing_decision.get("handoff", {}).get("ready") is True
    and routing_decision.get("execution_started") is False
    and routing_decision.get("handoff", {}).get(
        "execution_permission"
    ) is False
)
```

If `is_ready` is false, do not forward the request to C2. Return the
clarification, fallback, rejection, or error outcome to the caller.

If `is_ready` is true and C2 integration has been implemented and
enabled, pass the validated `routing_decision` to the C2 interface using
the exact schema agreed by both projects. C1 itself still does not
execute the chain.

------------------------------------------------------------------------

## 22. Source files referenced by this README

All C1 implementation references in this README map to the following
files in the inspected source archive:

  -------------------------------------------------------------------------------
  Source file                                 Main implementation
  ------------------------------------------- -----------------------------------
  `app/main.py`                               `run_c1()`, terminal demonstration,
                                              display helpers.

  `app/classification/intent_classifier.py`   Gemini structured-output classifier
                                              creation.

  `app/classification/prompts.py`             Classification prompt.

  `app/classification/schemas.py`             `ClassificationResult`.

  `app/config/settings.py`                    Environment variables and
                                              confidence threshold.

  `app/config/workflows.json`                 Five scenario workflow definitions
                                              and resource metadata.

  `app/config/agent_chains.json`              Scenario execution groups and
                                              conditional shared services.

  `app/config/agent_registry.json`            Agent metadata registry, future
                                              scope, orchestration component
                                              descriptions.

  `app/graph/state.py`                        `C1State`.

  `app/graph/nodes.py`                        Classification, workflow selection,
                                              chain selection, validation,
                                              routing-decision nodes.

  `app/graph/workflow.py`                     LangGraph StateGraph construction
                                              and compiled `c1_app`.

  `app/routing/workflow_selector.py`          `INTENT_WORKFLOW_MAP`,
                                              `load_workflows()`,
                                              `select_workflow()`.

  `app/routing/agent_selector.py`             Registry/config loading,
                                              validation, `select_agent_chain()`,
                                              workflow listing.

  `app/routing/routing_decision.py`           Structured decision construction
                                              and chain validation.

  `app/validation/agent_chain_validator.py`   Selected-chain comparison against
                                              trusted configuration.

  `app/validation/output_validator.py`        Complete routing-output validation.
  -------------------------------------------------------------------------------

------------------------------------------------------------------------

**End of README**
