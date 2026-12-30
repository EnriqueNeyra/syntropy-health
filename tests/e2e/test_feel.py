"""How the app behaves under a pointer: things that a still screenshot can't show. Real drags, hovers and timing."""
from __future__ import annotations

import pytest
from playwright import sync_api

from tests.e2e.conftest import CSRF, Session


def to_center(box):
    return box["x"] + box["width"] / 2, box["y"] + box["height"] / 2


@pytest.fixture
def moving(browser, server):
    s = Session(browser, server, reduced_motion="no-preference")
    yield s
    s.close()


def editing_overview(session):
    page = session.open("#/overview")
    page.get_by_role("button", name="Edit").click()
    page.wait_for_selector(".dash.editing")
    # The hint above the cards has opened, and everything has come to rest under it.
    page.evaluate("Promise.allSettled(document.querySelector('#view').getAnimations({ subtree: true }).map((a) => a.finished))")
    return page


def first_tile(page):
    tile = page.locator(".dash-item.is-tile").first
    # With room below it: a drag that leaves the window isn't reported the same way by every browser's automation.
    tile.evaluate("(n) => n.scrollIntoView({ block: 'start' })")
    tile.locator('[data-corner="br"]').wait_for(state="visible")
    return tile


def drag_corner(page, tile, dx, dy, corner="br"):
    x, y = to_center(tile.locator(f'[data-corner="{corner}"]').bounding_box())
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x + dx, y + dy, steps=8)


def test_small_charts_keep_round_dots_and_their_colour(session):
    page = session.open("#/overview")
    dots = page.evaluate("[...document.querySelectorAll('.tile .spark i')].map((d) => { const r = d.getBoundingClientRect(); return [r.width, r.height]; })")
    assert dots and all(w == h for w, h in dots)
    colours = page.evaluate("""(() => {
      const line = getComputedStyle(document.querySelector('.tile .spark path')).stroke;
      const probe = document.createElement('i'); probe.style.color = 'var(--series-1)'; document.body.append(probe);
      const accent = getComputedStyle(probe).color; probe.remove();
      return [line, accent];
    })()""")
    assert colours[0] == colours[1]
    assert session.errors == []


def test_no_card_starts_shorter_than_one_tall_and_a_tile_is_one_tall(session):
    page = session.open("#/overview")
    page.wait_for_selector("#dash .dash-item.is-tile")
    found = page.evaluate("""(() => {
      const grid = document.querySelector('#dash');
      const row = parseFloat(getComputedStyle(grid).getPropertyValue('--dash-row'));
      const items = [...grid.querySelectorAll('.dash-item:not([data-rows])')];
      return { row, cards: items.map((i) => [i.dataset.id, i.classList.contains('is-tile'), i.firstElementChild.getBoundingClientRect().height]) };
    })()""")
    short = [(id_, h) for id_, _, h in found["cards"] if h < found["row"] - 0.5]
    assert not short, f"shorter than 1 tall ({found['row']}px): {short}"
    tiles = [h for _, tile, h in found["cards"] if tile]
    assert tiles and min(tiles) <= found["row"] + 1.5
    assert session.errors == []


def test_a_card_snaps_through_sizes_from_its_corner_and_keeps_them(session):
    page = editing_overview(session)
    tile = first_tile(page)
    id_ = tile.get_attribute("data-id")
    box = tile.locator(".dash-inner").bounding_box()
    drag_corner(page, tile, box["width"] + 20, 170)
    sync_api.expect(page.locator(".dash-sizer")).to_have_text("2 wide, 2 tall")
    page.mouse.up()
    assert page.locator(".dash-sizer").count() == 0
    item = page.locator(f'.dash-item[data-id="{id_}"]')
    assert "size-m" in item.get_attribute("class") and item.get_attribute("data-rows") == "2"
    assert item.locator(".dash-inner").bounding_box()["width"] > box["width"] * 1.8
    with page.expect_response(lambda r: "/overview" in r.url and r.request.method == "PUT"):
        page.get_by_role("button", name="Done").click()
    page.reload()
    page.wait_for_selector("#dash")
    item = page.locator(f'.dash-item[data-id="{id_}"]')
    assert "size-m" in item.get_attribute("class") and item.get_attribute("data-rows") == "2"
    # Back as it was, for the tests that follow.
    client = session.ctx.request
    pid = client.get(f"{session.server.url}/api/profiles").json()["profiles"][0]["id"]
    assert client.delete(f"{session.server.url}/api/profiles/{pid}/overview", headers=CSRF).ok
    assert session.errors == []


def test_a_number_opens_after_a_card_was_removed_and_not_while_editing(session):
    page = editing_overview(session)
    tiles = page.locator(".dash-item.is-tile")
    before = tiles.count()
    tiles.first.locator('[data-action="remove"]').click()
    sync_api.expect(tiles).to_have_count(before - 1)
    card = tiles.first.locator(".card.tile")
    x, y = to_center(card.bounding_box())
    page.mouse.click(x, y)
    assert page.url.endswith("#/overview") and card.evaluate("(n) => { n.focus(); return document.activeElement !== n; }")
    with page.expect_response(lambda r: "/overview" in r.url and r.request.method == "PUT"):
        page.get_by_role("button", name="Done").click()
    metric = card.get_attribute("data-metric")
    card.click()
    page.wait_for_url(f"**/#/trends?metric={metric}")
    # Back as it was, for the tests that follow.
    client = session.ctx.request
    pid = client.get(f"{session.server.url}/api/profiles").json()["profiles"][0]["id"]
    assert client.delete(f"{session.server.url}/api/profiles/{pid}/overview", headers=CSRF).ok
    assert session.errors == []


def test_the_page_follows_a_corner_held_near_the_bottom_of_the_window(session):
    page = editing_overview(session)
    tile = first_tile(page)
    scroller = "document.scrollingElement.scrollTop"
    before = page.evaluate(scroller)
    x, y = to_center(tile.locator('[data-corner="br"]').bounding_box())
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x, page.viewport_size["height"] - 20, steps=8)
    page.wait_for_timeout(500)
    assert page.evaluate(scroller) > before
    page.mouse.move(x, 300)         # away from the edge, so the page holds still to be measured
    page.wait_for_timeout(100)
    sizer = page.locator(".dash-sizer").bounding_box()
    box = tile.locator(".dash-inner").bounding_box()
    assert abs(sizer["y"] - box["y"]) < 4          # the outline moved with the card
    page.keyboard.press("Escape")
    page.mouse.up()
    assert session.errors == []


def test_sideways_alone_leaves_a_cards_height_to_its_content(session):
    page = editing_overview(session)
    tile = first_tile(page)
    box = tile.locator(".dash-inner").bounding_box()
    drag_corner(page, tile, box["width"] + 20, 0)
    page.mouse.up()
    assert "size-m" in tile.get_attribute("class") and tile.get_attribute("data-rows") is None
    client = session.ctx.request
    pid = client.get(f"{session.server.url}/api/profiles").json()["profiles"][0]["id"]
    session.settle()
    client.delete(f"{session.server.url}/api/profiles/{pid}/overview", headers=CSRF)


def test_escape_puts_a_card_back_as_it_was(session):
    page = editing_overview(session)
    tile = first_tile(page)
    id_ = tile.get_attribute("data-id")
    box = tile.locator(".dash-inner").bounding_box()
    drag_corner(page, tile, box["width"] + 20, 170)
    page.keyboard.press("Escape")
    assert page.locator(".dash-sizer").count() == 0
    page.mouse.up()
    item = page.locator(f'.dash-item[data-id="{id_}"]')
    assert "size-s" in item.get_attribute("class") and item.get_attribute("data-rows") is None


def test_the_arrow_keys_resize_from_the_corner_and_move_from_the_grip(session):
    page = editing_overview(session)
    tile = first_tile(page)
    id_ = tile.get_attribute("data-id")
    tile.locator('[data-corner="br"]').focus()
    page.keyboard.press("ArrowRight")
    assert "size-m" in page.locator(f'.dash-item[data-id="{id_}"]').get_attribute("class")
    page.keyboard.press("ArrowLeft")
    assert "size-s" in page.locator(f'.dash-item[data-id="{id_}"]').get_attribute("class")
    order = lambda: page.evaluate("[...document.querySelectorAll('.dash-item')].map((i) => i.dataset.id)")
    before = order()
    page.locator(f'.dash-item[data-id="{id_}"] [data-handle]').focus()
    page.keyboard.press("ArrowRight")
    after = order()
    assert after != before and sorted(after) == sorted(before)
    page.keyboard.press("ArrowLeft")
    assert order() == before
    session.settle()
    client = session.ctx.request
    pid = client.get(f"{session.server.url}/api/profiles").json()["profiles"][0]["id"]
    client.delete(f"{session.server.url}/api/profiles/{pid}/overview", headers=CSRF)


ORDER = "[...document.querySelectorAll('.dash-item')].map((i) => i.dataset.id)"


def pick_up(page, card, dx=10, dy=10):
    """Holds a card by its title, a little way from where it was."""
    card.evaluate("(n) => n.scrollIntoView({ block: 'center' })")
    box = card.locator(".dash-inner").bounding_box()
    page.mouse.move(box["x"] + 40, box["y"] + 20)
    page.mouse.down()
    page.mouse.move(box["x"] + 40 + dx, box["y"] + 20 + dy, steps=4)
    page.wait_for_selector(".dash-item.dragging")
    page.wait_for_timeout(250)        # lifted
    return box


def forget_layout(s):
    s.settle()
    pid = s.ctx.request.get(f"{s.server.url}/api/profiles").json()["profiles"][0]["id"]
    s.ctx.request.delete(f"{s.server.url}/api/profiles/{pid}/overview", headers=CSRF)


def test_picking_up_a_card_moves_it_and_the_others_make_way(moving):
    page = editing_overview(moving)
    before = page.evaluate(ORDER)
    tiles = page.locator(".dash-item.is-tile")
    id_ = tiles.nth(0).get_attribute("data-id")
    a = pick_up(page, tiles.nth(0))
    b = tiles.nth(2).locator(".dash-inner").bounding_box()
    page.mouse.move(b["x"] + 40, b["y"] + 20, steps=10)
    page.wait_for_timeout(80)
    # While it travels, the cards it passed are on their way, not already there.
    assert page.evaluate("[...document.querySelectorAll('.dash-item:not(.dragging) .dash-inner')].some((i) => i.getAnimations().length)")
    page.wait_for_timeout(500)
    # Nothing but the outline of its place is where it will land.
    slot = page.locator(".dash-slot").bounding_box()
    assert abs(slot["x"] - b["x"]) < 2 and abs(slot["y"] - b["y"]) < 2 and abs(slot["width"] - a["width"]) < 2
    page.mouse.up()
    page.wait_for_selector(".dash-item.landing", state="detached")
    assert page.locator(".dash-item.dragging, .dash-slot").count() == 0
    assert page.evaluate(ORDER) != before
    box = page.locator(f'.dash-item[data-id="{id_}"] .dash-inner').bounding_box()
    assert abs(box["x"] - slot["x"]) < 2 and abs(box["y"] - slot["y"]) < 2
    forget_layout(moving)
    assert moving.errors == []


def test_a_card_is_moved_whole_and_its_chart_is_not_drawn_again(moving):
    """It used to be a copy cut off at 240px with its end faded out, and the chart drew itself in again on landing."""
    page = editing_overview(moving)
    card = page.locator('.dash-item[data-id="sleep"]')
    card.evaluate("(n) => n.scrollIntoView({ block: 'center' })")
    page.evaluate("""() => { window.started = []; window.drawn = document.querySelector('.dash-item[data-id="sleep"] svg');
      document.addEventListener('animationstart', (e) => started.push(e.animationName), true); }""")
    box = pick_up(page, card)
    held = card.locator(".dash-inner").bounding_box()
    assert held["height"] >= box["height"] > 240
    assert card.locator(".dash-inner").evaluate("(n) => getComputedStyle(n).maskImage || getComputedStyle(n).webkitMaskImage") in ("none", "")
    page.mouse.move(box["x"] - 300 if box["x"] > 600 else box["x"] + 500, max(120, box["y"] - 200), steps=12)
    page.wait_for_timeout(300)
    page.mouse.up()
    page.wait_for_selector(".dash-item.landing", state="detached")
    assert page.evaluate("started") == []
    assert page.evaluate("""document.querySelector('.dash-item[data-id="sleep"] svg') === drawn""")
    forget_layout(moving)
    assert moving.errors == []


def test_escape_puts_a_held_card_back(moving):
    page = editing_overview(moving)
    before = page.evaluate(ORDER)
    box = pick_up(page, page.locator(".dash-item.is-tile").nth(0))
    page.mouse.move(box["x"] + 40, box["y"] + 420, steps=10)
    page.wait_for_timeout(200)
    page.keyboard.press("Escape")
    page.wait_for_selector(".dash-item.landing", state="detached")
    page.mouse.up()
    assert page.evaluate(ORDER) == before and page.locator(".dash-slot, .dash-item.dragging").count() == 0
    assert page.locator(".dash.editing").count() == 1        # it ends the move, not the editing
    assert moving.errors == []


def test_a_held_card_stays_under_the_pointer_when_the_page_shifts(moving):
    page = editing_overview(moving)
    card = page.locator(".dash-item.is-tile").nth(0)
    box = pick_up(page, card)
    page.mouse.move(box["x"] + 60, box["y"] + 60)
    page.wait_for_timeout(100)
    held = card.locator(".dash-inner").bounding_box()
    page.evaluate("document.querySelector('#dash-hint').style.height = '200px'")
    page.wait_for_timeout(100)
    now = card.locator(".dash-inner").bounding_box()
    assert abs(now["x"] - held["x"]) < 2 and abs(now["y"] - held["y"]) < 2
    page.mouse.up()
    page.wait_for_selector(".dash-item.landing", state="detached")
    forget_layout(moving)
    assert moving.errors == []


@pytest.mark.parametrize("width", ["desktop", "phone"])
def test_the_places_a_held_card_is_offered_are_where_the_browser_puts_it(browser, server, width):
    s = Session(browser, server, width=width)
    page = s.open("#/overview")
    page.wait_for_selector("#dash .dash-item.is-tile")
    off = page.evaluate("""async () => {
      const { pack } = await appModule("dash-grid.js");
      const grid = document.querySelector("#dash"), at = grid.getBoundingClientRect();
      const cols = getComputedStyle(grid).gridTemplateColumns.split(" ").length, step = (grid.clientWidth + 16) / cols;
      const items = [...grid.querySelectorAll(".dash-item")], wrong = [];
      const check = () => {
        const boxes = items.map((i) => i.getBoundingClientRect());
        pack(items.map((i, n) => ({ cols: Math.round((boxes[n].width + 16) / step), rows: parseInt(i.style.gridRowEnd.slice(5), 10) })), cols)
          .forEach((p, n) => { if (Math.abs(at.left + p.col * step - boxes[n].left) > 1 || Math.abs(at.top + p.row * 2 - boxes[n].top) > 1) wrong.push(items[n].dataset.id); });
      };
      for (let turn = 0; turn < items.length; turn++) { check(); items.push(items.shift()); grid.append(items[items.length - 1]); }
      return wrong;
    }""")
    assert off == []
    s.close()


@pytest.mark.parametrize("width", ["desktop", "phone"])
def test_choosing_another_topic_in_trends_moves_nothing_above_the_list(browser, server, width):
    s = Session(browser, server, width=width)
    page = s.open("#/trends/labs")
    tops = "['h1', '#tr-tabs', '#tr-layout'].map((q) => document.querySelector(`#view ${q}`).getBoundingClientRect().top)"
    first = page.evaluate(tops)
    topics = page.locator(".topic")
    assert topics.count() > 1
    for i in range(topics.count()):
        topics.nth(i).click()
        assert topics.nth(i).get_attribute("aria-selected") == "true"
        assert page.evaluate(tops) == first
    topics.nth(0).click()
    topics.nth(0).focus()
    page.keyboard.press("ArrowRight")
    assert topics.nth(1).get_attribute("aria-selected") == "true"
    assert s.errors == []
    s.close()


def test_journals_new_entry_dialog_keeps_its_size_between_kinds(session):
    page = session.open("#/journal")
    page.get_by_role("button", name="New entry").click()
    page.wait_for_selector("#jr-form .jr-fields input")
    sizes = set()
    for kind in ("checkin", "symptom", "note", "medication", "period", "other"):
        page.click(f'#jr-form [data-kind="{kind}"]')
        session.settle()
        page.wait_for_timeout(120)     # past the dialog's own entrance
        box = page.locator(".modal").bounding_box()
        sizes.add((round(box["width"]), round(box["height"])))
    assert len(sizes) == 1, sizes


def test_choosing_a_mood_changes_only_the_choice(session):
    page = session.open("#/journal")
    page.evaluate("document.querySelector('.jr-mood').dataset.same = '1'")
    page.locator(".jr-mood").nth(3).click()
    assert page.locator(".jr-mood").first.get_attribute("data-same") == "1"
    assert page.locator(".jr-mood.active").count() == 1
    assert page.locator('[data-action="save-checkin"]').is_enabled()


# With less motion a move is still a transition, over by the next frame.
MOVED = "async (e) => { await new Promise(requestAnimationFrame); await Promise.all(e.getAnimations().map((a) => a.finished)); }"


def test_a_trend_chart_finds_the_nearest_value_and_says_it_above_the_plot(session):
    page = session.open("#/trends?metric=resting_heart_rate")
    page.wait_for_selector("#tr-chart svg[role=img]")
    assert page.locator("text=Before and after").count() == 0
    svg = page.locator("#tr-chart svg[role=img]")
    box = svg.bounding_box()
    # Anywhere near will do, and the pointer can be nowhere near the line up or down.
    page.mouse.move(box["x"] + box["width"] * 0.6, box["y"] + box["height"] - 40)
    tip = page.locator("#tr-chart .chart-tip")
    tip.evaluate(MOVED)
    assert tip.is_visible() and "bpm" in tip.inner_text()
    # On one line over the day it's from, clear of everything that's drawn and of the heading.
    dot, drawn, head = page.evaluate("""(() => { const box = (q) => document.querySelector(q).getBoundingClientRect();
      const d = box('#tr-chart .hover-dot'); return [(d.left + d.right) / 2, box('#tr-chart .line').top, box('.trend-head').bottom]; })()""")
    tipped = tip.bounding_box()
    assert tipped["y"] >= head - 1 and tipped["y"] + tipped["height"] <= drawn and tipped["height"] < 34
    assert tipped["x"] + tipped["width"] / 2 == pytest.approx(dot, abs=1.5)
    # At the very edge it stays inside the chart.
    page.mouse.move(box["x"] + box["width"] - 2, box["y"] + 60)
    tip.evaluate(MOVED)
    tipped = page.locator("#tr-chart .chart-tip").bounding_box()
    assert tipped["x"] >= box["x"] - 1 and tipped["x"] + tipped["width"] <= box["x"] + box["width"] + 1
    page.mouse.move(box["x"] - 200, box["y"])
    assert not tip.is_visible()
    # The keyboard reaches the same values.
    svg.focus()
    page.keyboard.press("ArrowRight")
    first = tip.inner_text()
    page.keyboard.press("ArrowRight")
    assert tip.is_visible() and tip.inner_text() != first
    page.keyboard.press("Escape")
    assert not tip.is_visible()
    assert session.errors == []


def test_medications_and_diagnoses_start_off_the_charts(session):
    page = session.open("#/trends?metric=resting_heart_rate")
    page.wait_for_selector("#tr-chart svg[role=img]")
    assert page.locator("#tr-chart .event").count() == 0
    assert page.evaluate("(() => { try { return localStorage.getItem('syntropy-trends-show-events') } catch { return 'x' } })()") in (None, "0")


def test_a_period_with_nothing_says_when_the_latest_reading_was(session):
    def nothing_recent(route):
        days = int(route.request.url.split("days=")[1].split("&")[0])
        if days >= 3650:
            return route.continue_()
        real = route.fetch().json()
        route.fulfill(json={**real, "points": [], "stats": {"count": 0, "mean": None, "min": None, "max": None, "latest": None}})
    session.ctx.route("**/api/biometrics/daily*", nothing_recent)
    page = session.open("#/trends/heart")
    page.locator("[data-action=pick]", has_text="Resting heart rate").first.click()
    page.wait_for_selector("#tr-nothing")
    assert "latest reading is from" in page.locator("#tr-nothing").inner_text()
    assert page.locator("#tr-chart").count() == 0 and page.locator(".stat-row").count() == 0
    page.locator("#tr-nothing [data-action=range]").click()
    page.wait_for_selector("#tr-chart svg")
    assert page.locator("#tr-nothing").count() == 0
    assert session.errors == []


def test_a_new_range_keeps_the_chart_on_screen_until_the_next_is_ready(session):
    page = session.open("#/trends?metric=resting_heart_rate")
    page.wait_for_selector("#tr-chart svg[role=img]")
    release = []
    page.route("**/api/biometrics/daily*", lambda route: release.append(route))
    page.locator('button[data-days="90"]').click()
    page.wait_for_selector("#tr-detail.refreshing")
    assert page.locator("#tr-detail .skeleton").count() == 0 and page.locator("#tr-chart svg[role=img]").count() == 1
    assert page.locator('button[data-days="90"]').get_attribute("class") == "active"
    for route in release:
        route.continue_()
    page.unroute("**/api/biometrics/daily*")
    page.wait_for_selector("#tr-detail:not(.refreshing)")


def test_opening_a_page_with_cards_doesnt_shift_them(moving):
    page = moving.open("#/prepare")
    page.evaluate("""() => {
      window.shifted = 0;
      new PerformanceObserver((list) => { for (const e of list.getEntries()) window.shifted += e.value; }).observe({ type: 'layout-shift' });
    }""")
    moving.open("#/overview")
    page.wait_for_selector("#dash")
    page.wait_for_timeout(500)
    assert page.evaluate("window.shifted") < 0.03


def test_removing_a_source_says_so_while_its_data_is_deleted(session):
    client = session.ctx.request
    url = session.server.url
    pid = client.get(f"{url}/api/profiles").json()["profiles"][0]["id"]
    code = client.post(f"{url}/api/devices/pairing-code", data={"profile_id": pid}, headers=CSRF, params={"profile": pid}).json()["code"]
    assert client.post(f"{url}/api/devices/pair", data={"code": code, "device_name": "Slow iPhone", "platform": "ios"}, headers=CSRF).ok
    page = session.open("#/sources")
    row = page.locator(".src-row", has_text="Slow iPhone").first
    row.locator('[data-action="menu"]').click()
    page.locator(".dropdown .menu-item", has_text="Remove").click()
    held = []
    page.route("**/api/connections/*?delete_data=true", lambda route: held.append(route))
    page.click(".modal [data-wipe]")
    page.wait_for_selector(".src-row.is-going")
    assert "Removing" in page.locator(".src-row.is-going .src-line").inner_text()
    assert held
    held[0].continue_()
    page.unroute("**/api/connections/*?delete_data=true")
    page.locator(".src-name", has_text="Slow iPhone").wait_for(state="detached")


def test_search_shows_records_as_you_type_and_the_keys_choose_one(session):
    page = session.open("#/overview")
    box = page.locator("#top-search input")
    box.click()
    box.type("gluc", delay=20)
    page.wait_for_selector(".search-results .search-row")
    assert "Glucose" in page.locator(".search-results").inner_text()
    assert "Search" not in page.title()      # still on the same page
    page.keyboard.press("ArrowDown")
    assert page.locator(".search-row.active").count() == 1
    page.keyboard.press("Enter")
    sync_api.expect(page.locator(".drawer")).to_contain_text("Glucose")
    page.keyboard.press("Escape")
    page.wait_for_selector(".drawer", state="detached")
    box.click()
    box.type("nothing like this", delay=5)
    page.wait_for_selector(".search-results:has-text('Nothing on record')")
    page.keyboard.press("Escape")
    page.wait_for_selector(".search-results", state="detached")
    assert box.input_value() == ""
    box.click()
    box.type("gluc", delay=20)
    page.wait_for_selector(".search-row")
    page.keyboard.press("Enter")
    page.wait_for_selector("#rec-list .list-item")
    assert "q=gluc" in page.url
    assert session.errors == []


@pytest.mark.parametrize("pick", [False, True])
def test_back_closes_asks_panel_on_a_phone_and_then_leaves_ask(browser, server, pick):
    s = Session(browser, server, width="phone")
    try:
        s.ctx.route("**/api/ai/config*", lambda route: route.fulfill(json={"configured": True, "provider": "anthropic", "model": "test", "options": []}))
        page = s.open("#/records")
        page.evaluate("location.hash = '#/ask'")
        page.wait_for_selector("#ask-side-close", state="attached")
        panel = lambda: page.evaluate("document.querySelector('[data-side]').dataset.side")
        page.get_by_role("button", name="Show conversations").click()
        page.wait_for_timeout(100)
        assert panel() == "open"
        if pick:
            page.locator("#ask-side-close").click()
        else:
            page.go_back()
        page.wait_for_timeout(200)
        assert panel() == "closed" and "#/ask" in page.url and page.evaluate("history.state?.askPanel") in (None, False)
        page.go_back()
        page.wait_for_selector(".content")
        page.wait_for_timeout(200)
        assert "#/records" in page.url
        assert s.errors == []
    finally:
        s.close()


@pytest.mark.parametrize("kind", ["good", "bad", ""])
def test_a_notification_goes_away_where_it_is(moving, kind):
    """It took on the full-screen sign-in cover's style for its last moments, and the whole window flashed its colour."""
    page = moving.open("#/overview")
    seen = page.evaluate("""async (kind) => {
      const { toast } = await appModule("ui.js");
      toast("Saved", kind);
      const el = document.querySelector("#toasts .toast");
      await Promise.all(el.getAnimations().map((a) => a.finished));
      await new Promise((done) => setTimeout(done, 100));       // it has arrived, and the page has been told so
      const size = () => [el.offsetWidth, el.offsetHeight];
      const before = size(), after = [];
      el.click();
      while (el.isConnected) { after.push(size()); await new Promise(requestAnimationFrame); }
      return { before, after };
    }""", kind)
    assert len(seen["after"]) > 2               # it faded, rather than vanishing
    assert all(size == seen["before"] for size in seen["after"])
    assert moving.errors == []


# ------------------------------------------------------------------ nothing moves that nobody moved
PLACES = ["overview", "ask", "trends/labs", "trends/sleep", "trends?metric=step_count", "timeline", "records", "journal", "workouts", "scans", "sources", "report", "settings/general",
          "settings/ai", "settings/security"]
# Every transition running in any frame that changes where something is or how big: the line at the top while a page loads is meant to move.
SLIDES = """() => {
  window.slid = [];
  const placing = /^(top|right|bottom|left|width|height|transform|translate|scale|margin|padding|border-.*radius)/;
  const look = () => {
    for (const a of document.getAnimations()) {
      const on = a.effect?.target;
      if (a.transitionProperty && placing.test(a.transitionProperty) && on && on.id !== 'route-progress') window.slid.push(`${on.id || on.className}${a.effect.pseudoElement || ''} ${a.transitionProperty}`);
    }
    requestAnimationFrame(look);
  };
  requestAnimationFrame(look);
}"""


def test_nothing_slides_into_place_as_a_page_opens(moving):
    """Overview's numbers came as separate boxes and slid together, each time they were drawn."""
    page = moving.open("#/overview")
    page.evaluate(SLIDES)
    slid = {}
    for where in [*PLACES, "overview"]:
        page.evaluate("(where) => { window.slid = []; location.hash = '#/' + where; }", where)
        page.wait_for_timeout(450)
        slid[where] = sorted(set(page.evaluate("window.slid")))
    assert {where: what for where, what in slid.items() if what} == {}


def test_with_less_motion_a_change_is_there_at_once(session):
    """Everything had a transition of a hundredth of a millisecond then: a frame of what it was. In Firefox each Back to Sources came a pixel higher."""
    page = session.open("#/sources")
    assert page.evaluate("""() => {
      const el = document.querySelector('#view h1');
      getComputedStyle(el).paddingTop;
      el.style.paddingTop = '9px';
      const seen = [getComputedStyle(el).paddingTop, el.getAnimations().length];
      el.style.paddingTop = '';
      return seen;
    }""") == ["9px", 0]


def test_the_numbers_part_when_editing_starts_and_join_when_it_ends(moving):
    page = moving.open("#/overview")
    side = "getComputedStyle(document.querySelector('.is-tile[data-join~=\"r\"] .dash-inner'), '::before').right"
    assert page.evaluate(side) == "-8px"
    page.evaluate(SLIDES)
    page.get_by_role("button", name="Edit").click()
    page.wait_for_function(f"() => {side} === '0px'")
    assert any("right" in x for x in page.evaluate("window.slid"))
    page.evaluate("window.slid = []")
    page.get_by_role("button", name="Done").click()
    page.wait_for_function(f"() => {side} === '-8px'")
    assert any("right" in x for x in page.evaluate("window.slid"))


# ------------------------------------------------------------------ a button at work
def look_of(button):
    """Once its color has stopped changing."""
    button.evaluate("(b) => Promise.allSettled(b.getAnimations().filter((a) => a.transitionProperty !== 'opacity').map((a) => a.finished))")
    return button.evaluate("(b) => { const s = getComputedStyle(b); return [s.backgroundColor, s.color, Number(s.opacity)]; }")


def test_a_button_at_work_keeps_its_look_and_the_keyboard(moving):
    """Under the pointer it was gray on red while it saved, a quick save made it flash, and afterwards the keyboard was nowhere."""
    page = moving.open("#/journal")
    answers = []
    page.route("**/api/journal?**", lambda r: answers.append(r) if r.request.method == "POST" else r.continue_())
    page.locator("#jr-quick-note").fill("Slept well")
    page.locator(".jr-mood").first.click()
    save = page.locator("[data-action=save-checkin]")
    save.hover()
    before = look_of(save)
    save.click()
    page.wait_for_function("() => document.querySelector('[data-action=save-checkin]').getAttribute('aria-busy') === 'true'")
    assert look_of(save) == before and save.is_disabled()
    page.wait_for_function("() => Number(getComputedStyle(document.querySelector('[data-action=save-checkin]')).opacity) < .6")      # it is taking a while
    assert look_of(save)[:2] == before[:2]
    answers[0].fulfill(status=500, json={"detail": "It couldn't be saved."})
    page.wait_for_function("() => !document.querySelector('[data-action=save-checkin]').disabled")
    assert look_of(save) == before
    save.focus()
    page.keyboard.press("Enter")
    page.wait_for_function("() => document.querySelector('[data-action=save-checkin]').disabled")
    page.wait_for_timeout(50)
    answers[1].fulfill(status=500, json={"detail": "It couldn't be saved."})
    page.wait_for_function("() => !document.querySelector('[data-action=save-checkin]').disabled")
    assert page.evaluate("document.activeElement.dataset.action") == "save-checkin"


def test_a_list_of_readings_opens_without_its_date_picker(session):
    page = session.open("#/trends?metric=step_count")
    page.get_by_role("button", name="Readings", exact=True).click()
    page.wait_for_selector(".modal [data-until]")
    page.wait_for_timeout(200)
    assert page.evaluate("document.activeElement.className") == "modal"


@pytest.mark.parametrize("meanwhile, then", [
    ("(b) => b.replaceWith(b.cloneNode(true))", "Goal"),         # the page was drawn again under the dialog
    ("(b) => b.remove()", "page"),
])
def test_the_keyboard_has_a_place_after_a_dialog_whose_button_is_gone(session, meanwhile, then):
    page = session.open("#/trends?metric=step_count")
    button = page.locator('#view [data-action="goal"]')
    button.press("Enter")
    page.wait_for_selector(".overlay")
    button.evaluate(meanwhile)
    page.keyboard.press("Escape")
    page.wait_for_selector(".overlay", state="detached")
    at = page.evaluate("[document.activeElement.localName, document.activeElement.dataset.action ?? '']")
    assert at == (["button", "goal"] if then == "Goal" else ["h1", ""])
