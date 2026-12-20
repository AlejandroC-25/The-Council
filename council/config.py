"""Council configuration. Change models here, never in the code."""
ROLE_MODELS = {
    "adventurer": "gemma4:e4b",
    "devils_advocate": "ministral-3:8b",
    "judge": "qwen3.5:9b",
}
MODEL_OPTIONS = {"temperature": 0.3, "num_ctx": 8192}
# Per-role overrides: the judge reasons first, so it needs more context room
ROLE_OPTIONS = {"judge": {"num_ctx": 12288}}
THINK = {"adventurer": False, "devils_advocate": False, "judge": True}
