import json
from datetime import datetime

import streamlit as st

from render import render_council
from ui import ROOT, disclaimer, page_header

COUNCILS = ROOT / "data" / "councils"

page_header("Session", "A full council, from dossier to verdict.")
files = sorted(COUNCILS.glob("*.json"), reverse=True)
if not files:
    st.info("No saved councils yet. Convene one first.")
    disclaimer()
    st.stop()


def label(path):
    stamp, ticker = path.stem.split("_", 1)
    return f"{ticker} · {datetime.strptime(stamp, '%Y%m%d-%H%M%S'):%Y-%m-%d %H:%M}"


names = [f.name for f in files]
wanted = st.session_state.get("open_council")
index = names.index(wanted) if wanted in names else 0
choice = st.selectbox("Council", files, index=index, format_func=label)
render_council(json.loads(choice.read_text(encoding="utf-8")))
disclaimer()