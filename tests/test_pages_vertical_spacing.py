import os
from pathlib import Path

import pytest
from playwright.sync_api import Page, expect

from tests import ROOT_DIRECTORY, wait_for_canvases
from tests.e2e_utils import StreamlitRunner

BASIC_EXAMPLE_FILE = os.path.join(ROOT_DIRECTORY, "tests", "streamlit_apps", "example_pages_vertical_spacing.py")
SPACING = 30


@pytest.fixture(autouse=True, scope="module")
def streamlit_app():
    with StreamlitRunner(Path(BASIC_EXAMPLE_FILE)) as runner:
        yield runner


@pytest.fixture(autouse=True, scope="function")
def go_to_app(page: Page, streamlit_app: StreamlitRunner):
    page.goto(streamlit_app.server_url)
    expect(page.get_by_role("img", name="Running...")).not_to_be_visible()


def test_frame_height_includes_page_spacing(page: Page):
    iframe_component = page.locator('iframe[title="streamlit_pdf_viewer.streamlit_pdf_viewer"]').nth(0)
    expect(iframe_component).to_be_visible()

    iframe_frame = page.frame_locator('iframe[title="streamlit_pdf_viewer.streamlit_pdf_viewer"]')
    canvases = wait_for_canvases(iframe_frame.locator("canvas"))
    assert len(canvases) == 8

    # The frame must fit every page plus the spacing between pages, otherwise the last page is clipped.
    content_height = iframe_frame.locator("#pdfViewer").evaluate("e => e.scrollHeight")
    frame_height = iframe_component.evaluate("e => e.getBoundingClientRect().height")
    assert frame_height >= content_height - SPACING - 1
