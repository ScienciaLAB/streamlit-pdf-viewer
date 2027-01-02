import os

import streamlit as st

from streamlit_pdf_viewer import pdf_viewer
from tests import ROOT_DIRECTORY

st.subheader("Test PDF Viewer with persistent highlights")

enabled = st.checkbox("Persistent highlight", value=True)
green = st.checkbox("Green")
thick = st.checkbox("Large page spacing")

pdf_viewer(
    os.path.join(ROOT_DIRECTORY, "resources/test.pdf"),
    width=600,
    height=600,
    key="viewer",
    pages_to_render=[1],
    render_text=True,
    pages_vertical_spacing=30 if thick else 2,
    persistent_highlight=enabled,
    persistent_highlight_color="rgba(0, 255, 0, 0.4)" if green else "rgba(255, 235, 59, 0.4)",
)
