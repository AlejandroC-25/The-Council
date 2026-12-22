"""Summarize the rotation experiment from the saved councils. Works on partial results.
Usage: python -m council.analyze"""
import json
from pathlib import Path

import pandas as pd

EXP_DIR = Path("data/experiment")
OUT_DIR = EXP_DIR / "analysis"
ROLES = ["adventurer", "devils_advocate", "judge"]
DIMENSIONS = ["growth", "profitability", "financial_health", "valuation", "risks_and_catalysts"]
SHORT = {"gemma4:e4b": "gemma", "ministral-3:8b": "ministral", "qwen3.5:9b": "qwen"}


def load_records():
    return [json.loads(p.read_text(encoding="utf-8")) for p in sorted(EXP_DIR.glob("c*.json"))]


def config_label(models):
    return " / ".join(SHORT.get(models[role], models[role]) for role in ROLES)


def agent_table(records):
    """One row per agent output: format, traceability, conviction or ties, time."""
    rows = []
    for r in records:
        for role in ROLES:
            a = r.get(role) or {}
            if not a:
                continue  # first 22 councils kept only their verdict
            check = a.get("check") or {}
            row = {"id": r["experiment_id"], "ticker": r["ticker"], "config": r["config"], "kind": r["kind"],
                   "role": role, "model": SHORT.get(a.get("model"), a.get("model")),
                   "seconds": a.get("seconds"), "invalid": bool(a.get("error")),
                   "numbers": check.get("numbers"), "untraceable": len(check["untraceable"]) if check else None,
                   "fallback": bool(a.get("fallback")), "conviction": None, "tie_share": None}
            if a.get("raw") and not a.get("error"):
                parsed = json.loads(a["raw"])
                if role == "judge":
                    winners = [parsed[d]["winner"] for d in DIMENSIONS]
                    row["tie_share"] = winners.count("tie") / len(winners)
                else:
                    row["conviction"] = parsed["conviction"]
            rows.append(row)
    df = pd.DataFrame(rows)
    df["untraceable_share"] = df["untraceable"] / df["numbers"].where(df["numbers"] > 0)
    return df


def verdict_table(records):
    return pd.DataFrame([{
        "id": r["experiment_id"], "config": r["config"], "setup": config_label(r["models"]),
        "kind": r["kind"], "repeat": r["repeat"], "ticker": r["ticker"], "order": r["judge_order"],
        "judge": SHORT.get(r["models"]["judge"]), "label": r["verdict"]["label"],
        "score": r["verdict"]["score"], "minutes": r.get("minutes"),
    } for r in records])


def section(title, frame):
    print(f"\n=== {title} ===")
    print(frame.to_string())


def main():
    records = load_records()
    if not records:
        print("No experiment results yet.")
        return
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    agents, verdicts = agent_table(records), verdict_table(records)
    base = verdicts[verdicts["repeat"] == 0]
    print(f"{len(records)} councils analysed ({len(base)} base, {len(verdicts) - len(base)} repeats)")

    by_model_role = agents.groupby(["role", "model"]).agg(
        outputs=("id", "count"), invalid_rate=("invalid", "mean"),
        untraceable_avg=("untraceable", "mean"), untraceable_share=("untraceable_share", "mean"),
        conviction=("conviction", "mean"), judge_tie_share=("tie_share", "mean"),
        judge_fallback=("fallback", "mean"), seconds=("seconds", "mean")).round(2)
    section("Each model in each role (base runs)", by_model_role)

    scores = base.pivot_table(index=["config", "setup"], columns="ticker", values="score")
    labels = base.pivot_table(index=["config", "setup"], columns="ticker", values="label", aggfunc="first")
    section("Verdict score by configuration (adventurer / devil's advocate / judge)", scores.round(1))
    section("Verdict label by configuration", labels)

    scored = base.dropna(subset=["score"]).copy()
    scored["vs_company_avg"] = scored["score"] - scored.groupby("ticker")["score"].transform("mean")
    order = scored.groupby("order")["vs_company_avg"].agg(["count", "mean"]).round(2)
    order_by_judge = scored.pivot_table(index="judge", columns="order", values="vs_company_avg",
                                        aggfunc="mean").round(2)
    section("Judge reading order: score vs company average", order)
    section("Reading order effect by judge model", order_by_judge)

    default = verdicts[verdicts["config"] == 0]
    consistency = default.groupby("ticker").agg(
        runs=("id", "count"), labels=("label", lambda s: ", ".join(s)),
        score_avg=("score", "mean"), score_range=("score", lambda s: s.max() - s.min())).round(2)
    section("Consistency of the default configuration (same inputs, repeated)", consistency)

    theses = agents[(agents["role"] != "judge") & (agents["kind"] != "repeat")]
    diversity = theses.groupby("kind").agg(outputs=("id", "count"),
                                           untraceable_share=("untraceable_share", "mean")).round(2)
    verdict_spread = base.groupby("kind")["score"].agg(["count", "mean", "std"]).round(2)
    section("Single model vs three models: thesis traceability", diversity)
    section("Single model vs three models: verdict scores", verdict_spread)

    timing = verdicts.groupby("judge")["minutes"].agg(["count", "mean", "max"]).round(1)
    section("Minutes per council by judge model", timing)

    agents.to_csv(OUT_DIR / "agents.csv", index=False)
    verdicts.to_csv(OUT_DIR / "verdicts.csv", index=False)
    by_model_role.to_csv(OUT_DIR / "model_role_summary.csv")
    print(f"\nCSV files saved in {OUT_DIR}")


if __name__ == "__main__":
    main()