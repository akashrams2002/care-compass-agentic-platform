"""Build a test handoff through the existing C1 selector and validator."""
from app.c1.routing.agent_selector import select_agent_chain
from app.c1.routing.routing_decision import build_routing_decision


def c1_handoff():
    chain = select_agent_chain("SCN3")
    return build_routing_decision(
        workflow_id="SCN3",
        selected_chain=chain,
        classification={"intent": "test_workflow", "domain": "CARE", "confidence": 1.0},
        request_id="C2-INTEGRATION-TEST",
    )
