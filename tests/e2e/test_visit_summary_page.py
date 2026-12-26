"""The visit summary, which is printed and handed to a clinician: what's on it, whose words, and nothing of it on the next printout."""
from __future__ import annotations

import re

import pytest

from tests.e2e.conftest import Session

LONG = "The left kidney is normal in size. " * 20
LISTS = ("allergies", "active_conditions", "unconfirmed_conditions", "conditions_status_unknown", "visit_diagnoses", "active_medications", "medications_to_check",
         "medications_planned", "medications_corrected", "flagged_labs", "recent_labs", "latest_vitals", "procedures", "procedures_unfinished", "imaging", "immunizations",
         "recent_encounters", "upcoming_encounters", "coverage")


@pytest.fixture
def summary(browser, server):
    """The summary with one made-up entry in each of its lists, each with something the person said about it."""
    s = Session(browser, server)

    def entry(name: str, **more) -> dict:
        return {"id": name, "title": f"Entry of {name}", "status": "active", "effective_at": "2026-01-15T12:00:00Z", "last_prescribed": "2026-01-15", "value_text": "5",
                "source_name": "Lakeside Health", "details": {}, "override": {"text": f"said of {name}"}, **more}

    def answer(route):
        res = route.fetch()
        body = {**res.json(), **{name: [entry(name)] for name in LISTS}}
        body["flagged_labs"] = [entry("flagged_labs", interpretation="high")]
        body["imaging"] = [entry("imaging", narrative=LONG)]
        body["immunizations"] = [entry(f"dose {n}", title="Influenza" if n < 3 else f"Vaccine {n}", override=None) for n in range(20)] + [entry("immunizations")]
        body["profile"] = {**body["profile"], "birth_date": "1980-06-15"}
        route.fulfill(response=res, json=body)
    s.page.route("**/api/report?*", answer)
    page = s.open("#/report")
    page.wait_for_selector("article.report")
    yield page
    assert s.errors == []
    s.close()


def test_it_says_when_they_were_born_and_how_old_they_are(summary):
    assert re.search(r"Born Jun 15, 1980 \(\d+", summary.locator(".report-head").inner_text())


def test_the_persons_words_are_on_every_table_of_entries(summary):
    words = summary.locator("article.report").text_content()
    assert [name for name in LISTS if f"said of {name}" not in words] == []


def test_insurance_is_left_off_until_its_chosen(summary):
    insurance = summary.locator("[data-section=insurance]")
    assert insurance.count() == 1
    for media in ("screen", "print"):
        summary.emulate_media(media=media)
        assert insurance.is_hidden() and summary.locator("[data-section=allergies]").is_visible()
    summary.emulate_media(media="screen")
    summary.locator(".report-choices summary").click()
    assert not summary.locator("[data-choice=insurance]").is_checked()


def test_every_vaccine_is_listed_with_its_doses_on_one_row(summary):
    rows = summary.locator("[data-section=immunizations] tbody tr")
    assert rows.count() == 19 and rows.filter(has_text="Influenza").locator("td").nth(1).inner_text() == "3"


def test_a_long_conclusion_says_that_it_continues(summary):
    said = summary.locator("[data-section=imaging] tbody").inner_text()
    assert "The left kidney is normal" in said and LONG.strip() not in said and "continues in Records" in said


def test_the_name_at_the_foot_of_each_page_goes_when_the_summary_does(summary):
    """Or it's printed on whatever is printed next."""
    foot = "[...document.querySelectorAll('style')].filter((s) => s.textContent.includes('@bottom-left')).map((s) => s.textContent).join()"
    assert "Alex" in summary.evaluate(foot)
    summary.evaluate("location.hash = '#/records'")
    summary.wait_for_selector("#rec-list")
    assert summary.evaluate(foot) == ""
