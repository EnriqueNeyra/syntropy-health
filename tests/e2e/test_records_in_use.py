"""Overview, Records and a single record as they're used: arranged and then filled, gone into and come back from, on a slow
server and a narrow phone. Nothing out of range is out of sight without a word about it."""
from __future__ import annotations

import re
from collections.abc import Iterator
from datetime import date, timedelta

import pytest

from tests.e2e.conftest import Server, Session, seed
from tests.e2e.test_bridge import STAND_IN, UA
from tests.e2e.test_overview_and_records import EARLIER, VISIT, bring_in, given, open_record, ranged, worded
from tests.e2e.test_record_views import LAB, VITAL, lab

SOON = (date.today() - timedelta(days=3)).isoformat()


def flagged(resource: dict, code: str) -> dict:
    return {**resource, "interpretation": [{"coding": [{"code": code}]}]}


def vital(id_: str, name: str, code: str, when: str, value: float, unit: str) -> dict:
    return {**lab(id_, name, code, when, value, unit), "category": [{"coding": [VITAL]}]}


# Fourteen kinds of vital sign, each a day older than the last. Two far down the list are out of range.
SIGNS = ["Heart rate", "Body temperature", "Oxygen saturation", "Body weight", "Body height", "Body mass index", "Head circumference", "Waist circumference",
         "Respiratory rate", "Pain score", "Peak flow", "Grip strength", "Inhaled oxygen", "Pulse pressure"]
VITALS = [vital(f"vs{n}", name, f"9{n:03}-1", f"2026-08-{28 - n:02}T09:00:00Z", 40 + n, "/min") for n, name in enumerate(SIGNS)]
VITALS[8], VITALS[13] = flagged(VITALS[8], "HH"), flagged(VITALS[13], "L")

CHART = [
    {"resourceType": "Patient", "id": "p1", "name": [{"family": "T", "given": ["Alex"]}]},
    {"resourceType": "Encounter", "id": "v1", "status": "finished", "type": [{"text": "Office visit"}], "period": {"start": VISIT}},
    ranged("s2", "Sodium", "2951-2", VISIT, 140, 135, 145, "mmol/L"), ranged("s1", "Sodium", "2951-2", EARLIER, 139, 135, 145, "mmol/L"),
    ranged("k1", "Creatinine", "2160-0", VISIT, 0.9, 0.6, 1.3), lab("g1", "Glucose", "2345-7", VISIT, 91), worded("w1", "Genotype", "Not detected"), worded("w2", "ANA titer", "1:80"), worded("w3", "Protein, dipstick", "2+"),
    flagged(lab("t1", "Troponin I", "10839-9", VISIT, 2.3, "ng/mL"), "A"), flagged(lab("pt", "Prothrombin time", "5902-2", VISIT, 41, "seconds"), "HH"),
    # One whose earlier result is in a unit that can't be put beside it, and one measured twice in a day.
    lab("e2", "Insulin", "20448-7", VISIT, 9, "titer"), lab("e1", "Insulin", "20448-7", EARLIER, 60, "mg/dL"),
    lab("h2", "Lactate", "2524-7", VISIT, 2.1, "mmol/L"), lab("h1", "Lactate", "2524-7", VISIT.replace("17:", "09:"), 1.4, "mmol/L"),
    *VITALS,
    # Panels of one visit: what's folded away holds a critical result, two out of range, and none.
    *[{"resourceType": "DiagnosticReport", "id": f"d{n}", "status": "final", "category": [{"coding": [LAB]}], "code": {"text": name}, "effectiveDateTime": VISIT, "encounter": {"reference": "Encounter/v1"},
       "result": [{"reference": f"Observation/{m}"} for m in members]} for n, (name, members) in enumerate({"Basic panel": ["b1", "b2"], "Lipid panel": ["b3", "b4"], "Iron panel": ["b5", "b6"]}.items())],
    *[{**(flagged(r, flag) if flag else r), "encounter": {"reference": "Encounter/v1"}} for r, flag in [
        (ranged("b1", "Potassium", "2823-3", VISIT, 6.9, 3.5, 5.1, "mmol/L"), "HH"), (ranged("b2", "Chloride", "2075-0", VISIT, 101, 98, 107, "mmol/L"), ""),
        (ranged("b3", "LDL cholesterol", "13457-7", VISIT, 190, 0, 100), "H"), (ranged("b4", "HDL cholesterol", "2085-9", VISIT, 31, 40, 90), "L"),
        (ranged("b5", "Iron", "2498-4", VISIT, 90, 60, 170, "ug/dL"), ""), (ranged("b6", "Transferrin", "3034-6", VISIT, 250, 200, 360), "")]],
    # Two flu shots given and one refused, and a vaccine that was only ever refused.
    given("i1", "Influenza, injectable", "2025-10-04"), given("i2", "Influenza, injectable", "2023-10-06"),
    {**given("i3", "Influenza, injectable", "2024-10-06"), "status": "not-done", "statusReason": {"text": "Patient declined"}},
    {**given("i4", "Zoster, recombinant", "2024-03-01"), "status": "not-done"}, {**given("i5", "Zoster, recombinant", "2025-03-01"), "status": "not-done"},
]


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


# ------------------------------------------------------------------ Overview
def test_a_section_thats_empty_for_now_keeps_its_place(browser, fresh_server):
    """What's changed has nothing in it on the day the sections are arranged. A critical result a week later shows where that section was."""
    c = seed(fresh_server)
    bring_in(c, CHART)
    c.close()
    s = Session(browser, fresh_server)
    changes: list[dict] = []
    s.page.route("**/api/insights?*", lambda route: route.fulfill(json={"insights": changes}))
    page = s.open("#/overview")
    drawn = "(items) => items.map((i) => i.dataset.id)"
    before = page.locator(".dash-item").evaluate_all(drawn)
    assert "insights" not in before
    page.locator("[data-action=edit]").click()
    grip = page.locator(".dash-item[data-id=labs] [data-handle]")
    grip.wait_for()
    grip.focus()
    with page.expect_response(lambda r: "/overview" in r.url and r.request.method == "PUT"):
        page.keyboard.press("ArrowDown")
    page.locator("[data-action=done]").click()
    arranged = page.locator(".dash-item").evaluate_all(drawn)
    assert arranged != before and sorted(arranged) == sorted(before)
    changes.append({"id": "i1", "kind": "critical", "tone": "warn", "title": "Potassium is critical", "text": "Potassium was 6.9 mmol/L.", "link": "#/trends/labs", "data": {}})
    page.reload()
    page.wait_for_selector(".insight")
    s.settle()
    now = page.locator(".dash-item").evaluate_all(drawn)
    assert [i for i in now if i != "insights"] == arranged
    numbers = [n for n, i in enumerate(now) if i.startswith("m:")]
    assert now.index("insights") == numbers[-1] + 1, now
    assert s.errors == []
    s.close()


def test_moving_one_section_moves_nothing_that_isnt_shown(session):
    """`drawn` is what's on the page, in its new order; the rest of the layout is empty or removed, and stays where it was."""
    page = session.open("#/overview")
    after = lambda full, drawn, moved: page.evaluate("""async ([full, drawn, moved]) =>
      (await import('/static/js/views/overview.js')).reordered([...full].map((id) => ({ id })), [...drawn], moved).map((w) => w.id).join('')""", [full, drawn, moved])  # noqa: E731
    # Capitals are drawn, small letters aren't.
    assert after("nABxCDEy", "BACDE", "A") == "nBAxCDEy"         # just past the one it went by
    assert after("nABxCDEy", "ACDEB", "B") == "nAxCDEBy"         # to the end, and x stays between A and C
    assert after("nABxCDEy", "CABDE", "C") == "nCABxDEy"         # from after x to the start
    assert after("nABxCDEy", "ABCDE", "B") == "nABxCDEy"         # put back where it was
    assert after("ABxyC", "CAB", "C") == "CABxy" and after("xyAB", "BA", "B") == "xyBA"


def test_a_vital_sign_out_of_range_is_always_among_the_latest(sized):
    page = sized.open("#/overview")
    card = page.locator(".dash-item[data-id=vitals]")
    names = card.locator(".figure > span:first-child").all_inner_texts()
    assert {"Respiratory rate", "Pulse pressure"} <= set(names) and len(names) == 6, names
    assert "Critical high" in card.locator(".figure", has_text="Respiratory rate").inner_text() and "Low" in card.locator(".figure", has_text="Pulse pressure").inner_text()
    assert "High" not in card.locator(".figure", has_text="Heart rate").inner_text()
    # The rest are counted, where they can be read.
    rest = card.locator(".widget-rest")
    assert rest.inner_text().startswith("8 more")
    rest.locator("a").click()
    page.wait_for_function("() => location.hash.startsWith('#/records/vitals')")
    page.wait_for_selector("#rec-list .list-item")
    listed = page.locator("#rec-list").inner_text()
    assert [name for name in SIGNS if name not in listed] == []


def test_every_vital_sign_out_of_range_is_shown_however_many(browser, fresh_server):
    c = seed(fresh_server, simulated=False)
    bring_in(c, [flagged(r, "H") for r in VITALS[:8]] + VITALS[8:])
    s = Session(browser, fresh_server)
    card = s.open("#/overview").locator(".dash-item[data-id=vitals]")
    assert card.locator(".figure").count() == 10 and card.locator(".widget-rest").inner_text().startswith("4 more")
    s.close()
    c.close()


# ------------------------------------------------------------------ Records
# Words of letters alone that were drawn on two lines.
CUT = r"""() => [...document.querySelectorAll('#rec-list :is(.title, .rec-value b, .rec-value small, .rec-value .out-of-range)')].flatMap((e) => {
  const n = [...e.childNodes].find((c) => c.nodeType === 3);
  return !n ? [] : [...n.data.matchAll(/\p{L}+/gu)].filter((m) => { const r = document.createRange(); r.setStart(n, m.index); r.setEnd(n, m.index + m[0].length);
    return new Set([...r.getClientRects()].filter((b) => b.width > 0).map((b) => Math.round(b.top))).size > 1; }).map((m) => m[0]);
})"""


@pytest.mark.parametrize("width", [320, 360, 390])
def test_a_word_beside_a_result_is_whole_on_the_narrowest_phone(browser, server, width):
    s = Session(browser, server, width="phone")
    s.page.set_viewport_size({"width": width, "height": 700})
    page = s.open("#/records/labs")
    words = page.locator("#rec-list .rec-value .out-of-range").all_inner_texts()
    assert {"Abnormal", "Critical high", "High"} <= set(words)
    assert page.evaluate(CUT) == []
    assert page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth") <= 0
    # Every word ends where the numbers do, and stays in its card.
    ends = page.evaluate("""() => [...document.querySelectorAll('#rec-list .rec-value .out-of-range')].map((e) => { const r = document.createRange(); r.selectNodeContents(e); return Math.round(r.getBoundingClientRect().right); })""")
    assert max(ends) - min(ends) <= 1, ends
    s.close()


@pytest.mark.parametrize("width", [320, 360, 390])
def test_the_name_of_a_coming_visit_is_whole_on_the_narrowest_phone(browser, fresh_server, width):
    c = seed(fresh_server, simulated=False)
    ahead = [(date.today() + timedelta(days=n)).isoformat() + "T17:00:00Z" for n in (3, 9)]
    bring_in(c, [CHART[0], *[{"resourceType": "Encounter", "id": f"n{n}", "status": "planned", "type": [{"text": name}], "period": {"start": when}}
                             for n, (name, when) in enumerate(zip(("Gastroenterology", "Cardiology visit"), ahead))]])
    s = Session(browser, fresh_server, width="phone")
    s.page.set_viewport_size({"width": width, "height": 700})
    page = s.open("#/overview")
    row = page.locator(".list-item", has_text="Gastroenterology")
    row.wait_for()
    assert "Upcoming" in row.inner_text()
    assert page.evaluate(CUT.replace("#rec-list :is(.title,", ".list-item:has(.row-date) :is(.title,")) == []
    assert page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth") <= 0
    s.close()
    c.close()


def many(count: int) -> list[dict]:
    day = date(2026, 9, 1)
    return [CHART[0], *[ranged(f"m{n}", f"Test {n}", f"7{n:04}-1", (day - timedelta(days=n)).isoformat() + "T09:00:00Z", 5, 3, 9, "mmol/L") for n in range(count)],
            *[ranged(f"m{n}b", f"Test {n}", f"7{n:04}-1", (day - timedelta(days=900 + n)).isoformat() + "T09:00:00Z", 6, 3, 9, "mmol/L") for n in range(count)]]


# An entry of the browser's history whose address is replaced keeps its state in Safari and the phone's web views, and loses it in Chrome.
KEEPS_STATE = """(() => {
  let last = null;
  for (const name of ['pushState', 'replaceState']) {
    const real = history[name].bind(history);
    history[name] = (state, ...rest) => { last = state; return real(state, ...rest); };
    history[`real_${name}`] = real;
  }
  window.addEventListener('popstate', () => { if (history.state === null && last?.drawer) history.real_replaceState(last, ''); else last = history.state; });
})()"""


@pytest.mark.parametrize("keeps, wait", [(False, 0), (True, 0), (False, 1200)], ids=["as-here", "as-in-safari", "slow-server"])
def test_back_from_a_results_history_is_the_list_with_all_its_rows(browser, fresh_server, keeps, wait):
    c = seed(fresh_server, simulated=False)
    bring_in(c, many(130))
    s = Session(browser, fresh_server)
    if keeps:
        s.ctx.add_init_script(KEEPS_STATE)
    s.open("#/overview")
    page = s.open("#/records/labs?q=Test")
    rows = page.locator("#rec-list .list-item")
    for shown in (200, 260):
        page.locator("#rec-list [data-action=more]").click()
        page.wait_for_function("(n) => document.querySelectorAll('#rec-list .list-item').length === n", arg=shown)
    row = rows.filter(has=page.locator(".title:text-is('Test 121')")).first
    row.scroll_into_view_if_needed()
    row.click()
    page.locator(".drawer a", has_text="See history").click()
    page.wait_for_function("() => location.hash.startsWith('#/trends/labs') && !document.querySelector('.drawer')")
    s.settle()
    page.wait_for_timeout(300)
    page.route("**/api/records?*", lambda route: (page.wait_for_timeout(wait), route.continue_()))
    page.go_back()
    page.wait_for_function("() => location.hash.startsWith('#/records')")
    page.wait_for_selector("#view:not([aria-busy]) #rec-list .list-item")
    assert rows.count() == 260
    top = row.evaluate("(e) => e.getBoundingClientRect().top")
    assert 0 < top < page.viewport_size["height"], top
    # In another order it starts from the first rows again.
    page.locator("[data-sort]").select_option("name")
    page.wait_for_function("() => document.querySelectorAll('#rec-list .list-item').length === 100")
    s.settle()
    assert rows.count() == 100 and page.locator("#rec-list [data-action=more]").count() == 1
    assert s.errors == []
    s.close()
    c.close()


def test_a_vaccine_that_was_refused_isnt_a_dose(sized):
    page = sized.open("#/records/immunizations")
    flu = page.locator("#rec-list .list-item", has_text="Influenza")
    said = re.sub(r"\s+", " ", flu.inner_text())
    assert "2 doses" in said and "Oct 6, 2024 Not given" in said and said.count("Not given") == 1
    assert flu.locator("[data-action=open]").count() == 3         # and all three are still there to open
    zoster = page.locator("#rec-list .list-item", has_text="Zoster").inner_text()
    assert "dose" not in zoster and zoster.count("Not given") == 2
    flu.locator("[data-action=open]", has_text="Oct 6, 2024").click()
    page.wait_for_selector(".drawer .record-lead")
    assert "Not given" in page.locator(".drawer").inner_text() and "Patient declined" in page.locator(".drawer").inner_text()


# ------------------------------------------------------------------ a single record
@pytest.mark.parametrize("title, said, in_words", [("ANA titer", "1:80", False), ("Protein, dipstick", "2+", False), ("Genotype", "Not detected", True)])
def test_a_titer_is_set_as_a_number_and_a_word_as_a_word(browser, server, title, said, in_words):
    s = Session(browser, server)
    try:
        value = open_record(s, title).locator(".drawer .trend-value")
        assert value.inner_text().strip() == said
        assert ("words" in value.get_attribute("class").split()) is in_words
    finally:
        s.close()


@pytest.mark.parametrize("title, charted", [("Sodium", "line"), ("Creatinine", "strip"), ("Glucose", ""), ("Genotype", ""), ("Heart rate", ""), ("Potassium", "strip"), ("Insulin", ""), ("Lactate", "line")])
def test_a_records_text_never_moves_once_its_there(browser, server, title, charted):
    """On a slow server its words used to come first and jump when the chart did, or when there turned out to be none."""
    s = Session(browser, server, width="phone")
    page = s.open("#/records")
    page.route(re.compile(r"/api/(records/[0-9a-f]+|observations/series)"), lambda route: (page.wait_for_timeout(500), route.continue_()))
    page.locator("#rec-list .list-item", has=page.locator(f".title:text-is('{title}')")).first.click()
    page.wait_for_selector(".drawer .record-lead")
    tops = "() => [...document.querySelectorAll('.drawer .record > *, .drawer .kv > dt, .drawer .record-end summary')].filter((e) => !e.matches('.record-history')).map((e) => Math.round(e.getBoundingClientRect().top))"
    first = page.evaluate(tops)
    page.wait_for_timeout(1400)
    assert page.evaluate(tops) == first
    chart = page.locator(".drawer .record-chart")
    assert chart.count() == bool(charted) and (not charted or chart.locator("svg").count() == 1)
    assert charted != "strip" or "strip" in chart.get_attribute("class")
    s.close()


def test_a_visits_closed_panels_say_whats_out_of_range_in_them(sized):
    page = open_record(sized, "Office visit")
    panel = lambda name: re.sub(r"\s+", " ", page.locator(".drawer summary", has_text=name).inner_text())  # noqa: E731
    assert "Critical high" in panel("Basic panel")
    assert "High" in panel("Lipid panel") and "Low" in panel("Lipid panel") and "Critical" not in panel("Lipid panel")
    assert panel("Iron panel").strip() == "Iron panel 2"


def test_a_result_comes_with_the_history_trends_has(fresh_server):
    c = seed(fresh_server, simulated=False)
    bring_in(c, CHART)
    items = c.get("/api/records", params={"limit": 200}).json()["items"]
    for title, category, points in [("Sodium", "labs", 2), ("Heart rate", "vitals", 1)]:
        record = c.get(f"/api/records/{next(r['id'] for r in items if r['title'] == title)}").json()
        assert len(record["series"]["points"]) == points
        assert record["series"] == c.get("/api/observations/series", params={"code": record["code"], "category": category, "profile": record["profile_id"]}).json()
    assert "series" not in c.get(f"/api/records/{next(r['id'] for r in items if r['category'] == 'encounters')}").json()
    c.close()


def test_a_page_drawn_again_in_place_stays_where_it_is(browser, fresh_server):
    """Fresh data went back to where the page was left before, however far it had been scrolled since."""
    c = seed(fresh_server, simulated=False)
    bring_in(c, many(60))
    s = Session(browser, fresh_server, width="phone", user_agent=UA)
    s.ctx.add_init_script(STAND_IN)
    page = s.open("#/records/labs")
    page.wait_for_selector("#rec-list .list-item")
    place = "document.scrollingElement.scrollTop"
    page.evaluate(f"{place} = 500")
    page.wait_for_timeout(100)
    s.open("#/timeline")
    page.go_back()
    page.wait_for_selector("#view:not([aria-busy]) #rec-list .list-item")
    page.wait_for_function(f"() => {place} === 500")
    page.evaluate(f"{place} = 1200")
    page.evaluate("window.old = document.querySelector('#view'); SyntropyShell.refresh()")
    page.wait_for_function("() => document.querySelector('#view') !== window.old && !document.querySelector('#view[aria-busy]')")
    s.settle()
    assert page.evaluate(place) == 1200
    s.close()
    c.close()
