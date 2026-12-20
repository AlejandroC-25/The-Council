import json
import threading

import streamlit as st
from ollama import list as ollama_list

from council.config import ROLE_MODELS, THINK
from council.dossier import DOSSIER_DIR, build_dossier, save_dossier
from council.edgar import company_list
from council.orchestrator import initial_state, save_council, stream_council, to_record
from render import render_council
from ui import ROLE_NAMES, disclaimer, page_header

LIVE_DIR = DOSSIER_DIR / "live"
DONE = {"run_adventurer": "Adventurer delivered the bull case",
        "run_devils_advocate": "Devil's Advocate delivered the bear case",
        "run_judge": "Judge weighed both theses",
        "compute_verdict": "Verdict computed by the scoring rules"}
NEXT = {"start": "Adventurer is building the bull case",
        "run_adventurer": "Devil's Advocate is building the bear case",
        "run_devils_advocate": "Judge is weighing both theses (the longest step)",
        "run_judge": "Computing the verdict",
        "compute_verdict": "Council adjourned"}


@st.cache_data(ttl=24 * 3600)
def companies():
    return [f"{ticker} · {name}" for ticker, name in company_list()]


@st.cache_data(ttl=600)
def installed_models():
    names = [m.model for m in ollama_list().models]
    return [n for n in names if not any(k in n for k in ("embed", "bge"))]


@st.cache_resource
def gpu_lock():
    """One council at a time: the 8 GB GPU holds a single model."""
    return threading.Lock()


def frozen_dossier(ticker):
    files = sorted(DOSSIER_DIR.glob(f"{ticker}_*.json"))
    return files[-1] if files else None


page_header("The Council", "Three local AI agents debate a US-listed company. Code computes the verdict.")

options = companies()
default = next((i for i, o in enumerate(options) if o.startswith("NVDA ·")), 0)
choice = st.selectbox("Company", options, index=default,
                      help="Search by ticker or name. US companies that file with the SEC.")
ticker = choice.split(" · ")[0]

frozen = frozen_dossier(ticker)
sources = ["Fresh dossier with today's data (about 1 minute)"]
if frozen:
    sources.insert(0, f"Frozen dossier from {frozen.stem.split('_', 1)[1]}")
source = st.radio("Dossier", sources, horizontal=True)

with st.expander("Advanced options"):
    models_available = installed_models()
    cols = st.columns(3)
    models = {}
    for col, role in zip(cols, ["adventurer", "devils_advocate", "judge"]):
        default_model = ROLE_MODELS[role]
        index = models_available.index(default_model) if default_model in models_available else 0
        models[role] = col.selectbox(f"{ROLE_NAMES[role]} model", models_available, index=index)
    order_label = st.radio("Judge reads first", ["Bull thesis", "Bear thesis"], horizontal=True)
    judge_order = "bull_first" if order_label == "Bull thesis" else "bear_first"
    st.caption(f"Judge reasoning mode: {'on' if THINK.get('judge') else 'off'} (set in council/config.py). "
               "With reasoning on, a council takes about 5 minutes.")

if st.button("Convene the council", type="primary"):
    lock = gpu_lock()
    if not lock.acquire(blocking=False):
        st.warning("A council is already in session on this machine. Wait for it to finish.")
        st.stop()
    try:
        if frozen and source.startswith("Frozen"):
            dossier = json.loads(frozen.read_text(encoding="utf-8"))
        else:
            with st.spinner("Building a fresh dossier from SEC filings, market data and news..."):
                dossier = build_dossier(ticker)
                save_dossier(dossier, LIVE_DIR)
        if not dossier["coverage"]["ok"]:
            st.warning(f"Incomplete data coverage ({', '.join(dossier['coverage']['missing'])}). "
                       "The council will deliberate, but no verdict will be issued.")

        st.caption("Keep this page open while the council deliberates.")
        status = st.status(NEXT["start"], expanded=True)
        live = st.empty()
        with live.container():
            render_council(to_record(initial_state(dossier, models, judge_order)), dossier)

        state = None
        for node, state in stream_council(dossier, models, judge_order):
            status.write(DONE[node])
            status.update(label=NEXT[node])
            with live.container():
                render_council(to_record(state), dossier)
        status.update(label="Council adjourned", state="complete", expanded=False)

        path = save_council(state)
        st.session_state["open_council"] = path.name
        st.success(f"Saved as {path.name}. You can reopen it any time from Session or History.")
    finally:
        lock.release()

disclaimer()