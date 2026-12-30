"""The charts themselves: what they draw from what they're given, and what they say when they're pointed at. Every value here is invented."""
from __future__ import annotations

import re
from datetime import date, timedelta

import pytest

from tests.e2e.conftest import PASSWORD, Session
from tests.e2e.test_bridge import STAND_IN, UA

# Draws with the app's own charts.js on the page that's open. `day(n)` is n days before the last.
SETUP = """async () => {
  window.C = await appModule('charts.js');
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


def test_charts_are_in_the_accent_and_a_result_out_of_range_still_stands_out(board):
    """With every accent, light and dark: the line and its marks are the accent, a second line is another color, and beside a
    range a result out of it is filled where one in it is open."""
    found = board.evaluate("""() => {
      const root = document.documentElement, was = [root.dataset.accent, root.dataset.theme], out = [];
      const rgb = (c) => { const x = document.createElement('canvas').getContext('2d'); x.fillStyle = c; x.fillRect(0, 0, 1, 1); return [...x.getImageData(0, 0, 1, 1).data].slice(0, 3); };
      const of = (el, prop) => rgb(getComputedStyle(el)[prop]);
      for (const accent of ['heart', 'orange', 'green', 'teal', 'blue', 'indigo', 'purple', 'graphite']) for (const theme of ['light', 'dark']) {
        if (accent === 'heart') delete root.dataset.accent; else root.dataset.accent = accent;
        root.dataset.theme = theme;
        const points = [5, 6, 9].map((v, i) => ({ t: day(300 - i * 100), v, flag: v > 8 ? 'high' : null, ref: { low: 4, high: 8 } }));
        C.lineChart(document.querySelector('#chart'), [{ name: 'A', points }, { name: 'B', alt: true, points: points.map((p) => ({ t: p.t, v: p.v - 3 })) }], { label: 'Test', unit: 'mg/L' });
        const chart = document.querySelector('#chart');
        chart.querySelectorAll('*').forEach((n) => { n.style.transition = 'none'; });
        out.push({ accent, theme, chosen: rgb(getComputedStyle(root).getPropertyValue('--accent').trim()), line: of(chart.querySelector('.line:not(.alt)'), 'stroke'),
          second: of(chart.querySelector('.line.alt'), 'stroke'), flag: of(chart.querySelector('.pt.flag'), 'fill'), within: of(chart.querySelector('.pt.open'), 'fill'), page: rgb(getComputedStyle(root).getPropertyValue('--surface').trim()) });
      }
      if (was[0]) root.dataset.accent = was[0]; else delete root.dataset.accent;
      if (was[1]) root.dataset.theme = was[1]; else delete root.dataset.theme;
      return out;
    }""")
    assert len(found) == 16
    for f in found:
        assert f["line"] == f["flag"] == f["chosen"] and f["within"] == f["page"], f
        assert sum((a - b) ** 2 for a, b in zip(f["line"], f["second"])) ** 0.5 > 80, f


def test_a_chart_clicked_has_no_ring_and_one_reached_by_key_has_the_app_s(board):
    board.evaluate("line([5, 6, 7].map((v, i) => ({ t: day(300 - i * 100), v })))")
    outline = "(() => { const s = getComputedStyle(document.querySelector('#chart > svg')); return [document.activeElement.tagName, s.outlineStyle]; })()"
    board.locator("#chart > svg").click()
    assert board.evaluate(outline) == ["svg", "none"]
    board.keyboard.press("ArrowLeft")
    board.keyboard.press("Tab")             # on to the next, and back
    board.keyboard.press("Shift+Tab")
    assert board.evaluate(outline) == ["svg", "solid"]


def test_days_without_readings_are_a_gap_in_the_line_and_between_bars(board):
    pieces = board.evaluate("""() => {
      const points = [...Array(40)].map((_, i) => ({ t: day(40 - i), v: 60 + (i % 5) })).filter((_, i) => i < 15 || i > 24);
      line(points, { every: 'day' });
      return document.querySelector('#chart .line').getAttribute('d').match(/M/g).length;
    }""")
    assert pieces == 2
    lefts = board.evaluate("""() => {
      C.barChart(document.querySelector('#chart'), [0, 1, 2, 6, 7].map((n) => ({ day: day(7 - n), value: 5 })), { label: 'Steps' });
      return [...document.querySelectorAll('#chart .bar')].map((b) => b.getBBox().x);
    }""")
    step = lefts[1] - lefts[0]
    assert lefts[3] - lefts[2] == pytest.approx(step * 4, abs=0.5)      # three missing days, and room for them


@pytest.mark.parametrize("apart, pieces", [
    ("7", 1), ("14", 1), ("i % 3 ? 5 : 9", 1),       # once a week, every other week, and whenever someone steps on the scale
    ("i === 10 ? 60 : 7", 2), ("i === 10 ? 8 : 1", 2),       # two months without a weekly measure, and a week without a daily one
])
def test_a_line_keeps_the_pace_of_what_it_measures(board, apart, pieces):
    """VO2 max comes about once a week, and was drawn as loose dots: every week looked like days without readings."""
    drawn = board.evaluate(f"""() => {{
      let n = 400;
      line([...Array(20)].map((_, i) => ({{ t: day(n -= {apart}), v: 40 + (i % 4) }})), {{ every: 'day' }});
      return document.querySelector('#chart .line').getAttribute('d').match(/M/g).length;
    }}""")
    assert drawn == pieces


def test_a_small_line_shows_a_small_change_as_small(board):
    """Height measured at 177.8 and 178.1 cm went from the bottom of its little chart to the top."""
    tall = board.evaluate("""() => {
      const box = document.querySelector('#chart'), height = (html) => { box.innerHTML = String(html); return box.querySelector('path').getBBox().height / box.querySelector('svg').viewBox.baseVal.height; };
      const dated = (values) => values.map((v, i) => [day(900 - i * 90), v]);
      return Object.fromEntries([['height', [177.8, 178.1, 177.8, 178]], ['weight', [80, 84, 88, 91]], ['same', [5, 5, 5]]].map(([name, v]) => [name, [height(C.listLine(dated(v))), height(C.sparkline(v))]]));
    }""")
    assert max(tall["height"]) < 0.1 and max(tall["same"]) == 0
    assert min(tall["weight"]) > 0.5


def test_an_average_says_the_lowest_and_highest_day_behind_its_bar(board):
    found = board.evaluate("""async () => {
      C.barChart(document.querySelector('#chart'), [[6, 8000, 3100, 12400], [3, 7000, 7000, 7000]].map(([n, value, low, high]) => ({ day: day(n), value, low, high })), { label: 'Steps', unit: 'steps' });
      const svg = document.querySelector('#chart svg');
      svg.focus();
      svg.dispatchEvent(new KeyboardEvent('keydown', { key: 'Home', bubbles: true }));
      document.querySelector('#chart .chart-table summary').click();
      await new Promise((r) => setTimeout(r, 100));
      return { tip: document.querySelector('#chart .chart-tip').innerText, said: document.querySelector('#chart [aria-live]').textContent, table: document.querySelector('#chart table').textContent };
    }""")
    assert all("3,100 steps to 12,400 steps" in words for words in found.values()), found
    assert "7,000 steps to" not in found["table"]        # one day behind it has no lowest and highest


def test_what_a_chart_says_never_covers_its_dates(board):
    """Six prescriptions of one visit made a list as tall as the chart, over the dates under it."""
    tip = board.evaluate("""async () => {
      const markers = [...Array(6)].map((_, i) => ({ t: day(200), label: `Ordered medicine ${i + 1} with a long name, 600 MG Oral Tablet`, kind: 'med' }));
      line([{ t: day(400), v: 5 }, { t: day(200), v: 9 }, { t: day(5), v: 5 }], { markers, height: 220 });
      const mark = document.querySelector('#chart .event circle').getBoundingClientRect(), svg = document.querySelector('#chart svg');
      svg.dispatchEvent(new PointerEvent('pointermove', { clientX: mark.x + 8, clientY: mark.y + 8, pointerType: 'mouse', bubbles: true }));
      await new Promise((r) => setTimeout(r, 300));
      const tip = document.querySelector('#chart .chart-tip'), dates = [...document.querySelectorAll('#chart text.date')].map((n) => n.getBoundingClientRect().top);
      return { words: tip.innerText, bottom: tip.getBoundingClientRect().bottom, dates: Math.min(...dates) };
    }""")
    assert tip["bottom"] <= tip["dates"] + 1
    assert tip["words"].count("Ordered medicine") == 3 and "and 3 more" in tip["words"]
    assert len(re.findall(r"\b20\d\d\b", tip["words"])) == 1       # one day, said once


def test_a_bar_that_steps_back_doesnt_look_like_a_day_thats_still_going(board):
    looks = board.evaluate("""async () => {
      C.barChart(document.querySelector('#chart'), [3, 2, 1, 0].map((n) => ({ day: day(n), value: 5, partial: n === 0 })), { label: 'Steps' });
      const look = (n) => { const s = getComputedStyle(n); return { line: s.stroke !== 'none' && parseFloat(s.strokeWidth) > 0, seen: Number(s.opacity) }; };
      const bars = [...document.querySelectorAll('#chart .bar')], svg = document.querySelector('#chart svg'), today = look(bars[3]);
      svg.focus();
      svg.dispatchEvent(new KeyboardEvent('keydown', { key: 'Home', bubbles: true }));
      await new Promise((r) => setTimeout(r, 300));
      return { today, back: look(bars[1]), key: getComputedStyle(document.querySelector('#chart .key-partial')).borderTopWidth };
    }""")
    assert looks["today"] == {"line": True, "seen": 1} and not looks["back"]["line"] and looks["back"]["seen"] < 1
    assert float(looks["key"].rstrip("px")) >= 1        # and its key is drawn the same way


def test_a_result_out_of_range_is_filled_and_a_limit_has_a_shape_of_its_own(board):
    found = board.evaluate("""() => {
      line([{ t: day(400), v: 5, bound: true, prefix: '<' }, { t: day(200), v: 4 }, { t: day(5), v: 9, flag: true }], { band: { high: 5 } });
      const at = (cls) => document.querySelector('#chart .pt' + cls);
      const style = (n) => getComputedStyle(n);
      return { flagged: at('.flag').getAttribute('d'), plain: at(':not(.flag):not(.bound)').getAttribute('d'),
        limit: at('.bound').getAttribute('d'), open: style(at('.bound')).fill === style(at(':not(.flag):not(.bound)')).fill,
        filled: style(at('.flag')).fill === style(at('.bound')).stroke && style(at('.flag')).fill !== style(at('.bound')).fill,
        keys: [...document.querySelectorAll('#chart .chart-keys span')].map((s) => s.textContent) };
    }""")
    assert "a" in found["plain"] and "a" in found["flagged"] and "a" not in found["limit"]        # round, against a triangle's straight sides
    assert found["open"] and found["filled"]
    assert found["keys"] == ["Reference range", "Out of range", "A limit, like “<5”"]


def test_a_result_that_came_with_no_range_doesnt_look_in_or_out_of_one(board):
    """130 against a range of 70 to 99 was an open dot, as if in range. And pointing at an open dot filled it: out of range, to the key."""
    found = board.evaluate("""async () => {
      const ref = { low: 70, high: 99 };
      line([{ t: day(400), v: 88, ref }, { t: day(200), v: 130 }, { t: day(5), v: 108, flag: true, ref }]);
      const fill = (n) => getComputedStyle(n).fill, at = (cls) => document.querySelector('#chart .pt' + cls);
      const hit = document.querySelector('#chart .hit'), box = hit.getBoundingClientRect(), r = at('.open').getBoundingClientRect();
      hit.dispatchEvent(new PointerEvent('pointermove', { bubbles: true, pointerType: 'mouse', clientX: r.x + r.width / 2, clientY: box.y + 60 }));
      await new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done)));
      await Promise.allSettled(document.querySelector('#chart').getAnimations({ subtree: true }).map((a) => a.finished));      // even a color that changes at once takes a frame
      return { fills: [fill(at('.open')), fill(at('.unsure')), fill(at('.flag'))], pointed: fill(document.querySelector('#chart .hover-dot')),
        keys: [...document.querySelectorAll('#chart .chart-keys span')].map((s) => s.textContent) };
    }""")
    assert len(set(found["fills"])) == 3 and found["pointed"] == found["fills"][0], found
    assert found["keys"] == ["Reference range", "Out of range", "No range given"]


def test_a_result_a_lab_called_high_stands_out_in_a_test_that_never_came_with_a_range(board):
    fills = board.evaluate("""() => {
      line([{ t: day(400), v: 88 }, { t: day(200), v: 130, flag: true }, { t: day(5), v: 90 }]);
      return ['.flag', ':not(.flag)'].map((cls) => getComputedStyle(document.querySelector('#chart .pt' + cls)).fill);
    }""")
    assert fills[0] != fills[1]


@pytest.mark.parametrize("values, opts", [([97, 100, 96], "{ unit: '%' }"), ([40, 100, 66], "{ most: 100 }")])
def test_a_score_or_a_percentage_has_no_scale_past_a_hundred(board, values, opts):
    top = board.evaluate(f"""() => {{ line({values}.map((v, i) => ({{ t: day(900 - i * 300), v }})), {opts});
      return Math.max(...[...document.querySelectorAll('#chart .axis text')].map((t) => t.textContent).filter((t) => /^\\d+$/.test(t) && t < 1900).map(Number)); }}""")
    assert top == 100


@pytest.mark.parametrize("values", ["[62, 71, 88]", "[2.6, 4.6, 5.1]", "[140, 141]", "[0, 3, 9]", "[-0.4, 0.2]", "[11450, 9020, 4345]", "[98.6, 98.6]"])
def test_the_axis_runs_from_a_number_below_every_reading_to_one_above(board, values):
    """The top number was 85 with a reading of 88 above it: how high that was had to be guessed. And the line is straight between
    readings, so it never says anything about the days between them."""
    found = board.evaluate(f"""() => {{
      const values = {values};
      line(values.map((v, i) => ({{ t: day(900 - i * 300), v }})));
      const lines = [...document.querySelectorAll('#chart .grid-line')].map((l) => l.getBBox().y), pts = [...document.querySelectorAll('#chart .pt')].map((p) => {{ const b = p.getBBox(); return b.y + b.height / 2; }});
      return {{ lines, pts, d: document.querySelector('#chart .line').getAttribute('d') }}; }}""")
    assert min(found["lines"]) <= min(found["pts"]) + 1 and max(found["lines"]) >= max(found["pts"]) - 1, found
    assert "C" not in found["d"], found["d"]


RANGES = [(None, 100), (100, None), (70, 100), (99.5, 100)]
RESULTS = [[160, 161], [1600, 1601], [100.1, 100.2], [100, 100], [100, 161], [70, 70], [69.9, 69.8], [20, 21], [0.4, 0.5], [85, 85.1], [20, 161], [99, 101, 99, 101], [160], [20], [100]]


@pytest.mark.parametrize("low, high", RANGES)
@pytest.mark.parametrize("given", ["its own", "the chart's"])
def test_a_result_outside_its_range_is_never_on_the_green(board, low, high, given):
    """LDL 160 and 161 with a range of 100 or less were drawn in the middle of it: the limit was off the axis, and the green filled the plot."""
    wrong = board.evaluate("""([low, high, given, all]) => {
      const wrong = [], chart = document.querySelector('#chart'), range = { low, high };
      const out = (v) => (low != null && v < low) || (high != null && v > high);
      const check = (values, when) => {
        const boxes = [...chart.querySelectorAll('.band')].map((b) => b.getBBox());
        const dots = [...chart.querySelectorAll('.pt')].map((p) => p.getBBox()).sort((a, b) => a.x + a.width / 2 - b.x - b.width / 2).map((b) => b.y + b.height / 2);
        values.forEach((v, i) => {
          const within = boxes.some((b) => dots[i] > b.y + 0.06 && dots[i] < b.y + b.height - 0.06), touching = boxes.some((b) => dots[i] > b.y - 0.2 && dots[i] < b.y + b.height + 0.2);
          if (out(v) ? within : !touching) wrong.push(`${v} of ${values} ${when}`);
        });
        if (dots.length < values.length) wrong.push(`${values}: ${dots.length} drawn`);
      };
      for (const values of all.filter((v) => v.length > 1)) {
        line(values.map((v, i) => ({ t: day(400 - i * 90), v, flag: out(v), ...(given === 'its own' ? { ref: range } : {}) })), given === 'its own' ? {} : { band: range });
        check(values, 'as drawn');
        chart.querySelector('svg').focus();
        chart.querySelector('svg').dispatchEvent(new KeyboardEvent('keydown', { key: 'End', bubbles: true }));
        check(values, 'while read');
      }
      return wrong;
    }""", [low, high, given, RESULTS])
    assert wrong == []


@pytest.mark.parametrize("low, high", RANGES)
def test_a_single_result_outside_its_range_is_beside_the_green_of_its_strip(board, low, high):
    wrong = board.evaluate("""([low, high, all]) => all.filter((v) => {
      C.rangeStrip(document.querySelector('#chart'), { t: day(1), v, flag: true }, { band: { low, high }, num: String, label: 'Test' });
      const strip = document.querySelector('#chart .strip.in'), green = strip.getBBox(), mark = document.querySelector('#chart .pt').getBBox(), x = mark.x + mark.width / 2;
      const { stroke, strokeWidth, strokeLinecap } = getComputedStyle(strip), cap = stroke !== 'none' && strokeLinecap === 'round' ? parseFloat(strokeWidth) / 2 : 0;
      const inside = x > green.x - cap + 0.06 && x < green.x + green.width + cap - 0.06, near = x > green.x - 0.2 && x < green.x + green.width + 0.2;
      return (low != null && v < low) || (high != null && v > high) ? inside : !near;
    })""", [low, high, sorted({v for values in RESULTS for v in values})])
    assert wrong == []


def test_each_result_is_read_against_the_range_it_came_with(board):
    """A lab moved its range up, and the results it had called high sat in the green of a range they never had. One that came
    without a range is beside the last one given, paler and dashed."""
    found = board.evaluate("""() => {
      const old = { low: 65, high: 99 }, now = { low: 70, high: 120 };
      line([[1200, 105, old], [900, 108, old], [600, 107, null], [300, 107, now], [5, 106, now]].map(([n, v, ref]) => ({ t: day(n), v, ref, flag: ref === old })));
      const boxes = [...document.querySelectorAll('#chart .band')].map((b) => b.getBBox());
      const on = [...document.querySelectorAll('#chart .pt')].map((p) => p.getBBox()).sort((a, b) => a.x + a.width / 2 - b.x - b.width / 2).map((b) => { const x = b.x + b.width / 2, y = b.y + b.height / 2;
        return boxes.some((k) => x >= k.x && x <= k.x + k.width && y > k.y && y < k.y + k.height); });
      return { on, bands: boxes.length, held: [...document.querySelectorAll('#chart .band')].map((b) => b.classList.contains('held')), earlier: [...document.querySelectorAll('#chart .limit-number')].map((t) => t.textContent) };
    }""")
    assert found["on"] == [False, False, False, True, True]
    assert found["bands"] == 3 and found["held"] == [False, True, False]
    assert {"65", "99"} <= set(found["earlier"])             # what the earlier limits were, where they were


# Marks as { flag, bound, x, y, r }, lowest first as they're painted, and the greens as boxes.
MARKS = """() => ({
  marks: [...document.querySelectorAll('#chart .pt')].map((p) => { const b = p.getBBox(); return { flag: p.classList.contains('flag'), bound: p.classList.contains('bound'), x: b.x + b.width / 2, y: b.y + b.height / 2, r: b.width / 2 }; }),
  greens: [...document.querySelectorAll('#chart .band')].map((p) => { const b = p.getBBox(); return [b.x, b.y, b.x + b.width, b.y + b.height]; }),
  keys: [...document.querySelectorAll('#chart .chart-keys span')].map((s) => s.textContent) })"""


@pytest.mark.parametrize("days, latest", [(7, 99.9), (1, 99.9), (0, 100.4), (7, 100.5), (300, 99.9)])
def test_a_result_out_of_range_is_drawn_however_close_the_next_one_is(board, days, latest):
    """100.4 High, and 99.9 a week later: only the 99.9 was drawn, over a key that said "Out of range"."""
    flag = "true" if latest > 100 else "false"
    board.evaluate(f"""() => line([[1700, 80], [1200, 92], [640, 75], [{days}, 100.4, true], [0, {latest}, {flag}]].map(([n, v, flag]) => ({{ t: day(n), v, flag, ref: {{ low: 70, high: 100 }} }})))""")
    drawn = board.evaluate(MARKS)
    red = [i for i, m in enumerate(drawn["marks"]) if m["flag"]]
    assert len(red) == 1 + (latest > 100) and "Out of range" in drawn["keys"]
    assert len(drawn["marks"]) == 5                       # and the latest is still there
    assert min(red) >= 5 - len(red)                       # red on top: the latest never hides it


def test_every_result_out_of_range_is_drawn_and_a_limit_beside_the_latest_too(board):
    board.evaluate("line([...Array(300)].map((_, i) => ({ t: day(300 - i), v: 6 + (i % 7) / 10, flag: i % 3 === 0 })))")
    assert sum(m["flag"] for m in board.evaluate(MARKS)["marks"]) == 100
    board.evaluate("line([{ t: day(900), v: 7 }, { t: day(400), v: 6 }, { t: day(3), v: 5, bound: true, prefix: '<' }, { t: day(0), v: 5.02 }])")
    drawn = board.evaluate(MARKS)
    assert sum(m["bound"] for m in drawn["marks"]) == 1 and "A limit, like “<5”" in drawn["keys"]


@pytest.mark.parametrize("points", [
    "[[700, 104, 100], [200, 108, 110], [200, 105, 100], [0, 107, 110]]",        # one day, two labs: 105 is high for one of them
    "[[700, 104, 100], [200, 105, 100], [200, 108, 110], [0, 107, 110]]",
    "[[700, 90, 110], [202, 105, 100], [200, 108, 110], [0, 107, 110]]",
    "[[700, 90, 110], [202, 108, 110], [201, 105, 100], [200, 108, 110], [0, 107, 110]]",
    "[[700, 90, 110], [201, 105, null], [200, 95, 110], [0, 107, 110]]",         # high, by a lab that gave no range
    "[[2, 105, 100], [0, 95, 110]]", "[[0, 105, 100], [0, 95, 110]]",
])
def test_a_red_mark_is_clear_of_another_results_green(board, points):
    """Two results of one day from two labs: the mark of the one that's high sat half over the edge of the other's green."""
    board.evaluate(f"line({points}.map(([n, v, high]) => ({{ t: day(n), v, flag: v === 105 || v === 104, ref: high && {{ low: null, high }} }})))")
    drawn = board.evaluate(MARKS)
    red = [m for m in drawn["marks"] if m["flag"]]
    assert red and drawn["greens"]
    for m in red:
        for left, top, right, bottom in drawn["greens"]:
            assert m["x"] + m["r"] <= left or m["x"] - m["r"] >= right or m["y"] + m["r"] <= top or m["y"] - m["r"] >= bottom, (m, drawn["greens"])


@pytest.mark.parametrize("wide", [700, 330])
def test_labs_that_take_turns_have_each_limit_written_once(board, wide):
    """Two labs with ranges of their own, one after the other for eight years, wrote 25 numbers over the chart."""
    board.evaluate("""(wide) => {
      document.querySelector('#chart').style.width = `${wide}px`;
      line([...Array(16)].map((_, i) => ({ t: day(2900 - i * 180), v: 86 + (i * 5) % 7, ref: i % 2 ? { low: 65, high: 105 } : { low: 70, high: 99 } })));
    }""", wide)
    numbers = board.evaluate("""[...document.querySelectorAll('#chart .axis text')].filter((t) => t.getAttribute('text-anchor') === 'end' || t.classList.contains('limit-number')).map((t) => t.textContent)""")
    assert {limit: numbers.count(limit) for limit in ("65", "70", "99", "105")} == {"65": 1, "70": 1, "99": 1, "105": 1}, numbers


def test_the_range_says_its_limits_and_no_two_numbers_sit_on_each_other(board):
    board.evaluate("line([{ t: day(400), v: 5.6 }, { t: day(5), v: 6.1, flag: true }], { band: { low: 4, high: 5.6 }, num: (v) => v.toFixed(1), places: 1 })")
    texts = board.evaluate("""() => [...document.querySelectorAll('#chart .axis text')].map((t) => {
      // The characters alone: to Firefox, the edge that keeps them readable over a line is part of an element's box.
      const o = t.getExtentOfChar(0), z = t.getExtentOfChar(t.getNumberOfChars() - 1), m = t.getScreenCTM(), s = t.ownerSVGElement.getBoundingClientRect();
      const b = { left: o.x * m.a + m.e, right: (z.x + z.width) * m.a + m.e, top: o.y * m.d + m.f, bottom: (o.y + o.height) * m.d + m.f };
      return { text: t.textContent, strong: t.classList.contains('strong'), left: b.left, right: b.right, top: b.top, bottom: b.bottom, inside: b.left >= s.left - 1 && b.right <= s.right + 1 }; })""")
    assert {"5.6", "4.0"} <= {t["text"] for t in texts}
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
      line([...Array(5000)].map((_, i) => ({ t: day(5000 - i), v: v += Math.sin(i * 7) })), { every: 'day' });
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


def test_a_result_without_a_unit_is_never_cut_to_make_one(board):
    """INR 1.1 was listed as "1 .1", with the end of it small and gray like a unit."""
    shown = board.evaluate("""async (texts) => {
      const { splitUnit } = await appModule('views/trend-tools.js'), { mount } = await appModule('ui.js');
      const box = document.createElement('div');
      return texts.map((text) => { mount(box, splitUnit(text)); return [box.textContent, box.querySelector('small')?.textContent ?? null]; });
    }""", list(UNITS))
    assert dict(zip(UNITS, shown)) == {text: [as_shown or text, unit] for text, (as_shown, unit) in UNITS.items()}


# What a result reads as, how it's shown if not the same, and the part of it that's its unit.
UNITS = {
    "1.1": (None, None), "0.5": (None, None), "1,180": (None, None), "1,180.75": (None, None), "<0.01": (None, None), "> 1.030": (None, None),
    "1:80": (None, None), "2+": (None, None), "12-14": (None, None), "1E5": (None, None), "Negative": (None, None), "5 ft 11 in": (None, None), "7h 13m": (None, None),
    "1/80": (None, None), "120/80": (None, None), "1st trimester": (None, None),
    "6.1 %": (None, "%"), "14/min": (None, "/min"), "121/77 mmHg": (None, "mmHg"), "<5 mg/L": (None, "mg/L"), "97.9 °F": (None, "°F"),
    "1.2 µIU/mL": (None, "µIU/mL"), "4 #/HPF": (None, "#/HPF"), "6.2 ×10³/µL": (None, "×10³/µL"), "6.2 x10E3/uL": ("6.2 ×10³/µL", "×10³/µL"), "6.2 x10(3)/uL": ("6.2 ×10³/µL", "×10³/µL"), "7 10E9/L": ("7 ×10⁹/L", "×10⁹/L"),
    "4.87 10*6/uL": ("4.87 ×10⁶/µL", "×10⁶/µL"), "4.87 10*12/L": ("4.87 ×10¹²/L", "×10¹²/L"), "-1 x10^3/uL": ("−1 ×10³/µL", "×10³/µL"), "250x10*9/L": ("250 ×10⁹/L", "×10⁹/L"),
    "110*6/uL": (None, None), "10*6": (None, None),
    "33ng/mL": ("33 ng/mL", "ng/mL"),
}


def test_a_range_says_its_unit_as_the_result_does(session):
    said = session.open("#/trends").evaluate("async () => { const { rangeSaid } = await appModule('ui.js'); return ['150–450 10*3/uL', '-8–-4 mmol/L', '4.0-10.5 x10E3/uL', '<5 mg/L'].map(rangeSaid); }")
    assert said == ["150–450 ×10³/µL", "−8 to −4 mmol/L", "4.0-10.5 ×10³/µL", "<5 mg/L"]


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


def test_the_line_in_the_list_is_a_direction_and_not_a_scribble(board):
    """A month of days in the width of a word went up and down thirty times."""
    turns, few, last = board.evaluate("""() => {
      const box = document.querySelector('#chart'), ys = (d) => { const p = Object.assign(document.createElementNS('http://www.w3.org/2000/svg', 'path')); p.setAttribute('d', d);
        const l = p.getTotalLength(); return [...Array(300)].map((_, i) => p.getPointAtLength(l * i / 299).y); };
      const drawn = (points) => { box.innerHTML = C.listLine(points); return ys(box.querySelector('path:not(.pt)').getAttribute('d')); };
      const turned = (list) => list.slice(1).map((y, i) => y - list[i]).filter((step) => Math.abs(step) > .001).filter((step, i, all) => i && Math.sign(step) !== Math.sign(all[i - 1])).length;
      const month = [...Array(30)].map((_, i) => [day(30 - i), 50 + (i % 2 ? 9 : 0) + i / 3]);
      const many = turned(drawn(month)), dot = box.querySelector('.pt').getBBox(), high = drawn(month).at(-1);
      return [many, turned(drawn([[day(9), 5], [day(6), 9], [day(3), 5], [day(0), 9]])), Math.abs(dot.y + dot.height / 2 - high)];
    }""")
    assert turns <= 6 and few == 2       # what there's room for is drawn as it was
    assert last < 0.6                    # and it ends at the latest value itself, not at an average


def test_a_date_that_a_whole_section_shares_is_said_once(browser, fresh_server):
    c = fresh_server.client()
    assert c.post("/api/setup", json={"password": PASSWORD, "profile_name": "Alex", "accept_terms": True}).status_code == 200
    assert c.post("/api/onboarding/done").status_code == 200
    def add(when, **tests):
        assert c.post("/api/labs", json={"collected": when, "results": [{"test": t.replace("_", " "), "value": v, "unit": "ng/mL"} for t, v in tests.items()]}).status_code == 200
    add("2026-01-10", Ferritin=80, Vitamin_B12=512)
    s = Session(browser, fresh_server)
    try:
        page = s.open("#/trends/labs")
        page.wait_for_selector("#tr-list .list-item")
        assert page.locator("#tr-list").inner_text().count("Jan 10, 2026") == 1
        assert "Jan 10, 2026" in page.locator(".split-section").first.inner_text()
        # One that's from another day has its own date beside it, and so do the others.
        add("2026-02-20", Ferritin=85)
        page.reload()
        page.wait_for_selector("#tr-list .list-item")
        assert "Feb 20, 2026" in page.locator("#tr-list .list-item", has_text="Ferritin").inner_text()
        assert "Jan 10, 2026" in page.locator("#tr-list .list-item", has_text="Vitamin B12").inner_text()
        assert "20" not in page.locator(".split-section").first.inner_text()
        assert s.errors == []
    finally:
        s.close()


@pytest.mark.parametrize("wide", [1360, 390, 320])
def test_a_long_unit_leaves_room_for_the_name_and_one_minus_is_written_everywhere(browser, fresh_server, wide):
    c = fresh_server.client()
    assert c.post("/api/setup", json={"password": PASSWORD, "profile_name": "Alex", "accept_terms": True}).status_code == 200
    assert c.post("/api/onboarding/done").status_code == 200
    for when, change in (("2026-01-10", 0), ("2026-02-20", 1.2)):
        results = [{"test": "N-telopeptide cross-links", "value": 41.5 + change, "unit": "nmol BCE/mmol creat"}, {"test": "Ferritin", "value": 80, "unit": "ng/mL"},
                   {"test": "Base excess", "value": -4.6 + change, "unit": "mmol/L", "ref_low": -2, "ref_high": 3}]
        assert c.post("/api/labs", json={"collected": when, "results": results}).status_code == 200
    s = Session(browser, fresh_server)
    try:
        s.page.set_viewport_size({"width": wide, "height": 900})
        page = s.open("#/trends/labs")
        page.wait_for_selector("#tr-list .list-item")
        rows = page.evaluate("""() => [...document.querySelectorAll('#tr-list .list-item')].map((r) =>
          [r.querySelector('.title').clientWidth, r.querySelector('.value').getBoundingClientRect().left])""")
        assert min(name for name, _ in rows) >= 100, rows
        assert len({round(left) for _, left in rows}) == 1, "the values don't start in one column"
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        assert "\u22123.4" in page.locator("#tr-list .list-item", has_text="Base excess").inner_text()
        page.locator("#tr-list .list-item", has_text="Base excess").click()
        page.wait_for_selector("#tr-detail .stat-row")
        page.wait_for_selector("#tr-chart svg[role=img]")
        text = page.locator("#tr-detail").inner_text()
        assert "\u22122.0 to 3.0" in text and not re.search(r"(?<![\d\w])-\d", text), text
        tops = page.evaluate("[...document.querySelectorAll('.stat-row > div')].map((d) => [Math.round(d.getBoundingClientRect().top), Math.round(d.querySelector('b').getBoundingClientRect().top)])")
        assert len(set(map(tuple, tops))) == len({top for top, _ in tops}), "figures in one row aren't level"
        assert s.errors == []
    finally:
        s.close()


@pytest.mark.parametrize("language", ["en-US", "sv-SE", "he-IL", "ar-EG", "fa-IR"])
def test_a_result_below_zero_reads_the_same_on_every_page_in_every_language(browser, fresh_server, language):
    """Some languages have digits of their own, or put a mark before the minus. A change of theirs read "No change"."""
    c = fresh_server.client()
    assert c.post("/api/setup", json={"password": PASSWORD, "profile_name": "Alex", "accept_terms": True}).status_code == 200
    assert c.post("/api/onboarding/done").status_code == 200
    ago = [(date.today() - timedelta(days=days)).isoformat() for days in (40, 5)]
    for when, value in zip(ago, (-7.2, -8.6)):
        results = [{"test": "Base excess", "value": value, "unit": "mmol/L", "ref_low": -4.5, "ref_high": -1}, {"test": "Ferritin", "value": 80, "unit": "ng/mL"}]
        assert c.post("/api/labs", json={"collected": when, "results": results}).status_code == 200
    s = Session(browser, fresh_server, locale=language)
    try:
        number = lambda v, places: s.page.evaluate("([v, d]) => Math.abs(v).toLocaleString(undefined, { minimumFractionDigits: d })", [v, places])
        page = s.open("#/trends?title=Base excess")
        page.wait_for_selector("#tr-chart svg[role=img]")
        figures = page.locator(".stat-row").inner_text()
        assert f"\u2212{number(1.4, 1)}" in figures and "No change" not in figures, figures
        assert re.search(rf"\u2212{number(4.5, 1)} to \W*\u2212{number(1, 1)}", figures), figures
        page = s.open("#/trends?title=Ferritin")
        page.locator(".trend-head h2", has_text="Ferritin").wait_for()
        page.wait_for_selector("#tr-chart svg[role=img]")
        assert "No change" in page.locator(".stat-row").inner_text()
        # The lab's own words elsewhere, with the same minus.
        page = s.open("#/overview")
        row = page.locator("[data-action=lab]", has_text="Base excess").first
        row.wait_for()
        assert "\u22128.6" in row.inner_text() and "Range \u22124.5 to \u22121" in row.inner_text(), row.inner_text()
        assert not re.search(r"(?<![^\s(])-\d", page.locator("#view").inner_text()), page.locator("#view").inner_text()
        page = s.open("#/records")
        page.locator("#rec-list .list-item", has_text="Base excess").first.click()
        page.wait_for_selector(".drawer h2:text-is('Base excess')")
        s.settle()
        said = page.locator(".drawer").inner_text()
        assert "\u22128.6" in said and "\u22124.5 to \u22121" in said and "\u22127.2" in said, said
        assert not re.search(r"(?<![\d\w-])-\d", said), said
        assert s.errors == []
    finally:
        s.close()


@pytest.mark.parametrize("wide", [1360, 390, 320])
def test_compare_keeps_its_name_beside_what_it_compares(browser, server, wide):
    s = Session(browser, server)
    try:
        s.page.set_viewport_size({"width": wide, "height": 900})
        page = s.open("#/trends/heart?metric=resting_heart_rate&compare=sleep_duration")
        page.wait_for_selector(".compare-summary")
        title = page.locator(".compare-card h2").bounding_box()
        assert title["width"] >= 60 and title["height"] < 30
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.locator("[data-clear]").click()
        assert page.evaluate("document.activeElement.matches('[data-compare]')")
        assert s.errors == []
    finally:
        s.close()


def test_a_reading_is_never_said_to_be_outside_the_range_it_is_shown_in(session):
    """The latest was 52 and the usual range 52 to 58, from 52.04: "outside it" was true of numbers nobody could see."""
    page = session.open("#/trends?metric=resting_heart_rate")
    said = []
    def answer(route):
        body = route.fetch().json()
        body.update(enough=True, low=said[0], high=said[0] + 6)
        route.fulfill(json=body)
    page.wait_for_selector(".stat-row")
    latest = float(heading(page)[0].split()[0])
    page.route("**/api/insights/baseline**", answer)
    for low, outside in ((latest + 0.04, False), (latest + 2, True)):
        said[:] = [low]
        page.reload()
        page.wait_for_selector(".stat-row")
        assert ("outside it" in page.locator(".stat-row").inner_text()) is outside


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
        assert row.locator(".list-line .pt").count() == 1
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


@pytest.mark.parametrize("days", [30, 90, 365])
def test_what_comes_once_a_week_is_a_line_on_its_page(session, days):
    def weekly(route):
        real = route.fetch().json()
        points = [{**real["points"][-1], "day": (date.today() - timedelta(days=n)).isoformat(), "value": 41 + n % 5} for n in range(days // 7 * 7, 0, -7)]
        route.fulfill(json={**real, "points": points, "start": points[0]["day"], "end": points[-1]["day"]})
    session.ctx.route("**/api/biometrics/daily*", weekly)
    session.ctx.add_init_script(f"localStorage.setItem('syntropy-trends-days', '{days}')")
    page = session.open("#/trends?metric=resting_heart_rate")
    page.wait_for_selector("#tr-chart svg")
    assert page.locator("#tr-chart .line").get_attribute("d").count("M") == 1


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


def test_a_chart_that_was_out_of_sight_comes_back_at_its_new_size_without_a_page_error(browser, server):
    """It was drawn while the browser was telling sizes, which changed one of them again: a page error, now and then."""
    s = Session(browser, server)
    try:
        s.page.set_viewport_size({"width": 860, "height": 800})
        page = s.open("#/trends/heart")
        page.locator("#tr-list .list-item", has_text="Resting heart rate").click()
        page.wait_for_selector("#tr-chart svg")
        # A chart as tall as it's wide changes the size of what it's in each time it's drawn.
        page.evaluate("""async () => {
          const { responsive } = await import([...performance.getEntriesByType("resource")].map((r) => r.name).find((u) => u.endsWith("/js/charts.js")));
          const box = document.createElement("div"), draws = window.draws = [];
          box.id = "made-up";
          document.querySelector("#view").append(box);
          responsive(box, () => { draws.push(box.clientWidth); box.innerHTML = `<div style="height:${box.clientWidth}px"></div>`; });
        }""")
        for width in (760, 700, 760, 640):
            page.evaluate("() => { document.getElementById('made-up').hidden = true; }")
            page.wait_for_timeout(120)
            page.set_viewport_size({"width": width, "height": 800})
            page.evaluate("() => { document.getElementById('made-up').hidden = false; }")
            page.wait_for_timeout(120)
            box = page.locator("#made-up").bounding_box()
            assert abs(box["width"] - box["height"]) <= 1
        assert 0 not in page.evaluate("window.draws") and s.errors == []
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


# ------------------------------------------------------------------ on the pages

def test_small_limits_and_changes_keep_their_digits(browser, fresh_server):
    """A limit of 0.0025 read "0.003", and a fall from 0.0021 to 0.0018 "No change"."""
    c = fresh_server.client()
    assert c.post("/api/setup", json={"password": PASSWORD, "profile_name": "Alex", "accept_terms": True}).status_code == 200
    assert c.post("/api/onboarding/done").status_code == 200
    rows = [("2024-01-10", 0.0021, 99, 1180.75), ("2025-01-10", 0.0034, 99, 1234.56), ("2026-01-10", 0.0018, 120, 1302.25)]
    for when, tiny, high, ferritin in rows:
        results = [{"test": "Tiny marker", "value": tiny, "unit": "ng/mL", "ref_high": 0.0025}, {"test": "Moved marker", "value": 105, "unit": "mg/dL", "ref_low": 70, "ref_high": high},
                   {"test": "Ferritin", "value": ferritin, "unit": "ng/mL", "ref_low": 30, "ref_high": 400},
                   {"test": "Range once", "value": 95, "unit": "mg/dL", **({} if when.startswith("2026") else {"ref_high": 100})}]
        assert c.post("/api/labs", json={"collected": when, "results": results}).status_code == 200
    s = Session(browser, fresh_server)
    try:
        page = s.open("#/trends?title=Tiny marker")
        page.wait_for_selector("#tr-chart svg")
        facts = page.locator(".stat-row").inner_text()
        assert heading(page)[0].split() == ["0.0018", "ng/mL"] and "≤ 0.0025" in facts and "−0.0003" in facts, facts
        assert "0.0025" in page.locator("#tr-chart .axis").first.text_content()
        # A range that changed says what it was, and until when.
        page = s.open("#/trends?title=Moved marker")
        page.locator(".trend-head h2", has_text="Moved marker").wait_for()
        page.wait_for_selector("#tr-chart svg")
        facts = page.locator(".stat-row").inner_text()
        assert "70–120" in facts and "70–99 until Jan 10, 2025" in facts, facts
        assert page.locator("#tr-chart .band").count() == 2
        # When the latest came without one, the range has the date of the result it came with.
        page = s.open("#/trends?title=Range once")
        page.locator(".trend-head h2", has_text="Range once").wait_for()
        page.wait_for_selector("#tr-chart svg")
        facts = page.locator(".stat-row").inner_text()
        assert "≤ 100" in facts and "With the result of Jan 10, 2025" in facts, facts
        # The list has the digits the lab gave, as the chart does.
        assert "1302.25" in page.locator("#tr-list .list-item", has_text="Ferritin").inner_text()
        assert s.errors == []
    finally:
        s.close()


def test_the_next_days_measure_carries_its_own_date(session):
    """Compared with the next day's sleep, the night after June 3 was dated June 3."""
    page = session.open("#/trends?metric=step_count&compare=sleep_duration&lag=1")
    page.wait_for_selector("[data-chart-b] svg")
    pairs = page.evaluate("""async () => (await (await fetch(performance.getEntriesByType('resource').map((r) => r.name).find((n) => n.includes('/api/insights/compare')))).json()).pairs""")
    first, second = page.evaluate("""([a]) => { const d = new Date(a + 'T12:00:00'), say = () => d.toLocaleDateString(undefined, { month: 'short', day: 'numeric', year: 'numeric' }); const one = say(); d.setDate(d.getDate() + 1); return [one, say()]; }""", [pairs[-1]["day"]])
    page.locator("[data-chart-b] svg").focus()
    page.keyboard.press("End")
    assert second in page.locator("[data-chart-b] .chart-tip").inner_text()
    assert page.locator("[data-chart-xy] .hover-dot").get_attribute("d")        # the same pair, marked in the other
    page.locator("[data-chart-xy] summary").click()
    assert f"{first} and {second}" in page.locator("[data-chart-xy] table").text_content()


def test_the_chosen_topic_stays_marked_when_a_phone_is_turned(browser, server):
    """The tabs have less padding upright than on their side, which changed their size but not that of what's in them."""
    s = Session(browser, server)
    try:
        s.page.set_viewport_size({"width": 390, "height": 844})
        page = s.open("#/trends/activity")
        page.wait_for_selector("#tr-tabs .topic[aria-selected=true]")
        off = """() => { const at = (q) => document.querySelector(q).getBoundingClientRect(), tab = at('#tr-tabs .topic[aria-selected=true]'), mark = at('#tr-tabs .topics-thumb');
                 return Math.abs(tab.x - mark.x) + Math.abs(tab.width - mark.width); }"""
        for size in ({"width": 844, "height": 390}, {"width": 390, "height": 844}):
            page.set_viewport_size(size)
            page.wait_for_timeout(400)
            assert page.evaluate(off) < 1, size
    finally:
        s.close()


def test_workouts_are_charted_the_way_they_are_listed(session):
    """The chart said 9.25 min/mi where the list said 9:15, and the weekly average passed over the weeks without a workout."""
    weeks = [f"2026-{m:02d}-{d:02d}" for m, d in ((3, 30), (4, 6), (4, 13), (4, 20), (4, 27), (5, 4), (5, 11), (5, 18), (5, 25), (6, 1), (6, 8), (6, 15))]
    minutes = {"2026-05-04": 120, "2026-05-25": 60, "2026-06-15": 30}
    run = {"distance_m": 5000, "avg_hr": 150}

    def training(route):
        real = route.fetch().json()
        route.fulfill(json={**real, "since": "2026-05-06", "weeks": [{**real["weeks"][0], "week": w, "count": int(w in minutes), "minutes": minutes.get(w, 0), "load": 0, "distance_m": 0} for w in weeks],
                            "progress": [{**run, "t": f"2026-{m:02d}-10T12:00:00Z", "duration_s": 1725 + 60 * m, "pace_s_per_km": pace, "id": f"w{m}", "name": "Running"}
                                         for m, pace in ((3, 372.6), (4, 360.3), (5, 345))], "bests": []})
    session.ctx.route("**/api/biometrics/training?*", training)
    page = session.open("#/workouts?type=Running")
    page.wait_for_selector("[data-chart=progress] svg")
    # Six full weeks since the first run, two of them with one: three hours over six weeks.
    assert "Average of 6 full weeks 30 min" in page.locator("[data-chart=weeks] .chart-keys").inner_text()
    page.locator("[data-chart=progress] summary").click()
    said = page.locator("[data-chart=progress] table").text_content()
    axis = page.locator("[data-chart=progress] .axis").first.text_content()
    assert "9:15 /mi" in said and "10:00 /mi" in said and "min/mi" not in said and "9:60" not in said, said
    assert re.search(r"\d:[0-5]\d", axis) and "." not in axis, axis
