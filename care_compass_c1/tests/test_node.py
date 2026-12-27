from app.graph.nodes import classification_node

initial_state = {
    "request_id": "REQ001",
    "user_input": "Find patient records for patient P1001.",
    "request_context": {}
}

result = classification_node(initial_state)

print("\nLangGraph Node Result:")
print(result)
