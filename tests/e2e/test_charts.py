"""The charts themselves: what they draw from what they're given, and what they say when they're pointed at. Every value here is invented."""
from __future__ import annotations

import re

import pytest

from tests.e2e.conftest import PASSWORD, Session
from tests.e2e.test_bridge import STAND_IN, UA

# Draws with the app's own charts.js on the page that's open. `day(n)` is n days before the last.
SETUP = """async () => {
  window.C = await import('/static/js/charts.js');
  const box = document.createElement('div');
  box.id = 'drawn'; box.style.cssText = 'position:fixed;inset:0;z-index:99;padding:40px;overflow:auto;background:var(--surface)';
  box.innerHTML = '<div id="chart" style="width:700px"></div>';
  document.body.append(box);
  window.day = (n) => { const d = new Date(2026, 5, 30, 12); d.setDate(d.getDate() - n);
    return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`; };
  window.line = (points, opts = {}) => C.lineChart(document.querySelector('#chart'), [{ name: 'Test', points }], { label: 'Test', unit: 'mg/L', ...opts });
}"""


@pytest.fixture
def board(session):
    page = session.open("#/journal")
    page.evaluate(SETUP)
    yield page
    assert session.errors == []


def numbers(path: str) -> list[float]:
    return [float(n) for n in re.findall(r"-?\d+\.?\d*", path)]


def test_a_line_never_passes_what_was_measured(board):
    """A smooth line through a jump must not dip under the lowest result or bulge over the highest: nobody measured that."""
    board.evaluate("line([5, 5.1, 5, 9, 9.1, 9, 5, 5.2].map((v, i) => ({ t: day(700 - i * 90), v })), { height: 300 })")
    low, high, top, bottom = board.evaluate("""() => {
      const path = document.querySelector('#chart .line'), length = path.getTotalLength();
      const ys = [...Array(800)].map((_, i) => path.getPointAtLength(length * i / 799).y);
      const dots = [...document.querySelectorAll('#chart .pt')].map((p) => { const b = p.getBBox(); return b.y + b.height / 2; });
      return [Math.min(...ys), Math.max(...ys), Math.min(...dots), Math.max(...dots)];
    }""")
    assert low >= top - 0.2 and high <= bottom + 0.2


def test_days_without_readings_are_a_gap_in_the_line_and_between_bars(board):
    pieces = board.evaluate("""() => {
      const points = [...Array(40)].map((_, i) => ({ t: day(40 - i), v: 60 + (i % 5) })).filter((_, i) => i < 15 || i > 24);
      line(points, { gap: 3 });
      return document.querySelector('#chart .line').getAttribute('d').match(/M/g).length;
    }""")
    assert pieces == 2
    lefts = board.evaluate("""() => {
      C.barChart(document.querySelector('#chart'), [0, 1, 2, 6, 7].map((n) => ({ day: day(7 - n), value: 5 })), { label: 'Steps' });
      return [...document.querySelectorAll('#chart .bar')].map((b) => b.getBBox().x);
    }""")
    step = lefts[1] - lefts[0]
    assert lefts[3] - lefts[2] == pytest.approx(step * 4, abs=0.5)      # three missing days, and room for them


def test_an_out_of_range_result_has_a_shape_of_its_own_and_a_limit_is_hollow(board):
    found = board.evaluate("""() => {
      line([{ t: day(400), v: 5, bound: true, prefix: '<' }, { t: day(200), v: 4 }, { t: day(5), v: 9, flag: true }], { band: { high: 5 } });
      const at = (cls) => document.querySelector('#chart .pt' + cls);
      const style = (n) => getComputedStyle(n);
      return { flagged: at('.flag').getAttribute('d'), plain: at(':not(.flag):not(.bound)').getAttribute('d'),
        hollow: style(at('.bound')).fill === style(document.querySelector('#drawn')).backgroundColor,
        keys: [...document.querySelectorAll('#chart .chart-keys span')].map((s) => s.textContent) };
    }""")
    assert "a" in found["plain"] and "a" not in found["flagged"]        # round, against a diamond's straight sides
    assert found["hollow"]
    assert found["keys"] == ["Reference range", "Out of range", "A limit, like “<5”"]


def test_the_range_says_its_limits_and_no_two_numbers_sit_on_each_other(board):
    board.evaluate("line([{ t: day(400), v: 5.6 }, { t: day(5), v: 6.1, flag: true }], { band: { low: 4, high: 5.6 }, num: (v) => v.toFixed(1), places: 1 })")
    texts = board.evaluate("""() => [...document.querySelectorAll('#chart .axis text')].map((t) => {
      const b = t.getBoundingClientRect(), s = t.ownerSVGElement.getBoundingClientRect();
      return { text: t.textContent, strong: t.classList.contains('strong'), left: b.left, right: b.right, top: b.top, bottom: b.bottom, inside: b.left >= s.left - 1 && b.right <= s.right + 1 }; })""")
    assert {"5.6", "4.0"} <= {t["text"] for t in texts if t["strong"]}
    assert all(t["inside"] for t in texts)
    # Every number on the axis has the same decimals.
    assert all(re.fullmatch(r"\d\.\d", t["text"]) for t in texts if "." in t["text"] or len(t["text"]) < 3)
    for i, a in enumerate(texts):
        for b in texts[i + 1:]:
            apart = a["right"] <= b["left"] or b["right"] <= a["left"] or a["bottom"] <= b["top"] + 2 or b["bottom"] <= a["top"] + 2
            assert apart, (a["text"], b["text"])


def test_marks_never_overlap_and_every_result_can_still_be_read(board):
    """Two results a few days apart in five years of them used to be two dots half over each other."""
    for last in ("7.1", "7", "6"):
        board.evaluate(f"""() => {{ window.seen = [];
          line([{{ t: day(1800), v: 5 }}, {{ t: day(900), v: 6 }}, {{ t: day(20), v: {last} }}, {{ t: day(2), v: 7 }}], {{ read: (f) => seen.push(f && f.points[0].p.v) }}); }}""")
        marks = board.evaluate("""() => [...document.querySelectorAll('#chart .pt')].map((p) => { const b = p.getBBox(); return [b.x + b.width / 2, b.y + b.height / 2, b.width / 2]; })""")
        for i, (x, y, r) in enumerate(marks):
            assert all(((x - a) ** 2 + (y - b) ** 2) ** 0.5 >= r + c for a, b, c in marks[i + 1:]), (last, marks)
        board.locator("#chart svg").focus()
        for _ in range(4):
            board.keyboard.press("ArrowRight")
        assert board.evaluate("seen") == [5, 6, float(last), 7]
        board.keyboard.press("Escape")
        board.evaluate("document.activeElement.blur()")


def test_one_day_far_from_the_rest_is_named_on_the_chart(board):
    board.evaluate("line([2, 2.2, 1.9, 88, 2.4, 2.1].map((v, i) => ({ t: day(600 - i * 100), v })))")
    assert board.locator("#chart .far").text_content() == "88"
    board.evaluate("line([2, 2.2, 1.9, 2.6, 2.4, 2.1].map((v, i) => ({ t: day(600 - i * 100), v })))")
    assert board.locator("#chart .far").count() == 0


@pytest.mark.parametrize("points", ["[{ t: day(3), v: 5 }]", "[{ t: day(9), v: 0 }, { t: day(3), v: 0 }]", "[{ t: day(9), v: -0.2 }, { t: day(3), v: 0.3 }]"])
def test_one_value_no_values_above_zero_and_values_below_it_all_draw(board, points):
    board.evaluate(f"line({points})")
    assert "NaN" not in board.locator("#chart").inner_html() and board.locator("#chart .pt").count() >= 1
    board.evaluate("line([])")
    assert board.locator("#chart").inner_text().strip() == "No data points yet."


def test_thousands_of_days_draw_no_more_than_the_chart_has_pixels_for(board):
    """Thirteen years of days: a mark, a table row or a curve for each would take longer than a frame to draw."""
    counts = board.evaluate("""() => {
      let v = 70;
      line([...Array(5000)].map((_, i) => ({ t: day(5000 - i), v: v += Math.sin(i * 7) })), { gap: 3 });
      return { nodes: document.querySelectorAll('#chart *').length, rows: document.querySelectorAll('#chart tbody tr').length,
        steps: document.querySelector('#chart .line').getAttribute('d').match(/[MLC]/g).length };
    }""")
    assert counts["nodes"] < 80 and counts["rows"] == 0 and counts["steps"] <= 700 * 4
    # Following the pointer moves what's there, and adds nothing.
    box = board.locator("#chart svg").bounding_box()
    board.mouse.move(box["x"] + 100, box["y"] + 80)
    before = board.locator("#chart svg *").count()
    board.mouse.move(box["x"] + 600, box["y"] + 80, steps=30)
    assert board.locator("#chart svg *").count() == before
    # And every day is still in the table, once it's asked for.
    board.locator("#chart .chart-table summary").click()
    assert board.locator("#chart tbody tr").count() == 5000


def test_what_a_chart_says_is_read_out_as_the_arrows_move(board):
    board.evaluate("line([{ t: day(10), v: 5 }, { t: day(3), v: 9, flag: true }], { band: { high: 6 } })")
    svg = board.locator("#chart svg")
    assert "2 values from Jun 20, 2026 to Jun 27, 2026. Latest 9 mg/L, lowest 5 mg/L, highest 9 mg/L." in svg.get_attribute("aria-label")
    svg.focus()
    board.keyboard.press("End")
    live = board.locator("#chart [aria-live]")
    assert live.inner_text() == "Jun 27, 2026: 9 mg/L, out of range"
    board.keyboard.press("Home")
    assert live.inner_text() == "Jun 20, 2026: 5 mg/L"


# ------------------------------------------------------------------ on the Trends page
def heading(page):
    return page.locator(".trend-head [data-read=value]").inner_text(), page.locator(".trend-head [data-read=when]").inner_text()


def test_the_value_at_the_top_follows_the_pointer_and_nothing_moves(session):
    page = session.open("#/trends?metric=resting_heart_rate")
    page.wait_for_selector("#tr-chart svg")
    latest = heading(page)
    place = "(() => [...document.querySelectorAll('.trend-head, #tr-chart svg, .stat-row')].map((n) => { const r = n.getBoundingClientRect(); return [r.top, r.height]; }))()"
    before = page.evaluate(place)
    box = page.locator("#tr-chart svg").bounding_box()
    seen = set()
    for i in range(1, 12):
        page.mouse.move(box["x"] + box["width"] * i / 14, box["y"] + 90)
        value, when = heading(page)
        seen.add(when)
        assert "bpm" in value
        assert page.locator("#tr-chart .chart-tip .tip-value").first.inner_text().split()[0] == value.split()[0]
        assert page.evaluate(place) == before
    assert len(seen) > 5
    page.mouse.move(2, 2)
    assert heading(page) == latest


def test_a_finger_reads_a_chart_sideways_and_scrolls_past_it(browser, server):
    s = Session(browser, server, "phone", has_touch=True)
    try:
        page = s.open("#/trends?metric=resting_heart_rate")
        page.wait_for_selector("#tr-chart svg")
        latest = heading(page)
        svg = page.locator("#tr-chart svg")
        svg.scroll_into_view_if_needed()
        assert svg.evaluate("(n) => getComputedStyle(n).touchAction") == "pan-y"
        send = """([kind, dx, dy]) => { const n = document.querySelector('#tr-chart svg'), r = n.getBoundingClientRect();
          n.dispatchEvent(new PointerEvent(kind, { pointerType: 'touch', pointerId: 5, bubbles: true, clientX: r.left + 80 + dx, clientY: r.top + 80 + dy })); }"""
        # Up and down is the page's: nothing is read, whatever the finger passed over.
        page.evaluate(send, ["pointerdown", 0, 0])
        page.evaluate(send, ["pointermove", 2, 9])
        page.evaluate(send, ["pointercancel", 2, 9])
        assert heading(page) == latest
        # Along the chart is a reading, in the heading rather than under the finger, and it stays when the finger lifts.
        page.evaluate(send, ["pointerdown", 0, 0])
        page.evaluate(send, ["pointermove", 60, 2])
        page.evaluate(send, ["pointerup", 60, 2])
        read = heading(page)
        assert read != latest and page.locator("#tr-chart .chart-tip").is_hidden()
        page.locator(".trend-head h2").dispatch_event("pointerdown")
        assert heading(page) == latest
        assert s.errors == []
    finally:
        s.close()


def test_the_list_shows_how_each_test_has_gone(browser, fresh_server):
    c = fresh_server.client()
    assert c.post("/api/setup", json={"password": PASSWORD, "profile_name": "Alex", "accept_terms": True}).status_code == 200
    assert c.post("/api/onboarding/done").status_code == 200
    for when, glucose in (("2025-01-10", 90), ("2025-06-10", 97), ("2026-01-10", 112)):
        results = [{"test": "Glucose", "value": glucose, "unit": "mg/dL", "ref_low": 70, "ref_high": 99}]
        if when == "2026-01-10":
            results.append({"test": "Ferritin", "value": 80, "unit": "ng/mL", "ref_low": 30, "ref_high": 400})
            results.append({"test": "Vitamin B12", "value": 512, "unit": "pg/mL"})
        assert c.post("/api/labs", json={"collected": when, "results": results}).status_code == 200
    s = Session(browser, fresh_server)
    try:
        page = s.open("#/trends/labs")
        row = page.locator("#tr-list .list-item", has_text="Glucose")
        assert row.locator(".list-line .pt.flag").count() == 1
        assert "High" in row.locator(".out-of-range").inner_text()
        # One result is no line, and has its place in the range drawn instead of a point alone on a chart.
        single = page.locator("#tr-list .list-item", has_text="Ferritin")
        assert single.locator(".list-line").count() == 0
        single.click()
        page.wait_for_selector("#tr-chart .strip.in", state="attached")
        assert "1 value on Jan 10, 2026. Latest 80 ng/mL" in page.locator("#tr-chart svg").get_attribute("aria-label")
        # And with no range either, the heading has said it all.
        page.locator("#tr-list .list-item", has_text="Vitamin B12").click()
        page.locator(".trend-head h2", has_text="Vitamin B12").wait_for()
        assert heading(page)[0].split() == ["512", "pg/mL"] and page.locator("#tr-chart").count() == 0
        assert "None given" in page.locator(".stat-row").inner_text()
        assert s.errors == []
    finally:
        s.close()


def test_years_of_days_say_theyre_averages_and_show_the_days_behind_them(session):
    def years(route):
        real = route.fetch().json()
        days = [f"{y}-{m:02d}-{d:02d}" for y in (2024, 2025) for m in range(1, 13) for d in range(1, 29)]
        points = [{"day": day, "value": 55 + i % 9, "min": None, "max": None, "source": "Watch"} for i, day in enumerate(days)]
        route.fulfill(json={**real, "points": points, "start": "2017-01-01", "end": "2025-12-28", "sources": ["Watch"],
                            "stats": {"count": len(points), "mean": 59, "min": 55, "max": 63, "latest": points[-1]}})
    session.ctx.route("**/api/biometrics/daily*", years)
    page = session.open("#/trends?metric=resting_heart_rate")
    page.wait_for_selector("#tr-chart svg")
    keys = page.locator("#tr-chart .chart-keys span").all_inner_texts()
    assert keys[:2] == ["Weekly average", "Lowest to highest day"]
    assert page.locator("#tr-chart .spread").count() == 1
    page.locator("#tr-chart svg").focus()
    page.keyboard.press("Home")
    assert "Average of" in heading(page)[1] and "Week of" in heading(page)[1]


def test_a_narrow_window_shows_the_list_or_a_chart_and_not_both_squeezed(browser, server):
    """Between a phone's width and a desktop's, the chart used to get what the menu and the list had left: 150 pixels of it."""
    s = Session(browser, server)
    try:
        s.page.set_viewport_size({"width": 860, "height": 800})
        page = s.open("#/trends/heart")
        chart = page.locator("#tr-detail")
        assert page.locator("#tr-list").is_visible() and not chart.is_visible()
        page.locator("#tr-list .list-item", has_text="Resting heart rate").click()
        page.wait_for_selector("#tr-chart svg")
        assert not page.locator("#tr-list").is_visible() and page.locator("#tr-chart svg").bounding_box()["width"] > 450
        page.locator(".split-back").click()
        page.locator("#tr-list").wait_for()
        # With the room for both, both are there, and only then without a way back.
        page.set_viewport_size({"width": 1280, "height": 800})
        chart.wait_for()
        assert page.locator("#tr-list").is_visible() and not page.locator(".split-back").is_visible()
        assert s.errors == []
    finally:
        s.close()


def test_the_iphone_app_has_the_only_way_back_from_a_chart(browser, server):
    s = Session(browser, server, "phone", user_agent=UA)
    try:
        s.ctx.add_init_script(STAND_IN)
        page = s.open("#/trends?metric=resting_heart_rate")
        page.wait_for_selector("#tr-chart svg")
        assert not page.locator(".split-back").is_visible() and not page.locator("#tr-list").is_visible()
    finally:
        s.close()
