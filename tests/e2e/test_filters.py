"""Narrowing Records and the Timeline: several filters at once, kept in the address, on a computer and on a phone."""
from __future__ import annotations

import base64
import json

import pytest
from playwright.sync_api import expect

from tests.e2e.conftest import Server, Session, seed

NOTE = """CHIEF COMPLAINT: Annual physical

HISTORY:
Comes in for a yearly visit and has no new complaints today. Exercises four
times a week and sleeps about seven hours a night.

PLAN:
1. Labs ordered today
2. Return in one year
"""


def chart():
    """Two years of visits with a note each, and a lab with one result out of range."""
    out = []
    for n, (day, who) in enumerate([("2024-03-04", "Rivera, Dana, MD"), ("2024-09-09", "Okafor, Sam, MD"), ("2025-03-10", "Rivera, Dana, MD")]):
        out += [{"resourceType": "Encounter", "id": f"v{n}", "status": "finished", "type": [{"text": "Office Visit"}],
                 "period": {"start": f"{day}T17:00:00Z"}, "participant": [{"individual": {"display": who}}]},
                {"resourceType": "DocumentReference", "id": f"n{n}", "status": "current", "type": {"text": "Progress Notes"}, "date": f"{day}T18:00:00Z",
                 "author": [{"display": who}], "content": [{"attachment": {"contentType": "text/plain", "data": base64.b64encode(NOTE.encode()).decode()}}]},
                {"resourceType": "Observation", "id": f"o{n}", "status": "final", "category": [{"coding": [{"code": "laboratory"}]}], "code": {"text": "Sodium"},
                 "effectiveDateTime": f"{day}T17:30:00Z", "valueQuantity": {"value": 150 if n == 1 else 140, "unit": "mmol/L"},
                 "referenceRange": [{"low": {"value": 135}, "high": {"value": 145}}]}]
    return {"resourceType": "Bundle", "type": "collection", "entry": [{"resource": r} for r in out]}


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    s = Server(tmp_path_factory.mktemp("e2e"))
    c = seed(s, simulated=False)
    pid = c.get("/api/status").json()["profiles"][0]["id"]
    r = c.post("/api/imports/fhir", files={"file": ("chart.json", json.dumps(chart()), "application/json")}, data={"profile_id": pid})
    assert r.status_code == 200, r.text
    c.close()
    yield s
    s.stop()


def open_filter(page, facet):
    page.locator(f'[data-facet="{facet}"] .filter-btn').click()
    return page.locator(".filter-pop:not(.closing)")


def listed(page, count):
    """The number of records the bar says there are, once the list has caught up with it."""
    expect(page.locator(".filters-count")).to_have_text(count)


@pytest.mark.parametrize("where, box", [("timeline", "#tl-q"), ("records", "#rec-q")])
def test_a_filter_pressed_straight_after_typing_a_search_opens(session, where, box):
    """Leaving the box has the filters drawn again, and the one being pressed was drawn away from under the press."""
    page = session.open(f"#/{where}")
    kind = page.locator("[data-facet=type] > button")
    kind.wait_for()
    page.focus(box)
    page.keyboard.type("s")
    at = kind.bounding_box()
    page.mouse.move(at["x"] + at["width"] / 2, at["y"] + at["height"] / 2)
    page.mouse.down()
    page.wait_for_timeout(110)
    page.mouse.up()
    expect(kind).to_have_attribute("aria-expanded", "true")


@pytest.mark.parametrize("address,list_", [("#/records", "#rec-list"), ("#/timeline", "#tl-body")])
def test_several_types_can_be_chosen_and_the_address_brings_them_back(session, address, list_):
    page = session.open(address)
    pop = open_filter(page, "type")
    boxes = pop.locator(".filter-option")
    assert boxes.count() >= 3
    a, b = (int(boxes.nth(i).locator(".n").inner_text()) for i in range(2))
    boxes.nth(0).click()
    boxes.nth(1).click()
    expect(page.locator('[data-facet="type"] .filter-n')).to_have_text("2")
    listed(page, f"{a + b} " + ("records" if "records" in address else "entries"))
    page.keyboard.press("Escape")
    assert page.url.count("type=") == 2
    page.reload()
    page.wait_for_selector("#view:not([aria-busy])")
    expect(page.locator('[data-facet="type"] .filter-n')).to_have_text("2")
    listed(page, f"{a + b} " + ("records" if "records" in address else "entries"))
    page.locator(".filters-clear").click()
    expect(page.locator(".filters-clear")).to_be_hidden()
    assert "type=" not in page.url
    assert page.locator(list_).inner_text().strip()
    assert session.errors == []


def test_one_type_is_its_own_address_and_out_of_range_narrows_it(session):
    page = session.open("#/records")
    open_filter(page, "type").locator(".filter-option", has_text="Lab results").click()
    page.wait_for_url("**/#/records/labs")
    page.keyboard.press("Escape")
    pop = open_filter(page, "result")
    pop.locator(".filter-option", has_text="Out of range").click()
    page.wait_for_url("**/#/records/labs?result=out")
    page.keyboard.press("Escape")
    expect(page.locator('[data-facet="result"] .filter-btn')).to_have_text("Out of range")
    expect(page.locator("#rec-list .list-item")).to_have_count(1)
    expect(page.locator("#rec-list .list-item")).to_contain_text("150 mmol/L")


def test_choosing_filters_never_moves_the_list(session):
    page = session.open("#/records")
    top = "document.querySelector('#rec-list').getBoundingClientRect().top"
    before = page.evaluate(top)
    options = open_filter(page, "type").locator(".filter-option")
    for i in range(options.count()):
        options.nth(i).click()
        expect(page.locator(".filters-clear")).to_be_visible()
        assert page.evaluate(top) == before
        options.nth(i).click()


def test_a_click_that_puts_the_choices_away_opens_nothing_behind_them(session):
    page = session.open("#/records")
    open_filter(page, "type")
    row = page.locator("#rec-list .list-item").nth(4).bounding_box()
    page.mouse.click(row["x"] + row["width"] - 40, row["y"] + row["height"] / 2)
    expect(page.locator(".filter-pop:not(.closing)")).to_have_count(0)
    page.wait_for_timeout(200)
    assert page.locator(".drawer").count() == 0
    page.mouse.click(row["x"] + row["width"] - 40, row["y"] + row["height"] / 2)
    page.wait_for_selector(".drawer")


def test_choices_by_keyboard(session):
    page = session.open("#/records")
    page.locator('[data-facet="type"] .filter-btn').focus()
    page.keyboard.press("Enter")
    page.wait_for_selector(".filter-pop")
    page.keyboard.press("ArrowDown")
    page.keyboard.press("Space")
    expect(page.locator('[data-facet="type"] .filter-btn')).to_have_class("filter-btn on")
    page.keyboard.press("Escape")
    expect(page.locator(".filter-pop:not(.closing)")).to_have_count(0)
    assert page.evaluate("document.activeElement.closest('[data-facet]').dataset.facet") == "type"


def test_a_search_with_no_match_offers_the_way_back(session):
    page = session.open("#/timeline")
    page.locator("#tl-q").fill("zzzz nothing")
    page.wait_for_selector("#tl-body [data-action=clear-all]")
    page.locator("#tl-body [data-action=clear-all]").click()
    page.wait_for_selector("#tl-body .timeline-day")
    assert page.locator("#tl-q").input_value() == ""


def test_typing_and_leaving_at_once_leaves_the_next_pages_address_alone(session):
    page = session.open("#/records")
    page.locator("#rec-q").press_sequentially("glu", delay=5)
    page.evaluate("location.hash = '#/trends'")
    page.wait_for_selector("#tr-tabs")
    page.wait_for_timeout(500)
    assert "#/trends" in page.url


@pytest.mark.parametrize("address", ["#/records", "#/timeline"])
def test_on_a_phone_every_filter_is_on_one_sheet(browser, server, address):
    s = Session(browser, server, width="phone")
    page = s.open(address)
    assert page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth") <= 1
    page.locator(".filters-all").click()
    page.locator("[data-sheet=type] summary").click()
    page.locator("[data-sheet=type] .filter-option").first.click()
    expect(page.locator(".filters-all .filter-n")).to_have_text("1")
    done = page.locator("[data-sheet-done]")
    expect(done).to_contain_text("Show")
    page.wait_for_timeout(400)
    count = done.inner_text().removeprefix("Show ")
    done.click()
    page.wait_for_selector(".filter-modal", state="detached")
    listed(page, count)
    assert s.errors == []
    s.close()


def test_a_note_reads_as_headings_paragraphs_and_lists(session):
    page = session.open("#/records/notes")
    page.locator("#rec-list .list-item").first.click()
    note = page.locator(".drawer .note-text")
    note.wait_for()
    assert note.locator("h3").all_inner_texts() == ["History", "Plan"]
    # Lines the sender broke at a fixed width are one paragraph again.
    assert "Exercises four times a week" in note.locator("p").nth(1).inner_text()
    assert note.locator("li").count() == 2
    assert session.errors == []
