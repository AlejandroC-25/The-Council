"""The full council: Adventurer -> Devil's Advocate -> Judge -> verdict, one model at a time.
Usage: python -m council.orchestrator TICKER [--bear-first]"""
import json
import sys
from datetime import datetime
from pathlib import Path
from typing import TypedDict

from langgraph.graph import END, START, StateGraph

from council.agents import print_thesis, run_agent
from council.config import MODEL_OPTIONS, ROLE_MODELS, THINK
from council.dossier import load_dossier, render_dossier
from council.factcheck import check_judge, check_thesis
from council.prompts import JUDGE_PROMPT_VERSION, PROMPT_VERSION
from council.schemas import JudgeReport, Thesis

DIMENSIONS = ["growth", "profitability", "financial_health", "valuation", "risks_and_catalysts"]
COUNCILS_DIR = Path("data/councils")


class CouncilState(TypedDict, total=False):
    dossier: dict
    dossier_text: str
    models: dict
    judge_order: str
    adventurer: dict
    devils_advocate: dict
    judge: dict
    verdict: dict


def _thesis_node(role):
    def node(state):
        print(f"> {role} ({state['models'][role]})...", flush=True)
        result = run_agent(role, state["dossier_text"], Thesis, state["models"][role])
        result["check"] = check_thesis(result["output"], state["dossier_text"]) if result["output"] else None
        print(f"  done in {result['seconds']} s", flush=True)
        return {role: result}
    return node


def _thesis_block(title, result):
    if result["output"] is None:
        return f"## {title}\nThis agent returned an invalid output. Ignore this side."
    thesis = result["output"]
    arguments = "\n".join(f"{i}. {a.claim}\n   Evidence: {a.evidence}"
                          for i, a in enumerate(thesis.arguments, 1))
    untraceable = ", ".join(result["check"]["untraceable"]) or "none"
    return (f"## {title} (conviction {thesis.conviction}/10)\n{arguments}\n"
            f"Key condition: {thesis.key_condition}\n"
            f"Fact check, numbers not found in the dossier: {untraceable}")


def judge_node(state):
    print(f"> judge ({state['models']['judge']})...", flush=True)
    bull = _thesis_block("Adventurer (bull thesis)", state["adventurer"])
    bear = _thesis_block("Devil's Advocate (bear thesis)", state["devils_advocate"])
    theses = [bull, bear] if state["judge_order"] == "bull_first" else [bear, bull]
    content = f"{state['dossier_text']}\n\n# Council theses\n\n" + "\n\n".join(theses)
    result = run_agent("judge", content, JudgeReport, state["models"]["judge"])
    result["fallback"] = False
    if result["error"] and THINK.get("judge"):
        print("  invalid output with reasoning; retrying without it", flush=True)
        retry = run_agent("judge", content, JudgeReport, state["models"]["judge"], think=False)
        retry["seconds"] = round(result["seconds"] + retry["seconds"], 1)
        retry["fallback"] = True
        result = retry
    result["check"] = check_judge(result["output"], state["dossier_text"]) if result["output"] else None
    print(f"  done in {result['seconds']} s", flush=True)
    return {"judge": result}


def verdict_node(state):
    """The verdict is computed by code, never by a model."""
    if not state["dossier"]["coverage"]["ok"]:
        return {"verdict": {"label": "No verdict", "score": None, "reason": "incomplete data coverage"}}
    report = state["judge"]["output"]
    if report is None:
        return {"verdict": {"label": "No verdict", "score": None, "reason": "invalid judge output"}}
    score = sum(getattr(report, d).score for d in DIMENSIONS) / len(DIMENSIONS)
    label = "Invest" if score >= 7 else "Wait" if score >= 5 else "Discard"
    return {"verdict": {"label": label, "score": round(score, 1), "reason": None}}


def build_graph():
    graph = StateGraph(CouncilState)
    graph.add_node("run_adventurer", _thesis_node("adventurer"))
    graph.add_node("run_devils_advocate", _thesis_node("devils_advocate"))
    graph.add_node("run_judge", judge_node)
    graph.add_node("compute_verdict", verdict_node)
    graph.add_edge(START, "run_adventurer")
    graph.add_edge("run_adventurer", "run_devils_advocate")
    graph.add_edge("run_devils_advocate", "run_judge")
    graph.add_edge("run_judge", "compute_verdict")
    graph.add_edge("compute_verdict", END)
    return graph.compile()


def initial_state(dossier, models=None, judge_order="bull_first"):
    return {"dossier": dossier, "dossier_text": render_dossier(dossier),
            "models": {**ROLE_MODELS, **(models or {})}, "judge_order": judge_order}


def stream_council(dossier, models=None, judge_order="bull_first"):
    """Yield (node_name, state) each time a node finishes, so a UI can update live."""
    state = initial_state(dossier, models, judge_order)
    for chunk in build_graph().stream(state, stream_mode="updates"):
        for node, update in chunk.items():
            state.update(update)
            yield node, state


def run_council(ticker, models=None, judge_order="bull_first"):
    return build_graph().invoke(initial_state(load_dossier(ticker), models, judge_order))


def to_record(state):
    """JSON-safe snapshot of a council, complete or in progress."""
    def pack(result):
        if not result:
            return None
            return {key: result.get(key) for key in
                ("model", "seconds", "raw", "error", "check", "thinking", "fallback", "think_used")}

    dossier = state["dossier"]
    return {"ticker": dossier["ticker"], "dossier_created": dossier["created"],
            "prompt_version": PROMPT_VERSION, "judge_prompt_version": JUDGE_PROMPT_VERSION,
            "options": MODEL_OPTIONS, "think": THINK, "judge_order": state["judge_order"],
            "models": state["models"],
            "adventurer": pack(state.get("adventurer")),
            "devils_advocate": pack(state.get("devils_advocate")),
            "judge": pack(state.get("judge")), "verdict": state.get("verdict")}


def save_council(state):
    COUNCILS_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    path = COUNCILS_DIR / f"{stamp}_{state['dossier']['ticker']}.json"
    path.write_text(json.dumps(to_record(state), indent=2, ensure_ascii=False), encoding="utf-8")
    return path


def print_judge(result):
    print(f"\n=== judge | {result['model']} | {result['seconds']} s ===")
    if result["error"]:
        print(f"INVALID FORMAT:\n{result['error']}\n\nRaw output:\n{result['raw']}")
        return
    report = result["output"]
    for name in DIMENSIONS:
        d = getattr(report, name)
        print(f"  {name:<20} {d.score:>2}/10  winner: {d.winner:<16} {d.reason}")
    print("Unsupported claims:")
    for claim in report.unsupported_claims or ["none"]:
        print(f"  - {claim}")
    print(f"Deciding point: {report.deciding_point}")
    print(f"What would change it: {report.what_would_change}")
    check = result["check"]
    print(f"\nJudge fact check: {check['numbers']} numbers, {len(check['untraceable'])} not in dossier: "
          f"{', '.join(check['untraceable']) or 'none'}")


if __name__ == "__main__":
    ticker = (sys.argv[1] if len(sys.argv) > 1 else "NVDA").upper()
    order = "bear_first" if "--bear-first" in sys.argv else "bull_first"
    final = run_council(ticker, judge_order=order)
    print_thesis(final["adventurer"], final["dossier_text"])
    print_thesis(final["devils_advocate"], final["dossier_text"])
    print_judge(final["judge"])
    v = final["verdict"]
    score = f" ({v['score']} / 10)" if v["score"] is not None else ""
    print(f"\n>>> VERDICT: {v['label']}{score}" + (f" - {v['reason']}" if v["reason"] else ""))
    print(f"Saved: {save_council(final)}")