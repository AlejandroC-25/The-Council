"""Blind scoring of the single-model councils (c6, c7, c8): 3 models x 3 roles x 4 companies.
Usage: python -m council.blind             -> writes the reading sheet, the score sheet and a hidden key
       python -m council.blind --results   -> joins your scores with the key"""
import json
import random
import sys
from pathlib import Path

import pandas as pd

EXP_DIR = Path("data/experiment")
OUT_DIR = EXP_DIR / "blind"
CONFIGS = ["c6", "c7", "c8"]
TICKERS = ["NVDA", "TSLA", "KO", "RIVN"]
ROLES = ["adventurer", "devils_advocate", "judge"]
ROLE_NAMES = {"adventurer": "Adventurer (bull case)", "devils_advocate": "Devil's Advocate (bear case)",
              "judge": "Judge"}
DIMENSIONS = ["growth", "profitability", "financial_health", "valuation", "risks_and_catalysts"]
SHORT = {"gemma4:e4b": "gemma", "ministral-3:8b": "ministral", "qwen3.5:9b": "qwen"}


def thesis_text(raw):
    t = json.loads(raw)
    lines = [f"Conviction {t['conviction']}/10"]
    for i, a in enumerate(t["arguments"], 1):
        lines += [f"{i}. {a['claim']}", f"   Evidence: {a['evidence']}"]
    lines.append(f"Key condition: {t['key_condition']}")
    return "\n".join(lines)


def judge_text(raw):
    j = json.loads(raw)
    lines = [f"- {d}: {j[d]['score']}/10, winner: {j[d]['winner']}. {j[d]['reason']}" for d in DIMENSIONS]
    lines.append(f"Unsupported claims: {'; '.join(j['unsupported_claims']) or 'none'}")
    lines.append(f"Deciding point: {j['deciding_point']}")
    lines.append(f"What would change it: {j['what_would_change']}")
    return "\n".join(lines)


def build_sheet():
    items = []
    for config in CONFIGS:
        for ticker in TICKERS:
            record = json.loads((EXP_DIR / f"{config}-{ticker}.json").read_text(encoding="utf-8"))
            for role in ROLES:
                agent = record[role]
                if agent is None or agent.get("error"):
                    continue
                text = judge_text(agent["raw"]) if role == "judge" else thesis_text(agent["raw"])
                items.append({"ticker": ticker, "role": role, "model": SHORT[agent["model"]],
                              "council": record["experiment_id"], "text": text})
    random.Random(42).shuffle(items)
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    reading = ["# Blind scoring sheet", "",
               "Score each item in scores.csv. Do not open key.csv until you finish.", ""]
    for n, item in enumerate(items, 1):
        reading += [f"## Item {n} · {item['ticker']} · {ROLE_NAMES[item['role']]}", "", item["text"], ""]
    (OUT_DIR / "reading_sheet.md").write_text("\n".join(reading), encoding="utf-8")

    scores = pd.DataFrame([{"item": n, "ticker": i["ticker"], "role": i["role"],
                            "quality": "", "role_fit": "", "notes": ""} for n, i in enumerate(items, 1)])
    scores.to_csv(OUT_DIR / "scores.csv", index=False, encoding="utf-8-sig")
    key = pd.DataFrame([{"item": n, "model": i["model"], "council": i["council"]}
                        for n, i in enumerate(items, 1)])
    key.to_csv(OUT_DIR / "key.csv", index=False)
    print(f"{len(items)} items. Read {OUT_DIR / 'reading_sheet.md'}, score in {OUT_DIR / 'scores.csv'}.")


def results():
    scores = pd.read_csv(OUT_DIR / "scores.csv", encoding="utf-8-sig")
    merged = scores.merge(pd.read_csv(OUT_DIR / "key.csv"), on="item")
    missing = merged[["quality", "role_fit"]].isna().any(axis=1).sum()
    if missing:
        print(f"Warning: {missing} items without a score.")
    summary = merged.groupby(["role", "model"])[["quality", "role_fit"]].mean().round(2)
    print(summary.to_string())
    summary.to_csv(OUT_DIR / "blind_summary.csv")


if __name__ == "__main__":
    results() if "--results" in sys.argv else build_sheet()