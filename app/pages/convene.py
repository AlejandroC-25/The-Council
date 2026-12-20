import streamlit as st
from ui import disclaimer, page_header, role_heading

page_header("The Council", "Three local AI agents debate a US-listed company. Code computes the verdict.")
cols = st.columns(3)
for col, role in zip(cols, ["adventurer", "devils_advocate", "judge"]):
    with col:
        role_heading(role)
st.info("Convene module: coming next.")
disclaimer()
