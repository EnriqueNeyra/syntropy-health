"""Settings → About → Report a problem: a public GitHub issue is given the version and the platform, and nothing else."""
from __future__ import annotations

import re
from urllib.parse import parse_qs, urlsplit

import pytest

from app.core.config import APP_VERSION
from tests.e2e.conftest import Session, seed


def _report(page) -> dict[str, str]:
    page.locator('[data-action="report-problem"]').click()
    page.wait_for_selector(".modal [data-go]")
    link = page.locator(".modal [data-go]")
    assert "noreferrer" in link.get_attribute("rel")
    url = urlsplit(link.get_attribute("href"))
    assert (url.scheme, url.netloc, url.path, url.fragment) == ("https", "github.com", "/EnriqueNeyra/syntropy-health/issues/new", "")
    return {k: v[0] for k, v in parse_qs(url.query, strict_parsing=True).items()}


@pytest.mark.parametrize("width", ["desktop", "phone"])
def test_a_report_carries_only_the_version_and_the_platform(browser, fresh_server, width):
    c = seed(fresh_server, simulated=False)
    s = Session(browser, fresh_server, width=width)
    page = s.open("#/settings/general")
    filled = _report(page)
    assert filled.pop("version") == APP_VERSION
    assert filled.pop("template") == "bug_report.yml"
    assert filled.pop("install") == "From a clone (./run.sh)"
    assert re.fullmatch(r"Chrome on (Mac|Linux|Windows), server on (macOS [\d.]+|Linux|Windows \w+)", filled.pop("browser"))
    assert filled == {}
    # What goes is on the page before it goes, with what to leave out and where the log is.
    text = page.locator(".modal").inner_text()
    assert "Reports are public" in text and "health information" in text and APP_VERSION in text and "In the window" in text
    page.locator(".modal [data-cancel]").click()
    page.wait_for_selector(".modal", state="detached")
    assert s.errors == []
    s.close()
    c.close()


@pytest.mark.parametrize("agent, words", [
    ("Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 Mobile/15E148 SyntropyHealthApp/2.2.0 SyntropyNav/1", "The iPhone app 2.2.0"),
    ("Something nobody has heard of, belonging to Alex", ""),
])
def test_only_words_it_knows_describe_the_browser(browser, fresh_server, agent, words):
    c = seed(fresh_server, simulated=False)
    s = Session(browser, fresh_server, width="phone", user_agent=agent)
    where = _report(s.open("#/settings/general"))["browser"]
    assert where.startswith(f"{words}, server on " if words else "server on ") and "Alex" not in where
    s.close()
    c.close()
