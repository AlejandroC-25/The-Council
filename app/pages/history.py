import json
from datetime import datetime

import pandas as pd
import streamlit as st

from render import VERDICT_COLORS
from ui import ROOT, disclaimer, page_header

COUNCILS = ROOT / "data" / "councils"

page_header("History", "Every council saved on this machine.")
files = sorted(COUNCILS.glob("*.json"), reverse=True)
if not files:
    st.info("No saved councils yet. Convene one first.")
    disclaimer()
    st.stop()


def model_of(record, role):
    models = record.get("models") or {}
    packed = record.get(role) or {}
    return models.get(role) or packed.get("model") or "?"


rows = []
for path in files:
    record = json.loads(path.read_text(encoding="utf-8"))
    verdict = record.get("verdict") or {}
    judge = record.get("judge") or {}
    stamp = path.stem.split("_", 1)[0]
    rows.append({
        "Date": datetime.strptime(stamp, "%Y%m%d-%H%M%S"),
        "Ticker": record["ticker"],
        "Verdict": verdict.get("label", "?"),
        "Score": verdict.get("score"),
        "Adventurer": model_of(record, "adventurer"),
        "Devil's Advocate": model_of(record, "devils_advocate"),
        "Judge": model_of(record, "judge"),
        "Judge reads first": "bull" if record.get("judge_order") == "bull_first" else "bear",
        "Judge retried": "yes" if judge.get("fallback") else "",
        "Prompts": f"{record.get('prompt_version', '?')} / {record.get('judge_prompt_version', '?')}",
        "file": path.name,
    })
table = pd.DataFrame(rows)
table["Score"] = pd.to_numeric(table["Score"], errors="coerce")

tickers = sorted(table["Ticker"].unique())
chosen = st.multiselect("Filter by company", tickers, placeholder="All companies")
view = table[table["Ticker"].isin(chosen)] if chosen else table

cols = st.columns(4)
cols[0].metric("Councils", len(view))
for col, label in zip(cols[1:], ["Invest", "Wait", "Discard"]):
    col.metric(label, int((view["Verdict"] == label).sum()))


def color_verdict(value):
    return f"color: {VERDICT_COLORS.get(value, '#9A958A')}"


shown = view.drop(columns="file").reset_index(drop=True)
selection = st.dataframe(
    shown.style.map(color_verdict, subset=["Verdict"]).format({"Score": "{:.1f}"}, na_rep="-"),
    hide_index=True, use_container_width=True,
    on_select="rerun", selection_mode="single-row",
    column_config={"Date": st.column_config.DatetimeColumn(format="YYYY-MM-DD HH:mm")},
)

picked = selection.selection.rows
if picked:
    name = view.iloc[picked[0]]["file"]
    if st.button("Open in Session", type="primary"):
        st.session_state["open_council"] = name
        st.switch_page("pages/session.py")
else:
    st.caption("Select a row to open that council.")
disclaimer()
