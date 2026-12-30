"""The pages the server writes itself look like the app, and need nothing but themselves."""

import re

import pytest

from app import main
from app.core import config, own_page
from app.services import door

PAGES = {
    "pair": lambda: door.browser_page(),
    "wrong code": lambda: door.browser_page(error="That <code> is invalid"),
    "setup": lambda: door.browser_page(setup=True),
    "not allowed": lambda: door.browser_page(allowed=False),
    "can't start": lambda: main._problem_page("The key is <gone>.", True, main._unlock_form("That password doesn't open it.")),
}


@pytest.mark.parametrize("name", PAGES)
def test_a_page_of_its_own_loads_nothing_and_says_what_it_is(name):
    """Most are for someone who may not be allowed anything else: a picture or a stylesheet would be turned away."""
    text = PAGES[name]()
    assert text.count("<h1>") == 1 and "<title>" in text and 'aria-label="Syntropy Health"' in text
    assert not re.findall(r'(?:src|href)="|url\((?!#)|@import|<script', text)
    assert "<gone>" not in text and "That <code>" not in text


def test_the_wordmark_is_the_apps():
    svg = (config.APP_DIR / "static" / "img" / "wordmark.svg").read_text(encoding="utf-8")
    app = (config.APP_DIR / "static" / "js" / "ui.js").read_text(encoding="utf-8")
    for name in ("WORDMARK_PATH", "WORDMARK_HEART"):
        assert re.search(rf'const {name} = "([^"]+)"', app)[1] in svg


def test_the_colors_are_the_apps():
    css = (config.APP_DIR / "static" / "css" / "app.css").read_text(encoding="utf-8")
    light, dark = css.split(":root {", 1)[1].split("}", 1)[0], css.split(':root[data-theme="dark"] {', 1)[1].split("}", 1)[0]
    mine_light, mine_dark = re.findall(r":root\{([^}]*)\}", own_page.STYLE)
    for mine, theirs in ((mine_light, light), (mine_dark, dark)):
        for here, there in (("bg", "bg"), ("border", "border"), ("strong", "border-strong"), ("text", "text"), ("muted", "text-3"), ("fill", "accent-fill"),
                            ("ring", "accent"), ("bad", "bad")):
            assert re.search(rf"--{here}:([^;]+)", mine)[1] == re.search(rf"--{there}:\s*([^;]+);", theirs)[1], there
