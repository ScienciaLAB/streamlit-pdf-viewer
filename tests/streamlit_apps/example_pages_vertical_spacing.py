import os

import streamlit as st

from streamlit_pdf_viewer import pdf_viewer
from tests import ROOT_DIRECTORY

st.subheader("Test PDF Viewer with large vertical spacing between pages")

pdf_viewer(os.path.join(ROOT_DIRECTORY, "resources/test.pdf"), width=600, pages_vertical_spacing=30)
