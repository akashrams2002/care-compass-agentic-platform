  # Care Compass S5 --- Explanation Agent

  ## 1. Purpose and responsibility

  S5 is the **Explanation Agent** in the Care Compass multi-agent system.
  Its responsibility is to explain an upstream specialist agent's
  already-produced result in clear, role-appropriate language.

  S5 receives a structured `ExplanationRequest`. The request identifies:

  -   the source specialist agent;
  -   the original decision, flag, risk assessment, alert, recommendation
      or other outcome;
  -   the contributing factors supplied by that source agent;
  -   the evidence records and evidence identifiers supplied with those
      factors;
  -   upstream confidence information and warnings; and
  -   the intended reader's role and language.

  S5 uses deterministic validation and mapping services together with a
  LangGraph workflow and Gemini text generation to produce a structured
  `ExplanationResponse`.

  S5 is an **explanation layer**, not a decision-making or
  evidence-acquisition layer. It must explain the supplied decision rather
  than make a new clinical or device decision.

  ### 1.1 Supported domains

    ----------------------------------------------------------------------------
    Domain                  Meaning                      Demonstrated sample
    ----------------------- ---------------------------- -----------------------
    `CARE`                  Healthcare/patient-related   H1 patient risk
                            specialist-agent results     assessment

    `DEVICE`                Device/asset-related         M4 device failure risk
                            specialist-agent results     assessment
    ----------------------------------------------------------------------------

  The domain is supplied in the request. S5 does not infer a different
  domain from free text.

  ### 1.2 What S5 does

  1.  Validates the incoming request against the Pydantic input contract.
  2.  Maps each supplied contributing factor to its supplied evidence
      identifiers.
  3.  Checks whether referenced evidence identifiers and source
      information exist in the request.
  4.  Preserves upstream confidence, warnings, uncertainties and
      limitations.
  5.  Builds a structured explanation context.
  6.  Builds a grounded prompt for Gemini.
  7.  Invokes Gemini through the Google Gen AI SDK.
  8.  Parses and validates the generated structured response.
  9.  Checks response identifiers, factor references and evidence
      references.
  10. Preserves the upstream confidence metadata rather than allowing
      Gemini to replace it.
  11. Constructs a JSON-serializable response for the calling application.

  ### 1.3 What S5 does not do

  S5 does not:

  -   create the original clinical/device decision;
  -   recalculate the source agent's risk score;
  -   independently diagnose a patient or determine a device's actual
      condition;
  -   discover evidence that was not included in the request;
  -   query the Care Compass database, EHR, telemetry store or document
      repository by itself;
  -   turn a generic C2 mock output into clinical/device evidence;
  -   prove that a referenced record semantically supports a claim;
  -   replace upstream confidence with a confidence score invented by
      Gemini;
  -   authenticate API callers or enforce the host application's
      user/tenant permissions; or
  -   provide its own HTTP server or FastAPI route in this project.

  The calling backend must retrieve and authorize source records,
  construct a complete `ExplanationRequest`, and expose the required HTTP
  endpoint if S5 is to be called over HTTP.

  ------------------------------------------------------------------------

  ## 2. Architecture

  ### 2.1 Processing architecture

  ``` text
  Caller / FastAPI backend
          |
          | ExplanationRequest (JSON)
          v
  S5 application entry point
          |
          v
  LangGraph Explanation Workflow
          |
          +--> Input validation
          |
          +--> Factor mapping
          |
          +--> Evidence-reference validation
          |
          +--> Uncertainty processing
          |
          +--> Explanation-context preparation
          |
          +--> Prompt generation
          |
          +--> Gemini generation
          |
          +--> Output validation
          |
          +--> Response construction
          |
          v
  ExplanationResponse (JSON)
          |
          v
  Calling backend / S6 / user interface
  ```

  ### 2.2 LangGraph node sequence

  The compiled graph in `app/graph/workflow.py` registers the following
  nodes:

    ---------------------------------------------------------------------------------
                          Order Node                       Responsibility
    ---------------------------- -------------------------- -------------------------
                              1 `input_validation`         Validates the payload as
                                                            an `ExplanationRequest`.

                              2 `factor_mapping`           Maps factor evidence IDs
                                                            against evidence supplied
                                                            in the request.

                              3 `evidence_validation`      Validates evidence
                                                            references and source
                                                            information.

                              4 `uncertainty_processing`   Preserves confidence and
                                                            upstream
                                                            warnings/uncertainties.

                              5 `explanation_context`      Builds the structured
                                                            context used by the
                                                            prompt builder.

                              6 `prompt_generation`        Builds the grounded
                                                            Gemini prompt.

                              7 `gemini_generation`        Calls Gemini and records
                                                            the raw generated
                                                            response.

                              8 `output_validation`        Parses and validates the
                                                            generated response
                                                            against the output schema
                                                            and source request.

                              9 `response_construction`    Builds the final response
                                                            and processing statuses.
    ---------------------------------------------------------------------------------

  After Gemini generation, the graph uses conditional routing:

  -   a generated response proceeds to `output_validation`;
  -   a generation failure proceeds to `response_construction` so the
      caller receives a structured failure response.

  The graph is compiled as `explanation_graph` in `app/graph/workflow.py`.
  The integration adapters invoke this graph with
  `{"request_payload": ...}`.

  ### 2.3 Main responsibilities by module

    -------------------------------------------------------------------------------------
    Path                                              Responsibility
    ------------------------------------------------- -----------------------------------
    `app/main.py`                                     Application entry point; exposes
                                                      `S5Application` and
                                                      `process_explanation_request`.

    `app/agents/explanation_agent.py`                 Explanation Agent interface used by
                                                      the application.

    `app/graph/state.py`                              Typed shared LangGraph state.

    `app/graph/nodes.py`                              Node implementations and Gemini
                                                      generation-node factory.

    `app/graph/workflow.py`                           Builds and compiles the LangGraph
                                                      workflow.

    `app/models/input_schema.py`                      Pydantic request models.

    `app/models/output_schema.py`                     Pydantic response models.

    `app/config/settings.py`                          Loads Gemini settings from
                                                      environment variables / `.env`.

    `app/services/input_validator.py`                 Validates incoming explanation
                                                      payloads.

    `app/services/factor_mapping_service.py`          Maps factor IDs to supplied
                                                      evidence IDs.

    `app/services/evidence_validation_service.py`     Checks evidence-reference
                                                      consistency.

    `app/services/uncertainty_service.py`             Preserves confidence, warnings and
                                                      limitations.

    `app/services/explanation_service.py`             Prepares the explanation context.

    `app/services/prompt_builder_service.py`          Builds the grounded Gemini prompt.

    `app/services/gemini_service.py`                  Calls the Google Gen AI SDK.

    `app/services/output_validation_service.py`       Parses and validates Gemini output
                                                      and preserves upstream confidence.

    `app/integrations/shared_service_interfaces.py`   Shared S5 integration envelope and
                                                      response models.

    `app/integrations/c2_adapter.py`                  Validates a C2 result and invokes
                                                      S5 for a selected C2 agent.

    `app/integrations/s6_adapter.py`                  Adds selected S5 explanations to an
                                                      S6-compatible operator request.

    `app/integrations/orchestration_service.py`       Validates the combined C2/S6
                                                      handoff and coordinates S5
                                                      enrichment.
    -------------------------------------------------------------------------------------

  The project ZIP originally exchanged during development may predate
  later additions. The table above describes the implementation after the
  subsequent application, adapter and orchestration work. Keep the current
  working project files as the source of truth.

  ------------------------------------------------------------------------

  ## 3. Project structure

  The working project contains the following principal structure. Test
  files are grouped by unit, scenario and integration purpose.

  ``` text
  care_compass_s5/
  |
  +-- app/
  |   +-- agents/
  |   |   +-- explanation_agent.py
  |   |
  |   +-- config/
  |   |   +-- settings.py
  |   |
  |   +-- graph/
  |   |   +-- state.py
  |   |   +-- nodes.py
  |   |   +-- workflow.py
  |   |
  |   +-- integrations/
  |   |   +-- shared_service_interfaces.py
  |   |   +-- c2_adapter.py
  |   |   +-- s6_adapter.py
  |   |   +-- orchestration_service.py
  |   |
  |   +-- models/
  |   |   +-- input_schema.py
  |   |   +-- output_schema.py
  |   |
  |   +-- services/
  |       +-- input_validator.py
  |       +-- factor_mapping_service.py
  |       +-- evidence_validation_service.py
  |       +-- uncertainty_service.py
  |       +-- explanation_service.py
  |       +-- prompt_builder_service.py
  |       +-- gemini_service.py
  |       +-- output_validation_service.py
  |
  +-- input/
  |   +-- sample_care_h1.json
  |   +-- sample_device_m4.json
  |
  +-- output/
  |
  +-- tests/
  |   +-- unit/
  |   +-- scenarios/
  |   +-- integration/
  |
  +-- .env                  # local only; do not commit
  +-- .gitignore
  +-- pytest.ini
  +-- requirements.txt
  +-- README.md
  ```

  `__pycache__`, `.pytest_cache` and virtual-environment folders are
  generated runtime/test artifacts and should not be committed.

  ------------------------------------------------------------------------

  ## 4. Technology stack and dependencies

    -----------------------------------------------------------------------
    Technology                          Use in S5
    ----------------------------------- -----------------------------------
    Python                              Application implementation

    LangGraph                           Orchestration of the
                                        explanation-processing nodes

    Pydantic v2                         Input/output schema validation

    Google Gen AI SDK (`google-genai`)  Gemini model invocation

    python-dotenv                       Local environment-variable loading

    pytest                              Unit, scenario and integration
                                        testing

    FastAPI                             **Host backend integration
                                        option**; FastAPI is not part of
                                        the S5 `requirements.txt` shown
                                        below
    -----------------------------------------------------------------------

  ### 4.1 `requirements.txt`

  The S5 dependency file contains:

  ``` text
  langgraph>=1.0,<2.0
  pydantic>=2.0,<3.0
  python-dotenv>=1.0,<2.0
  pytest>=8.0,<10.0
  google-genai>=3.0.0,<4.0.0
  ```

  Install the dependencies from the S5 project root:

  ``` powershell
  python -m pip install -r requirements.txt
  ```

  Use a virtual environment where possible so S5 dependencies do not
  unintentionally alter the host backend's environment.

  ### 4.2 Python runtime

  The development and regression run reported during implementation used
  Python 3.13.1. When embedding S5 in another backend, use a Python
  version compatible with the installed LangGraph, Pydantic and Google Gen
  AI SDK versions. Install and test dependencies in the host application's
  own environment before deployment.

  ------------------------------------------------------------------------

  ## 5. Configuration and Gemini setup

  S5 uses the Google Gen AI SDK through `app/services/gemini_service.py`.

  The settings module supports the API-key environment variable names:

  -   `GEMINI_API_KEY`
  -   `GOOGLE_API_KEY`

  `GEMINI_API_KEY` takes precedence when both are supplied. The selected
  Gemini model is read from `GEMINI_MODEL`.

  Create a local `.env` file in the S5 project root:

  ``` dotenv
  GEMINI_API_KEY=replace_with_your_key
  GEMINI_MODEL=your_approved_gemini_model
  ```

  Alternatively, use `GOOGLE_API_KEY` instead of `GEMINI_API_KEY` if that
  is how the host environment is configured.

  **Do not commit `.env`, paste API keys into source code, include keys in
  ZIP files, or print them in logs.** Add `.env` to `.gitignore`. For
  deployed environments, inject secrets using the platform's secret
  manager or protected environment configuration rather than shipping a
  `.env` file.

  ### 5.1 Verify configuration without printing the key

  From the S5 project root:

  ``` powershell
  python -c "from app.config.settings import settings; print('Gemini API key configured:', bool(settings.GEMINI_API_KEY)); print('Gemini model configured:', bool(settings.GEMINI_MODEL))"
  ```

  This check should print booleans only. Do not print the actual key.

  If the settings object in the local branch exposes a different attribute
  spelling, inspect `app/config/settings.py` and use the existing names;
  do not create a second settings implementation just for the check.

  ### 5.2 Gemini call behavior

  The Gemini service creates a Google Gen AI client using the configured
  key and model, sends the generated prompt to the model, and returns the
  text response. The output-validation service then parses and validates
  that text.

  A valid API key and model configuration are required for live
  generation. Unit and integration tests should inject a mock Gemini
  service or mock graph so tests do not depend on the external API.

  ------------------------------------------------------------------------

  ## 6. Input contract --- `ExplanationRequest`

  The authoritative input model is `ExplanationRequest` in
  `app/models/input_schema.py`.

  ### 6.1 Request fields

    --------------------------------------------------------------------------------
    Field                    Type                          Required Description
    ------------------------ ---------------- --------------------- ----------------
    `request_id`             string                             Yes Request
                                                                    identifier
                                                                    shared with the
                                                                    upstream
                                                                    workflow.

    `explanation_id`         string                             Yes Unique
                                                                    identifier for
                                                                    this explanation
                                                                    operation.

    `domain`                 `CARE` or                          Yes Domain of the
                            `DEVICE`                               upstream result.

    `source_agent`           object                             Yes Agent ID and
                                                                    agent name of
                                                                    the source
                                                                    specialist.

    `decision`               object                             Yes Original
                                                                    decision ID,
                                                                    type, label and
                                                                    value.

    `contributing_factors`   array                               No Factors supplied
                                                                    by the source
                                                                    agent. Defaults
                                                                    to an empty
                                                                    array.

    `evidence`               array                               No Evidence records
                                                                    supplied by the
                                                                    caller. Defaults
                                                                    to an empty
                                                                    array.

    `confidence`             object or null                      No Upstream
                                                                    confidence
                                                                    score, level and
                                                                    explanation.

    `warnings`               string array                        No Warnings
                                                                    supplied by the
                                                                    upstream
                                                                    component.

    `user_context`           object                             Yes Intended reader
                                                                    role and
                                                                    language.

    `caller`                 object or null                      No Calling
                                                                    component and
                                                                    optional
                                                                    authorization
                                                                    context.

    `additional_metadata`    object                              No Additional
                                                                    structured
                                                                    metadata.
    --------------------------------------------------------------------------------

  Unknown fields are forbidden by the Pydantic base schema. Strings are
  stripped of surrounding whitespace. Duplicate factor IDs and duplicate
  evidence IDs are rejected.

  ### 6.2 Nested objects

  **`source_agent`**

  ``` json
  {
    "agent_id": "H1",
    "agent_name": "Patient Risk Agent"
  }
  ```

  **`decision`**

  `decision_type` must be one of:

  -   `flag`
  -   `risk_assessment`
  -   `alert`
  -   `decision`
  -   `recommendation`
  -   `sla_status`
  -   `other`

  Example:

  ``` json
  {
    "decision_id": "DEC-CARE-001",
    "decision_type": "risk_assessment",
    "decision_label": "Patient Risk Classification",
    "decision_value": "HIGH"
  }
  ```

  `decision_value` is typed as `Any` because different specialist agents
  may return different structured values. The caller remains responsible
  for supplying the original value without changing its meaning.

  **`contributing_factors`**

  ``` json
  [
    {
      "factor_id": "F001",
      "description": "Elevated clinical acuity",
      "value": "HIGH",
      "evidence_ids": ["EV001"]
    }
  ]
  ```

  Each factor can reference zero or more evidence IDs. Those IDs must
  correspond to evidence supplied in the same request if they are to pass
  reference validation.

  **`evidence`**

  ``` json
  [
    {
      "evidence_id": "EV001",
      "source_id": "SRC001",
      "source_type": "clinical_record",
      "description": "Clinical record supporting the acuity assessment",
      "snippet": "Authorized source excerpt supplied by the caller",
      "metadata": {
        "record_type": "illustrative"
      }
    }
  ]
  ```

  Evidence content must be retrieved and authorized by the host backend
  before it is sent to S5. Do not pass an entire patient record when only
  a permitted excerpt or relevant metadata is required.

  **`confidence`**

  ``` json
  {
    "score": 0.91,
    "level": "HIGH",
    "explanation": "Confidence metadata supplied by the source agent"
  }
  ```

  The score, if present, must be between `0.0` and `1.0`. Confidence is
  upstream metadata; S5 preserves it rather than creating a replacement
  score.

  **`user_context`**

  ``` json
  {
    "user_role": "operator",
    "language": "en"
  }
  ```

  **`caller`**

  ``` json
  {
    "component_id": "C2",
    "request_purpose": "Explain the selected specialist-agent result",
    "authorization_context": {}
  }
  ```

  The `authorization_context` is descriptive input. S5 does not
  independently authenticate or authorize the caller based on this object.
  The API backend must enforce access control before calling S5.

  ### 6.3 Complete illustrative CARE request

  The repository sample `input/sample_care_h1.json` is the tested CARE H1
  request. A shortened illustrative shape is:

  ``` json
  {
    "request_id": "REQ-CARE-001",
    "explanation_id": "EXP-CARE-001",
    "domain": "CARE",
    "source_agent": {
      "agent_id": "H1",
      "agent_name": "Patient Risk Agent"
    },
    "decision": {
      "decision_id": "DEC-CARE-001",
      "decision_type": "risk_assessment",
      "decision_label": "Patient Risk Classification",
      "decision_value": "HIGH"
    },
    "contributing_factors": [
      {
        "factor_id": "F001",
        "description": "Elevated clinical acuity",
        "value": "HIGH",
        "evidence_ids": ["EV001"]
      },
      {
        "factor_id": "F002",
        "description": "Elevated readmission risk",
        "value": "HIGH",
        "evidence_ids": ["EV002"]
      }
    ],
    "evidence": [
      {
        "evidence_id": "EV001",
        "source_id": "SRC001",
        "source_type": "clinical_record",
        "description": "Clinical record supporting acuity assessment",
        "snippet": "Illustrative authorized evidence excerpt",
        "metadata": {}
      },
      {
        "evidence_id": "EV002",
        "source_id": "SRC002",
        "source_type": "risk_record",
        "description": "Risk record supporting readmission assessment",
        "snippet": "Illustrative authorized evidence excerpt",
        "metadata": {}
      }
    ],
    "confidence": {
      "score": 0.91,
      "level": "HIGH",
      "explanation": "Illustrative confidence metadata"
    },
    "warnings": [],
    "user_context": {
      "user_role": "operator",
      "language": "en"
    },
    "caller": {
      "component_id": "C2",
      "request_purpose": "Explain patient risk classification",
      "authorization_context": {}
    },
    "additional_metadata": {}
  }
  ```

  This example illustrates the contract. For exact tested sample values,
  use the JSON file in the repository rather than copying this shortened
  example.

  ------------------------------------------------------------------------

  ## 7. Output contract --- `ExplanationResponse`

  The output model is `ExplanationResponse` in
  `app/models/output_schema.py`.

  ### 7.1 Response fields

    ------------------------------------------------------------------------------
    Field                    Type                    Description
    ------------------------ ----------------------- -----------------------------
    `request_id`             string                  Original request ID.

    `explanation_id`         string                  Explanation operation ID.

    `domain`                 `CARE` or `DEVICE`      Domain carried from the
                                                    request.

    `source_agent_id`        string                  Specialist agent being
                                                    explained.

    `explanation_status`     enum                    `SUCCESS`,
                                                    `INSUFFICIENT_INFORMATION`,
                                                    `VALIDATION_FAILED`,
                                                    `NOT_IMPLEMENTED` or `ERROR`.

    `decision_explanation`   object or null          Title, summary and
                                                    factor-level explanations.

    `facts`                  string array            Facts grounded in the
                                                    supplied request context.

    `assumptions`            string array            Assumptions explicitly
                                                    identified by the generated
                                                    response.

    `uncertainties`          string array            Uncertainty information that
                                                    must remain visible.

    `evidence_references`    array                   Evidence ID and source ID
                                                    references.

    `limitations`            string array            Warnings and limitations.

    `validation`             object                  Evidence-reference status,
                                                    factor-mapping status and
                                                    unsupported claims.

    `metadata`               object                  Upstream confidence and
                                                    additional validation
                                                    metadata.
    ------------------------------------------------------------------------------

  ### 7.2 Successful response shape

  ``` json
  {
    "request_id": "REQ-CARE-001",
    "explanation_id": "EXP-CARE-001",
    "domain": "CARE",
    "source_agent_id": "H1",
    "explanation_status": "SUCCESS",
    "decision_explanation": {
      "title": "Patient Risk Classification",
      "summary": "The patient risk assessment resulted in a HIGH classification based on the supplied contributing factors.",
      "contributing_factors": [
        {
          "factor_id": "F001",
          "explanation": "Elevated clinical acuity contributes to the supplied risk classification.",
          "evidence_ids": ["EV001"]
        },
        {
          "factor_id": "F002",
          "explanation": "Elevated readmission risk contributes to the supplied risk classification.",
          "evidence_ids": ["EV002"]
        }
      ]
    },
    "facts": [],
    "assumptions": [],
    "uncertainties": [],
    "evidence_references": [
      {
        "evidence_id": "EV001",
        "source_id": "SRC001"
      },
      {
        "evidence_id": "EV002",
        "source_id": "SRC002"
      }
    ],
    "limitations": [],
    "validation": {
      "evidence_reference_status": "VALID",
      "factor_mapping_status": "VALID",
      "unsupported_claims": []
    },
    "metadata": {
      "confidence_score": 0.91,
      "confidence_level": "HIGH",
      "semantic_support_verified": false
    }
  }
  ```

  The actual generated wording can vary. The schema and
  identifier/reference checks are the stable contract.

  ### 7.3 Important interpretation of validation

  -   `evidence_reference_status` reports whether the evidence references
      are structurally present and valid according to the supplied
      request.
  -   `factor_mapping_status` reports whether factor evidence IDs map to
      evidence supplied in the request.
  -   `unsupported_claims` reports claims identified by the
      output-validation logic.
  -   `semantic_support_verified` is explicitly `false` in the tested
      output. S5's current validation does **not** establish that the
      underlying source document semantically proves the explanation.

  Do not present `VALID` evidence-reference status as a clinical
  correctness certification.

  ------------------------------------------------------------------------

  ## 8. Run S5 locally

  Run all commands from the `care_compass_s5` project root.

  ### 8.1 Install dependencies

  ``` powershell
  python -m pip install -r requirements.txt
  ```

  ### 8.2 Configure Gemini

  Create the local `.env` file as described in Section 5. Do not commit
  it.

  ### 8.3 Run the CARE H1 sample

  ``` powershell
  python -c "import json; from app.main import process_explanation_request; f=open('input/sample_care_h1.json',encoding='utf-8'); p=json.load(f); f.close(); r=process_explanation_request(p); print(json.dumps(r,indent=2,ensure_ascii=False))"
  ```

  The successful run observed during development returned:

  -   `status`: `SUCCESS`
  -   `request_id`: `REQ-CARE-001`
  -   `explanation.explanation_status`: `SUCCESS`
  -   `processing_status`: `RESPONSE_CONSTRUCTED`
  -   `generation_status`: `VALIDATED`
  -   two contributing-factor explanations;
  -   two evidence references;
  -   confidence score `0.91`, level `HIGH`; and
  -   `semantic_support_verified`: `false`.

  ### 8.4 Run the DEVICE M4 sample

  ``` powershell
  python -c "import json; from app.main import process_explanation_request; f=open('input/sample_device_m4.json',encoding='utf-8'); p=json.load(f); f.close(); r=process_explanation_request(p); print(json.dumps(r,indent=2,ensure_ascii=False))"
  ```

  The successful run observed during development returned:

  -   `status`: `SUCCESS`
  -   `request_id`: `REQ-DEVICE-001`
  -   `explanation.explanation_status`: `SUCCESS`
  -   `processing_status`: `RESPONSE_CONSTRUCTED`
  -   `generation_status`: `VALIDATED`
  -   two contributing-factor explanations;
  -   two evidence references;
  -   confidence score `0.87`, level `HIGH`; and
  -   `semantic_support_verified`: `false`.

  ### 8.5 Run the regression tests

  ``` powershell
  python -m pytest -v
  ```

  The latest full-suite run reported during development was:

  ``` text
  134 passed
  ```

  The 134 passing tests include unit, scenario, adapter, workflow and
  orchestration coverage present in the working project at that time.
  Re-run the suite on the exact branch/commit being deployed and record
  the resulting count.

  The adapter and orchestration tests use mock graph outputs; they do not
  make the full C1/C2/S5/S6 production pipeline a verified end-to-end
  integration.

  ------------------------------------------------------------------------

  ## 9. Calling S5 from an existing FastAPI backend

  ### 9.1 Integration model

  The S5 project currently exposes Python-callable interfaces. It does not
  itself define a FastAPI `app = FastAPI()` instance or publish an HTTP
  endpoint.

  There are two common ways to integrate it:

  **Pattern A --- Direct explanation endpoint**

  The FastAPI backend receives a complete `ExplanationRequest`, calls
  `process_explanation_request()`, and returns the resulting S5 response.

  **Pattern B --- C2 → S5 → S6 orchestration inside the backend**

  The backend already has the completed C2 envelope and an S6-compatible
  `OperatorRequest`. It calls `enrich_s6_request_with_s5()` for explicitly
  selected agents, then passes the enriched request to the existing S6
  application interface.

  Use Pattern A if the API needs an endpoint dedicated to explanations.
  Use Pattern B if S5 is an internal stage between C2 and S6.

  ### 9.2 Dependency and deployment choices

  There are two practical deployment choices:

  1.  **Same Python application/environment:** Make the S5 package
      importable by the FastAPI project and install the S5 dependencies in
      the backend environment. This is the simplest initial integration,
      but the backend must manage dependency compatibility.
  2.  **Separate S5 service:** Run S5 as a separately deployed service and
      communicate over HTTP. This provides a service boundary and
      independent scaling, but requires an HTTP API wrapper around the S5
      callable interface, service authentication, network configuration,
      timeouts and operational monitoring.

  The current S5 implementation is a Python package with callable
  interfaces. A separate HTTP service requires the host/API wrapper
  described below; it is not created automatically by the existing S5
  files.

  ### 9.3 Make S5 importable by the FastAPI project

  For a same-environment integration, arrange the repository or package
  installation so that the FastAPI process can import the S5 package.

  For local development, one possible layout is:

  ``` text
  care_compass_backend/
  |
  +-- app/
  |   +-- main.py
  |   +-- api/
  |   |   +-- routes/
  |   |       +-- explanations.py
  |   +-- services/
  |
  +-- care_compass_s5/
  |   +-- app/
  |       +-- main.py
  |       +-- models/
  |       +-- graph/
  |       +-- integrations/
  |       +-- services/
  |
  +-- requirements.txt
  ```

  This is an illustrative combined layout, not a required change to the S5
  repository. Avoid naming/import collisions between the backend's `app`
  package and S5's `app` package. Python projects that both use a
  top-level package named `app` can shadow one another depending on
  `PYTHONPATH` and the working directory.

  For a reliable same-process integration, package S5 under a unique
  import package name (for example, `care_compass_s5`) or install it as a
  proper Python distribution. Do not simply add two unrelated `app`
  directories to the same import path and assume imports will resolve
  correctly.

  If the project is not packaged yet, the safest alternatives are: -
  refactor the S5 package name before integration; or - deploy S5
  separately behind an internal HTTP API.

  Do not move or rename the existing S5 modules without coordinating the
  import changes and rerunning its tests.

  ### 9.4 FastAPI endpoint --- direct explanation

  The following is a **host-backend example**. Place it in the FastAPI
  repository, not in the S5 project. It assumes the host can import the S5
  callable and Pydantic request model under the import paths shown. Adjust
  the import package prefix to match the actual installed package name.

  Example file: `backend/app/api/routes/explanations.py`

  ``` python
  from typing import Any

  from fastapi import APIRouter, HTTPException
  from starlette.concurrency import run_in_threadpool

  # Adjust these imports to the installed S5 package name.
  from care_compass_s5.app.main import process_explanation_request
  from care_compass_s5.app.models.input_schema import ExplanationRequest

  router = APIRouter(
      prefix="/api/v1/explanations",
      tags=["S5 Explanation Agent"],
  )


  @router.post("/generate")
  async def generate_explanation(
      request: ExplanationRequest,
  ) -> dict[str, Any]:
      """
      Generate a grounded explanation for a supplied specialist-agent result.

      The caller must already have authenticated/authorized the user and
      assembled the complete ExplanationRequest from permitted source data.
      """

      try:
          result = await run_in_threadpool(
              process_explanation_request,
              request.model_dump(mode="json"),
          )
      except Exception as exc:
          # Log the full exception in the backend's protected logs.
          # Do not expose stack traces, secrets or internal prompts.
          raise HTTPException(
              status_code=500,
              detail="S5 explanation processing failed.",
          ) from exc

      if result.get("status") != "SUCCESS":
          # Map application-level S5 errors to an appropriate HTTP error.
          # A production API may use a more detailed stable error mapping.
          raise HTTPException(
              status_code=422,
              detail={
                  "message": "S5 could not produce a successful explanation.",
                  "s5_result": result,
              },
          )

      return result
  ```

  Register the router in the host FastAPI application:

  ``` python
  from fastapi import FastAPI
  from app.api.routes.explanations import router as explanations_router

  app = FastAPI(
      title="Care Compass API",
  )

  app.include_router(explanations_router)
  ```

  The route is then available at:

  ``` text
  POST /api/v1/explanations/generate
  ```

  The actual URL depends on the prefix used by the host application and
  any API gateway prefix.

  **Why `run_in_threadpool` is used:** the current S5 callable invokes a
  synchronous graph/model service. Calling synchronous, potentially
  network-bound work directly inside an `async def` endpoint can block the
  event loop. The threadpool wrapper keeps that synchronous call off the
  event loop. If the host uses a synchronous `def` route instead, FastAPI
  runs that route in its worker threadpool.

  ### 9.5 Example HTTP request

  Send a JSON body conforming to `ExplanationRequest`. For example:

  ``` http
  POST /api/v1/explanations/generate
  Content-Type: application/json
  Authorization: Bearer <host-issued-access-token>
  ```

  ``` json
  {
    "request_id": "REQ-CARE-001",
    "explanation_id": "EXP-CARE-001",
    "domain": "CARE",
    "source_agent": {
      "agent_id": "H1",
      "agent_name": "Patient Risk Agent"
    },
    "decision": {
      "decision_id": "DEC-CARE-001",
      "decision_type": "risk_assessment",
      "decision_label": "Patient Risk Classification",
      "decision_value": "HIGH"
    },
    "contributing_factors": [
      {
        "factor_id": "F001",
        "description": "Elevated clinical acuity",
        "value": "HIGH",
        "evidence_ids": ["EV001"]
      }
    ],
    "evidence": [
      {
        "evidence_id": "EV001",
        "source_id": "SRC001",
        "source_type": "clinical_record",
        "description": "Authorized clinical evidence",
        "snippet": "Permitted evidence excerpt",
        "metadata": {}
      }
    ],
    "confidence": {
      "score": 0.91,
      "level": "HIGH",
      "explanation": "Confidence supplied by H1"
    },
    "warnings": [],
    "user_context": {
      "user_role": "operator",
      "language": "en"
    },
    "caller": {
      "component_id": "C2",
      "request_purpose": "Explain the H1 risk result",
      "authorization_context": {}
    },
    "additional_metadata": {}
  }
  ```

  The bearer token above is a placeholder. The host backend must verify
  the token and enforce permissions before it calls S5. S5 does not
  validate that token.

  ### 9.6 Example response

  A successful HTTP response has the application wrapper returned by
  `process_explanation_request()`:

  ``` json
  {
    "status": "SUCCESS",
    "request_id": "REQ-CARE-001",
    "explanation": {
      "request_id": "REQ-CARE-001",
      "explanation_id": "EXP-CARE-001",
      "domain": "CARE",
      "source_agent_id": "H1",
      "explanation_status": "SUCCESS",
      "decision_explanation": {
        "title": "Patient Risk Classification",
        "summary": "Explanation generated from the supplied decision and factors.",
        "contributing_factors": []
      },
      "facts": [],
      "assumptions": [],
      "uncertainties": [],
      "evidence_references": [],
      "limitations": [],
      "validation": {
        "evidence_reference_status": "VALID",
        "factor_mapping_status": "VALID",
        "unsupported_claims": []
      },
      "metadata": {
        "semantic_support_verified": false
      }
    },
    "processing_status": "RESPONSE_CONSTRUCTED",
    "generation_status": "VALIDATED"
  }
  ```

  The content shown is an illustrative response shape. Actual generated
  text, factors, evidence references and metadata depend on the request.

  ### 9.7 Recommended HTTP status mapping

  The example route uses `422` for a non-success S5 application result and
  `500` for an unexpected exception. A production backend should define
  and test a stable mapping that distinguishes:

    ------------------------------------------------------------------------
    Condition                    Suggested HTTP status Notes
    --------------------- ---------------------------- ---------------------
    Successful                                   `200` S5 returned
    explanation                                        `status: SUCCESS`.

    Invalid request                              `422` FastAPI/Pydantic
    schema                                             request validation.

    Caller not                                   `401` Enforced by the host
    authenticated                                      backend.

    Caller lacks                                 `403` Enforced by the host
    permission                                         backend.

    S5 cannot produce a     `422` or a domain-specific Preserve the S5
    valid explanation                           status error/status in a
                                                      safe response body.

    Gemini provider                     `502` or `503` Use a stable
    unavailable or timed                               provider-failure
    out                                                mapping and log
                                                      correlation details.

    Unexpected backend                           `500` Do not expose stack
    error                                              traces or secrets.
    ------------------------------------------------------------------------

  This mapping is a host API design recommendation; it is not a built-in
  S5 HTTP status contract.

  ------------------------------------------------------------------------

  ## 10. C2 → S5 → S6 integration

  ### 10.1 Important input requirement

  A generic C2 specialist-agent output is not automatically a valid S5
  request.

  C2's aggregated results identify agent execution, status, output and
  provenance. The S5 explanation request separately requires:

  -   `request_id`;
  -   `explanation_id`;
  -   `domain`;
  -   source agent identity;
  -   original decision;
  -   contributing factors;
  -   evidence records;
  -   optional confidence and warnings; and
  -   user context.

  Therefore, the caller must provide a complete `ExplanationRequest` for
  every selected agent. S5 must not invent missing clinical/device factors
  or evidence from a generic completion message.

  ### 10.2 C2 outer envelope

  The C2 adapter expects the completed C2 envelope to contain:

  ``` json
  {
    "c2_status": "EXECUTION_COMPLETED",
    "execution_authorized": true,
    "execution_status": "SUCCESS",
    "aggregated_result": {
      "request_id": "REQ-CARE-001",
      "decision_id": "DEC-CARE-001",
      "workflow_id": "WF-001",
      "status": "SUCCESS",
      "agent_results": [
        {
          "execution_id": "EXEC-H1-001",
          "agent_id": "H1",
          "agent_name": "Patient Risk Agent",
          "status": "SUCCESS",
          "mock_execution": false,
          "output": {}
        }
      ]
    }
  }
  ```

  The actual C2 response may contain additional fields. The adapter
  validates the required fields and the selected agent's identity/status.
  The orchestration service additionally checks the outer and inner
  request, decision and workflow identifiers.

  ### 10.3 Direct C2 adapter usage

  The C2 adapter exposes `C2Adapter` with:

  -   `build_c2_invocation_envelope(...)`
  -   `invoke_s5_from_c2(...)`

  Example:

  ``` python
  from app.integrations.c2_adapter import C2Adapter

  adapter = C2Adapter()

  integration_response = adapter.invoke_s5_from_c2(
      c2_result=c2_result,
      selected_agent_id="H1",
      explanation_request=complete_h1_explanation_request,
  )

  explanation = integration_response.explanation_response
  ```

  The `explanation_request` must be the complete request described in
  Section 6. The adapter checks that the request ID, decision ID and
  source-agent identity match the selected C2 result. The invocation
  method calls the S5 LangGraph and validates the resulting
  `ExplanationResponse`.

  ### 10.4 S6-compatible operator request

  The S6 `OperatorRequest` contract includes these fields:

  ``` json
  {
    "request_id": "REQ-CARE-001",
    "user_query": "Prepare an operational briefing and explain the selected agent results.",
    "user_id": "operator_001",
    "user_role": "operator",
    "case_id": "CASE-001",
    "workflow_id": "WF-001",
    "request_context": {
      "requested_scope": "selected_agents",
      "source_component": "C2",
      "c1_decision_id": "DEC-CARE-001",
      "c2_execution_status": "SUCCESS"
    },
    "access_context": {},
    "agent_outputs": [
      {
        "agent_id": "H1",
        "agent_name": "Patient Risk Agent",
        "status": "SUCCESS",
        "output": {},
        "provenance": {
          "source_component": "C2",
          "execution_id": "EXEC-H1-001",
          "mock_execution": false
        }
      }
    ],
    "integration_metadata": {
      "workflow_id": "WF-001",
      "decision_id": "DEC-CARE-001",
      "request_id": "REQ-CARE-001"
    }
  }
  ```

  The S6 request schema belongs to the S6 project. S5's adapter accepts an
  S6-compatible dictionary or Pydantic model and preserves the original
  request and original C2 outputs.

  ### 10.5 Add S5 explanations to S6

  The S5 S6 adapter exposes:

  -   `invoke_s5_for_s6(...)`
  -   `build_s6_enriched_request(...)`

  The orchestration service exposes:

  -   `S5OrchestrationService.enrich_s6_request(...)`
  -   `enrich_s6_request_with_s5(...)`

  The orchestration function is the recommended entry point when both the
  completed C2 envelope and the S6 operator request are available.

  Example:

  ``` python
  from app.integrations.orchestration_service import (
      enrich_s6_request_with_s5,
  )

  enriched_operator_request = enrich_s6_request_with_s5(
      c2_result=completed_c2_envelope,
      operator_request=s6_operator_request,
      selected_agent_ids=["H1"],
      explanation_requests={
          "H1": complete_h1_explanation_request
      },
  )
  ```

  For multiple selected agents:

  ``` python
  enriched_operator_request = enrich_s6_request_with_s5(
      c2_result=completed_c2_envelope,
      operator_request=s6_operator_request,
      selected_agent_ids=["H1", "H2"],
      explanation_requests={
          "H1": complete_h1_explanation_request,
          "H2": complete_h2_explanation_request
      },
  )
  ```

  Each mapping key must match the corresponding `source_agent.agent_id` in
  that explanation request and the selected C2 agent.

  ### 10.6 What the S6 adapter appends

  For each selected agent, the adapter appends a separate output shaped
  like:

  ``` json
  {
    "agent_id": "S5",
    "agent_name": "Explanation Agent",
    "status": "SUCCESS",
    "output": {
      "request_id": "REQ-CARE-001",
      "explanation_id": "EXP-CARE-001",
      "domain": "CARE",
      "source_agent_id": "H1",
      "explanation_status": "SUCCESS"
    },
    "provenance": {
      "source_component": "S5",
      "source_agent_id": "H1",
      "source_agent_name": "Patient Risk Agent",
      "source_execution_id": "EXEC-H1-001",
      "mock_execution": false
    }
  }
  ```

  The example is shortened. The actual `output` contains the full
  `ExplanationResponse`.

  The adapter: - preserves the original C2 outputs; - appends S5
  explanation outputs rather than overwriting C2 results; - records the
  source agent and source execution ID; - preserves the source agent's
  mock-execution flag; - increments `s5_explanations_added`; - records
  `s5_selected_source_agents`; and - records
  `s5_integration_source: "S5"`.

  The `mock_execution` flag in the appended explanation provenance
  deliberately reflects the source agent's provenance. An explanation
  generated by a live Gemini call over a mocked source result must not be
  misrepresented as an explanation of verified production data.

  ### 10.7 Pass the enriched request to S6

  After enrichment, the host backend can call the S6 public interface:

  ``` python
  from app.main import process_operator_request

  s6_result = process_operator_request(
      enriched_operator_request
  )
  ```

  This import is an example for the S6 package. In a combined backend, use
  the actual installed S6 package/module name to avoid collisions with
  S5's and the host's own `app` package.

  The sequence is:

  ``` text
  C1 handoff
    |
    v
  C2 completed execution envelope
    |
    +--> S6-compatible OperatorRequest
    |
    +--> Complete ExplanationRequest per selected agent
                  |
                  v
          S5 orchestration service
                  |
                  +--> Validate C2 outer/inner IDs
                  +--> Validate S6 request IDs
                  +--> Validate selected agent identity
                  +--> Validate execution ID and mock provenance
                  +--> Invoke S5 graph for each selected agent
                  +--> Append explanation output(s)
                  |
                  v
          Enriched S6 OperatorRequest
                  |
                  v
          S6 process_operator_request(...)
                  |
                  v
          S6 response
  ```

  ### 10.8 Orchestration validation performed

  The orchestration service checks:

  -   C2 status is `EXECUTION_COMPLETED`;
  -   C2 execution is authorized;
  -   C2 execution status is `SUCCESS`;
  -   C2 aggregated status is `SUCCESS`;
  -   outer and inner C2 `request_id`, `decision_id` and `workflow_id`
      match;
  -   each C2 agent result is successful and has required
      identity/execution fields;
  -   selected agent IDs are non-empty and unique;
  -   S6 request ID and workflow ID match C2;
  -   S6 metadata decision/request/workflow IDs match C2;
  -   S6 context decision ID, when supplied, matches C2;
  -   selected agent exists in both C2 and S6;
  -   selected agent name, execution ID and mock provenance match;
  -   every selected agent has a complete `ExplanationRequest`; and
  -   S5 returns a successful, schema-valid explanation matching the
      source request.

  The orchestration service does not construct the S6 request from
  scratch. It validates and enriches the S6-compatible request supplied by
  the caller.

  ------------------------------------------------------------------------

  ## 11. FastAPI integration for the complete C2 → S5 → S6 flow

  If the existing FastAPI backend already coordinates C2 and S6, the
  orchestration call belongs in the backend's service layer---not inside a
  route that contains all business logic.

  A recommended host-backend structure is:

  ``` text
  backend/
  +-- app/
      +-- api/
      |   +-- routes/
      |       +-- operations.py
      +-- services/
      |   +-- care_compass_pipeline.py
      +-- schemas/
      +-- main.py
  ```

  Example service file: `backend/app/services/care_compass_pipeline.py`

  ``` python
  from typing import Any

  from app.integrations.orchestration_service import (
      enrich_s6_request_with_s5,
  )

  # Import this from the actual S6 package in the host environment.
  from care_compass_s6.app.main import process_operator_request


  def run_c2_s5_s6_pipeline(
      c2_result: dict[str, Any],
      s6_operator_request: dict[str, Any],
      selected_agent_ids: list[str],
      explanation_requests: dict[str, Any],
  ) -> dict[str, Any]:
      """
      Enrich the S6 request with S5 explanations, then invoke S6.

      C2 execution and creation of the S6-compatible request happen
      before this function is called.
      """

      enriched_request = enrich_s6_request_with_s5(
          c2_result=c2_result,
          operator_request=s6_operator_request,
          selected_agent_ids=selected_agent_ids,
          explanation_requests=explanation_requests,
      )

      return process_operator_request(enriched_request)
  ```

  Example FastAPI route:

  ``` python
  from typing import Any

  from fastapi import APIRouter, HTTPException
  from starlette.concurrency import run_in_threadpool

  from app.services.care_compass_pipeline import (
      run_c2_s5_s6_pipeline,
  )

  router = APIRouter(
      prefix="/api/v1/operations",
      tags=["Care Compass Operations"],
  )


  @router.post("/execute")
  async def execute_operations_pipeline(
      payload: dict[str, Any],
  ) -> dict[str, Any]:
      """
      Host-backend example.

      The payload must contain the completed C2 envelope,
      the S6-compatible request, selected agent IDs and a complete
      ExplanationRequest for each selected agent.

      In the actual system, obtain the C2 result and S6 request from
      trusted internal services rather than trusting arbitrary client
      supplied execution results.
      """

      try:
          result = await run_in_threadpool(
              run_c2_s5_s6_pipeline,
              payload["c2_result"],
              payload["s6_operator_request"],
              payload["selected_agent_ids"],
              payload["explanation_requests"],
          )

          return result

      except KeyError as exc:
          raise HTTPException(
              status_code=422,
              detail=f"Missing required pipeline field: {exc}",
          ) from exc

      except Exception as exc:
          # Log protected diagnostic details with a correlation ID.
          raise HTTPException(
              status_code=502,
              detail="Care Compass agent pipeline execution failed.",
          ) from exc
  ```

  This is a wiring example, not a drop-in route for the current production
  backend. The backend must define Pydantic request schemas,
  authentication/authorization, trusted C2 invocation, error mapping,
  logging and timeouts. Do not accept a client-supplied C2 result as
  trusted proof of execution.

  ------------------------------------------------------------------------

  ## 12. Integration rules and data ownership

  ### 12.1 Source of truth

    -----------------------------------------------------------------------
    Information                         Authoritative owner
    ----------------------------------- -----------------------------------
    Original decision and decision      Source specialist agent / upstream
    value                               workflow

    Contributing factors                Source specialist agent

    Evidence content and source IDs     Authorized source system / host
                                        backend

    Upstream confidence and warnings    Source specialist agent

    Plain-language explanation          S5

    Operator synthesis/briefing         S6

    Authentication and authorization    Host API backend

    C2 execution ID and execution       C2
    status                              
    -----------------------------------------------------------------------

  S5 should not overwrite the source decision or reinterpret the source
  agent's confidence.

  ### 12.2 Evidence handling

  The caller must: 1. authenticate the user; 2. authorize access to the
  case/device/record; 3. retrieve the permitted evidence; 4. minimize the
  evidence sent to the model; 5. provide stable evidence IDs and source
  IDs; 6. include the evidence records referenced by the factors; and 7.
  retain the mapping from S5 evidence references to the source system.

  S5 checks reference consistency. The host backend remains responsible
  for the source record's access policy and lifecycle.

  ### 12.3 Mock data

  If C2 indicates `mock_execution: true`, preserve that provenance through
  S5 and S6. Do not label the result as production-verified. S6 uses the
  mock flag when composing its response and disclosures.

  ### 12.4 Multiple selected agents

  The S5 S6 adapter supports a list of selected agent IDs and a mapping
  from agent ID to complete `ExplanationRequest`.

  Use only the agents that need explanation. Each selected agent must have
  its own complete request. If one request is missing, the adapter rejects
  the operation rather than silently inventing missing details.

  ### 12.5 Repeated invocation

  The current adapter appends new S5 entries to `agent_outputs`. The
  caller should avoid invoking the same enrichment operation repeatedly on
  an already enriched request unless duplicate S5 outputs are
  intentionally handled by the host. Use request/workflow idempotency at
  the API orchestration layer if retries are possible.

  ------------------------------------------------------------------------

  ## 13. Security, privacy and production considerations

  S5 is intended to operate in a sensitive healthcare/device environment.
  Before production deployment:

  1.  **Authentication:** Require authenticated service-to-service calls
      or authenticated user requests at the API boundary.
  2.  **Authorization:** Verify the caller's access to the patient, case,
      device, tenant and evidence records before constructing the S5
      request.
  3.  **Data minimization:** Send only the evidence excerpts and metadata
      necessary for the explanation.
  4.  **Secret management:** Keep Gemini credentials in a secret manager
      or protected environment variables.
  5.  **Transport security:** Use HTTPS/TLS for external or
      service-to-service traffic.
  6.  **Network boundaries:** Restrict internal S5 endpoints so they are
      not publicly exposed without an approved access layer.
  7.  **Logging:** Log request IDs, workflow IDs, status and latency.
      Avoid logging API keys, full prompts, full patient records or
      sensitive evidence.
  8.  **Timeouts:** Configure provider and API timeouts. Decide how the
      caller handles slow model responses.
  9.  **Retries:** Retry only appropriate transient provider failures.
      Avoid duplicate downstream side effects.
  10. **Rate limits:** Apply request and concurrency limits at the API
      gateway/backend.
  11. **Model governance:** Validate the approved Gemini model, region,
      data-processing terms and organizational policy before sending
      regulated data.
  12. **Evaluation:** Evaluate explanation faithfulness, unsupported
      claims, language quality and role suitability with domain-approved
      test cases.
  13. **Human oversight:** Do not use S5 explanations as autonomous
      clinical decisions or as a replacement for the responsible
      professional's judgment.
  14. **Auditability:** Preserve source agent, request, decision, evidence
      and execution identifiers for traceability.

  The S5 code does not itself implement all of these controls. They must
  be provided by the host backend and deployment platform.

  ------------------------------------------------------------------------

  ## 14. Error handling and troubleshooting

  ### 14.1 Input validation error

  **Cause:** Missing required fields, unsupported domain/decision type,
  duplicate IDs or unexpected fields.

  **Action:** Validate the request against `app/models/input_schema.py`.
  Confirm that the host sends the complete request contract.

  ### 14.2 Evidence mapping/reference warning or failure

  **Cause:** A factor references an evidence ID that is not present in the
  request, or evidence source information is incomplete.

  **Action:** Retrieve the correct authorized evidence and ensure IDs are
  consistent. Do not simply mark an invalid reference as valid.

  ### 14.3 Gemini configuration or provider error

  **Cause:** Missing/invalid key, missing model name, network failure,
  quota/rate limit or provider-side error.

  **Action:** - verify that `GEMINI_API_KEY` or `GOOGLE_API_KEY` is
  configured; - verify `GEMINI_MODEL`; - check network connectivity and
  provider quota; - inspect protected application logs; and - avoid
  printing the API key.

  ### 14.4 Output validation failure

  **Cause:** Gemini output is not valid JSON, does not match the output
  schema, contains mismatched identifiers, or references factors/evidence
  outside the supplied request.

  **Action:** Inspect the validation failure in protected logs and test
  with a controlled input. Do not bypass output validation to force a
  success response.

  ### 14.5 C2 adapter rejects the request

  **Check:** - `c2_status` is `EXECUTION_COMPLETED`; -
  `execution_authorized` is `true`; - `execution_status` and aggregated
  status are `SUCCESS`; - selected agent exists exactly once and
  succeeded; - request/decision/workflow identifiers match; - a complete
  `ExplanationRequest` is supplied; and - source agent ID/name match the
  selected C2 agent.

  ### 14.6 S6 adapter rejects the request

  **Check:** - the S6 request contains an `agent_outputs` list; - selected
  C2 agent output exists and succeeded; - provenance includes execution ID
  and `mock_execution`; - explanation request agent identity matches the
  selected output; - explanation request decision ID matches the S6
  decision ID; and - S5 returned a successful schema-valid response.

  ### 14.7 Requests dependency warning

  A warning such as:

  ``` text
  RequestsDependencyWarning: urllib3 or chardet/charset_normalizer
  doesn't match a supported version
  ```

  is a Python environment dependency compatibility warning. It is not
  itself an S5 workflow failure. Check the installed dependency
  compatibility in the active virtual environment and resolve it through a
  tested dependency lock/update rather than randomly upgrading packages in
  the shared backend environment.

  ------------------------------------------------------------------------

  ## 15. Testing strategy

  ### 15.1 Unit tests

  Unit tests cover individual services and contracts, including:

  -   request validation;
  -   factor mapping;
  -   evidence-reference validation;
  -   uncertainty/confidence handling;
  -   prompt construction;
  -   Gemini service behavior with controlled clients;
  -   output parsing and validation; and
  -   confidence preservation.

  ### 15.2 Scenario tests

  Scenario tests exercise representative CARE and DEVICE explanation
  requests and shared-agent behavior.

  ### 15.3 Integration tests

  Integration tests cover:

  -   LangGraph workflow execution using controlled/mocked generation;
  -   C2 contract validation;
  -   S6 contract validation;
  -   selected-agent matching;
  -   C2/S6 identifier consistency;
  -   multi-agent selection;
  -   missing explanation requests;
  -   preservation of original C2 outputs;
  -   execution ID and mock provenance consistency; and
  -   orchestration error paths.

  ### 15.4 Live sample tests

  The following two application-level tests were run successfully with
  Gemini during development:

    Scenario    Source agent   Domain   Observed result
    ----------- -------------- -------- -----------------
    CARE H1     H1             CARE     `SUCCESS`
    DEVICE M4   M4             DEVICE   `SUCCESS`

  These tests demonstrate live explanation generation for the supplied
  sample inputs. They do not prove production data correctness or full
  end-to-end integration with all specialist agents.

  ### 15.5 Full regression command

  ``` powershell
  python -m pytest -v
  ```

  Latest reported result during development:

  ``` text
  134 passed
  ```

  Always run the test suite again after changing code, dependencies,
  schemas or the host integration.

  ------------------------------------------------------------------------

  ## 16. Deployment guidance

  S5 can be deployed in the same runtime as the host FastAPI backend or as
  a separate internal service.

  ### 16.1 Same-runtime deployment

  -   Install compatible S5 dependencies in the backend environment.
  -   Package S5 under a unique Python import namespace.
  -   Inject Gemini credentials through the platform's secret mechanism.
  -   Initialize the S5 graph/service at application startup or through a
      controlled dependency provider.
  -   Call the synchronous S5 operation using a threadpool from
      asynchronous FastAPI routes.
  -   Set API-level timeouts, concurrency limits and request-size limits.
  -   Keep S5 and host backend tests in CI.

  ### 16.2 Separate internal service deployment

  If S5 is deployed independently:

  1.  Add a FastAPI wrapper around `process_explanation_request`.
  2.  Define the request and response schemas in the service API.
  3.  Add service-to-service authentication.
  4.  Restrict network ingress to authorized internal callers.
  5.  Inject the Gemini key from a secret manager.
  6.  Configure timeouts and bounded retries.
  7.  Return stable error responses and correlation IDs.
  8.  Add health/readiness checks and structured logs.
  9.  Publish the service's OpenAPI contract to the backend integration
      team.
  10. Test the deployed service using the same CARE and DEVICE sample
      requests.

  A Dockerfile, Kubernetes manifest, cloud deployment configuration and
  standalone S5 HTTP service are not included in the current S5
  implementation described here. Add them according to the target platform
  and deployment standards.

  ------------------------------------------------------------------------

  ## 17. Known limitations and integration readiness

  ### Implemented and tested in S5

  -   LangGraph explanation workflow;
  -   Gemini generation service;
  -   structured request and response schemas;
  -   factor mapping;
  -   evidence-reference validation;
  -   confidence and uncertainty preservation;
  -   prompt generation;
  -   output validation;
  -   application entry point;
  -   C2 adapter;
  -   S6 adapter;
  -   multi-agent orchestration service; and
  -   regression tests.

  ### Requires real system integration / deployment verification

  -   connection to each teammate's actual specialist-agent output
      interface;
  -   production source-data retrieval and evidence authorization;
  -   real C1 → C2 → S5 → S6 end-to-end execution;
  -   deployment-specific FastAPI route and authentication;
  -   production secret management and network policy;
  -   performance/load testing and timeout/retry policy;
  -   domain evaluation and semantic faithfulness review; and
  -   operational monitoring and production sign-off.

  The adapters and orchestration tests performed during S5 development use
  mock C2/S6 payloads and mock graph outputs. The complete production
  pipeline should be marked as pending until the actual agent interfaces
  and deployment environment have been tested.

  ------------------------------------------------------------------------

  ## 18. Integration checklist for the FastAPI team

  ### Before calling S5

  -   [ ] Authenticate the API caller.
  -   [ ] Authorize access to the patient/case/device and evidence.
  -   [ ] Obtain a successful upstream specialist-agent result.
  -   [ ] Preserve the source agent ID, name and execution ID.
  -   [ ] Construct a complete `ExplanationRequest`.
  -   [ ] Include the original decision and decision ID.
  -   [ ] Include all contributing factors to be explained.
  -   [ ] Include evidence records for the referenced evidence IDs.
  -   [ ] Include upstream confidence and warnings without alteration.
  -   [ ] Supply the intended user role and language.
  -   [ ] Confirm Gemini configuration is available to the S5 runtime.

  ### During S5 invocation

  -   [ ] Use `process_explanation_request()` for direct application
      invocation, or the C2/S6 adapter/orchestration entry point for
      internal integration.
  -   [ ] Set a bounded request timeout.
  -   [ ] Preserve the request and workflow correlation identifiers.
  -   [ ] Do not log secrets or unnecessary sensitive data.
  -   [ ] Handle non-success S5 statuses explicitly.

  ### Before passing to S6

  -   [ ] Confirm the selected agent exists and succeeded.
  -   [ ] Confirm the explanation request matches the selected agent and
      decision.
  -   [ ] Preserve C2 output and provenance.
  -   [ ] Preserve mock/real provenance.
  -   [ ] Append the S5 explanation as a separate agent output.
  -   [ ] Do not add S5 evidence references to S6's evidence-source list
      as if they were newly verified source records.
  -   [ ] Pass the enriched request to the S6 application.
  -   [ ] Preserve S6's mock-data disclosure and limitations.

  ### Before production release

  -   [ ] Run all S5 regression tests.
  -   [ ] Run live CARE and DEVICE tests with approved non-production
      data.
  -   [ ] Test the actual C2 and S6 interfaces.
  -   [ ] Test authentication and authorization failures.
  -   [ ] Test provider timeout, rate limit and unavailable cases.
  -   [ ] Verify logging, monitoring, secret handling and audit
      traceability.
  -   [ ] Obtain required security, privacy and domain-owner approvals.

  ------------------------------------------------------------------------

  ## 19. Quick reference --- public Python interfaces

    --------------------------------------------------------------------------------------------------------------------
    Interface                                         Module                                     Purpose
    ------------------------------------------------- ------------------------------------------ -----------------------
    `process_explanation_request(request_payload)`    `app.main`                                 Process one complete S5
                                                                                                request and return a
                                                                                                JSON-compatible
                                                                                                application result.

    `S5Application`                                   `app.main`                                 Application wrapper
                                                                                                around request
                                                                                                processing.

    `explanation_graph`                               `app.graph.workflow`                       Compiled S5 LangGraph
                                                                                                workflow.

    `C2Adapter.build_c2_invocation_envelope(...)`     `app.integrations.c2_adapter`              Validate C2 and
                                                                                                construct the S5
                                                                                                invocation envelope.

    `C2Adapter.invoke_s5_from_c2(...)`                `app.integrations.c2_adapter`              Invoke S5 from a
                                                                                                selected C2 result.

    `invoke_s5_for_s6(...)`                           `app.integrations.s6_adapter`              Enrich an S6-compatible
                                                                                                request with selected
                                                                                                S5 explanations.

    `build_s6_enriched_request(...)`                  `app.integrations.s6_adapter`              Descriptive alias for
                                                                                                S6 enrichment.

    `S5OrchestrationService.enrich_s6_request(...)`   `app.integrations.orchestration_service`   Validate C2/S6 handoff
                                                                                                and invoke S5
                                                                                                enrichment.

    `enrich_s6_request_with_s5(...)`                  `app.integrations.orchestration_service`   Public convenience
                                                                                                function for C2 → S5 →
                                                                                                S6 orchestration.
    --------------------------------------------------------------------------------------------------------------------

  The exact function signatures in the checked-out source are
  authoritative. Keep this README synchronized with the code whenever an
  interface changes.

  ------------------------------------------------------------------------

  ## 20. Ownership boundary

  S5 owns explanation generation, explanation-specific validation and the
  S5 integration adapters/orchestration code in this repository.

  The host FastAPI backend owns: - HTTP routes and OpenAPI exposure; -
  authentication and authorization; - case/patient/device access
  control; - source-data retrieval; - construction of complete explanation
  requests; - C2 and S6 invocation order; - API error/status mapping; -
  request tracing, audit and rate limiting; and - deployment and
  operational controls.

  C2 owns specialist-agent execution and its execution metadata. S6 owns
  operator-facing synthesis. S5 must remain a bounded explanation
  component and must not silently assume responsibilities belonging to
  those systems.
