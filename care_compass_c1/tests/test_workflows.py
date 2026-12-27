
import json

from pathlib import Path

config_path = (
    Path(__file__).parent
    / "app"
    / "config"
    / "workflows.json"
)

with open(config_path, "r", encoding="utf-8") as file:
    data = json.load(file)

workflows = data["workflows"]

print("Total workflows:", len(workflows))

for workflow in workflows:
    print(
        workflow["workflow_id"],
        "-",
        workflow["workflow_name"]
    )

print("\nWorkflow configuration loaded successfully!")
