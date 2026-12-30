"""Every page in a small, a usual and a wide window, light and dark: nothing is cut off, too faint to read, wider than the
window or in the program's own words."""
from __future__ import annotations

import pytest

from tests.e2e.conftest import PASSWORD, Server, Session
from tests.e2e.test_stays_put import of_sample

PAGES = ["overview", "trends/labs", "trends/vitals", "trends?metric=step_count", "trends?metric=sleep_duration", "records", "records/labs",
         "timeline", "workouts", "journal", "scans", "prepare", "report", "ask", "sources", "settings/general", "settings/people",
         "settings/wearables", "settings/security", "settings/ai", "settings/data", "settings/log", "settings/developer"]
WRONG = r"""() => {
  const wide = document.documentElement.clientWidth, found = new Set();
  const say = (what, el, more = '') => found.add(`${what}: ${el.localName}.${el.getAttribute('class') || ''} "${el.textContent.trim().slice(0, 40)}" ${more}`);
  if (document.documentElement.scrollWidth > wide + 1) found.add(`wider than the window: ${document.documentElement.scrollWidth} > ${wide}`);
  const rgba = (s) => { const m = s.startsWith('rgb') && s.match(/[\d.]+/g).map(Number); return m ? [m[0], m[1], m[2], m[3] ?? 1] : null; };
  const light = (c) => { const [r, g, b] = c.map((v) => ((v /= 255) <= .03928 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4)); return .2126 * r + .7152 * g + .0722 * b; };
  const behind = (el) => { for (let e = el; e; e = e.parentElement) { const s = getComputedStyle(e), c = rgba(s.backgroundColor);
    if (s.backgroundImage !== 'none' || !c) return null; if (c[3] === 1) return c; if (c[3]) return null; } return null; };
  for (const el of document.querySelectorAll('main *, header *, nav *, aside *')) {
    const box = el.getBoundingClientRect(), s = getComputedStyle(el);
    if (!box.width || !box.height || s.visibility === 'hidden' || +s.opacity === 0 || el.closest('.sr-only, .skip-link, svg')) continue;
    if (![...el.childNodes].some((n) => n.nodeType === 3 && n.textContent.trim())) continue;
    if (s.overflowX === 'hidden' && s.textOverflow !== 'ellipsis' && el.scrollWidth > el.clientWidth + 1) say('cut off', el);
    const text = rgba(s.color), back = behind(el);
    if (!text || !back || text[3] !== 1 || el.closest('[disabled], [aria-disabled=true]')) continue;
    const [a, b] = [light(text), light(back)].sort((x, y) => y - x), contrast = (a + .05) / (b + .05), size = parseFloat(s.fontSize);
    if (contrast < (size >= 24 || (size >= 18.66 && +s.fontWeight >= 700) ? 3 : 4.5)) say('faint', el, contrast.toFixed(2));
  }
  const odd = document.querySelector('main').innerText.match(/.{0,30}(\b(undefined|NaN|null)\b|\[object).{0,20}/);
  if (odd) found.add(`the program's own word: ${odd[0]}`);
  return [...found];
}"""


def set_up(server: Server) -> None:
    """Somebody with nothing in their record yet."""
    with server.client() as c:
        c.post("/api/setup", json={"password": PASSWORD, "profile_name": "Alex", "accept_terms": True}).raise_for_status()
        c.post("/api/onboarding/done").raise_for_status()


@pytest.mark.parametrize("width,look", [("phone", "dark"), ("phone", "light"), ("desktop", "dark"), ("desktop", "light")])
def test_every_page_fits_its_window_and_can_be_read(browser, full, width, look):
    s = of_sample(browser, full, width)
    try:
        s.page.emulate_media(color_scheme=look, reduced_motion="reduce")
        if (width, look) == ("phone", "light"):
            s.page.set_viewport_size({"width": 320, "height": 640})
        found = {}
        for where in PAGES:
            s.open(f"#/{where}")
            if wrong := s.page.evaluate(WRONG):
                found[where] = wrong
        assert not found
    finally:
        s.close()


def test_the_log_says_who_in_words(browser, fresh_server):
    set_up(fresh_server)
    s = Session(browser, fresh_server)
    try:
        page = s.open("#/settings/log")
        events = [("user", "user"), ("scheduler", "scheduler"), ("cli", "cli"), ("ai", "ai"), ("user:acc_1", "user:acc_1"), ("mcp:0123456789abcdef", "0123456789abcdef"),
                  ("device:d1", "Alex's iPhone"), ("mcp:t1", "Claude Desktop"), ("screen:scr_1", "screen:scr_1"), ("screen:scr_2", "Kitchen laptop")]
        page.route("**/api/audit?*", lambda r: r.fulfill(json={"events": [{"at": 1767000000 - i, "action": "connection.created", "actor": actor, "who": who, "detail": None}
                                                                         for i, (actor, who) in enumerate(events)]}))
        page.reload()
        page.wait_for_selector(".log-row")
        assert page.locator(".log-who").all_inner_texts() == ["", "Automatic", "Command line", "AI", "Removed account", "Removed AI app", "Alex's iPhone", "Claude Desktop",
                                                                  "Removed device", "Kitchen laptop"]
    finally:
        s.close()


SQUEEZED = r"""() => {
  const found = new Set(), view = document.querySelector('#view'), words = document.createTreeWalker(view, NodeFilter.SHOW_TEXT);
  for (let n; (n = words.nextNode());) {
    const p = n.parentElement;
    if (!p.offsetParent || p.closest('svg, .sr-only, textarea, select, code')) continue;
    for (const m of n.textContent.matchAll(/[\p{L}\p{N}]{3,}/gu)) {
      const word = document.createRange(); word.setStart(n, m.index); word.setEnd(n, m.index + m[0].length);
      const tops = [...word.getClientRects()].filter((r) => r.width > 1).map((r) => r.top);
      if (Math.max(...tops) - Math.min(...tops) > 8) found.add(`broken in two: ${m[0]} in "${p.textContent.trim().slice(0, 40)}"`);
    }
  }
  for (const n of view.querySelectorAll('.title, .src-name, .segmented button, .jr-scale button'))
    if (n.offsetParent && getComputedStyle(n).textOverflow === 'ellipsis' && n.scrollWidth > n.clientWidth + 1) found.add(`cut short: ${n.textContent.trim()}`);
  return [...found];
}"""


@pytest.mark.parametrize("width", [320, 375, 900, 1100])
def test_no_word_is_broken_and_no_name_cut_short(browser, full, width):
    """Also in the sizes between a phone and a wide window, where a row can have less room than on a phone."""
    s = of_sample(browser, full, "desktop" if width > 640 else "phone")
    try:
        s.page.emulate_media(reduced_motion="reduce")
        s.page.set_viewport_size({"width": width, "height": 800})
        found = {}
        for where in PAGES:
            s.open(f"#/{where}")
            if wrong := s.page.evaluate(SQUEEZED):
                found[where] = wrong
        assert not found
    finally:
        s.close()


@pytest.mark.parametrize("percent", [120, 135, 200])
def test_no_name_is_cut_short_at_a_phones_larger_text(browser, full, percent):
    if browser.browser_type.name != "chromium":
        pytest.skip("Only Chrome's engine and an iPhone's follow a text size here")
    s = of_sample(browser, full, "phone", is_mobile=True, has_touch=True)
    try:
        s.page.emulate_media(reduced_motion="reduce")
        s.ctx.add_init_script(f"new MutationObserver(() => {{ if (document.documentElement) document.documentElement.style.webkitTextSizeAdjust = '{percent}%'; }}).observe(document, {{ childList: true }})")
        s.page.reload()
        found = {}
        for where in PAGES:
            s.open(f"#/{where}")
            # An address or a setting's own name in the server's files has nowhere better to break.
            wrong = [w for w in s.page.evaluate(SQUEEZED) if not where.startswith(("settings/general", "settings/ai", "settings/security", "settings/developer"))]
            cut = s.page.evaluate("""() => [...document.querySelectorAll('.tile .k .truncate, .trend-when span, .log-who, .page-head h1, .mobile-nav a')]
              .filter((n) => n.offsetParent && n.scrollWidth > n.clientWidth + 1).map((n) => n.textContent.trim())""")
            if wrong or cut:
                found[where] = wrong + cut
        assert not found
    finally:
        s.close()


def test_a_long_name_goes_on_after_its_slash(browser, full):
    s = of_sample(browser, full, "phone")
    try:
        page = s.open("#/overview")
        assert page.evaluate("""() => appModule('ui.js').then((m) => { const d = document.createElement('div');
          return ['Albumin/creatinine ratio, urine', '<b>x</b>/y', 'T4', null].map((name) => { m.mount(d, m.breakable(name)); return [d.innerHTML, d.textContent]; }); })""") == [
            ["Albumin/<wbr>creatinine ratio, urine", "Albumin/creatinine ratio, urine"], ["&lt;b&gt;x&lt;/b&gt;/y", "<b>x</b>/y"], ["T4", "T4"], ["", ""]]
    finally:
        s.close()


@pytest.mark.parametrize("where", ["report", "prepare"])
def test_a_visit_summary_is_under_records_in_the_menu(session, where):
    page = session.open(f"#/{where}")
    assert page.locator("#nav a[aria-current=page]").all_inner_texts() == ["Records"]
    page.set_viewport_size({"width": 390, "height": 800})
    assert page.locator("#mobile-nav .active").all_inner_texts() == ["More"]


def test_a_kind_there_is_nothing_of_is_named_in_words(browser, fresh_server):
    set_up(fresh_server)
    s = Session(browser, fresh_server)
    try:
        for where, name in (("records/immunizations", "Immunizations"), ("timeline?type=workouts", "Workouts"), ("timeline?type=labs", "Lab results")):
            page = s.open(f"#/{where}")
            assert page.locator("[data-facet=type]").first.inner_text().strip().startswith(name), where
    finally:
        s.close()
