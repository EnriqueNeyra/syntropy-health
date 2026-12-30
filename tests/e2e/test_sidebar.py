"""Arranging the sections in the sidebar: dragging, the keyboard, hiding, and what the rest of the app makes of it."""
from __future__ import annotations

from pathlib import Path

import httpx
import pytest

from tests.e2e.conftest import CSRF, Session, seed
from tests.e2e.test_bridge import STAND_IN, UA
from tests.e2e.test_smoke import AXE, SETTINGS, _axe

USUAL = ["overview", "ask", "trends", "scans", "workouts", "journal", "timeline", "records", "sources", "settings"]
MAC = "Mozilla/5.0 (Macintosh) AppleWebKit/605.1.15 (KHTML, like Gecko) SyntropyHealthDesktop/1.9 (Mac)"
MODULE = "sidebar.js"
NAV = [["top", None, ["overview", "ask"]], ["health", "Your health", ["trends", "workouts", "journal"]], ["manage", "Manage", ["sources", "settings"]]]


@pytest.fixture
def open_session(browser, server):
    """Sessions on a sidebar nobody has touched, whatever the test before did."""
    made = []

    def make(**kw):
        s = Session(browser, server, **kw)
        made.append(s)
        s.ctx.request.put(f"{server.url}/api/preferences", data={"sidebar": {}}, headers=CSRF)
        return s
    yield make
    for s in made:
        s.ctx.request.put(f"{server.url}/api/preferences", data={"sidebar": {}}, headers=CSRF)
        s.close()


def kept(s):
    return s.ctx.request.get(f"{s.server.url}/api/preferences").json()["sidebar"]


def shown(page):
    """The sections in the sidebar, in order, whether or not it's being edited."""
    return page.eval_on_selector_all("#nav [data-key]:not(.nav-label)", "els => els.map((e) => e.dataset.key)")


def bar(page):
    return page.eval_on_selector_all("#mobile-nav a", "els => els.map((e) => e.getAttribute('href').slice(2))")


def customize(page):
    page.hover(".sidebar")
    page.click("#customize-btn")
    page.wait_for_selector("#nav.nav-edit")


def done(page):
    page.click("[data-action=nav-done]")
    page.wait_for_selector("#nav:not(.nav-edit)")


def grab(page, key, grip=False):
    box = page.locator(f".nav-row[data-key={key}] {'.nav-grip' if grip else '.truncate'}").bounding_box()
    x, y = box["x"] + min(20, box["width"] / 2), box["y"] + box["height"] / 2
    page.mouse.move(x, y)
    page.mouse.down()
    return x, y


def middle(page, key):
    box = page.locator(f".nav-row[data-key={key}]").bounding_box()
    return box["y"] + box["height"] / 2


def saved(page, act):
    with page.expect_response(lambda r: r.url.endswith("/api/preferences") and r.request.method == "PUT") as r:
        act()
    assert r.value.ok, r.value.text()


# ---------------------------------------------------------------- what an arrangement means
def arranged(page, saved, moved=None):
    return page.evaluate("""async ([nav, saved, moved, module]) => {
      const { arranged } = await appModule(module);
      const { groups, hidden } = arranged(nav, saved, moved || {});
      return [groups.map((g) => g.keys), [...hidden]];
    }""", [NAV, saved, moved, MODULE])


def test_an_arrangement_from_another_version_still_fits(open_session):
    page = open_session().open()
    assert arranged(page, None) == [[["overview", "ask"], ["trends", "workouts", "journal"], ["sources", "settings"]], []]
    # Kept before Workouts existed: it comes in after the section it usually follows, wherever that is now in its group.
    older = {"groups": {"top": ["ask", "overview"], "health": ["journal", "trends"], "manage": ["sources", "settings"]}, "hidden": ["journal"]}
    assert arranged(page, older) == [[["ask", "overview"], ["journal", "trends", "workouts"], ["sources", "settings"]], ["journal"]]
    # A section that's gone, a group that's gone, one listed twice, and one renamed since.
    odd = {"groups": {"top": ["overview", "fax"], "gone": ["ask", "journal"], "health": ["activity", "overview", "trends"]}, "hidden": ["fax", "activity"]}
    assert arranged(page, odd, {"activity": "workouts"}) == [[["overview", "ask"], ["workouts", "journal", "trends"], ["sources", "settings"]], ["workouts"]]
    # One that isn't in a shape this version knows is passed over, rather than stopping the app from opening.
    usual = arranged(page, None)
    for unknown in ({"hidden": {"ask": True}}, {"groups": {"top": {"ask": 1}}, "hidden": "ask"}, {"groups": "ask"}, "ask"):
        assert arranged(page, unknown) == usual
    # Nobody hides the way back.
    assert arranged(page, {"hidden": ["settings", "overview", "ask"]})[1] == ["ask"]


def test_scans_has_a_place_for_those_who_arranged_theirs_before_it_existed(open_session, server):
    """In the sidebar and in what the phone apps are told: after Trends, wherever they put that, with what they hid still hidden."""
    s, phone = open_session(), open_session(width="phone", user_agent=UA)
    older = {"groups": {"top": ["overview", "ask"], "health": ["records", "journal", "trends", "workouts", "timeline"],
                        "manage": ["sources", "settings"]}, "hidden": ["journal"]}
    assert s.ctx.request.put(f"{server.url}/api/preferences", data={"sidebar": older}, headers=CSRF).ok
    assert shown(s.open()) == ["overview", "ask", "records", "trends", "scans", "workouts", "timeline", "sources", "settings"]
    phone.ctx.add_init_script(STAND_IN)
    sections = phone.open().evaluate("window.__sent.filter((m) => m.type === 'sections').at(-1).sections")
    assert "scans" in [x["route"] for x in sections] and [x["route"] for x in sections if x["hidden"]] == ["journal"]


def test_only_an_order_that_differs_is_kept(open_session):
    page = open_session().open()
    kept = page.evaluate("""async ([nav, module]) => {
      const { arranged, packed } = await appModule(module);
      return [packed(nav, arranged(nav, null)), packed(nav, arranged(nav, { hidden: ["ask"] })), packed(nav, arranged(nav, { groups: { top: ["ask", "overview"] } }))];
    }""", [NAV, MODULE])
    assert kept[0] == {"groups": {}, "hidden": []} and kept[1] == {"groups": {}, "hidden": ["ask"]}
    assert kept[2]["groups"] == {"top": ["ask", "overview"], "health": ["trends", "workouts", "journal"], "manage": ["sources", "settings"]}


# ---------------------------------------------------------------- dragging
@pytest.mark.parametrize("look", [{}, {"user_agent": MAC}, {"reduced_motion": "no-preference"}], ids=["plain", "mac", "moving"])
def test_a_section_is_dragged_to_another_place(open_session, look):
    s = open_session(**look)
    page = s.open()
    customize(page)
    assert shown(page) == USUAL
    x, y = grab(page, "records")
    page.mouse.move(x, y - 8, steps=2)
    to = middle(page, "trends")
    page.mouse.move(x, to, steps=10)
    # It's under the pointer, and the others have made room, before it's let go of.
    page.wait_for_function("(y) => Math.abs(document.querySelector('.nav-row.dragging').getBoundingClientRect().top + 15 - y) < 25", arg=to)
    page.wait_for_function("""() => { const top = (k) => document.querySelector(`.nav-row[data-key=${k}]`).getBoundingClientRect().top;
      return top('trends') > document.querySelector('.nav-slot').getBoundingClientRect().top + 20; }""")
    saved(page, page.mouse.up)
    assert shown(page) == ["overview", "ask", "records", "trends", "scans", "workouts", "journal", "timeline", "sources", "settings"]
    assert page.locator(".nav-slot, .dragging").count() == 0
    assert page.evaluate("[...document.querySelectorAll('#nav [data-key]')].every((e) => !e.style.transform)")
    done(page)
    page.reload()
    page.wait_for_selector("#view:not([aria-busy])")
    assert shown(page)[2] == "records"
    assert s.errors == []


def test_escape_puts_back_what_is_being_dragged_and_goes_on_editing(open_session):
    s = open_session()
    page = s.open()
    customize(page)
    x, y = grab(page, "records")
    page.mouse.move(x, y - 150, steps=8)
    page.wait_for_selector(".nav-row.dragging")
    page.keyboard.press("Escape")
    page.wait_for_selector(".nav-row.dragging", state="detached")
    page.mouse.up()
    assert shown(page) == USUAL and page.locator("#nav.nav-edit").count() == 1
    page.keyboard.press("Escape")
    page.wait_for_selector("#nav:not(.nav-edit)")
    assert kept(s) is None


def test_a_group_can_be_emptied_and_filled_again(open_session):
    s = open_session()
    page = s.open()
    customize(page)
    for key in ("ask", "overview"):
        x, y = grab(page, key)
        to = middle(page, "workouts")
        page.mouse.move(x, to, steps=10)
        page.wait_for_timeout(50)
        saved(page, page.mouse.up)
    assert page.eval_on_selector_all(".nav-rows", "els => els.map((e) => e.children.length)") == [0, 8, 2]
    done(page)
    assert page.eval_on_selector_all("#nav .nav-label", "els => els.map((e) => e.textContent)") == ["Your health", "Manage"]
    customize(page)
    empty = page.locator(".nav-rows").first.bounding_box()
    assert empty["height"] > 20
    x, y = grab(page, "settings")
    page.mouse.move(x, empty["y"] + empty["height"] / 2, steps=12)
    page.wait_for_timeout(50)
    saved(page, page.mouse.up)
    assert shown(page)[0] == "settings"


def test_a_list_taller_than_the_window_scrolls_under_what_is_held(open_session):
    s = open_session()
    page = s.open()
    page.set_viewport_size({"width": 1100, "height": 330})
    page.wait_for_function("() => innerHeight === 330 && document.querySelector('.sidebar').scrollHeight <= innerHeight")
    assert page.locator("#profile-btn").bounding_box()["y"] < 330
    customize(page)
    x, y = grab(page, "overview")
    foot = page.locator("#nav-foot").bounding_box()["y"]
    page.mouse.move(x, foot - 5, steps=8)
    page.wait_for_function("() => { const n = document.querySelector('#nav'); return n.scrollTop + n.clientHeight >= n.scrollHeight - 2; }")
    page.mouse.move(x, foot + 10, steps=2)
    page.wait_for_timeout(100)
    saved(page, page.mouse.up)
    assert shown(page).index("overview") >= 6


# ---------------------------------------------------------------- without a mouse
def test_everything_works_from_the_keyboard(open_session):
    s = open_session()
    page = s.open()
    page.locator("#customize-btn").focus()
    page.keyboard.press("Enter")
    page.wait_for_selector("#nav.nav-edit")
    assert page.evaluate("document.activeElement.getAttribute('aria-label')") == "Move Overview"
    grip = page.locator(".nav-grip[data-id=trends]")
    grip.focus()
    # Past the top of its group and into the one above.
    saved(page, lambda: page.keyboard.press("ArrowUp"))
    assert shown(page)[:3] == ["overview", "ask", "trends"]
    assert page.eval_on_selector_all(".nav-rows", "els => els.map((e) => e.children.length)")[0] == 3
    assert page.evaluate("document.activeElement.dataset.id") == "trends"
    assert page.locator(".sidebar [aria-live]").inner_text() == "Trends, 3 of 3"
    page.keyboard.press("ArrowUp")
    assert shown(page)[:3] == ["overview", "trends", "ask"]
    # Showing and hiding is a switch.
    eye = page.get_by_role("switch", name="Show Trends")
    assert eye.get_attribute("aria-checked") == "true"
    eye.focus()
    page.keyboard.press("Space")
    assert eye.get_attribute("aria-checked") == "false"
    assert page.get_by_role("switch", name="Show Settings").count() == 0 and page.get_by_role("switch", name="Show Overview").count() == 0
    page.keyboard.press("Escape")
    page.wait_for_selector("#nav:not(.nav-edit)")
    assert page.evaluate("document.activeElement.id") == "customize-btn"
    assert "trends" not in shown(page)
    assert s.errors == []


def test_a_press_of_the_grip_offers_the_moves(open_session):
    """For whoever can't drag, and for screen readers that keep the arrow keys to themselves."""
    page = open_session().open()
    customize(page)
    page.click(".nav-grip[data-id=overview]")
    assert page.locator(".dropdown .menu-item").all_inner_texts() == ["Move down", "Move to bottom"]
    # Escape is for the menu first.
    page.keyboard.press("Escape")
    page.wait_for_selector(".dropdown", state="detached")
    assert page.locator("#nav.nav-edit").count() == 1
    page.click(".nav-grip[data-id=overview]")
    page.click(".dropdown >> text=Move to bottom")
    assert shown(page)[-1] == "overview"
    assert page.evaluate("document.activeElement.dataset.id") == "overview"
    # The press that ends a drag isn't one.
    x, y = grab(page, "ask", grip=True)
    page.mouse.move(x, y + 90, steps=6)
    page.mouse.move(x, y, steps=6)
    page.mouse.up()
    page.wait_for_timeout(100)
    assert page.locator(".dropdown").count() == 0


# ---------------------------------------------------------------- hiding
def test_a_hidden_section_is_out_of_the_way_and_still_there(open_session):
    s = open_session()
    page = s.open()
    page.click("#nav a[data-key=timeline]", button="right")
    saved(page, lambda: page.click(".dropdown >> text=Hide Timeline"))
    assert "timeline" not in shown(page) and kept(s) == {"groups": {}, "hidden": ["timeline"]}
    # Its address and links go on working, and while it's open it has its place in the sidebar.
    s.open("#/timeline")
    assert page.locator("#nav a[aria-current=page]").get_attribute("href") == "#/timeline"
    assert shown(page) == USUAL
    s.open("#/journal")
    assert "timeline" not in shown(page)
    customize(page)
    assert shown(page) == USUAL and page.locator(".nav-row.off").count() == 1
    saved(page, lambda: page.get_by_role("switch", name="Show Timeline").click())
    done(page)
    assert shown(page) == USUAL
    assert s.errors == []


def test_a_hidden_section_is_in_the_menu_on_the_pages_under_it_too(open_session):
    s = open_session()
    page = s.open()
    page.click("#nav a[data-key=records]", button="right")
    saved(page, lambda: page.click(".dropdown >> text=Hide Records"))
    for where in ("records", "report", "prepare"):
        s.open(f"#/{where}")
        assert page.locator("#nav a[aria-current=page]").get_attribute("href") == "#/records"
    s.open("#/journal")
    assert "records" not in shown(page)


def test_hiding_the_section_that_is_open_hides_it(open_session):
    s = open_session()
    page = s.open("#/workouts")
    page.click("#nav a[data-key=workouts]", button="right")
    saved(page, lambda: page.click(".dropdown >> text=Hide Workouts"))
    page.evaluate("window.dispatchEvent(new HashChangeEvent('hashchange'))")      # drawn again, still the same section
    page.wait_for_timeout(200)
    assert "workouts" not in shown(page)


def test_a_hidden_section_that_is_open_keeps_its_place_while_others_change(open_session, server):
    s = open_session()
    s.ctx.request.put(f"{server.url}/api/preferences", data={"sidebar": {"hidden": ["timeline"]}}, headers=CSRF)
    page = s.open("#/timeline")
    customize(page)
    saved(page, lambda: page.get_by_role("switch", name="Show Ask").click())
    done(page)
    assert shown(page) == [k for k in USUAL if k != "ask"]
    s.open("#/journal")
    assert "timeline" not in shown(page)


def test_settings_and_overview_cant_be_hidden(open_session):
    page = open_session().open()
    for key in ("settings", "overview"):
        page.click(f"#nav a[data-key={key}]", button="right")
        assert page.locator(".dropdown .menu-item").all_inner_texts() == ["Open in new tab", "Customize sidebar"]
        page.keyboard.press("Escape")
        page.wait_for_selector(".dropdown", state="detached")


def test_reset_can_be_undone(open_session):
    s = open_session()
    page = s.open()
    customize(page)
    reset = page.locator("[data-action=nav-reset]")
    assert reset.is_disabled()
    saved(page, lambda: page.get_by_role("switch", name="Show Ask").click())
    page.locator(".nav-grip[data-id=records]").focus()
    page.keyboard.press("ArrowUp")
    theirs = shown(page)
    saved(page, reset.click)
    assert shown(page) == USUAL and page.locator(".nav-row.off").count() == 0
    saved(page, reset.click)
    assert shown(page) == theirs and page.locator(".nav-row.off").count() == 1
    reset.click()
    for _ in range(50):       # changes made while one is being saved go together in the next
        if kept(s) is None:
            break
        page.wait_for_timeout(50)
    assert kept(s) is None


def test_one_that_couldnt_be_saved_goes_back(open_session):
    s = open_session()
    page = s.open()
    customize(page)
    page.route("**/api/preferences", lambda r: r.abort() if r.request.method == "PUT" else r.continue_())
    page.get_by_role("switch", name="Show Ask").click()
    page.wait_for_selector(".toast.bad")
    page.wait_for_selector(".nav-row.off", state="detached")
    assert page.locator("#nav.nav-edit").count() == 1


# ---------------------------------------------------------------- everywhere else
def test_it_follows_the_person_to_another_window(open_session, server):
    s = open_session()
    page = s.open()
    s.ctx.request.put(f"{server.url}/api/preferences", data={"sidebar": {"hidden": ["ask"]}}, headers=CSRF)
    page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
    page.wait_for_selector("#nav a[data-key=ask]", state="detached")


@pytest.mark.parametrize("by", ["menu", "editor"])
def test_a_change_here_keeps_one_made_in_another_window(open_session, server, by):
    s = open_session()
    page = s.open()
    s.ctx.request.put(f"{server.url}/api/preferences", data={"sidebar": {"hidden": ["ask"]}}, headers=CSRF)      # this window hasn't heard
    assert "ask" in shown(page)
    if by == "menu":
        page.click("#nav a[data-key=timeline]", button="right")
        saved(page, lambda: page.click(".dropdown >> text=Hide Timeline"))
    else:
        customize(page)
        page.wait_for_selector(".nav-row.off[data-key=ask]")
        saved(page, lambda: page.get_by_role("switch", name="Show Timeline").click())
        done(page)
    assert sorted(kept(s)["hidden"]) == ["ask", "timeline"]
    assert shown(page) == [k for k in USUAL if k not in ("ask", "timeline")]


def test_a_short_window_shows_the_open_section(open_session):
    s = open_session()
    page = s.open("#/settings")
    in_sight = """() => { const nav = document.querySelector("#nav"), a = nav.querySelector("a.active");
      const n = nav.getBoundingClientRect(), r = a?.getBoundingClientRect(); return r && nav.scrollHeight > nav.clientHeight && r.top >= n.top && r.bottom <= n.bottom - 13; }"""
    page.set_viewport_size({"width": 1100, "height": 420})
    page.wait_for_function(in_sight)
    for section in ("overview", "settings"):
        s.open(f"#/{section}")
        page.wait_for_function(in_sight)


def test_a_long_name_leaves_room_for_the_button(open_session):
    s = open_session()
    page = s.open()
    page.eval_on_selector("#sidebar-footer span:last-child", "el => { el.textContent = 'Signed in as ' + 'Wolfeschlegelstein'.repeat(3); }")
    button, side = page.locator("#customize-btn").bounding_box(), page.locator(".sidebar").bounding_box()
    assert button["x"] + button["width"] <= side["x"] + side["width"] - 12


def test_editing_outlives_a_change_of_page_and_theme(open_session):
    s = open_session()
    page = s.open()
    customize(page)
    page.click("#theme-btn")
    s.open("#/journal")
    assert page.locator("#nav.nav-edit .nav-row").count() == len(USUAL)
    # The sidebar goes with a narrow window, and the editor with it.
    page.set_viewport_size({"width": 500, "height": 800})
    page.wait_for_selector("#nav:not(.nav-edit)", state="attached")      # a window made wide again in the same moment was never narrow
    page.set_viewport_size({"width": 1280, "height": 800})
    page.wait_for_selector("#nav:not(.nav-edit)")
    assert page.locator("#nav a[aria-current=page]").get_attribute("href") == "#/journal"
    page.click("#theme-btn")
    assert s.errors == []


def test_settings_leads_to_it(open_session):
    s = open_session()
    page = s.open("#/settings/general")
    page.click("[data-action=sections]")
    page.wait_for_selector("#nav.nav-edit")
    page.click("[data-action=nav-done]")
    page.set_viewport_size({"width": 390, "height": 800})
    page.click("[data-action=sections]")
    page.wait_for_selector(".popover.sheet .nav-row")
    assert s.errors == []


def test_the_phones_bottom_bar_follows(open_session, server):
    s = open_session(width="phone", has_touch=True)
    page = s.open()
    assert bar(page) == ["overview", "trends", "journal", "ask"]
    page.click("#mobile-nav [data-action=more]")
    page.click("[data-more=sections]")
    page.wait_for_selector(".sheet .nav-row")
    # Something hidden makes room for the next one, with the rest where they were.
    saved(page, lambda: page.get_by_role("switch", name="Show Journal").click())
    assert bar(page) == ["overview", "trends", "ask", "records"]
    # A move further down the list isn't about the bar.
    page.locator(".nav-grip[data-id=records]").focus()
    saved(page, lambda: page.keyboard.press("ArrowUp"))
    assert bar(page) == ["overview", "trends", "ask", "records"]
    # Whatever is put at the top of the list is in it.
    page.click(".nav-grip[data-id=timeline]")
    saved(page, lambda: page.click(".dropdown >> text=Move to top"))
    assert bar(page) == ["timeline", "overview", "ask", "trends"]
    assert page.locator(".sheet .nav-row").count() == len(USUAL), "a press in the menu closed the sheet"
    page.click("[data-action=nav-done]")
    page.wait_for_selector(".sheet", state="detached")
    page.click("#mobile-nav [data-action=more]")
    more = page.eval_on_selector_all(".sheet a[href^='#/']", "els => els.map((e) => e.getAttribute('href').slice(2))")
    assert more[-4:] == ["workouts", "records", "sources", "settings"] and "journal" not in more
    page.keyboard.press("Escape")
    s.open("#/journal")
    assert page.locator("#mobile-nav [data-action=more]").get_attribute("class") == "active"
    page.click("#mobile-nav [data-action=more]")
    assert page.locator(".sheet a[href='#/journal'].active").count() == 1
    assert s.errors == []


def test_a_finger_scrolls_on_a_row_and_drags_by_its_grip(browser, open_session):
    s = open_session(width="phone", has_touch=True, is_mobile=True)
    page = s.open()
    page.tap("#mobile-nav [data-action=more]")
    page.tap("[data-more=sections]")
    page.wait_for_selector(".sheet .nav-row")
    if browser.browser_type.name != "chromium":
        pytest.skip("Only Chrome's automation has a finger")
    touch = page.context.new_cdp_session(page)

    def swipe(selector, dy):
        box = page.locator(selector).bounding_box()
        x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
        assert box["width"] >= 44 and box["height"] >= 44
        touch.send("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": [{"x": x, "y": y}]})
        for i in range(1, 11):
            touch.send("Input.dispatchTouchEvent", {"type": "touchMove", "touchPoints": [{"x": x, "y": y + dy * i / 10}]})
            page.wait_for_timeout(16)
        page.wait_for_timeout(60)
        touch.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})
        page.wait_for_timeout(100)

    rows = "els => els.map((e) => e.dataset.key)"
    swipe(".sheet .nav-row[data-key=workouts]", 100)
    assert page.eval_on_selector_all(".sheet .nav-row", rows) == USUAL
    saved(page, lambda: swipe(".sheet .nav-grip[data-id=workouts]", -46))
    assert page.eval_on_selector_all(".sheet .nav-row", rows)[2:5] == ["trends", "workouts", "scans"]


def test_the_phone_apps_keep_every_section(open_session, server):
    """The apps choose their own tabs, from this list: a section missing from it would take its tab off someone's phone."""
    s = open_session(width="phone", user_agent=UA)
    s.ctx.request.put(f"{server.url}/api/preferences", data={"sidebar": {"groups": {"top": ["settings", "overview"]}, "hidden": ["records"]}}, headers=CSRF)
    s.ctx.add_init_script(STAND_IN)
    page = s.open()
    sections = page.evaluate("window.__sent.filter((m) => m.type === 'sections').at(-1).sections")
    assert [x["route"] for x in sections if x["tab"]] == ["overview", "trends", "ask", "records"]
    assert set(USUAL) <= {x["route"] for x in sections}
    assert [x["route"] for x in sections if x["hidden"]] == ["records"]
    s.open("#/settings/general")
    assert page.locator("[data-action=sections]").count() == 0
    assert s.errors == []


@pytest.mark.skipif(not AXE or not Path(AXE).is_file(), reason="AXE_CORE_JS names a copy of axe-core; CI fetches one")
@pytest.mark.parametrize(("width", "dark"), SETTINGS)
def test_axe_finds_nothing_serious_while_customizing(open_session, width, dark):
    s = open_session(width=width, dark=dark, bypass_csp=True)
    page = s.open("#/settings/general")
    page.click("[data-action=sections]")
    page.wait_for_selector(".nav-edit .nav-row")
    page.get_by_role("switch", name="Show Ask").click()
    page.wait_for_timeout(300)
    found = _axe(page, Path(AXE).read_text())
    assert not found, found


def test_someone_who_only_views_a_record_still_has_their_own_sidebar(browser, fresh_server):
    """The arrangement belongs to whoever is signed in, not to the record they're looking at."""
    owner = seed(fresh_server, simulated=False)
    mine = owner.get("/api/status").json()["account"]["id"]
    robin = owner.post("/api/profiles", json={"name": "Robin", "relationship": "partner"}).json()["id"]
    code = owner.post(f"/api/profiles/{robin}/invite").json()["code"]
    theirs = httpx.Client(base_url=fresh_server.url, headers=CSRF, timeout=30)
    assert theirs.post("/api/invites/accept", json={"code": code, "password": "another long password", "accept_terms": True}).status_code == 200
    assert theirs.put(f"/api/profiles/{robin}/access", json={"account_id": mine, "level": "view"}).status_code == 200
    s = Session(browser, fresh_server, sign_in=False)
    s.ctx.add_cookies([{"name": c.name, "value": c.value, "url": fresh_server.url} for c in owner.cookies.jar])
    s.signed_in = True
    s.ctx.add_init_script(f"localStorage.setItem('syntropy-profile', '{robin}')")
    page = s.open()
    assert page.evaluate("document.documentElement.hasAttribute('data-view-only')")
    customize(page)
    saved(page, lambda: page.get_by_role("switch", name="Show Ask").click())
    done(page)
    assert "ask" not in shown(page) and kept(s)["hidden"] == ["ask"]
    assert theirs.get("/api/preferences").json()["sidebar"] is None
    assert s.errors == []
    s.close()
    theirs.close()
    owner.close()
