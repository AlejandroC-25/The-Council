"""Council configuration. Change models here, never in the code."""
ROLE_MODELS = {
    "adventurer": "gemma4:e4b",
    "devils_advocate": "ministral-3:8b",
    "judge": "qwen3.5:9b",
}
MODEL_OPTIONS = {"temperature": 0.3, "num_ctx": 8192}
THINK = False