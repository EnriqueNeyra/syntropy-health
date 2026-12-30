"""Overview, the list of records and a single record, as someone reads them: what comes first, what's said once, what lines
up, and that nothing a source wrote is cut short."""
from __future__ import annotations

import base64
import json
import re
import time
from collections.abc import Iterator

import pytest

from tests.e2e.conftest import PASSWORD, Server, Session, seed
from tests.e2e.test_bridge import STAND_IN, UA
from tests.e2e.test_record_views import LAB, lab, pressure

VISIT, EARLIER = "2026-09-14T17:00:00Z", "2026-03-02T17:00:00Z"
CULTURE = "Mixed growth of three or more organisms, probably from the skin. No single organism grew enough to name, so none was tested further."
NOTE = "HISTORY:\nHere for a yearly look over.\n\nPLAN:\n1. Same again next year\n"


def ranged(id_: str, name: str, code: str, when: str, value: float, low: float, high: float, unit: str = "mg/dL") -> dict:
    return {**lab(id_, name, code, when, value, unit), "referenceRange": [{"low": {"value": low, "unit": unit}, "high": {"value": high, "unit": unit}}]}


def worded(id_: str, name: str, words: str, flag: str | None = None) -> dict:
    return {"resourceType": "Observation", "id": id_, "status": "final", "category": [{"coding": [LAB]}], "code": {"text": name}, "effectiveDateTime": VISIT,
            "valueString": words, **({"interpretation": [{"coding": [{"code": flag}]}]} if flag else {})}


def given(id_: str, vaccine: str, when: str) -> dict:
    return {"resourceType": "Immunization", "id": id_, "status": "completed", "vaccineCode": {"text": vaccine}, "occurrenceDateTime": when}


CHART = [
    {"resourceType": "Patient", "id": "p1", "name": [{"family": "T", "given": ["Alex"]}]},
    {"resourceType": "Encounter", "id": "v1", "status": "finished", "type": [{"text": "Office visit"}], "period": {"start": VISIT},
     "participant": [{"individual": {"display": "Dana Rivera, MD"}}]},
    {"resourceType": "DocumentReference", "id": "n1", "status": "current", "type": {"text": "Progress note"}, "date": VISIT,
     "content": [{"attachment": {"contentType": "text/plain", "data": base64.b64encode(NOTE.encode()).decode()}}]},
    ranged("s2", "Sodium", "2951-2", VISIT, 140, 135, 145, "mmol/L"), ranged("s1", "Sodium", "2951-2", EARLIER, 139, 135, 145, "mmol/L"),
    ranged("f1", "Ferritin", "2276-4", VISIT, 18, 30, 400, "ng/mL"), ranged("k1", "Creatinine", "2160-0", VISIT, 0.9, 0.6, 1.3),
    worded("w1", "Urine culture", CULTURE, "A"),
    pressure("bp1", VISIT, 121, 79),
    {"resourceType": "MedicationRequest", "id": "m1", "status": "active", "intent": "order", "authoredOn": EARLIER, "medicationCodeableConcept": {"text": "Lisinopril 10 MG Oral Tablet"},
     "dosageInstruction": [{"text": "Take 1 tablet every morning"}], "requester": {"display": "Dana Rivera, MD"}},
    {"resourceType": "Condition", "id": "c1", "clinicalStatus": {"coding": [{"code": "active"}]}, "code": {"text": "Asthma", "coding": [{"system": "http://hl7.org/fhir/sid/icd-10-cm", "code": "J45.909"}]},
     "onsetDateTime": "2019"},
    {"resourceType": "AllergyIntolerance", "id": "a1", "clinicalStatus": {"coding": [{"code": "active"}]}, "code": {"text": "Penicillin"}, "recordedDate": "2015-02-01",
     "reaction": [{"manifestation": [{"text": "Hives"}], "severity": "mild"}]},
    {"resourceType": "Procedure", "id": "pr1", "status": "completed", "code": {"text": "Colonoscopy"}, "performedDateTime": EARLIER},
    given("i1", "Influenza, injectable", "2025-10-04"), given("i2", "Influenza, injectable", "2024-10-06"), given("i3", "Tetanus and diphtheria", "2019-05-01"),
]


def bring_in(client, resources: list[dict], profile: str | None = None) -> None:
    pid = profile or client.get("/api/profiles").json()["profiles"][0]["id"]
    bundle = json.dumps({"resourceType": "Bundle", "type": "collection", "entry": [{"resource": r} for r in resources]})
    r = client.post("/api/imports/fhir", files={"file": ("chart.json", bundle, "application/json")}, data={"profile_id": pid})
    assert r.status_code == 200, r.text
    job = r.json().get("job_id")
    for _ in range(150):
        if not job or client.get(f"/api/imports/{job}").json()["status"] in ("completed", "error"):
            break
        time.sleep(0.1)


@pytest.fixture(scope="module")
def server(tmp_path_factory) -> Iterator[Server]:
    s = Server(tmp_path_factory.mktemp("e2e"))
    c = seed(s, simulated=False)
    bring_in(c, CHART)
    c.close()
    yield s
    s.stop()


@pytest.fixture(params=["desktop", "phone"])
def sized(request, browser, server) -> Iterator[Session]:
    s = Session(browser, server, width=request.param)
    yield s
    assert s.errors == []
    s.close()


def open_record(session: Session, title: str):
    page = session.open("#/records")
    page.locator("#rec-list .list-item", has=page.locator(f".title:text-is('{title}')")).first.click()
    page.wait_for_selector(f".drawer h2:text-is('{title}')")
    session.settle()
    return page


def test_everything_taken_off_the_overview_isn_t_no_records(browser, fresh_server):
    """With records there, "add a source" would be the wrong thing to say to someone who removed the cards themselves."""
    bring_in(seed(fresh_server), CHART)
    s = Session(browser, fresh_server)
    page = s.open("#/overview")
    page.get_by_role("button", name="Edit").click()
    while left := page.locator(".dash-item [data-action=remove]").count():
        page.locator(".dash-item [data-action=remove]").first.click()
        page.wait_for_function("(n) => document.querySelectorAll('.dash-item [data-action=remove]').length < n", arg=left)
    page.get_by_role("button", name="Add sections").wait_for()
    assert not page.get_by_text("Nothing here yet").count()
    assert s.errors == []
    s.close()


# ------------------------------------------------------------------ Overview
def test_a_section_with_nothing_in_it_takes_no_room(sized):
    page = sized.open("#/overview")
    shown = page.locator(".dash-item").evaluate_all("(items) => items.map((i) => i.dataset.id)")
    # Records, no wearable, no workouts and nothing logged: only what there is, and the way to add more.
    assert {"labs", "medications", "conditions", "visits", "allergies", "vitals"} <= set(shown)
    assert not {"sleep", "workouts", "events", "goals"} & set(shown)
    assert page.locator(".dash-item .empty").count() == 0


def test_a_long_result_in_words_leaves_its_name_room(sized):
    page = sized.open("#/overview")
    row = page.locator(".dash-item[data-id=labs] .list-item", has_text="Urine culture")
    assert row.locator(".title").evaluate("(e) => e.getBoundingClientRect().width") > 120
    assert "Mixed growth" in row.inner_text() and "Abnormal" in row.inner_text()
    assert page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth") <= 1


def test_numbers_side_by_side_are_one_panel(browser, fresh_server):
    seed(fresh_server).close()
    s = Session(browser, fresh_server, width="phone")
    page = s.open("#/overview")
    tiles = page.locator(".dash-item.is-tile")
    assert tiles.count() == 4
    joined = tiles.evaluate_all("(items) => items.map((i) => i.dataset.join || '')")
    assert joined[0].split() == ["r", "b"] and joined[3].split() == ["l", "t"], joined
    # What's under each number starts at the same height, whether or not the number has a unit.
    under = tiles.evaluate_all("(items) => items.map((i) => Math.round(i.querySelector('.v').nextElementSibling.getBoundingClientRect().top - i.getBoundingClientRect().top))")
    assert len(set(under)) == 1, under
    # Also with names of any length and numbers from another day, whose day is under the number: here, all of them.
    page.evaluate("""async () => { const { tile } = await appModule('views/overview.js'), { mount } = await appModule('ui.js');
      const m = (label) => ({ label, metric: 'resting_heart_rate', unit: 'count/min', latest: { day: '2020-01-02', value: 52 }, avg_7d: 53, spark: [] });
      const [a, b] = [...document.querySelectorAll('.dash-item.is-tile .dash-inner')].slice(0, 2); window.__was = [a.innerHTML, b.innerHTML];
      mount(a, tile(m('Sleep'))); mount(b, tile(m('Resting heart rate'))); }""")
    level = tiles.evaluate_all("(items) => items.slice(0, 2).map((i) => [Math.round(i.querySelector('.v').getBoundingClientRect().top), i.querySelector('.truncate').scrollWidth <= i.querySelector('.truncate').clientWidth, i.innerText.includes('Jan 2')])")
    assert level[0] == level[1] and level[0][1:] == [True, True], level
    page.evaluate("() => [...document.querySelectorAll('.dash-item.is-tile .dash-inner')].slice(0, 2).forEach((n, i) => { n.innerHTML = window.__was[i]; })")
    # A day of 10,000 steps or more: the unit stays beside the number, so the row stays even whatever the day was like.
    steps = page.locator(".dash-item.is-tile", has_text="Steps").locator(".v")
    for wide in (360, 375, 390):
        page.set_viewport_size({"width": wide, "height": 800})
        # With reduced motion a change of size still takes an instant, and until then the number has its old one.
        steps.evaluate("async (v) => { getComputedStyle(v).fontSize; await Promise.all(v.getAnimations().map((a) => a.finished)); }")
        # By the tile's own width: each browser keeps its own amount of room for a scrollbar.
        size, tile = steps.evaluate("(v) => [getComputedStyle(v).fontSize, v.closest('.dash-item').getBoundingClientRect().width]")
        assert size == ("28px" if tile > 160 else "25px"), (wide, tile)
        one_line = steps.evaluate("(v) => { v.firstChild.data = '8,888'; const was = v.offsetHeight; v.firstChild.data = '28,888'; return [was, v.offsetHeight, v.closest('.dash-item').clientWidth]; }")
        assert one_line[0] == one_line[1], (wide, one_line)
    # They come first, then what's on record. With nothing but a wearable, the last night comes before them.
    shown = page.locator(".dash-item").evaluate_all("(items) => items.map((i) => i.dataset.id)")
    assert all(i.startswith("m:") for i in shown[:4]) and "labs" in shown[4:], shown
    first = page.evaluate("""async () => (await appModule("views/overview.js")).resolveLayout(null, ["step_count"], { sleepFirst: true }).filter((w) => w.visible).map((w) => w.id)""")
    assert first[:3] == ["new", "sleep", "m:step_count"], first
    assert page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth") <= 1
    assert s.errors == []
    s.close()


def test_all_of_whats_changed_can_be_shown(session):
    changes = [{"id": f"i{n}", "kind": "metric", "tone": "info", "title": f"Change {n}", "text": f"What changed, {n}.", "link": "#/trends?metric=step_count", "data": {}} for n in range(7)]
    session.page.route("**/api/insights?*", lambda route: route.fulfill(json={"insights": changes}))
    page = session.open("#/overview")
    rows = page.locator(".insight")
    assert rows.count() == 4
    page.get_by_role("button", name="Show 3 more").focus()
    page.keyboard.press("Enter")
    page.locator(".insight", has_text="Change 6").wait_for()
    assert rows.count() == 7 and page.locator("[data-action=all-insights]").count() == 0
    # The keyboard goes on from the first of those it brought.
    assert page.evaluate("document.activeElement.innerText") == "Change 4"
    assert session.errors == []


def test_a_medication_can_be_both_as_needed_and_out_of_date(session):
    def answer(route):
        res = route.fetch()
        old = {"id": "m1", "title": "Ibuprofen 200 MG Oral Tablet", "med_tier": "check", "med_reason": "Ordered 3 years ago", "details": {"as_needed": True}}
        route.fulfill(response=res, json={**res.json(), "medications_to_check": [old]})
    session.page.route("**/api/summary?*", answer)
    page = session.open("#/overview")
    row = page.locator('.dash-item[data-id="medications"] .list-item', has_text="Ibuprofen").inner_text()
    assert "Ordered 3 years ago" in row and "As needed" in row and "May be out of date" in row
    assert session.errors == []


def test_add_says_which_sections_are_waiting_for_something_to_show(session):
    page = session.open("#/overview")
    assert page.locator('.dash-item[data-id="goals"]').count() == 0
    page.locator("[data-action=edit]").click()
    page.locator("[data-action=add]").click()
    waiting = page.locator(".modal .list-item:not(button)", has_text="Goals")
    waiting.wait_for()
    assert page.locator(".modal button.list-item", has_text="Goals").count() == 0
    page.locator("[data-done]").click()
    page.locator("[data-action=done]").click()
    assert session.errors == []


def test_a_result_the_lab_marked_critical_comes_first(browser, fresh_server):
    c = seed(fresh_server)
    today = time.strftime("%Y-%m-%d")
    bring_in(c, [CHART[0], {**ranged("k9", "Potassium", "2823-3", today, 6.9, 3.5, 5.0, "mmol/L"), "interpretation": [{"coding": [{"code": "HH"}]}]}])
    c.close()
    s = Session(browser, fresh_server)
    page = s.open("#/overview")
    order = page.locator(".dash-item").evaluate_all("(items) => items.map((i) => i.dataset.id)")
    first_number = next(i for i, x in enumerate(order) if x.startswith("m:"))
    assert order.index("insights") < first_number
    assert "critical" in page.locator(".dash-item[data-id=insights]").inner_text().lower()
    s.close()


# ------------------------------------------------------------------ the list
def test_a_days_date_and_source_are_said_once_and_its_records_by_kind(sized):
    page = sized.open("#/records")
    day = page.locator("#rec-list .rec-day").filter(has_text="Office visit").first
    text = day.inner_text()
    assert text.count("Imported chart.json") == 1 and text.count("Sep 14") == 1
    assert re.search(r"Office visit\s+Visit\s+Dana Rivera, MD", text) and re.search(r"Progress note\s+Note", text)
    # The visit first, then what came of it, with the results under their own name.
    assert text.index("Office visit") < text.index("Progress note") < text.index("Lab results") < text.index("Ferritin") < text.index("Blood pressure")
    assert page.locator("#rec-list .ev-icon").count() == 0


def test_results_line_up_in_a_column_and_say_which_are_out_of_range(sized):
    page = sized.open("#/records/labs")
    ends = page.evaluate("""() => [...document.querySelectorAll('#rec-list .rec-value small')].map((u) => Math.round(u.getBoundingClientRect().left))""")
    assert len(ends) >= 3 and max(ends) - min(ends) <= 1, ends
    ferritin = page.locator("#rec-list .list-item", has_text="Ferritin")
    assert ferritin.locator(".out-of-range").inner_text() == "Low"
    assert page.locator("#rec-list .list-item", has_text="Sodium").first.locator(".out-of-range").count() == 0


def test_a_vaccine_is_listed_once_with_the_days_it_was_given(sized):
    page = sized.open("#/records/immunizations")
    row = page.locator("#rec-list .list-item", has_text="Influenza")
    assert row.count() == 1 and "2 doses" in row.inner_text()
    row.locator("a", has_text="2024").click()
    page.wait_for_selector(".drawer .record-lead")
    assert "Oct 6, 2024" in page.locator(".drawer .record-lead").inner_text() or "Oct 5, 2024" in page.locator(".drawer .record-lead").inner_text()


def test_one_button_adds_everything_and_the_keyboard_reaches_it(browser, server):
    s = Session(browser, server)
    page = s.open("#/records")
    assert page.locator("#view .page-head .btn").all_inner_texts() == ["Visit summary", "Add"]
    page.locator("#view [data-action=add]").focus()
    page.keyboard.press("Enter")
    page.wait_for_selector("[role=menu]")
    assert page.locator("[role=menuitem]").all_inner_texts() == ["Lab results", "Lab report", "Medication or allergy", "Document"]
    page.keyboard.press("Escape")
    page.wait_for_selector("[role=menu]", state="detached")
    assert page.evaluate("document.activeElement.dataset.action") == "add"
    assert s.errors == []
    s.close()


def test_in_the_iphone_app_adding_is_in_the_title_bar(browser, server):
    s = Session(browser, server, width="phone", user_agent=UA)
    s.ctx.add_init_script(STAND_IN)
    page = s.open("#/records")
    bars = page.evaluate("window.__sent.filter((m) => m.type === 'toolbar').at(-1)")
    menu = next(i for i in bars["items"] if i["id"] == "add")
    assert [i["title"] for section in menu["menu"] for i in section["items"]] == ["Type In Lab Results", "Read a Lab Report", "Medication or Allergy", "Document"]
    assert page.locator("#view [data-action=add]").count() == 0
    s.close()


# ------------------------------------------------------------------ one record
def test_a_result_says_the_result_first_then_how_it_has_gone(sized):
    page = open_record(sized, "Sodium")
    lines = [line for line in page.locator(".drawer .record").inner_text().splitlines() if line.strip()]
    assert re.match(r"140\s*mmol/L", lines[0]) and "Sodium" not in lines[0]
    page.wait_for_selector(".drawer [data-history] svg")
    assert page.locator(".drawer h2").count() == 1 and page.locator(".drawer").inner_text().count("Sodium") == 1, "The title is said twice"
    details = page.locator(".drawer .kv").first.inner_text()
    assert "135–145" in details and "139" in details and "Mar 2, 2026" in details


def test_from_a_result_to_its_history_and_back_to_the_list(sized):
    page = open_record(sized, "Sodium")
    link = page.locator(".drawer a", has_text="See history")
    to = link.get_attribute("href")
    link.click()
    page.wait_for_function("(to) => location.hash === to && !document.querySelector('.drawer')", arg=to)
    sized.settle()
    page.wait_for_timeout(300)        # a step back that was still on its way would have undone it by now
    assert to.startswith("#/trends/labs?") and page.evaluate("location.hash").startswith("#/trends/labs?") and "Sodium" in page.locator("#view").inner_text()
    page.go_back()
    page.wait_for_selector("#rec-list .list-item")
    assert page.evaluate("location.hash").startswith("#/records") and page.locator(".drawer").count() == 0


def test_codes_and_the_original_are_out_of_the_way_and_still_there(sized):
    page = open_record(sized, "Asthma")
    assert "J45.909" not in page.locator(".drawer").inner_text()
    page.locator(".drawer summary", has_text="Codes and original data").click()
    text = page.locator(".drawer").inner_text()
    assert "J45.909" in text and '"resourceType": "Condition"' in text


def test_a_result_in_words_is_there_in_full(sized):
    page = open_record(sized, "Urine culture")
    lead = page.locator(".drawer .record-lead").inner_text()
    assert CULTURE in lead and "Abnormal" in lead


def test_an_allergys_reaction_is_said_once(sized):
    page = open_record(sized, "Penicillin")
    assert page.locator(".drawer .record").inner_text().count("Hives") == 1


@pytest.mark.parametrize("title, first, also", [
    ("Office visit", "Sep 14, 2026", "Dana Rivera, MD"), ("Progress note", "Sep 14, 2026", "Same again next year"), ("Blood pressure", "121/79", "Systolic"),
    ("Lisinopril 10 MG Oral Tablet", "Take 1 tablet every morning", "Dana Rivera, MD"), ("Colonoscopy", "Mar 2, 2026", "Procedure"),
])
def test_every_kind_of_record_has_its_own_first_line(session, title, first, also):
    page = open_record(session, title)
    record = page.locator(".drawer .record").inner_text()
    assert record.strip().startswith(first), record[:80]
    assert also in record
    assert page.locator(".drawer details[open]").count() == 0


# ------------------------------------------------------------------ one way of writing, on every page
@pytest.mark.parametrize("address", ["#/overview", "#/records", "#/records/immunizations", "#/timeline", "#/journal", "#/workouts", "#/report", "#/prepare", "#/ask"])
def test_facts_are_told_apart_by_space(session, address):
    c = session.server.client()
    assert c.post("/api/auth/login", json={"password": PASSWORD}).status_code == 200
    if address == "#/journal" and not c.get("/api/journal", params={"days": 30}).json().get("events"):
        r = c.post("/api/journal", json={"event_type": "check_in", "category": "stateOfMind", "name": "Check-in", "start": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "value": 1,
                                         "value_label": "Pleasant", "details": {"energy": 4, "stress": 2}})
        assert r.status_code == 200, r.text
    c.close()
    page = session.open(address)
    said = page.locator("#view").inner_text()
    assert "·" not in said, [line for line in said.splitlines() if "·" in line][:3]
    assert page.locator("#view .chip, #view .chips").count() == 0
    # No small print shouted in capitals.
    shouted = page.evaluate("""() => [...document.querySelectorAll('#view *, .sidebar *')].filter((e) => e.offsetParent && getComputedStyle(e).textTransform === 'uppercase').map((e) => e.className)""")
    assert shouted == []


def test_the_timeline_reads_down_one_column_of_names(sized):
    page = sized.open("#/timeline")
    day = page.locator(".timeline-day", has_text="Office visit").first
    assert re.search(r"Office visit\s+Visit\s+Dana Rivera, MD", day.inner_text())
    assert day.inner_text().count("Imported chart.json") == 1
    lefts = day.locator(".ev .title").evaluate_all("(titles) => titles.map((t) => Math.round(t.getBoundingClientRect().left))")
    assert len(lefts) >= 3 and len(set(lefts)) == 1
    # A day's results are folded into one line, and open from it.
    fold = day.locator("[data-action=labs]")
    if fold.count():
        assert re.search(r"\d+ lab results", fold.inner_text()) and "2 out of range" in fold.inner_text()
        fold.click()
        expected = page.locator(".timeline-day", has_text="Office visit").first
        assert expected.locator(".ev", has_text="Ferritin").locator(".out-of-range").inner_text() == "Low"


# ------------------------------------------------------------------ a phone's text size, which its app applies to the text alone
# Words of letters alone that were drawn on two lines, and whether the page scrolls sideways.
SQUEEZED = r"""() => {
  const cut = [], walk = document.createTreeWalker(document.querySelector('#view').parentElement, NodeFilter.SHOW_TEXT);
  for (let n; (n = walk.nextNode());) {
    if (!n.parentElement.checkVisibility?.({ visibilityProperty: true }) || n.parentElement.closest('svg, select, option, .sr-only, pre')) continue;
    for (const m of n.data.matchAll(/\p{L}+/gu)) {
      const r = document.createRange(); r.setStart(n, m.index); r.setEnd(n, m.index + m[0].length);
      if (new Set([...r.getClientRects()].filter((b) => b.width > 0).map((b) => Math.round(b.top))).size > 1) cut.push(m[0]);
    }
  }
  return { cut, sideways: document.documentElement.scrollWidth - document.documentElement.clientWidth };
}"""


@pytest.mark.parametrize("percent", [100, 135, 200])
def test_the_bell_is_seen_behind_its_count_at_any_text_size(browser, fresh_server, percent):
    """The number grew over it, and at 150 % most of the bell was gone."""
    if browser.browser_type.name != "chromium":
        pytest.skip("Only Chrome's engine and an iPhone's follow a text size here")
    c = seed(fresh_server, simulated=False)
    s = Session(browser, fresh_server, width="phone", is_mobile=True, has_touch=True)
    s.ctx.add_init_script(f"new MutationObserver(() => {{ if (document.documentElement) document.documentElement.style.webkitTextSizeAdjust = '{percent}%'; }}).observe(document, {{ childList: true }})")
    page = s.open("#/overview")
    over = page.evaluate("""() => { const count = [...document.querySelectorAll('.count-badge')].find((x) => x.parentElement.offsetParent); count.hidden = false; count.textContent = 12;
      const bell = count.parentElement.querySelector('svg').getBoundingClientRect(), n = count.getBoundingClientRect();
      return Math.max(0, bell.right - n.left) * Math.max(0, n.bottom - bell.top) / (bell.width * bell.height); }""")
    assert over < .5, over
    s.close()
    c.close()


@pytest.mark.parametrize("percent", [100, 135, 200])
def test_no_word_is_cut_in_two_at_a_phones_larger_text(browser, fresh_server, percent):
    if browser.browser_type.name != "chromium":
        pytest.skip("Only Chrome's engine and an iPhone's follow a text size here")
    c = seed(fresh_server)
    bring_in(c, CHART)
    c.post("/api/profiles/sample").raise_for_status()
    sample = next(p["id"] for p in c.get("/api/profiles").json()["profiles"] if p["relationship"] == "sample")
    s = Session(browser, fresh_server, width="phone", user_agent=UA, is_mobile=True, has_touch=True)
    s.ctx.add_init_script(STAND_IN)
    s.ctx.add_init_script(f"new MutationObserver(() => {{ if (document.documentElement) document.documentElement.style.webkitTextSizeAdjust = '{percent}%'; }}).observe(document, {{ childList: true }})")
    record = next(r["id"] for r in c.get("/api/records", params={"category": "labs"}).json()["items"] if r["title"] == "Sodium")
    page = s.open("#/overview")
    assert page.evaluate("document.documentElement.hasAttribute('data-large-text')") == (percent == 200)
    for address in ("#/overview", "#/records", f"#/_record/{record}", "#/timeline"):
        s.open(address)
        assert page.evaluate(SQUEEZED) == {"cut": [], "sideways": 0}, address
    # The note over the sample person's pages, with its button; what's below it stands clear of it.
    page.evaluate("(id) => localStorage.setItem('syntropy-profile', id)", sample)
    page.reload()
    for address in ("#/overview", "#/records", "#/timeline", "#/trends", "#/journal", "#/sources"):
        s.open(address)
        note = page.locator("#view-only")
        assert "made-up person" in note.inner_text(), address
        squeezed = page.evaluate(SQUEEZED)
        assert squeezed["sideways"] == 0 and (address == "#/sources" or squeezed["cut"] == []), f"{address}: {squeezed}"
        room = page.evaluate("""() => { const end = document.querySelector('#view-only').getBoundingClientRect().bottom;
          return Math.min(...[...document.querySelectorAll('#view *')].filter((e) => e.checkVisibility({ visibilityProperty: true }) && e.getBoundingClientRect().height && !e.children.length).map((e) => e.getBoundingClientRect().top).filter((t) => t > end - 60)) - end; }""")
        assert 8 <= room <= 48, f"{address}: {room}"
    assert s.errors == []
    s.close()
    c.close()
