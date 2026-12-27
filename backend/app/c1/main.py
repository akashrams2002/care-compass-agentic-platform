import uuid

from app.c1.graph.workflow import c1_app


# =========================================================
# RUN C1
# =========================================================

def run_c1(user_input: str) -> dict:
    """
    Executes the Care Compass C1 Router.
    """

    initial_state = {
        "request_id": str(uuid.uuid4()),
        "user_input": user_input,
        "request_context": {},
        "status": "received",
        "clarification_required": False,
        "route_outcome": "PENDING",
    }

    result = c1_app.invoke(initial_state)

    return result


# =========================================================
# DISPLAY AGENT CHAIN
# =========================================================

def display_agent_chain(result: dict) -> None:
    """
    Displays the selected agent execution groups
    and conditional shared services.

    C1 selects agents; C2 executes them.
    """

    print("\n--- AGENT CHAIN SELECTION ---")

    selection_status = result.get(
        "agent_selection_status",
        "not_started"
    )

    if str(selection_status).lower() != "success":

        print("Agent Chain Status:", selection_status)

        if result.get("agent_selection_error"):
            print(
                "Agent Selection Error:",
                result["agent_selection_error"]
            )

        return

    print("Agent Chain Status: SUCCESS")
    print("Total Agents:", result.get("total_agents", 0))

    execution_groups = result.get(
        "selected_agent_chain",
        []
    )

    if not execution_groups:
        print("No execution groups selected.")

    for group in execution_groups:

        print(
            f"\n{group['group_id']} "
            f"({group['mode'].upper()})"
        )

        for position, agent in enumerate(
            group["agents"],
            start=1
        ):

            print(
                f"  {position}. "
                f"{agent['demo']}/{agent['agent_id']}"
            )

            print(
                "     Component:",
                agent.get("component")
            )

            print(
                "     Type:",
                agent.get("component_type")
            )

            print(
                "     Responsibility:",
                agent.get("responsibility")
            )

    # -----------------------------------------
    # CONDITIONAL SHARED SERVICES
    # -----------------------------------------

    print("\n--- CONDITIONAL SHARED SERVICES ---")

    services = result.get(
        "conditional_shared_services",
        {}
    )

    if not services:

        print("No conditional shared services configured.")

    elif isinstance(services, dict):

        for service_id, service in services.items():

            print(
                f"\n{service_id} - "
                f"{service.get('demo', 'SHARED')}/{service_id}"
            )

            print(
                "  Component:",
                service.get("component", "Not specified")
            )

            print(
                "  Invocation Status:",
                "Conditional - Not invoked by C1"
            )

            conditions = service.get("invoke_when", [])

            if conditions:

                print("  Invocation Conditions:")

                for condition in conditions:
                    print("    -", condition)

            else:
                print("  No invocation conditions specified.")

    else:

        print(
            "Unexpected conditional shared services format:",
            type(services).__name__
        )

    # -----------------------------------------
    # CONFIGURATION STATUS
    # -----------------------------------------

    routing_output = result.get("routing_output", {})

    print(
        "\nConfiguration Status:",
        routing_output.get(
            "configuration_status",
            "UNKNOWN"
        )
    )

    print(
        "Execution Started:",
        routing_output.get("execution_started", False)
    )


# =========================================================
# DISPLAY ROUTING DECISION
# =========================================================

def display_routing_decision(result: dict) -> None:
    """
    Displays the final C1 routing decision
    and C2 handoff preparation status.
    """

    print("\n--- ROUTING DECISION / C2 HANDOFF ---")

    decision = result.get("routing_decision")

    if not isinstance(decision, dict) or not decision:

        print("Routing Decision: NOT GENERATED")

        print(
            "Reason:",
            result.get(
                "error_message",
                "No routing decision available."
            )
        )

        return

    print("Decision ID:", decision.get("decision_id"))
    print("Request ID:", decision.get("request_id"))
    print("Router:", decision.get("router"))

    print("Decision Status:", decision.get("status"))
    print("Routing Ready:", decision.get("routing_ready"))

    handoff = decision.get("handoff", {})

    print("Handoff Target:", handoff.get("target"))
    print("Handoff Ready:", handoff.get("ready"))

    print(
        "Execution Permission:",
        handoff.get("execution_permission")
    )

    print(
        "Execution Started:",
        decision.get("execution_started")
    )

    workflow = decision.get("workflow", {})

    print("\nSelected Workflow:")
    print("  ID:", workflow.get("workflow_id"))
    print("  Name:", workflow.get("workflow_name"))

    validation = decision.get("validation", {})

    print(
        "\nValidation Status:",
        validation.get("validation_status")
    )

    errors = validation.get("validation_errors", [])

    if errors:

        print("Validation Errors:")

        for error in errors:
            print("  -", error)

    print(
        "\nC2 Handoff Status:",
        result.get("routing_decision_status", "UNKNOWN")
    )


# =========================================================
# DISPLAY FINAL ROUTING OUTCOME
# =========================================================

def display_final_outcome(result: dict) -> None:
    """
    Displays the user-facing outcome of C1.
    """

    outcome = result.get("route_outcome", "UNKNOWN")

    print("\n--- FINAL C1 OUTCOME ---")
    print("Outcome:", outcome)

    if outcome == "READY_FOR_C2":

        print(
            "C1 successfully selected and validated "
            "the workflow and agent chain."
        )

        print(
            "The routing decision is ready for C2. "
            "No agent execution has started."
        )

    elif outcome == "CLARIFICATION_REQUIRED":

        print("C1 needs more information.")

        print(
            result.get(
                "clarification_message",
                result.get("error_message", "")
            )
        )

    elif outcome == "FALLBACK":

        print(
            "C1 could not find a matching configured scenario workflow."
        )

        print(
            result.get(
                "fallback_message",
                result.get("error_message", "")
            )
        )

    elif outcome == "REJECTED":

        print("C1 rejected the incoming request.")

        print(result.get("error_message", ""))

    elif outcome == "ERROR":

        print("C1 encountered an internal processing error.")

        print(
            result.get(
                "error_message",
                "An unexpected error occurred."
            )
        )

    else:

        print("C1 returned an unrecognized outcome.")

        if result.get("error_message"):
            print("Details:", result["error_message"])


# =========================================================
# MAIN PROGRAM
# =========================================================

if __name__ == "__main__":

    print("\n======================================")
    print("       CARE COMPASS - C1 ROUTER")
    print("======================================")

    query = input(
        "\nEnter your Care Compass request: "
    )

    result = run_c1(query)

    print("\n========== C1 ROUTER RESULT ==========")

    print("Request ID:", result.get("request_id"))

    print("\n--- CLASSIFICATION ---")

    print("User Input:", result.get("user_input"))
    print("Intent:", result.get("intent"))
    print("Domain:", result.get("domain"))
    print("Entities:", result.get("entities"))
    print("Confidence:", result.get("confidence"))

    print("\n--- WORKFLOW SELECTION ---")

    print("Workflow ID:", result.get("selected_workflow"))
    print("Workflow Name:", result.get("workflow_name"))
    print("Workflow Resources:", result.get("workflow_resources"))

    display_agent_chain(result)

    display_routing_decision(result)

    display_final_outcome(result)

    print("\n--- EXECUTION STATUS ---")

    print("Status:", result.get("status"))

    print(
        "Clarification Required:",
        result.get("clarification_required")
    )

    if result.get("error_message"):
        print("Error:", result["error_message"])

    print("\n======================================")
