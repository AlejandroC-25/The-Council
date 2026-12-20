"""The Council platform. Run from the project root: streamlit run app/main.py"""
import sys
from pathlib import Path

import streamlit as st

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))  # makes the `council` package importable from the pages

from ui import apply_style  # noqa: E402

st.set_page_config(page_title="The Council", layout="wide")
apply_style()

navigation = st.navigation([
    st.Page("pages/convene.py", title="Convene", default=True),
    st.Page("pages/session.py", title="Session"),
    st.Page("pages/history.py", title="History"),
])
navigation.run()
