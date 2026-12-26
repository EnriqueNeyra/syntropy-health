"""What the pages put first and how they hold together, checked in a real browser."""
from __future__ import annotations

from tests.e2e.conftest import PASSWORD, Session, add_record, seed
from tests.e2e.test_sources_settings import with_a_health_system


def test_a_new_overview_has_its_numbers_then_the_medical_record_and_a_saved_one_stays_put(session):
    page = session.open("#/overview")
    fresh, urgent, no_records, saved = page.evaluate("""() => import('/static/js/views/overview.js').then((m) => [
      m.resolveLayout(null, ['steps']).map((i) => i.id),
      m.resolveLayout(null, ['steps'], { alertFirst: true }).map((i) => i.id),
      m.resolveLayout(null, ['steps'], { sleepFirst: true }).map((i) => i.id),
      m.resolveLayout([{ id: 'workouts' }, { id: 'm:steps' }, { id: 'allergies' }], ['steps']).map((i) => i.id),
    ])""")
    assert fresh[:9] == ["new", "m:steps", "insights", "labs", "medications", "conditions", "visits", "allergies", "vitals"]
    # A result the lab marked critical comes before any number, and with only a watch last night does.
    assert urgent[:4] == ["new", "insights", "m:steps", "labs"] and no_records[:3] == ["new", "sleep", "m:steps"]
    assert all(sorted(order) == sorted(set(fresh)) for order in (urgent, no_records))
    assert [i for i in saved if i not in ("insights", "new")][:3] == ["workouts", "m:steps", "allergies"]


def test_charts_keep_their_lines_when_a_page_comes_back_from_the_browser(session):
    page = session.open("#/trends/heart")
    page.wait_for_selector(".chart .line")
    page.evaluate("window.dispatchEvent(new PageTransitionEvent('pageshow', { persisted: true }))")
    page.wait_for_selector("html.no-intro", state="attached")
    page.wait_for_selector("#view:not([aria-busy]) .chart .line")
    session.settle()
    style = page.evaluate("""() => { const s = getComputedStyle(document.querySelector('.chart .line'));
      return s.strokeDasharray === 'none' || Number.parseFloat(s.strokeDashoffset) === 0; }""")
    assert style, "The chart's line is hidden"


def test_timeline_is_split_by_year_and_a_day_from_one_place_names_it_once(session):
    page = session.open("#/timeline")
    years = page.locator(".timeline-year").all_inner_texts()
    assert years and len(years) == len(set(years))
    assert page.locator(".timeline-year").first.evaluate("(el) => el.tagName") == "H2"
    day = page.locator(".timeline-day").first
    named = day.locator(".timeline-date small").inner_text()
    if named:
        assert named not in day.locator(".ev").first.inner_text()


def test_records_are_split_by_month_except_by_name(session):
    page = session.open("#/records")
    assert page.locator("#rec-list .list-head").count() >= 1
    page.locator("[data-sort]").select_option("name")
    page.wait_for_selector("#rec-list .list-head", state="detached")
    assert page.locator("#rec-list .list-item").count() >= 1


def test_the_visit_summary_stacks_on_a_phone_and_stays_a_table_elsewhere(browser, server):
    s = Session(browser, server, width="phone")
    page = s.open("#/report")
    cell = page.locator(".report td").first
    assert cell.evaluate("(el) => getComputedStyle(el).display") == "block"
    assert page.locator(".report table").first.get_attribute("role") == "table"
    assert page.locator(".report td[data-label]").count() == page.locator(".report td").count()
    page.emulate_media(media="print")
    assert cell.evaluate("(el) => getComputedStyle(el).display") == "table-cell"
    s.close()
    s = Session(browser, server)
    assert s.open("#/report").locator(".report td").first.evaluate("(el) => getComputedStyle(el).display") == "table-cell"
    s.close()


def test_sources_lists_medical_records_first_and_offers_stay_quiet(session):
    with_a_health_system(session.page)
    page = session.open("#/sources")
    groups = page.locator(".src-connected .src-group :is(h2, h3)").all_inner_texts()
    assert groups[:2] == ["Medical records", "Wearables"]
    assert "Connect a health system" in page.locator(".src-offer").first.inner_text()
    assert page.locator(".src-offer .btn-primary").count() == 0


def test_the_android_app_is_coming_soon_and_only_a_developer_can_pair_it(browser, fresh_server):
    c = seed(fresh_server, simulated=False)
    s = Session(browser, fresh_server)
    page = s.open("#/sources")
    row = page.locator(".src-offer", has_text="Android app")
    assert "Coming soon" in row.inner_text() and row.locator("button, a").count() == 0
    assert page.locator(".src-offer", has_text="iPhone app").locator("[data-action=pair]").count() == 1
    page.locator(".src-offer [data-action=pair]").click()
    page.wait_for_selector(".modal .code-box")
    assert "Android" not in page.locator(".modal").inner_text()
    assert c.put("/api/settings/developer", json={"enabled": True}).status_code == 200
    page.reload()
    page.wait_for_selector(".src-offer")
    assert page.locator(".src-offer", has_text="Android app").locator("[data-action=pair]").count() == 1
    assert s.errors == []
    s.close()
    c.close()


def test_first_visit_has_one_main_step_and_it_is_medical_records(browser, fresh_server):
    with fresh_server.client() as c:
        assert c.post("/api/setup", json={"password": PASSWORD, "profile_name": "Alex", "accept_terms": True}).status_code == 200
        assert c.post("/api/onboarding/done").status_code == 200
    s = Session(browser, fresh_server)
    page = s.open("#/overview")
    main = page.locator("#view .card .btn-primary")
    assert main.count() == 1
    assert main.get_attribute("href") == "#/sources?add=ehr"
    assert s.errors == []
    s.close()


def test_a_disabled_main_button_is_grey_not_faded_accent(session):
    page = session.open("#/journal")
    colour, opacity = page.evaluate("""() => { const b = document.createElement('button'); b.className = 'btn btn-primary'; b.disabled = true;
      document.body.append(b); const s = getComputedStyle(b); const out = [s.backgroundColor, s.opacity]; b.remove(); return out; }""")
    accent = page.evaluate("getComputedStyle(document.documentElement).getPropertyValue('--accent-fill').trim()")
    assert opacity == "1"
    assert colour != accent


def test_a_name_of_only_spaces_stays_on_the_page(session):
    page = session.open("#/records")
    add_record(page, "Medication or allergy")
    posts: list[str] = []
    page.on("request", lambda r: posts.append(r.url) if r.method == "POST" and "self-reported" in r.url else None)
    page.locator('#own-form [name="name"]').fill("   ")
    page.locator('#own-form [type="submit"], .modal-foot [type="submit"]').first.click()
    page.wait_for_timeout(200)
    assert posts == [] and page.locator("#own-form").count() == 1


def test_a_toast_sits_above_the_phones_bottom_nav(browser, server):
    s = Session(browser, server, width="phone")
    page = s.open("#/overview")
    page.evaluate("import('/static/js/ui.js').then((ui) => ui.toast('Saved', 'good'))")
    page.wait_for_selector(".toast")
    toast, nav = page.locator(".toast").bounding_box(), page.locator(".mobile-nav").bounding_box()
    assert toast["y"] + toast["height"] <= nav["y"]
    s.close()


def test_a_dialogs_title_takes_a_second_line_on_a_phone(browser, server):
    s = Session(browser, server, width="phone")
    page = s.open("#/settings/general")
    whole = """async ([title, drawer]) => {
      const { modal } = await import("/static/js/ui.js");
      const m = modal({ title, drawer, body: "Text" }), h = m.el.querySelector(".modal-head h2"), close = m.el.querySelector("[data-close]");
      const at = { lines: Math.round(h.clientHeight / parseFloat(getComputedStyle(h).lineHeight)), cut: h.scrollHeight > h.clientHeight || h.scrollWidth > h.clientWidth,
        beside: h.getBoundingClientRect().right <= close.getBoundingClientRect().left };
      m.close();
      return at;
    }"""
    for drawer in (False, True):
        assert page.evaluate(whole, ["Send your questions to Model server (192.168.1.20)?", drawer]) == {"lines": 2, "cut": False, "beside": True}
        assert page.evaluate(whole, ["Rename", drawer]) == {"lines": 1, "cut": False, "beside": True}
        assert page.evaluate(whole, ["A long title " * 20, drawer])["lines"] == 2       # and never more than two
    assert s.errors == []
    s.close()
