from app.classification.intent_classifier import get_classifier
from app.classification.prompts import CLASSIFICATION_PROMPT


classifier = get_classifier()

user_input = "Find patient records for patient P1001."

prompt = CLASSIFICATION_PROMPT.format(
    user_input=user_input
)

result = classifier.invoke(prompt)

print("\nClassification Result:")
print(result.model_dump_json(indent=2))