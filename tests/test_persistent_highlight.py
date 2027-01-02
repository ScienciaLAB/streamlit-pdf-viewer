import os
from pathlib import Path

import pytest
from playwright.sync_api import Page, expect

from tests import ROOT_DIRECTORY
from tests.e2e_utils import StreamlitRunner

BASIC_EXAMPLE_FILE = os.path.join(ROOT_DIRECTORY, "tests", "streamlit_apps", "example_persistent_highlight.py")
YELLOW = "rgba(255, 235, 59, 0.4)"
GREEN = "rgba(0, 255, 0, 0.4)"


@pytest.fixture(autouse=True, scope="module")
def streamlit_app():
    with StreamlitRunner(Path(BASIC_EXAMPLE_FILE)) as runner:
        yield runner


@pytest.fixture(autouse=True, scope="function")
def go_to_app(page: Page, streamlit_app: StreamlitRunner):
    page.goto(streamlit_app.server_url)
    expect(page.get_by_role("img", name="Running...")).not_to_be_visible()


def get_frame(page: Page):
    return page.frame_locator('iframe[title="streamlit_pdf_viewer.streamlit_pdf_viewer"]')


def get_word(page: Page, text: str):
    return get_frame(page).locator(".textLayer span").get_by_text(text, exact=True).first


def select_word(page: Page, text: str):
    word = get_word(page, text)
    expect(word).to_be_visible(timeout=15000)
    box = word.bounding_box()
    y = box["y"] + box["height"] / 2
    page.mouse.move(box["x"] + 1, y)
    page.mouse.down()
    page.mouse.move(box["x"] + box["width"] - 1, y, steps=5)
    page.mouse.up()


def get_marks(page: Page):
    return get_frame(page).locator(".persistent-highlight")


def zoom_in(page: Page):
    """Zoom in and wait until the page has been rendered again."""
    frame = get_frame(page)
    scale = frame.locator(".page").get_attribute("data-scale")
    frame.locator("button.zoom-button").click()
    frame.get_by_text("Zoom In").click()
    expect(frame.locator(".page")).not_to_have_attribute("data-scale", scale)


def assert_mark_covers(page: Page, text: str):
    mark, word = get_marks(page).first.bounding_box(), get_word(page, text).bounding_box()
    for start, size in (("x", "width"), ("y", "height")):
        assert abs((mark[start] + mark[size] / 2) - (word[start] + word[size] / 2)) < 4


WORD = "Kostrzewa"


def test_highlight_follows_the_text_when_zooming(page: Page):
    select_word(page, WORD)
    expect(get_marks(page)).to_have_count(1)
    assert_mark_covers(page, WORD)
    width = get_marks(page).bounding_box()["width"]

    zoom_in(page)
    expect(get_marks(page)).to_have_count(1)
    assert_mark_covers(page, WORD)
    assert get_marks(page).bounding_box()["width"] == pytest.approx(width * 1.2, rel=0.05)


def test_escape_clears_highlights_for_good(page: Page):
    select_word(page, WORD)
    expect(get_marks(page)).to_have_count(1)
    page.keyboard.press("Escape")
    expect(get_marks(page)).to_have_count(0)

    zoom_in(page)
    expect(get_marks(page)).to_have_count(0)


def test_highlights_survive_parameter_changes(page: Page):
    select_word(page, WORD)
    expect(get_marks(page)).to_have_count(1)

    # Re-renders the pages
    page.get_by_text("Large page spacing").click()
    expect(get_frame(page).locator(".page")).to_have_css("margin-bottom", "30px")
    expect(get_marks(page)).to_have_count(1)
    expect(get_marks(page)).to_have_css("background-color", YELLOW)

    # A new color applies only to new highlights
    page.get_by_text("Green").click()
    page.wait_for_timeout(1000)
    expect(get_marks(page)).to_have_css("background-color", YELLOW)
    select_word(page, "superconductors")
    expect(get_marks(page)).to_have_count(2)
    expect(get_marks(page).nth(1)).to_have_css("background-color", GREEN)

    # Turning the option off hides them, turning it on shows them again
    page.get_by_text("Persistent highlight", exact=True).click()
    expect(get_marks(page)).to_have_count(0)
    page.get_by_text("Persistent highlight", exact=True).click()
    expect(get_marks(page)).to_have_count(2)
