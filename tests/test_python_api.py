import os

import pytest

import streamlit as st

from streamlit_pdf_viewer import _HANDLED_CLICKS_STATE_KEY, _is_new_click, pdf_viewer
from tests import ROOT_DIRECTORY

PDF_PATH = os.path.join(ROOT_DIRECTORY, "resources/test.pdf")


@pytest.fixture(autouse=True)
def clear_handled_clicks():
    # Session state outlives a test in bare mode, and CI runs each test once per browser in one process.
    st.session_state.pop(_HANDLED_CLICKS_STATE_KEY, None)
    yield
    st.session_state.pop(_HANDLED_CLICKS_STATE_KEY, None)


@pytest.mark.parametrize("zoom_level", [0, 11, 0.05, 20.0])
def test_zoom_level_out_of_range_is_rejected(zoom_level):
    with pytest.raises(ValueError):
        pdf_viewer(PDF_PATH, zoom_level=zoom_level)


@pytest.mark.parametrize("zoom_level", [True, [1], {"zoom": 1}])
def test_zoom_level_wrong_type_is_rejected(zoom_level):
    with pytest.raises(TypeError):
        pdf_viewer(PDF_PATH, zoom_level=zoom_level)


def test_zoom_level_invalid_string_is_rejected():
    with pytest.raises(ValueError):
        pdf_viewer(PDF_PATH, zoom_level="fit")


@pytest.mark.parametrize("resolution_boost", [0, 11])
def test_resolution_boost_out_of_range_is_rejected(resolution_boost):
    with pytest.raises(ValueError):
        pdf_viewer(PDF_PATH, resolution_boost=resolution_boost)


def test_click_is_handled_once():
    assert _is_new_click("click-1") is True
    assert _is_new_click("click-1") is False
    assert _is_new_click("click-2") is True


def test_click_without_id_is_always_handled():
    assert _is_new_click(None) is True
    assert _is_new_click(None) is True
