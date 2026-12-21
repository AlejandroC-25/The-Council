"""Run one council agent on a frozen dossier and validate its structured output."""
import json
import sys
import time
from datetime import datetime
from pathlib import Path

from ollama import ResponseError, chat, ps, show
from pydantic import ValidationError

from council.config import MODEL_OPTIONS, ROLE_MODELS, ROLE_OPTIONS, THINK
from council.dossier import load_dossier, render_dossier
from council.factcheck import check_thesis
from council.prompts import PROMPT_VERSION, SYSTEM_PROMPTS
from council.schemas import Thesis

RUNS_DIR = Path("data/runs")
_THINKING = {}


def supports_thinking(model):
    """Ask Ollama once per model whether it has a reasoning mode."""
    if model not in _THINKING:
        try:
            _THINKING[model] = "thinking" in (show(model).capabilities or [])
        except Exception:
            _THINKING[model] = False
    return _THINKING[model]


def _wait_until_unloaded(timeout=30):
    """keep_alive=0 unloads in the background; loading the next model too early
    crashes CUDA on an 8 GB GPU. Wait until Ollama reports no loaded models."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        if not ps().models:
            return
        time.sleep(1)


def run_agent(role, user_content, schema, model=None, think=None):
    model = model or ROLE_MODELS[role]
    wanted = THINK.get(role, False) if think is None else think
    use_think = bool(wanted) and supports_thinking(model)
    start = time.perf_counter()
    _wait_until_unloaded()
    for attempt in range(3):
        try:
            response = chat(
                model=model,
                messages=[{"role": "system", "content": SYSTEM_PROMPTS[role]},
                          {"role": "user", "content": user_content}],
                format=schema.model_json_schema(),
                options={**MODEL_OPTIONS, **ROLE_OPTIONS.get(role, {})},
                think=use_think,
                keep_alive=0,  # unload right after answering: one 8 GB GPU, one model at a time
            )
            break
        except ResponseError:
            if attempt == 2:
                raise
            time.sleep(5 * (attempt + 1))  # 5 s, then 10 s
            _wait_until_unloaded()
    seconds = round(time.perf_counter() - start, 1)
    raw = response.message.content
    thinking = getattr(response.message, "thinking", None)
    try:
        output, error = schema.model_validate_json(raw), None
    except ValidationError as exc:
        output, error = None, str(exc)
    return {"role": role, "model": model, "seconds": seconds, "output": output, "raw": raw,
            "error": error, "thinking": thinking, "think_used": use_think}


def save_run(result, ticker, dossier_created, check):
    """Store every run so it can be re-checked or scored later without re-running the model."""
    RUNS_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    path = RUNS_DIR / f"{stamp}_{ticker}_{result['role']}_{result['model'].replace(':', '-')}.json"
    record = {key: result[key] for key in ("role", "model", "seconds", "raw", "error", "think_used")}
    record.update({"ticker": ticker, "dossier_created": dossier_created,
                   "prompt_version": PROMPT_VERSION, "options": MODEL_OPTIONS, "fact_check": check})
    path.write_text(json.dumps(record, indent=2, ensure_ascii=False), encoding="utf-8")
    return path


def print_thesis(result, dossier_text):
    print(f"\n=== {result['role']} | {result['model']} | {result['seconds']} s ===")
    if result["error"]:
        print(f"INVALID FORMAT:\n{result['error']}\n\nRaw output:\n{result['raw']}")
        return None
    thesis = result["output"]
    print(f"Conviction: {thesis.conviction}/10")
    for i, arg in enumerate(thesis.arguments, 1):
        print(f"{i}. {arg.claim}\n   Evidence: {arg.evidence}")
    print(f"Key condition: {thesis.key_condition}")
    check = check_thesis(thesis, dossier_text)
    print(f"\nFact check: {check['numbers']} numbers, {len(check['untraceable'])} not in dossier: "
          f"{', '.join(check['untraceable']) or 'none'}")
    return check


if __name__ == "__main__":
    ticker = (sys.argv[1] if len(sys.argv) > 1 else "NVDA").upper()
    role = sys.argv[2] if len(sys.argv) > 2 else "adventurer"
    model = sys.argv[3] if len(sys.argv) > 3 else None
    dossier = load_dossier(ticker)
    text = render_dossier(dossier)
    result = run_agent(role, text, Thesis, model)
    check = print_thesis(result, text)
    print(f"Saved: {save_run(result, ticker, dossier['created'], check)}")