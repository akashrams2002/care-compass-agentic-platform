
from app.routing.workflow_selector import select_workflow


test_cases = [
    ("logistics", "storm_disruption"),
    ("clinical", "missed_therapy"),
    ("medtech", "device_failure"),
    ("medtech", "device_recall"),
    ("medtech", "firmware_update")
]


for domain, intent in test_cases:

    result = select_workflow(domain, intent)

    print("\nInput:")
    print("Domain:", domain)
    print("Intent:", intent)

    if result:
        print("Selected workflow:", result["workflow_id"])
        print("Workflow name:", result["workflow_name"])
    else:
        print("No matching workflow found.")
