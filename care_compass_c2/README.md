# Care Compass — C2 Supervisor

**Component:** C2 Supervisor  
**Orchestration framework:** LangGraph  
**Input owner:** C1 Router  
**Execution owner:** C2 Supervisor  
**Current agent implementation:** Mock agents  
**Supported handoff format:** JSON  
**Project directory:** `care_compass_c2`

---

## 1. Purpose and responsibility

C2 Supervisor is the execution-orchestration component between the C1 Router and Care Compass specialist agents.

C1 analyses the incoming Care Compass request, selects a configured workflow, chooses the specialist-agent chain, arranges the agents into execution groups, validates that routing decision and prepares a handoff. C1 does not execute the selected agents and must not authorize their execution.

C2 receives the routing decision produced by C1. It independently validates the handoff, initializes its execution state, applies its own execution-authorization gate, creates an execution plan, dispatches the selected agents through the configured execution groups, manages retry/recovery, aggregates the results and returns a structured execution envelope.

The main responsibility boundary is:

| Component | Responsibility |
|---|---|
| C1 Router | Understands the request, selects the workflow and agent chain, validates routing and prepares the C2 handoff. |
| C2 Supervisor | Validates the C1 handoff, authorizes execution within its current configured policy, plans and orchestrates agent execution, handles group dependencies and retries, and aggregates results. |
| Specialist agents | Perform the domain-specific work assigned to them and return structured results. |
| FastAPI backend | Exposes HTTP endpoints, authenticates callers, applies application-level authorization, invokes C1/C2, handles persistence and maps results to API responses. |

C2 does not replace C1, does not perform the original natural-language routing decision, and does not own the host backend's HTTP authentication or patient/device access-control implementation.

### 1.1 Current implementation boundary

The checked-in C2 implementation currently uses mock agents. The mock agents exercise the registry, input contract, execution dispatch, result structure, group orchestration and aggregation paths. A successful mock execution is **not** evidence that the corresponding real specialist agent has performed its business operation.

The current authorization gate is explicitly development-oriented: it authorizes the configured mock-agent execution only when mock execution is enabled and the C1 handoff satisfies the required conditions. Production authorization must be connected to the approved application/policy service before real operational actions are enabled.

The code currently includes retry/recovery handling in the execution-group manager. The manager retries only failed results that explicitly mark themselves `retryable: true`, and it observes the configured retry limit. The project settings default `MAX_RETRIES` to `2`; the Stage 6 retry tests and earlier development agreement exercised one retry in their controlled test configuration. Set the production value deliberately rather than assuming the test value is the runtime default.

---

## 2. Project structure

The source project is organized as follows:

```text
care_compass_c2/
|
|-- .env
|-- .gitignore
|-- README.md
|-- requirements.txt
|
|-- app/
|   |-- main.py
|   |
|   |-- agents/
|   |   |-- __init__.py
|   |   |-- mock_agent.py
|   |   `-- registry.py
|   |
|   |-- config/
|   |   |-- agent_registry.json
|   |   `-- settings.py
|   |
|   |-- execution/
|   |   `-- (reserved for execution-related extensions)
|   |
|   |-- graph/
|   |   |-- nodes.py
|   |   |-- state.py
|   |   `-- workflow.py
|   |
|   |-- models/
|   |   `-- schemas.py
|   |
|   `-- supervisor/
|       |-- execution_group_manager.py
|       |-- execution_planner.py
|       |-- handoff_validator.py
|       |-- parallel_executor.py
|       `-- sequential_executor.py
|
|-- input/
|   |-- c1_handoff.json
|   `-- (scenario handoff backups used during development)
|
|-- output/
|   |-- handoff_validation.json
|   `-- s6_integration/
|       |-- SCN1_c2_result.json
|       |-- SCN2_c2_result.json
|       |-- SCN3_c2_result.json
|       |-- SCN4_c2_result.json
|       `-- SCN5_c2_result.json
|
`-- tests/
    |-- test_agent_registry.py
    |-- test_execution_group_manager.py
    |-- test_handoff_validator.py
    |-- test_mock_agent.py
    |-- test_parallel_executor.py
    |-- test_retry_output_verification.py
    |-- test_sequential_executor.py
    `-- test_supervisor_graph.py
```

### 2.1 File responsibilities

| File | Responsibility |
|---|---|
| `app/main.py` | Command-line entry point. Loads the C1 JSON file, validates it, invokes the LangGraph graph, builds the outer C2 result and saves it to a JSON file. |
| `app/graph/state.py` | Defines the `C2SupervisorState` TypedDict used to pass state between LangGraph nodes. |
| `app/graph/workflow.py` | Builds and compiles the LangGraph Supervisor workflow and defines the authorization conditional router. |
| `app/graph/nodes.py` | Implements state initialization, authorization, planning, execution-group management and result aggregation nodes. |
| `app/models/schemas.py` | Defines Pydantic models for the C1 handoff and its nested workflow, classification, agent-chain, group, validation and handoff objects. |
| `app/supervisor/handoff_validator.py` | Independently validates the C1 handoff before it enters the graph. |
| `app/supervisor/execution_planner.py` | Converts the validated C1 agent chain into C2's execution-plan structure. |
| `app/supervisor/execution_group_manager.py` | Executes groups in order, dispatches each group by execution mode, applies retry/recovery and stops downstream groups after a group failure. |
| `app/supervisor/parallel_executor.py` | Resolves and executes all agents in a parallel group using a thread pool and preserves configured result order. |
| `app/supervisor/sequential_executor.py` | Executes agents one at a time, makes prior successful agent outputs available to later agents and stops at the first failure. |
| `app/agents/registry.py` | Loads agent definitions and resolves executable agents or shared services by `(demo, agent_id)`. |
| `app/agents/mock_agent.py` | Provides the current mock agent, context, structured result and factory. |
| `app/config/agent_registry.json` | Registry of configured Care Compass agent definitions. |
| `app/config/settings.py` | Loads environment settings such as mock execution, parallel execution, retry limit, timeout and log level. |
| `requirements.txt` | Declares LangGraph, Pydantic, python-dotenv and pytest dependencies. |
| `input/c1_handoff.json` | Default local JSON input used by the command-line runner. |
| `output/handoff_validation.json` | Default local output file written by the command-line runner. |
| `tests/` | Automated tests for validation, registry, mock agent, executors, retry/recovery and graph flow. |

The `__pycache__` directories and virtual environment are runtime-generated and are not part of the application design.

---

## 3. Dependencies and environment setup

### 3.1 Python and packages

The development project was run with Python 3.13. The dependency declarations are:

```text
langgraph>=1.0,<2.0
pydantic>=2.0,<3.0
python-dotenv>=1.0,<2.0
pytest>=8.0,<10.0
```

Install the dependencies from the project root:

```bat
python -m venv .venv
.venv\Scripts\activate
python -m pip install --upgrade pip
pip install -r requirements.txt
```

For PowerShell, activate the environment with:

```powershell
.\.venv\Scripts\Activate.ps1
```

### 3.2 Environment configuration

The settings module reads `.env` from the process working directory using `python-dotenv`.

Example development `.env`:

```dotenv
APP_NAME=Care Compass C2 Supervisor
APP_ENV=development
DEBUG=true

MAX_RETRIES=2
AGENT_EXECUTION_TIMEOUT=60

ENABLE_PARALLEL_EXECUTION=true
ENABLE_MOCK_AGENTS=true

LOG_LEVEL=INFO
```

| Variable | Default in code | Meaning |
|---|---:|---|
| `APP_NAME` | `Care Compass C2 Supervisor` | Application/logging identity. |
| `APP_ENV` | `development` | Environment label. |
| `DEBUG` | `true` | Debug setting available to the application. |
| `MAX_RETRIES` | `2` | Maximum retry attempts applied by the execution-group manager. |
| `AGENT_EXECUTION_TIMEOUT` | `60` | Timeout setting declared in configuration. The current executor implementation must be checked before treating this as an enforced per-agent timeout. |
| `ENABLE_PARALLEL_EXECUTION` | `true` | Enables/disables parallel-group execution. |
| `ENABLE_MOCK_AGENTS` | `true` | Enables the current mock-agent authorization path. |
| `LOG_LEVEL` | `INFO` | Python logging level. |

Do not commit production secrets or environment-specific credentials to source control. The current C2 mock implementation does not require a model API key.

### 3.3 Run the existing command-line application

From the `care_compass_c2` directory:

```bat
python -m app.main
```

The default input is:

```text
input/c1_handoff.json
```

The default output is:

```text
output/handoff_validation.json
```

To specify paths:

```bat
python -m app.main --input input/c1_handoff.json --output output/my_c2_result.json
```

The CLI is a local file-based runner. It is not itself an HTTP server and does not define a FastAPI route.

---

## 4. C1-to-C2 handoff contract

C2 accepts the **routing decision object** generated by C1, not the entire C1 internal state and not a natural-language prompt that C2 must classify again.

At the outer level, the handoff must identify C1 as the source, indicate that routing is ready, identify the selected workflow and include the selected agent chain.

### 4.1 Required top-level fields

The `C1HandoffSchema` requires:

| Field | Type | Purpose |
|---|---|---|
| `decision_id` | string | Unique identifier for the routing decision. |
| `request_id` | string | Identifier of the original request. |
| `created_at` | string | C1 handoff creation timestamp. |
| `router` | string | Must be `C1`. |
| `status` | string | Must be `READY_FOR_C2`. |
| `routing_ready` | boolean | Must be `true`. |
| `execution_started` | boolean | Must be `false`; C1 must not execute agents. |
| `workflow` | object | Selected workflow metadata. |
| `classification` | object | C1 classification metadata. |
| `agent_chain` | object | Ordered execution groups and agent references. |
| `validation` | object | C1 validation result. |
| `handoff` | object | Target and handoff readiness/permission fields. |

The Pydantic base model allows additional fields (`extra="allow"`) to support forward-compatible C1 metadata. That does not mean required C2 fields can be omitted.

### 4.2 Workflow object

Required:

```json
{
  "workflow_id": "SCN3"
}
```

Optional supported metadata includes `workflow_name`, `workflow_demo` and `description`.

### 4.3 Classification object

The classification object may contain `intent`, `domain`, `entities` and `confidence`. These fields preserve the classification context selected by C1. C2 does not reclassify the request.

### 4.4 Agent-chain object

The agent chain contains:

- `total_agents`: declared number of agents.
- `execution_groups`: non-empty list of execution groups.

Each group contains:

- `group_id`: unique group identifier.
- `mode`: either `parallel` or `sequential`.
- `agents`: non-empty list of agent definitions.

Each agent contains:

- `demo`
- `agent_id`
- `component`
- `component_type`
- `responsibility`

The `demo` plus `agent_id` pair is the registry lookup identity. The component name and responsibility are descriptive metadata; the registry is used to resolve the executable definition.

### 4.5 Validation and handoff objects

C1 validation must report:

```json
{
  "validation_status": "SUCCESS",
  "validation_errors": []
}
```

The handoff object must target C2 and be ready, while leaving execution authorization to C2:

```json
{
  "target": "C2",
  "ready": true,
  "execution_permission": false
}
```

### 4.6 Illustrative handoff shape

The following is a structural example, not a replacement for the actual C1-generated payload:

```json
{
  "decision_id": "decision-uuid",
  "request_id": "request-uuid",
  "created_at": "2026-12-10T10:00:00+00:00",
  "router": "C1",
  "status": "READY_FOR_C2",
  "routing_ready": true,
  "execution_started": false,
  "workflow": {
    "workflow_id": "SCN3",
    "workflow_name": "Device Failure",
    "workflow_demo": "DEVICE",
    "description": "Analyze device identity, health and failure risk."
  },
  "classification": {
    "intent": "investigate_device_failure",
    "domain": "device_management",
    "entities": {
      "device_type": "hospital device"
    },
    "confidence": 0.95
  },
  "agent_chain": {
    "total_agents": 2,
    "execution_groups": [
      {
        "group_id": "SCN3_G1",
        "mode": "parallel",
        "agents": [
          {
            "demo": "DEVICE",
            "agent_id": "M1",
            "component": "Asset Identity Agent",
            "component_type": "Function",
            "responsibility": "Resolve the device asset identity."
          },
          {
            "demo": "DEVICE",
            "agent_id": "M2",
            "component": "Alarm and Health Agent",
            "component_type": "Function",
            "responsibility": "Evaluate device condition and alarms."
          }
        ]
      }
    ]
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

Use the actual C1 payload and actual configured agent IDs in integration. Do not hardcode the illustrative two-agent example as a production workflow.

---

## 5. Handoff validation

The public validation function is:

```python
from app.supervisor.handoff_validator import validate_c1_handoff
```

Call:

```python
validated_handoff = validate_c1_handoff(payload)
```

The function returns a `C1HandoffSchema` Pydantic model. Invalid input raises `HandoffValidationError`.

### 5.1 Checks performed

The validator checks:

1. The input is a Python dictionary representing a JSON object.
2. The payload satisfies the required Pydantic schema.
3. `router` equals `C1`.
4. `handoff.target` equals `C2`.
5. `status` equals `READY_FOR_C2`.
6. `routing_ready` is `true`.
7. `handoff.ready` is `true`.
8. `validation.validation_status` equals `SUCCESS`.
9. `validation.validation_errors` is empty.
10. `execution_started` is `false`.
11. `handoff.execution_permission` is `false`.
12. At least one execution group exists.
13. The actual number of agents across groups equals `agent_chain.total_agents`.
14. Group IDs are unique.

The schema also constrains group mode to `parallel` or `sequential`, and each group must contain at least one agent.

### 5.2 Rejection behaviour

A failed validation must stop the request before the LangGraph graph is invoked. The CLI converts validation errors into:

```json
{
  "c2_status": "HANDOFF_REJECTED",
  "execution_authorized": false,
  "execution_status": "NOT_STARTED",
  "message": "..."
}
```

A FastAPI host should map invalid handoff data to an appropriate client error response (normally HTTP 422 or 400, according to the host API convention). It must not invoke the graph after a validation failure.

---

## 6. Agent registry

The registry is loaded from:

```text
app/config/agent_registry.json
```

The registry stores each agent's:

- `demo`
- `agent_id`
- `component`
- `component_type`
- `responsibility`

The registry key is the normalized pair:

```text
(DEMO, agent_id)
```

The registry rejects malformed entries and duplicate keys. The registry exposes resolution methods for:

```python
agent_registry.resolve(demo, agent_id)
agent_registry.resolve_execution_agent(demo, agent_id)
agent_registry.resolve_shared_service(demo, agent_id)
```

The execution-specific resolver ensures that the selected definition is an executable agent. The current executable component types are `Function` and `AI Agent`. Shared services are represented separately and must not be dispatched as ordinary executable agents.

### 6.1 Adding or changing a registered agent

When a new specialist agent is introduced:

1. Agree the canonical `demo` and `agent_id` with the C1 workflow configuration and the agent owner.
2. Add or update its definition in `agent_registry.json`.
3. Ensure the matching C1 workflow uses the same `demo` and `agent_id`.
4. Ensure the agent is registered as an executable type if it is intended to run in an execution group.
5. Implement an adapter/factory that resolves this registry entry to the real agent implementation.
6. Test registry resolution and execution with the exact C1 handoff.
7. Confirm that the returned result follows the C2 result contract.

Do not change an agent ID in only one repository. C1 configuration, C2 registry and the actual agent adapter must agree.

---

## 7. Mock agent contract and real-agent replacement

### 7.1 Current mock implementation

`app/agents/mock_agent.py` defines:

- `MockAgentContext`
- `MockAgentResult`
- `MockAgent`
- `MockAgentFactory`

The context carries:

| Field | Meaning |
|---|---|
| `request_id` | Original request identifier. |
| `decision_id` | C1 routing-decision identifier. |
| `workflow_id` | Selected workflow identifier. |
| `demo` | Agent domain/demo identifier. |
| `input_data` | Dictionary supplied to the agent. |

The mock result includes:

| Field | Meaning |
|---|---|
| `execution_id` | Unique execution identifier. |
| `demo` / `agent_id` | Executed agent identity. |
| `agent_name` | Registry component name. |
| `status` | `SUCCESS` or `FAILED`. |
| `mock_execution` | `true` for the current mock implementation. |
| `started_at` / `completed_at` | UTC timestamps. |
| `input_data` | Input received by the mock. |
| `output` | Structured result object. |
| `error` | Error details when execution fails. |
| `retryable` | Whether C2 may retry the failed execution. |

The mock output deliberately identifies itself as simulated. It returns a message, responsibility, `simulated: true`, received input keys and the request/decision/workflow IDs.

### 7.2 Required real-agent adapter behaviour

The actual specialist agents may have different internal interfaces. C2 should not need to know those internal details. Integrate them through a stable adapter/factory boundary.

A real-agent adapter should:

1. Resolve the requested `(demo, agent_id)` to the correct specialist implementation.
2. Receive the C2 context, including request, decision and workflow identifiers.
3. Receive the handoff and dependency outputs required by that agent.
4. Invoke the real agent using its documented interface.
5. Convert its response to the standardized C2 result dictionary.
6. Include a unique `execution_id`.
7. Include the canonical `demo`, `agent_id` and `agent_name`.
8. Return a normalized `status`.
9. Preserve timestamps and error details.
10. Set `mock_execution` to `false` only when the real implementation actually ran.
11. Set `retryable` to `true` only for errors that are safe and meaningful to retry.
12. Avoid returning secrets, credentials or unrestricted patient/device records in logs.

Do not simply replace the mock output with arbitrary specialist output. The result envelope is consumed by the group manager and result aggregator and should remain stable.

### 7.3 Suggested adapter result shape

```json
{
  "execution_id": "unique-execution-id",
  "demo": "DEVICE",
  "agent_id": "M1",
  "agent_name": "Asset Identity Agent",
  "status": "SUCCESS",
  "mock_execution": false,
  "started_at": "2026-12-10T10:00:00+00:00",
  "completed_at": "2026-12-10T10:00:01+00:00",
  "input_data": {},
  "output": {
    "asset_id": "asset-reference",
    "device_status": "ACTIVE"
  },
  "error": null,
  "retryable": false
}
```

This example illustrates the envelope only. The domain-specific `output` schema must be agreed with the specialist-agent owner and downstream consumers.

### 7.4 Integration rule

Keep the orchestration contract independent from the specialist implementation. The real-agent integration should happen behind the agent resolution/execution layer used by the parallel and sequential executors. Do not put specialist business logic inside LangGraph nodes or inside FastAPI route functions.

---

## 8. LangGraph state and workflow

### 8.1 State definition

`app/graph/state.py` defines `C2SupervisorState`, a `TypedDict` with optional fields (`total=False`).

The state contains:

| State field | Purpose |
|---|---|
| `handoff` | Validated C1 handoff as a JSON-compatible dictionary. |
| `request_id` | Request identity. |
| `decision_id` | C1 decision identity. |
| `workflow_id` | Selected workflow identity. |
| `supervisor_status` | Current high-level C2 state. |
| `current_node` | Last/current graph node name. |
| `authorization_checked` | Whether the authorization gate ran. |
| `execution_authorized` | C2 authorization decision. |
| `authorization_reason` | Explanation for the decision. |
| `execution_plan` | C2 execution plan. |
| `total_agents` / `total_groups` | Planned counts. |
| `execution_status` | Execution status. |
| `execution_result` | Group-manager result. |
| `aggregated_result` | Flattened and consolidated result. |
| `errors` | Collected errors. |
| `final_status` | Final C2 graph outcome. |

### 8.2 Graph nodes

`app/graph/nodes.py` implements the following nodes.

#### A. `initialize_state_node`

- Validates the incoming handoff against `C1HandoffSchema`.
- Copies request, decision and workflow identifiers into the graph state.
- Initializes supervisor status to `INITIALIZED`.
- Marks authorization as not yet checked and not yet granted.
- Initializes empty plan/result/error structures.
- Copies the declared agent and group counts.

#### B. `authorization_gate_node`

This is the C2-owned gate. It does not trust C1 to authorize execution.

The current mock-development gate grants authorization only if:

- mock agents are enabled;
- C1 routing is ready;
- the handoff is ready;
- C1 has not started execution; and
- C1 has not set execution permission.

If any condition fails, the node returns `execution_authorized: false`, sets the supervisor state to `BLOCKED` and records the reason. The graph's conditional router ends the graph for a blocked request.

**Production requirement:** Replace/extend this development authorization path with the approved authorization/policy service before enabling real specialist-agent actions. The host backend must still enforce authentication and access control independently.

#### C. `execution_planner_node`

- Refuses to plan if C2 authorization is absent.
- Converts the validated C1 agent chain into a C2 plan.
- Numbers groups in their original order.
- Carries group IDs, execution modes and agent metadata forward.
- Initializes group and agent statuses as `PENDING`.
- Sets `plan_status` to `READY`.

#### D. `execution_group_manager_node`

- Refuses to execute without C2 authorization.
- Requires a non-empty execution plan.
- Calls the `ExecutionGroupManager`.
- Supplies the C1 handoff as initial agent input.
- Stores the group-level execution result and execution status.
- Converts manager exceptions into a structured failed execution result.

#### E. `result_aggregation_node`

- Iterates through group results.
- Flattens agent results while retaining group identity and execution mode.
- Calculates total, successful, failed and skipped agent counts.
- Retains group results and execution order.
- Carries request, decision and workflow IDs into the aggregated result.
- Marks the final graph status `EXECUTION_COMPLETED` only when execution status is `SUCCESS`; otherwise it returns `EXECUTION_FAILED`.

### 8.3 Graph topology

The compiled graph is exposed as:

```python
from app.graph.workflow import supervisor_graph
```

The graph topology is:

```text
START
  |
  v
initialize_state
  |
  v
authorization_gate
  |
  +---- authorized ----> execution_planner
  |                            |
  |                            v
  |                    execution_group_manager
  |                            |
  |                            v
  |                     result_aggregation
  |                            |
  |                            v
  |                           END
  |
  +---- blocked ----------------> END
```

`authorization_router()` returns `authorized` or `blocked` based on `execution_authorized`.

### 8.4 Invoke the graph

The graph expects a state dictionary containing the validated handoff:

```python
graph_result = supervisor_graph.invoke({
    "handoff": validated_handoff.model_dump(mode="json")
})
```

The graph returns the final state dictionary. The CLI wraps selected state fields into the external C2 response envelope. A FastAPI integration should use the same public graph and validation sequence, then build the same response envelope.

---

## 9. Execution planning

The planner function is:

```python
from app.supervisor.execution_planner import build_execution_plan
```

It accepts a `C1HandoffSchema` object and returns a dictionary.

The plan contains:

```json
{
  "request_id": "request-id",
  "workflow_id": "SCN3",
  "workflow_name": "Device Failure",
  "total_agents": 6,
  "total_groups": 3,
  "execution_groups": [],
  "plan_status": "READY"
}
```

Each group includes:

- `group_number`
- `group_id`
- `execution_mode`
- `agents`
- `group_status`

Each agent includes:

- `agent_id`
- `demo`
- `component`
- `component_type`
- `responsibility`
- `execution_status`

The planner preserves C1's group order and execution mode. C2 does not independently reorder agents or invent a new workflow chain.

### 9.1 Group dependency rule

Groups are executed in the order supplied by the C1 handoff. The next group receives the accumulated results from earlier groups as `previous_group_results`.

If a group fails after retry/recovery, later groups are marked `SKIPPED`. This protects downstream groups from executing when their prerequisite group did not complete successfully.

---

## 10. Parallel execution

The parallel executor is implemented in:

```text
app/supervisor/parallel_executor.py
```

For a parallel group, it:

1. Validates the group object and group ID.
2. Confirms that its mode is `parallel`.
3. Confirms that the agent list is non-empty.
4. Checks `ENABLE_PARALLEL_EXECUTION`.
5. Resolves every agent in the registry before starting any execution.
6. Creates a base input dictionary.
7. Submits the agents to a `ThreadPoolExecutor`.
8. Collects each future's result.
9. Converts execution exceptions into failed agent results.
10. Preserves the original configured order in the returned result list.
11. Calculates successful and failed counts.
12. Returns a structured `ParallelExecutionResult`.

Resolving every agent before execution avoids starting only part of a group when a later agent reference is invalid.

Parallel agents receive the group's shared input context. They do not receive each other's outputs during that same parallel group because the agents are intended to run concurrently. Outputs become available to later groups through `previous_group_results`.

The current implementation uses threads. Before using real agents, confirm that their libraries and external services are safe for concurrent invocation and that the configured worker count is appropriate for the deployment.

---

## 11. Sequential execution

The sequential executor is implemented in:

```text
app/supervisor/sequential_executor.py
```

For a sequential group, it:

1. Validates the group, ID, mode and agent list.
2. Validates the initial input.
3. Resolves every agent before execution begins.
4. Executes agents in their configured order.
5. Passes successful earlier outputs to later agents in `previous_agent_results`.
6. Stops when an agent returns a failure.
7. Records the failed agent in `stopped_at`.
8. Returns the results and execution order.

A sequential agent receives the original group input plus the previous successful agent outputs. This is the mechanism for passing dependencies forward inside a sequential group.

If an agent fails, subsequent agents in that group are not run during that failed attempt. The execution-group manager may retry the failed agent when it is explicitly retryable. If it recovers, the manager resumes the remaining tail of the sequential group.

---

## 12. Execution-group manager and retry/recovery

The group manager is implemented in:

```text
app/supervisor/execution_group_manager.py
```

It is responsible for ordered group execution and retry/recovery.

### 12.1 Plan validation

Before running groups, the manager validates:

- the plan is a dictionary;
- `plan_status` is `READY`;
- the group list is non-empty;
- every group is a dictionary;
- every group has a non-empty unique ID;
- every group mode is `parallel` or `sequential`; and
- every group has a non-empty agent list.

### 12.2 Group execution

The manager iterates through groups in order. For each group:

- It builds group input from the initial handoff and prior group results.
- It calls the parallel or sequential executor according to the plan.
- It evaluates failed agent results for retry.
- It calculates group success/failure.
- It records the group's agent results and execution order.
- It updates the plan's group and agent execution statuses.

If a group fails, the manager marks subsequent groups `SKIPPED` rather than executing them.

### 12.3 Retry eligibility

A failed agent is eligible for retry only when its result explicitly contains:

```json
{
  "status": "FAILED",
  "retryable": true
}
```

A failure without `retryable: true` is not retried.

The manager uses `max_retries` to limit retry attempts. The default setting comes from `settings.max_retries`, whose default environment value is `2`. Configure this intentionally. For a one-retry policy, set:

```dotenv
MAX_RETRIES=1
```

A retry should be used only when the operation is safe to repeat. For agents that create work orders, send notifications, update records or trigger external actions, use idempotency keys and/or an explicit operation-status check before retrying. Do not mark an uncertain external side effect as retryable.

### 12.4 No rerun of successful agents

The retry logic targets the failed agent result. Agents already recorded as successful are retained and are not deliberately re-executed as part of retrying that failed result.

### 12.5 Sequential recovery

For a sequential group:

1. The sequential executor stops at the first failed agent.
2. The manager checks whether that failed agent is retryable.
3. If retry succeeds, the manager identifies the remaining agents after the recovered agent.
4. It resumes the remaining sequence, passing the successful results forward.
5. If retry does not recover the failed agent, the group remains failed.
6. A failed group causes downstream groups to be skipped.

### 12.6 Retry history

The manager attaches `attempt_history` to the retried agent result. This records attempt number, status and error information so that the caller can inspect the recovery path.

### 12.7 Operational caution

The current `AGENT_EXECUTION_TIMEOUT` setting is declared in configuration. Do not assume it automatically cancels a running thread or guarantees a hard execution deadline unless timeout enforcement is implemented in the concrete agent adapter/executor. Production integrations should implement bounded network timeouts, cancellation where supported, idempotency and durable execution tracking.

---

## 13. C2 output contract

The CLI's `process_handoff()` function returns the C2 outer result and writes it to the requested output path.

The normal response envelope contains:

| Field | Meaning |
|---|---|
| `c2_status` | Overall C2 status, normally `EXECUTION_COMPLETED` or `EXECUTION_FAILED`. |
| `execution_authorized` | C2 authorization decision. |
| `authorization_reason` | Explanation for authorization. |
| `execution_status` | Aggregated execution status, such as `SUCCESS` or `FAILED`. |
| `request_id` | Original request identifier. |
| `decision_id` | C1 decision identifier. |
| `workflow_id` | Selected workflow identifier. |
| `total_agents` | Number of agents in the plan. |
| `total_groups` | Number of execution groups. |
| `execution_plan` | C2 plan, including group and agent statuses. |
| `execution_result` | Group manager output. |
| `aggregated_result` | Consolidated group and agent outputs. |
| `errors` | Collected errors. |

A successful mock run may look like this at the outer level:

```json
{
  "c2_status": "EXECUTION_COMPLETED",
  "execution_authorized": true,
  "authorization_reason": "C2 development authorization granted for the validated mock-agent execution plan.",
  "execution_status": "SUCCESS",
  "request_id": "request-id",
  "decision_id": "decision-id",
  "workflow_id": "SCN3",
  "total_agents": 6,
  "total_groups": 3,
  "execution_plan": {},
  "execution_result": {},
  "aggregated_result": {},
  "errors": []
}
```

The nested objects are intentionally omitted from this short illustration. The actual output includes the full execution plan, group results and agent results.

### 13.1 Agent result provenance

The `mock_execution` flag is important. Downstream components must preserve it. A downstream service must not present mock output as verified operational data.

### 13.2 Error envelopes

The CLI uses these top-level failure forms:

- `HANDOFF_REJECTED`: handoff validation, input-file or JSON validation failure.
- `INTERNAL_ERROR`: unexpected exception in C2 processing.
- `AUTHORIZATION_BLOCKED`: graph-level authorization did not permit execution.
- `EXECUTION_FAILED`: execution did not complete successfully.

The exact available fields differ between early validation errors and graph results. FastAPI code should normalize these to the host API's standard error schema without discarding the C2 status or diagnostic message.

---

## 14. FastAPI backend integration

This section describes how to integrate the existing C2 graph into the team's existing FastAPI backend.

**Important:** The current C2 repository is a Python application with a CLI entry point. It does not currently define a FastAPI application or HTTP route. The FastAPI route and service below are host-backend integration code. They call the existing C2 validator and compiled LangGraph graph; they are not claimed to be files already present in `care_compass_c2`.

### 14.1 Recommended integration boundary

Do not put the entire C2 implementation inside a FastAPI endpoint function. Keep the route thin and put orchestration in a service module.

Recommended host-backend structure:

```text
existing_fastapi_backend/
|
`-- app/
    |-- main.py
    |
    |-- api/
    |   `-- routes/
    |       `-- care_compass.py
    |
    |-- schemas/
    |   `-- c2.py
    |
    `-- services/
        `-- c2_service.py
```

The names can be adapted to the existing backend conventions. Do not create a second FastAPI application if the backend already has one.

### 14.2 Package/import arrangement

The C2 source uses imports beginning with `app.`:

```python
from app.graph.workflow import supervisor_graph
from app.supervisor.handoff_validator import validate_c1_handoff
```

This is suitable when C2 is run as its own Python project with its root on `PYTHONPATH`.

If C2 is copied into a backend that already has an `app` package, the two packages may collide. Do not blindly copy C2's `app` directory over the backend's `app` directory. Choose one of these arrangements:

**Option A — Separate C2 service/process (strong isolation):**

- Deploy C2 as a separate internal service.
- The FastAPI backend sends the C1 handoff to the internal C2 endpoint.
- C2 validates, executes and returns its result.
- Protect the internal endpoint with service authentication and network policy.
- This avoids Python package-name collisions and isolates dependencies.

**Option B — Install C2 as a uniquely named Python package:**

- Convert/rename the C2 package to a unique import root such as `care_compass_c2`.
- Update all internal imports consistently.
- Package and install it into the backend environment.
- Test the installed package rather than relying on the current working directory.
- This requires a deliberate packaging change and is not part of the current standalone source.

**Option C — Same repository, separate namespace:**

- Place the C2 package under a unique namespace directory.
- Update imports consistently and ensure the package root is unambiguous.
- Do not retain two competing top-level packages named `app`.

For a backend with an existing `app` package, Option A is the least invasive integration. Option B is suitable when the team wants in-process calls and can maintain a packaged C2 library.

### 14.3 C2 service function — in-process integration example

The following is a host-backend service example for the case where C2 has been installed under an importable, collision-free package name. If the standalone C2 project remains under its current root, the same function can live in that project and be called by a separate service/API process.

Create the service in the host backend, for example:

`app/services/c2_service.py`

```python
from typing import Any

from app.graph.workflow import supervisor_graph
from app.supervisor.handoff_validator import (
    validate_c1_handoff,
    HandoffValidationError,
)


class C2ServiceError(Exception):
    """Raised when C2 cannot process a C1 handoff."""


def execute_c1_handoff(c1_handoff: dict[str, Any]) -> dict[str, Any]:
    """
    Validate a C1 routing decision, invoke the C2 LangGraph
    Supervisor and return the same outer result contract used
    by the C2 command-line application.

    This function does not read or write JSON files.
    """

    try:
        validated_handoff = validate_c1_handoff(c1_handoff)

        initial_state = {
            "handoff": validated_handoff.model_dump(mode="json")
        }

        graph_result = supervisor_graph.invoke(initial_state)

        return {
            "c2_status": graph_result.get("final_status", "UNKNOWN"),
            "execution_authorized": graph_result.get(
                "execution_authorized", False
            ),
            "authorization_reason": graph_result.get(
                "authorization_reason", ""
            ),
            "execution_status": graph_result.get(
                "execution_status", "NOT_STARTED"
            ),
            "request_id": graph_result.get("request_id"),
            "decision_id": graph_result.get("decision_id"),
            "workflow_id": graph_result.get("workflow_id"),
            "total_agents": graph_result.get("total_agents", 0),
            "total_groups": graph_result.get("total_groups", 0),
            "execution_plan": graph_result.get("execution_plan", {}),
            "execution_result": graph_result.get("execution_result", {}),
            "aggregated_result": graph_result.get("aggregated_result", {}),
            "errors": graph_result.get("errors", []),
        }

    except HandoffValidationError:
        raise

    except Exception as exc:
        # Log the original exception in the host application.
        # Do not expose stack traces or secrets in the HTTP response.
        raise C2ServiceError(
            "C2 encountered an unexpected processing error."
        ) from exc
```

**Import note:** The imports above are exactly correct for the standalone C2 package when its project root is the active import root. In a backend that already owns the top-level `app` package, replace these imports only after C2 has been installed under a unique package namespace or isolated in a separate service. The code should not be pasted into an existing `app` package while leaving the package collision unresolved.

### 14.4 Request and response schemas

The backend can accept the C1 routing decision as a JSON object. A flexible wrapper is useful because the detailed handoff is validated by C2's own Pydantic schema.

Example host schema file:

`app/schemas/c2.py`

```python
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class C2ExecutionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    c1_handoff: dict[str, Any] = Field(
        ...,
        description="Validated C1 routing decision intended for C2.",
    )


class C2ExecutionResponse(BaseModel):
    c2_status: str
    execution_authorized: bool
    authorization_reason: str | None = None
    execution_status: str
    request_id: str | None = None
    decision_id: str | None = None
    workflow_id: str | None = None
    total_agents: int = 0
    total_groups: int = 0
    execution_plan: dict[str, Any] = Field(default_factory=dict)
    execution_result: dict[str, Any] = Field(default_factory=dict)
    aggregated_result: dict[str, Any] = Field(default_factory=dict)
    errors: list[str] = Field(default_factory=list)
    message: str | None = None
```

The request wrapper is a backend API design choice. The inner `c1_handoff` must still follow the actual C1 contract described in Section 4.

### 14.5 FastAPI route

Create a route module such as:

`app/api/routes/care_compass.py`

```python
import logging

from fastapi import APIRouter, HTTPException, status

from app.schemas.c2 import (
    C2ExecutionRequest,
    C2ExecutionResponse,
)
from app.services.c2_service import (
    execute_c1_handoff,
    C2ServiceError,
)
from app.supervisor.handoff_validator import HandoffValidationError


logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/care-compass",
    tags=["Care Compass"],
)


@router.post(
    "/c2/execute",
    response_model=C2ExecutionResponse,
    status_code=status.HTTP_200_OK,
)
def execute_c2(
    request: C2ExecutionRequest,
) -> C2ExecutionResponse:
    """
    Execute the agent chain selected by C1 through C2 Supervisor.
    """

    try:
        result = execute_c1_handoff(request.c1_handoff)

    except HandoffValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "code": "C1_HANDOFF_REJECTED",
                "message": str(exc),
            },
        ) from exc

    except C2ServiceError as exc:
        logger.exception("C2 service execution failed.")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail={
                "code": "C2_INTERNAL_ERROR",
                "message": str(exc),
            },
        ) from exc

    return C2ExecutionResponse(**result)
```

This is a synchronous route because the current C2 graph and executor interfaces are synchronous. Do not change it to `async def` and call blocking execution directly on the event loop. If the existing backend requires asynchronous endpoints, run the synchronous C2 service in a worker thread or expose C2 as a separate service and use an asynchronous HTTP client.

### 14.6 Register the route

In the existing backend's `app/main.py`, include the router using the backend's existing application setup:

```python
from fastapi import FastAPI
from app.api.routes.care_compass import router as care_compass_router

app = FastAPI(title="Care Compass API")

app.include_router(care_compass_router)
```

If the backend already defines `app = FastAPI(...)`, do not create a second app. Add only the import and `app.include_router(care_compass_router)` to the existing application.

### 14.7 Example HTTP request

Endpoint:

```text
POST /care-compass/c2/execute
Content-Type: application/json
```

Request body:

```json
{
  "c1_handoff": {
    "decision_id": "decision-uuid",
    "request_id": "request-uuid",
    "created_at": "2026-12-10T10:00:00+00:00",
    "router": "C1",
    "status": "READY_FOR_C2",
    "routing_ready": true,
    "execution_started": false,
    "workflow": {
      "workflow_id": "SCN3",
      "workflow_name": "Device Failure"
    },
    "classification": {
      "intent": "investigate_device_failure",
      "domain": "device_management",
      "entities": {},
      "confidence": 0.95
    },
    "agent_chain": {
      "total_agents": 1,
      "execution_groups": [
        {
          "group_id": "SCN3_G1",
          "mode": "parallel",
          "agents": [
            {
              "demo": "DEVICE",
              "agent_id": "M1",
              "component": "Asset Identity Agent",
              "component_type": "Function",
              "responsibility": "Resolve device identity."
            }
          ]
        }
      ]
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

This is a request-shape example. For real use, send the full routing decision emitted by C1, with its actual workflow and agent chain. The illustrative `M1` entry must exist in the registry and be executable.

### 14.8 Example successful response

The response uses the C2 outer result contract:

```json
{
  "c2_status": "EXECUTION_COMPLETED",
  "execution_authorized": true,
  "authorization_reason": "C2 development authorization granted for the validated mock-agent execution plan.",
  "execution_status": "SUCCESS",
  "request_id": "request-uuid",
  "decision_id": "decision-uuid",
  "workflow_id": "SCN3",
  "total_agents": 1,
  "total_groups": 1,
  "execution_plan": {
    "plan_status": "SUCCESS",
    "execution_groups": []
  },
  "execution_result": {
    "status": "SUCCESS",
    "group_results": []
  },
  "aggregated_result": {
    "status": "SUCCESS",
    "agent_results": []
  },
  "errors": []
}
```

The empty arrays/objects above are abbreviated placeholders for readability. Actual C2 responses contain full group and agent execution records.

### 14.9 Suggested HTTP status mapping

| Condition | Suggested HTTP status | API code |
|---|---:|---|
| C2 execution completed | 200 | `C2_EXECUTION_COMPLETED` |
| Invalid/malformed C1 handoff | 422 | `C1_HANDOFF_REJECTED` |
| C2 authorization blocked | 403 or 409, according to backend policy | `C2_AUTHORIZATION_BLOCKED` |
| Valid request but agent execution failed | 200 or 500, according to the host's established job/result convention | `C2_EXECUTION_FAILED` |
| Unexpected internal C2 exception | 500 | `C2_INTERNAL_ERROR` |
| C2 service unavailable (separate deployment) | 502/503 | `C2_SERVICE_UNAVAILABLE` |

Do not map every execution failure to HTTP 200 without making the failure explicit in the response body. Equally, do not lose the structured C2 execution result merely because the host maps the request to an error status.

### 14.10 C1-to-C2 invocation inside the backend

If C1 and C2 are both in-process components with collision-free package imports, the service layer can call C1 first and then pass its routing decision to C2:

```python
c1_result = run_c1(user_input)

if c1_result.get("route_outcome") != "READY_FOR_C2":
    return {
        "route_outcome": c1_result.get("route_outcome"),
        "c1_result": c1_result,
        "c2_result": None,
    }

routing_decision = c1_result.get("routing_decision")

if not isinstance(routing_decision, dict):
    raise ValueError("C1 did not produce a valid routing decision.")

c2_result = execute_c1_handoff(routing_decision)

return {
    "route_outcome": "READY_FOR_C2",
    "c1_result": c1_result,
    "c2_result": c2_result,
}
```

The existing C1 `run_c1()` interface returns a state dictionary and does not itself save a handoff file. In an API integration, pass `routing_decision` directly in memory. Do not create intermediate JSON files for normal request processing.

If C1 and C2 are deployed separately, the backend should serialize the routing decision and call the internal C2 endpoint instead.

### 14.11 Authentication and authorization

The route example intentionally does not invent the team's authentication dependency. Add the actual backend authentication dependency to the route or router.

The host backend must enforce:

- caller authentication;
- tenant/hospital/case/device scope;
- permission to initiate the requested workflow;
- request ownership and data access;
- audit requirements;
- rate limiting and abuse protection.

C2's current mock authorization gate is not a replacement for these controls. A real-agent deployment must connect the approved execution authorization policy and must not rely solely on a boolean supplied by C1 or by the API caller.

### 14.12 Persistence and long-running execution

The current graph invocation is synchronous. For short development mock executions, an in-process request/response call is suitable.

For real specialist agents that may take a long time, the backend should consider a background-job pattern:

1. Authenticate and authorize the caller.
2. Validate the C1 handoff.
3. Create a durable execution record with request/decision/workflow IDs.
4. Submit the C2 job to a worker.
5. Return HTTP 202 with an execution/job ID.
6. Execute C2 outside the request worker.
7. Persist state transitions and final result.
8. Expose a status/result endpoint.
9. Ensure retries and duplicate API submissions are idempotent.

Do not add a background queue unless the deployment architecture requires it. This is an integration design recommendation, not an existing C2 capability.

---

## 15. Testing

Run the full test suite from the C2 project root:

```bat
pytest -v
```

Run a focused test module:

```bat
pytest tests/test_handoff_validator.py -v
pytest tests/test_agent_registry.py -v
pytest tests/test_parallel_executor.py -v
pytest tests/test_sequential_executor.py -v
pytest tests/test_execution_group_manager.py -v
pytest tests/test_retry_output_verification.py -v
pytest tests/test_supervisor_graph.py -v
```

### 15.1 What the tests cover

| Test file | Main coverage |
|---|---|
| `test_handoff_validator.py` | Required C1 fields, routing readiness, handoff target, C1 execution/authorization boundary, group and agent count consistency. |
| `test_agent_registry.py` | Registry loading, valid resolution, missing references, duplicate/invalid entries and executable/shared-service classification. |
| `test_mock_agent.py` | Mock construction, execution, structured result, input preservation, execution IDs and timestamps. |
| `test_parallel_executor.py` | Parallel group validation, registry resolution, concurrent execution and structured results. |
| `test_sequential_executor.py` | Sequential order, passing previous outputs, stopping after failure and invalid group handling. |
| `test_execution_group_manager.py` | Ordered group execution, group status handling and downstream skip behaviour. |
| `test_retry_output_verification.py` | Retry eligibility, retry history, no rerun of successful agents and sequential recovery behaviour. |
| `test_supervisor_graph.py` | LangGraph initialization, authorization routing, execution and final aggregation. |

### 15.2 Scenario validation

C2 was manually exercised with the five configured C1 scenarios:

| Scenario | Workflow | Expected groups | Expected agents | Execution modes |
|---|---|---:|---:|---|
| SCN1 | Storm Disruption | 2 | 5 | Parallel and sequential |
| SCN2 | Missed Therapy | 2 | 5 | Parallel and sequential |
| SCN3 | Device Failure | 3 | 6 | Parallel, parallel, sequential |
| SCN4 | Device Recall | 3 | 8 | Parallel, parallel, sequential |
| SCN5 | Firmware Update Campaign | 3 | 8 | Parallel, parallel, sequential |

All five scenarios were reported as successfully executed through C2 during development using the current mock-agent implementation.

The development test history recorded a full suite of 84 passing tests after retry/recovery work. That is a historical development result, not a guarantee that a later checkout or changed dependency environment will still pass. Always run the test suite against the exact code being deployed.

### 15.3 What scenario success proves — and does not prove

It proves that the configured scenario handoffs can pass through the current C2 mock-based validation, planning, execution and aggregation flow.

It does not prove:

- that real specialist agents have been integrated;
- that real hospital/device/patient data is being retrieved;
- that external side effects are safe or idempotent;
- that production policy authorization is connected;
- that real agent timeouts, concurrency and failure modes have been load-tested; or
- that the host FastAPI integration has been deployed and tested end to end.

---

## 16. Troubleshooting

### 16.1 `C1 handoff schema validation failed`

Check that all required top-level and nested fields are present and have the expected types. Confirm that `workflow`, `classification`, `agent_chain`, `validation` and `handoff` are objects and that execution groups contain valid agent lists.

### 16.2 `Invalid router. Expected C1.`

The payload must contain:

```json
"router": "C1"
```

### 16.3 `C1 status is not READY_FOR_C2`

C1 must finish routing and validation successfully before C2 is invoked. Do not invoke C2 for clarification, fallback, rejected or error outcomes.

### 16.4 `Handoff target must be C2`

The handoff object must contain:

```json
"target": "C2"
```

### 16.5 `C1 must not authorize execution`

C1 must set `handoff.execution_permission` to `false`. C2 owns the execution authorization decision.

### 16.6 Agent not found in registry

Check the exact `demo` and `agent_id` pair in both the C1 workflow and `agent_registry.json`. Confirm capitalization/normalization and ensure the agent entry is executable.

### 16.7 Agent is not executable

The registry entry must use an executable component type (`Function` or `AI Agent`) for an agent that belongs in an execution group. Shared services are not ordinary executable agents.

### 16.8 Parallel execution disabled

Check:

```dotenv
ENABLE_PARALLEL_EXECUTION=true
```

Restart the process after changing environment settings.

### 16.9 Mock execution disabled

The current authorization node blocks execution if:

```dotenv
ENABLE_MOCK_AGENTS=false
```

This is expected for the current mock-specific authorization path. Do not turn mock execution off expecting real agents to run automatically; real-agent adapters and the production authorization path must first be implemented.

### 16.10 Downstream groups skipped

A preceding group failed after the configured recovery attempts or had a non-retryable failure. Inspect:

- group status;
- failed agent result;
- `retryable`;
- `attempt_history`;
- `stopped_at`;
- group-level error; and
- `errors` in the outer C2 response.

### 16.11 FastAPI import collision

If the backend already has a top-level `app` package, do not copy the C2 `app` directory into it. Use a separate C2 service or package C2 under a unique namespace and update imports consistently.

### 16.12 FastAPI request times out

The current C2 graph runs synchronously. Review agent network timeouts, API worker limits, concurrency and execution duration. For longer real-agent jobs, move execution to a background worker and expose job status/result endpoints.

---

## 17. Logging, security and operational requirements

### 17.1 Logging

The CLI configures Python logging using `LOG_LEVEL`. In a FastAPI deployment, use the host application's logging configuration and propagate structured request identifiers.

Useful identifiers to log:

- `request_id`
- `decision_id`
- `workflow_id`
- `group_id`
- `demo`
- `agent_id`
- `execution_id`
- attempt number
- status and elapsed time

Avoid logging raw patient/device information, authentication tokens, credentials or unrestricted agent input/output.

### 17.2 Data protection

- Validate the C1 handoff at the C2 boundary even if C1 has already validated it.
- Do not trust client-provided authorization flags.
- Enforce caller and data-scope authorization in the host backend.
- Apply least-privilege access to databases and external services.
- Keep secrets in a secret manager or protected environment configuration.
- Retain audit records according to the team's approved policy.
- Preserve mock provenance in every downstream result.

### 17.3 Idempotency and side effects

Retries can repeat an operation. Real agents that create work orders, update device records, send messages, schedule staff or otherwise change external state must support idempotency or verify whether the original action already completed before retrying.

### 17.4 Concurrency

Parallel execution uses threads. Before production rollout, define limits for concurrent requests and concurrent agents, ensure clients are thread-safe, and protect downstream services from overload.

### 17.5 Health and readiness

The host FastAPI backend should expose its standard health/readiness endpoints. A C2 readiness check should verify that the package is importable, configuration is loaded and the registry can be loaded. It should not execute a real specialist action merely to prove readiness.

---

## 18. Current implementation status and remaining integration work

### Implemented in the current C2 project

- C1 handoff Pydantic schema.
- Independent C1 handoff validation.
- Agent registry and executable-agent resolution.
- Mock-agent context, factory and structured result.
- LangGraph Supervisor state and compiled graph.
- C2 authorization gate for the current mock execution path.
- Execution-plan generation.
- Parallel execution.
- Sequential execution with previous-output propagation.
- Ordered execution-group management.
- Retry/recovery logic with explicit retryability and attempt history.
- Downstream group skipping after group failure.
- Final agent/group result aggregation.
- CLI JSON input/output.
- Automated tests for the components listed in Section 15.
- Manual mock-based scenario execution for SCN1 through SCN5.

### Not yet established as production-complete by this repository

- Real implementations/adapters for all specialist agents.
- Production execution authorization/policy service.
- Production shared-service invocation and human-approval integration.
- Durable job queue and persisted execution state for long-running tasks.
- Production timeout/cancellation enforcement across arbitrary agent implementations.
- Host FastAPI route integration in the team's actual backend.
- Production authentication, tenant scope and patient/device authorization wiring.
- Load, resilience and end-to-end testing with real specialist agents and approved production data.

The `conditional_shared_services` field is represented in the handoff schema, but the current LangGraph workflow shown in this project does not include a dedicated shared-service execution node or human-approval node. Do not describe those capabilities as implemented in the current C2 runtime.

---

## 19. Integration checklist for the backend engineering team

Use this section as the integration sequence when connecting C2 to the existing FastAPI backend:

1. Confirm the C1 route outcome is `READY_FOR_C2`.
2. Extract the actual `routing_decision` object from the C1 result.
3. Pass that object to C2; do not rebuild the handoff manually.
4. Resolve the Python package boundary so C1, C2 and the host backend do not collide on the top-level `app` package.
5. Install C2 dependencies in the intended runtime or deploy C2 as a separate internal service.
6. Invoke `validate_c1_handoff()` before graph execution.
7. Invoke `supervisor_graph` with the validated handoff dictionary.
8. Return the complete C2 outer result contract.
9. Preserve request, decision and workflow IDs.
10. Preserve `mock_execution` provenance on every agent result.
11. Map validation, authorization and execution failures to the host API's established response conventions.
12. Add the backend's real authentication and authorization dependencies.
13. Add persistence/job handling if real agent execution can exceed request limits.
14. Run all C2 automated tests.
15. Run SCN1–SCN5 end to end through the actual backend integration.
16. Replace mocks with specialist-agent adapters only after their input/output contracts are agreed.
17. Re-run scenario, retry, failure, concurrency and idempotency tests with real agents before production rollout.

---

## 20. Public C2 Python interfaces

The currently implemented imports and entry points are:

| Interface | Import path | Purpose |
|---|---|---|
| CLI processing function | `from app.main import process_handoff` | Reads a JSON file, validates, invokes graph, saves output and returns result. |
| Handoff validator | `from app.supervisor.handoff_validator import validate_c1_handoff` | Validates a Python dictionary and returns `C1HandoffSchema`. |
| Validation exception | `from app.supervisor.handoff_validator import HandoffValidationError` | Signals a rejected C1 handoff. |
| Compiled graph | `from app.graph.workflow import supervisor_graph` | Invokes the C2 LangGraph workflow. |
| Graph builder | `from app.graph.workflow import build_supervisor_graph` | Builds and compiles a Supervisor graph instance. |
| Execution planner | `from app.supervisor.execution_planner import build_execution_plan` | Builds a C2 plan from a validated handoff. |
| Group manager | `from app.supervisor.execution_group_manager import execution_group_manager` | Executes ordered groups and retry/recovery. |
| Agent registry | `from app.agents.registry import agent_registry` | Resolves registered agent definitions. |
| Settings | `from app.config.settings import settings` | Reads runtime configuration. |

For FastAPI integration, prefer a dedicated service wrapper that calls `validate_c1_handoff()` and `supervisor_graph.invoke()` and returns the same outer result shape as `process_handoff()`. Do not make an HTTP request handler read the local `input/c1_handoff.json` file or write every request to the shared `output/handoff_validation.json` path.

---

## 21. Ownership boundaries

| Area | Owner |
|---|---|
| Natural-language request understanding and workflow selection | C1 Router |
| C1-to-C2 handoff generation | C1 Router |
| Handoff validation at the execution boundary | C2 Supervisor |
| C2 execution authorization | C2 / approved policy integration |
| Execution plan and group ordering | C2 Supervisor |
| Parallel and sequential dispatch | C2 Supervisor |
| Specialist business logic | Individual specialist agents |
| Agent-specific input/output contract | Specialist-agent owner, coordinated with C2 |
| Retry eligibility declaration | Agent adapter/agent contract |
| Retry orchestration and group recovery | C2 Supervisor |
| HTTP API and authentication | Existing FastAPI backend |
| Patient/device/tenant access control | Existing backend and approved policy services |
| Durable job state and persistence | Existing backend/platform |
| Final user-facing presentation | Existing application/UI or downstream response component |

C2 should remain an orchestration component. Specialist business logic belongs in the specialist agents; HTTP and user identity belong in the backend; routing belongs in C1.

---

## 22. Final integration principle

The intended request path is:

```text
Client
  |
  v
Existing FastAPI backend
  |
  v
C1 Router
  |
  | routing_decision (JSON object)
  v
C2 handoff validation
  |
  v
C2 LangGraph Supervisor
  |
  +--> C2 authorization gate
  |
  +--> execution planner
  |
  +--> execution-group manager
          |
          +--> parallel executor
          |
          +--> sequential executor
          |
          +--> retry/recovery
  |
  v
Result aggregation
  |
  v
C2 execution envelope
  |
  v
Existing FastAPI backend
  |
  v
Downstream processing / response
```

C1 selects the work. C2 controls and coordinates execution. Specialist agents perform their assigned work. The FastAPI backend remains responsible for the API boundary, caller identity, access control and application-level persistence.
