"""Fixes from a review of the web app: what a page shows stays true while it loads, and when something fails."""
from __future__ import annotations

import json
import os
import re
from datetime import date, timedelta
from urllib.parse import parse_qs, urlsplit

import pytest

from tests.e2e.conftest import Session, seed
from tests.e2e.test_ask_browser import Model
from tests.test_data import EXPORT_XML

# Holds back the answers to chosen addresses for a while: window.__slow is a list of [part of the address, milliseconds].
SLOW = """(() => { const orig = window.fetch; window.__slow = window.__slow || [];
  window.fetch = async (u, o) => { const s = String(u); const hit = window.__slow.find(([p]) => s.includes(p));
    if (hit) await new Promise((r) => setTimeout(r, hit[1])); return orig(u, o); }; })()"""


@pytest.fixture
def two_people(fresh_server):
    """Alex, with a recent out-of-range result (an alert in the bell), and Sam, with nothing."""
    c = seed(fresh_server, simulated=False)
    alex = c.get("/api/profiles").json()["profiles"][0]["id"]
    recent = (date.today() - timedelta(days=3)).isoformat()
    r = c.post("/api/labs", json={"collected": recent, "results": [{"test": "Potassium", "value": 6.4, "unit": "mmol/L", "ref_low": 3.5, "ref_high": 5.1}]})
    assert r.status_code == 200, r.text
    sam = c.post("/api/profiles", json={"name": "Sam", "relationship": "child"}).json()["id"]
    c.close()
    return fresh_server, alex, sam


def _switch_to(page, profile_id):
    page.click("#profile-btn")
    page.click(f".popover [data-profile='{profile_id}']")


def _bell(page):
    """What the bell's panel lists."""
    page.wait_for_selector(".popover", state="detached")
    page.click(".topbar .alerts-btn")
    panel = page.locator(".popover[aria-label=Alerts] .popover-body")
    text = panel.inner_text()
    page.keyboard.press("Escape")
    return text


def test_nobodys_records_are_on_screen_under_someone_elses_name(browser, two_people):
    """The name changes at once, so what's under it goes at once too, however long the other person's page takes."""
    server, alex, sam = two_people
    s = Session(browser, server)
    page = s.page
    page.add_init_script(SLOW)
    s.open("#/records")
    page.get_by_text("Potassium").first.wait_for()
    page.evaluate(f"() => window.__slow.push(['{sam}', 1500])")
    # Looked at in every frame: whose name is above, and whether Alex's result is there to be seen.
    page.evaluate("""() => { window.__both = 0; const look = () => {
      const name = document.querySelector('#profile-btn')?.textContent || '';
      const there = [...document.querySelectorAll('#view *')].some((n) => n.childElementCount === 0 && n.textContent.includes('Potassium') && n.checkVisibility({ opacityProperty: true }));
      if (name.includes('Sam') && there) window.__both += 1;
      window.__frame = requestAnimationFrame(look); }; look(); }""")
    _switch_to(page, sam)
    page.wait_for_selector("#view .skeleton")       # and that it's on its way is seen before long
    page.wait_for_selector("#view:not([aria-busy])")
    assert "Potassium" not in page.inner_text("#view") and page.locator("#view").is_visible()
    assert page.evaluate("window.__both") == 0
    _switch_to(page, alex)
    page.get_by_text("Potassium").first.wait_for()
    assert s.errors == []
    s.close()


def test_switching_person_empties_the_bell_until_theirs_have_loaded(browser, two_people):
    server, alex, sam = two_people
    s = Session(browser, server)
    page = s.page
    page.add_init_script(SLOW)
    s.open("#/overview")
    page.wait_for_selector(".topbar .alerts-btn .count-badge:not([hidden])")
    assert "Potassium" in _bell(page)
    s.settle()
    page.evaluate(f"() => window.__slow.push(['/api/summary?profile={sam}', 3000])")
    seen: list[str] = []
    page.on("request", lambda r: seen.append(r.url) if r.method == "POST" and "/alerts" in r.url else None)
    _switch_to(page, sam)
    assert page.locator(".topbar .alerts-btn .count-badge").is_hidden()
    assert "Potassium" not in _bell(page)
    page.wait_for_selector("#view:not([aria-busy])")
    s.settle()
    assert "Potassium" not in _bell(page)
    # Opening the bell marks what's in it seen: never Alex's alerts, for Sam.
    assert not [u for u in seen if alex in u]
    _switch_to(page, alex)
    page.wait_for_selector("#view:not([aria-busy])")
    s.settle()
    assert "Potassium" in _bell(page)
    assert s.errors == []
    s.close()


def test_a_page_still_loading_for_the_last_person_leaves_the_bell_alone(browser, two_people):
    server, alex, sam = two_people
    s = Session(browser, server)
    page = s.page
    # Alex's Overview takes a while: Sam is chosen before it's done, and it finishes afterwards.
    page.add_init_script(f"window.__slow = [['/api/new-records?profile={alex}', 2500]];")
    page.add_init_script(SLOW)
    page.goto(f"{server.url}/#/overview")
    page.wait_for_selector("#profile-btn .avatar")
    _switch_to(page, sam)
    page.wait_for_timeout(3500)
    s.settle()
    assert "Sam" in page.inner_text("#profile-btn")
    assert page.locator(".topbar .alerts-btn .count-badge").is_hidden()
    assert "Potassium" not in _bell(page)
    assert s.errors == []
    s.close()


def test_alerts_that_cant_be_loaded_arent_left_from_before(browser, two_people):
    server, alex, sam = two_people
    s = Session(browser, server)
    page = s.page
    s.open("#/timeline")
    page.wait_for_selector(".topbar .alerts-btn .count-badge:not([hidden])")
    # Every page but the Overview asks for the alerts itself; this time the server can't answer.
    s.ctx.route(f"**/api/summary?profile={sam}*", lambda route: route.fulfill(status=500, body="{}"))
    _switch_to(page, sam)
    page.wait_for_selector("#view:not([aria-busy])")
    s.settle()
    assert "Potassium" not in _bell(page)
    s.close()


def test_a_record_files_warnings_stay_on_the_page(browser, fresh_server, tmp_path):
    c = seed(fresh_server, simulated=False)
    alex = c.get("/api/profiles").json()["profiles"][0]["id"]
    assert c.patch(f"/api/profiles/{alex}", json={"birth_date": "1980-01-01"}).status_code == 200
    c.close()
    # Someone else's record: the import says so, after the list has been drawn again with the new file in it.
    bundle = {"resourceType": "Bundle", "type": "collection", "entry": [
        {"resource": {"resourceType": "Patient", "id": "p1", "name": [{"given": ["Zed"], "family": "Other"}], "birthDate": "1990-05-05"}},
        {"resource": {"resourceType": "Condition", "id": "c1", "subject": {"reference": "Patient/p1"}, "code": {"text": "Asthma"},
                      "clinicalStatus": {"coding": [{"code": "active"}]}, "recordedDate": "2024-01-01"}}]}
    f = tmp_path / "other-person.json"
    f.write_text(json.dumps(bundle))
    s = Session(browser, fresh_server)
    page = s.open("#/sources")
    with page.expect_response(lambda r: "/api/imports/file" in r.url) as answer:
        page.set_input_files("#imp-file", str(f))
    assert answer.value.json()["warnings"]
    page.locator("#imp-status .src-problem").first.wait_for()
    assert "something to check" in page.inner_text("#imp-status")
    s.close()


def test_an_apple_health_imports_progress_shows_while_the_list_is_drawn_again(browser, server, tmp_path):
    s = Session(browser, server)
    page = s.page
    # A source syncing: the list is drawn again every second and a half while the import runs.
    def syncing(route):
        res = route.fetch()
        body = res.json()
        for c in body.get("connections", []):
            c["syncing"] = True
        route.fulfill(response=res, json=body)
    polls = {"n": 0}
    def running(route):
        if route.request.method != "GET" or polls["n"] >= 6:
            return route.fallback()
        polls["n"] += 1
        route.fulfill(json={"id": route.request.url.rsplit("/", 1)[-1], "status": "running", "processed": 100 * polls["n"]})
    page.route("**/api/connections?*", syncing)
    page.route(re.compile(r".*/api/imports/[^/?]+$"), running)
    page = s.open("#/sources")
    f = tmp_path / "export.xml"
    f.write_text(EXPORT_XML)
    page.set_input_files("#imp-file", str(f))
    page.wait_for_function("() => /processed/.test(document.querySelector('#imp-status')?.textContent)")
    page.wait_for_function("() => /[3-6]00 samples processed/.test(document.querySelector('#imp-status')?.textContent)")
    page.wait_for_function("() => /Imported/.test(document.querySelector('#imp-status')?.textContent)", timeout=20000)
    page.unroute_all(behavior="wait")       # the list may be on its way again: closing under it fails whichever test is next
    s.close()


def test_ask_reads_an_answer_out_once_when_its_written(browser, fresh_server):
    model = Model()
    c = seed(fresh_server, simulated=False)
    assert c.put("/api/ai/config", json={"provider": "local", "base_url": model.url, "model": "m"}).status_code == 200
    c.close()
    answer = " ".join(f"Sentence number {i} about your sleep and your heart rate." for i in range(40))
    model.script.append({"text": answer})
    # With motion: the answer is written out over many frames.
    s = Session(browser, fresh_server, reduced_motion="no-preference")
    page = s.open("#/ask?new=1")
    page.wait_for_selector("#chat-text")
    # Nothing the conversation draws is read out as it's drawn: neither each frame of an answer nor a whole thread opened.
    assert not page.evaluate("!!document.querySelector('#chat-log').closest('[aria-live], [role=status], [role=log], [role=alert]')")
    page.evaluate("""() => { window.__said = []; window.__busy = [];
      const status = document.querySelector('#ask-said');
      new MutationObserver(() => { if (status.textContent.trim()) window.__said.push(status.textContent); })
        .observe(status, { childList: true, characterData: true, subtree: true });
      new MutationObserver(() => { for (const n of document.querySelectorAll('.msg-ai.streaming')) window.__busy.push(n.getAttribute('aria-busy')); })
        .observe(document.querySelector('#chat-log'), { childList: true, characterData: true, subtree: true }); }""")
    page.fill("#chat-text", "How did I sleep?")
    page.press("#chat-text", "Enter")
    page.wait_for_function("() => window.__said.length > 0", timeout=20000)
    busy = page.evaluate("window.__busy")
    assert len(busy) > 5 and set(busy) == {"true"}, busy[:10]
    assert page.locator(".msg-ai[aria-busy]").count() == 0
    said = page.evaluate("window.__said")
    assert len(said) == 1 and "Sentence number 39" in said[0], said
    assert page.get_attribute("#ask-said", "role") == "status"
    # Opening it again draws the whole thread: nothing more is read out.
    page.wait_for_url("**#/ask?chat=*")      # once it's saved, which a slow machine does after the answer has been read out
    chat = page.url.split("#", 1)[1]
    page.click("#ask-new")
    page.evaluate("(h) => { location.hash = h; }", f"#{chat}")
    page.wait_for_selector(".msg-ai")
    page.wait_for_timeout(300)
    assert page.evaluate("window.__said.length") == 1
    assert s.errors == []
    s.close()


def test_the_health_system_search_says_what_it_found_without_moving_focus(browser, server):
    """The count under the search box is drawn again with every answer, where a screen reader in the box never comes
    across it (issue 79). The directory's answers are made up, so the vendors' lists can change under this."""
    def answer(route):
        asked = parse_qs(urlsplit(route.request.url).query)
        if asked["q"] == ["unknown"]:
            return route.fulfill(json={"total": 0, "results": [], "states": {}})
        total = 22 if asked.get("state") == ["CA"] else 33
        rows = [{"id": f"example-{n}", "name": f"Example Clinic {n}", "platform": "epic", "location": "Fresno, CA", "available": True}
                for n in range(min(total, int(asked["limit"][0])))]
        route.fulfill(json={"total": total, "results": rows, "states": {"CA": 22, "NY": 11}})

    s = Session(browser, server)
    page = s.open("#/sources")
    page.route(re.compile(r".*/api/directory\?.*"), answer)
    page.locator("[data-action=add-ehr]").first.click()
    page.wait_for_selector("#dir-q")
    # There before anything is searched for: a status added along with its first words isn't read out.
    assert page.get_attribute("#dir-said", "role") == "status" and page.inner_text("#dir-said") == ""
    assert page.get_attribute("#dir-q", "aria-label")
    page.evaluate("""() => { window.__said = [];
      const status = document.querySelector('#dir-said');
      new MutationObserver(() => window.__said.push(status.textContent))
        .observe(status, { childList: true, characterData: true, subtree: true }); }""")
    focused = "document.activeElement.id"

    page.locator("#dir-q").fill("clinic")
    page.wait_for_function("() => window.__said.at(-1) === '33 matches.'")
    assert page.evaluate(focused) == "dir-q"
    assert page.inner_text("#dir-count") == "33 matches"           # and still there to see

    page.locator("#dir-state").focus()
    page.locator("#dir-state").select_option("CA")
    page.wait_for_function("() => window.__said.at(-1) === '22 matches.'")
    assert page.evaluate(focused) == "dir-state"

    page.locator("#dir-q").fill("unknown")
    page.wait_for_function("""() => window.__said.at(-1) === 'No matches for “unknown”.'""")
    assert page.evaluate(focused) == "dir-q"

    page.locator("#dir-q").fill("")
    page.wait_for_function("() => window.__said.at(-1) === ''")         # the popular ones again: nothing found to speak of
    assert not s.errors, s.errors
    s.close()


def test_connecting_a_health_system_never_moves_the_window(browser, server):
    """It opened small and snapped to size once the list had come. It's one size from its first frame, through a search, a
    health system and back, where the search is as it was."""
    s = Session(browser, server)
    page = s.open("#/sources")
    page.route("**/api/directory/featured", lambda route: (page.wait_for_timeout(300), route.continue_()))
    page.evaluate("""() => { window.__sizes = new Set();
      const look = () => { const m = document.querySelector('.dir-modal'); if (m) window.__sizes.add([m.offsetWidth, m.offsetHeight].join()); requestAnimationFrame(look); }; look(); }""")
    page.locator("[data-action=add-ehr]").first.click()
    page.locator("#dir-q").fill("mayo clinic")
    page.locator(".inst").first.click()
    page.locator(".dir-step h2").wait_for()
    page.locator("[data-action=back]").click()
    page.locator(".inst").first.wait_for()
    assert page.input_value("#dir-q") == "mayo clinic" and page.evaluate("document.activeElement.id") == "dir-q"
    page.locator("[data-action=records]").click()
    page.locator("#rr-letter").wait_for()
    assert page.input_value("#rr-facility") == "mayo clinic"
    assert len(page.evaluate("[...window.__sizes]")) == 1
    assert s.errors == []
    s.close()


def test_the_popular_list_has_each_one_once_and_back_keeps_what_was_typed(browser, server):
    s = Session(browser, server)
    one = lambda i, name: {"id": i, "name": name, "platform": "epic", "platform_label": "Epic", "portal": "MyChart", "available": True, "mode": "live"}  # noqa: E731
    athena = one("athenahealth", "athenahealth")
    s.page.route("**/api/directory/featured", lambda route: route.fulfill(json={"results": [one("a", "Example Health"), athena], "total": 2, "athena": athena}))
    s.page.route(re.compile(r".*/api/directory\?.*"), lambda route: route.fulfill(json={"results": [one("b", "Lakeside Clinic")], "total": 1, "states": {}}))
    page = s.open("#/sources")
    page.locator("[data-action=add-ehr]").first.click()
    page.locator(".inst").first.wait_for()
    assert page.locator(".inst-name").all_inner_texts() == ["Example Health", "athenahealth"]
    # Chosen from the list before the search has begun: going back is to the search.
    page.evaluate("""() => { const q = document.querySelector('#dir-q'); q.value = 'lakeside'; q.dispatchEvent(new Event('input', { bubbles: true }));
      document.querySelector('.inst').click(); }""")
    page.locator(".dir-step h2").wait_for()
    page.locator("[data-action=back]").click()
    page.locator(".inst-name", has_text="Lakeside Clinic").wait_for()
    assert page.input_value("#dir-q") == "lakeside" and page.locator(".inst-name").count() == 1
    assert s.errors == []
    s.close()


def test_back_shows_the_state_that_was_chosen_even_before_its_answer_came(browser, server):
    s = Session(browser, server)
    one = lambda name: {"id": name, "name": name, "platform": "epic", "platform_label": "Epic", "portal": "MyChart", "available": True, "mode": "live"}  # noqa: E731
    waiting = []

    def answer(route, held=True):
        texas = "state=TX" in route.request.url
        if texas and held:
            return waiting.append(route)
        route.fulfill(json={"results": [one("Austin Clinic")] if texas else [one("Salem Clinic"), one("Austin Clinic")], "total": 1 if texas else 2, "states": {"OR": 1, "TX": 1}})
    s.page.route(re.compile(r".*/api/directory\?.*"), answer)
    page = s.open("#/sources")
    page.locator("[data-action=add-ehr]").first.click()
    page.locator("#dir-q").fill("clinic")
    page.locator("#dir-state").select_option("TX")
    page.locator(".inst", has_text="Salem").click()
    page.locator(".dir-step h2").wait_for()
    page.locator("[data-action=back]").click()
    page.wait_for_timeout(100)
    for route in waiting:
        answer(route, held=False)
    page.wait_for_function("() => document.querySelectorAll('.inst').length === 1")
    assert page.locator("#dir-state").input_value() == "TX" and page.locator(".inst-name").inner_text() == "Austin Clinic"
    assert s.errors == []
    s.close()


def test_a_window_whose_contents_are_coming_opens_at_its_own_size(browser, server):
    """Add to Overview (and others) opened as a small box and grew once its list had come."""
    s = Session(browser, server)
    page = s.open("#/sources")
    page.evaluate("""async () => { const { modal, loading, html } = await appModule('ui.js');
      window.__sizes = new Set();
      const look = () => { const m = document.querySelector('.modal'); if (m && getComputedStyle(m).opacity > 0) window.__sizes.add(m.offsetHeight); requestAnimationFrame(look); }; look();
      window.__m = modal({ title: 'Test', body: loading(2) });
      setTimeout(() => window.__m.setBody(html`<input id="first"><div style="height:380px"></div>`), 120); }""")
    page.locator("#first").wait_for()
    page.wait_for_function("() => document.activeElement.id === 'first'")
    page.wait_for_timeout(300)
    assert len(page.evaluate("[...window.__sizes]")) == 1
    # One that takes long shows that it's coming.
    page.evaluate("""async () => { const { modal, loading } = await appModule('ui.js'); window.__m.close(); window.__late = modal({ title: 'Late', body: loading(2) }); }""")
    page.locator(".modal .skeleton").first.wait_for(timeout=3000)
    assert s.errors == []
    s.close()


def test_settings_ai_keeps_ask_and_other_apps_apart_and_adds_an_ai_from_one_dialog(browser, fresh_server):
    seed(fresh_server, simulated=False).close()
    s = Session(browser, fresh_server)
    page = s.open("#/settings/ai")
    # Two parts: the AI that answers in Ask, and other AI apps reading the records.
    parts = page.locator("#set-body .set-group")
    assert parts.first.locator("h3").inner_text() == "Ask"
    assert parts.last.locator("h3").inner_text() == "Other AI apps"
    assert parts.last.locator("[data-action=connect-app]").count() == 1 and page.locator("[data-action=connect-app]").count() == 1
    # Nothing to scroll past: the ways to add an AI are behind one button, each saying what choosing it means.
    assert page.locator(".ai-tile").count() == 0
    page.locator("[data-action=add-ai]").first.click()
    kinds = page.locator(".modal .ai-kind")
    assert [k.locator("h3").first.inner_text() for k in kinds.all()][0] == "A model on your own computer"
    assert "Your own API key" in kinds.last.inner_text() and "Pay for what you use" in kinds.last.inner_text()
    assert "Questions stay on your network when the model runs there" in kinds.first.inner_text()
    # Choosing one closes the list and opens that AI's own dialog.
    page.locator(".modal [data-action=connect-key][data-id=anthropic]").click()
    page.wait_for_selector(".ai-connect-modal #ai-key")
    page.wait_for_selector(".modal .ai-kind", state="detached")
    assert page.locator(".ai-connect-head h2").inner_text() == "Connect Anthropic"
    assert not s.errors, s.errors
    s.close()


def test_only_a_model_known_to_run_at_home_is_said_to_stay_there(browser, fresh_server):
    """A gateway such as LiteLLM answers at home for models that run anywhere. It's asked about once, in words that are true
    of a real model at home as well."""
    model = Model()
    seed(fresh_server, simulated=False).close()
    s = Session(browser, fresh_server)
    page = s.open("#/settings/ai")
    page.locator("[data-action=add-ai]").first.click()
    assert "Nothing leaves" not in page.locator(".ai-kinds").inner_text()
    page.locator(".modal [data-action=connect-local][data-id='']").click()
    lead = page.locator(".ai-connect-head p")

    def look():
        if not page.locator("#local-url").is_visible():
            page.click(".ai-connect-modal summary")
        page.fill("#local-url", model.url)
        page.click(".modal [data-check]")
        page.wait_for_function("() => /: 2 models/.test(document.querySelector('#local-status')?.textContent)")
    look()
    assert lead.inner_text().endswith("Nothing leaves your network.")
    model.owner = "openai"
    look()
    assert lead.inner_text() == f"Your questions and the records Ask looks up go to Model server ({model.host})."

    page.click(".modal [data-connect]:not([disabled])")
    page.wait_for_selector(f".modal:has-text('Send your questions to Model server ({model.host})?')")
    asked = page.locator(".modal", has=page.locator("[data-yes]")).inner_text()
    assert "If it passes them on to a company" in asked and "or a summary of the record" in " ".join(asked.split())
    if os.environ.get("E2E_SCREENSHOTS"):
        s.settle()
        page.screenshot(path=os.path.join(os.environ["E2E_SCREENSHOTS"], "ai-gateway-asked.png"))
    page.click("button:has-text('I understand')")
    page.wait_for_selector(".ai-default .set-hint:has-text('Model server')")
    assert page.inner_text(".ai-default .set-hint").startswith(f"Questions and the records it looks up go to Model server ({model.host}).")
    assert page.locator(".ai-conn .tag").all_inner_texts() == ["Default"] and "Nothing leaves" not in page.inner_text("body")

    page = s.open("#/ask?new=1")
    page.wait_for_selector("#chat-text")
    assert page.inner_text("#ask-privacy") == f"Your questions and what it looks up go to Model server ({model.host})."
    page.fill("#chat-text", "How did I sleep?")
    page.press("#chat-text", "Enter")
    page.wait_for_selector(".msg-ai .msg-body:has-text('Fine.')")       # and nothing was asked again
    assert not [e for e in s.errors if "400" not in e], s.errors        # the stand-in for a model fails the check that follows connecting
    s.close()


def test_the_pairing_qr_code_fits_its_box(browser, fresh_server):
    seed(fresh_server, simulated=False).close()
    s = Session(browser, fresh_server)
    page = s.open("#/settings/ai")
    # The code a phone scans, drawn the way the pairing dialog draws it: all of it inside the box, however long the link.
    qr = page.evaluate("""async () => (await (await fetch('/api/devices/pairing-code', {method: 'POST', headers:
        {'Content-Type': 'application/json', 'X-Requested-With': 'syntropy'}, body: '{}'})).json()).qr""")
    box = page.evaluate("""(qr) => { const d = document.createElement('div'); d.className = 'pair-qr'; d.innerHTML = qr;
        document.body.appendChild(d); const b = d.getBoundingClientRect();
        const drawn = [...d.querySelectorAll('svg path')].map((p) => p.getBoundingClientRect());
        return {side: b.width, tall: b.height, right: Math.max(...drawn.map((r) => r.right)) - b.left,
                bottom: Math.max(...drawn.map((r) => r.bottom)) - b.top}; }""", qr)
    assert 0 < box["side"] <= 240 and abs(box["tall"] - box["side"]) < 1, box
    assert box["right"] <= box["side"] + 0.5 and box["bottom"] <= box["tall"] + 0.5, box       # nothing drawn past the box's edges
    s.close()


def _token_dialog(page):
    page.click("[data-action=connect-app]")
    page.locator(".ai-app", has_text="Cursor").click()
    return page.locator("#tok-profile")


def test_an_ai_apps_access_starts_at_the_one_person_and_everyone_says_it_includes_people_added_later(browser, fresh_server):
    c = seed(fresh_server, simulated=False)
    alex = c.get("/api/profiles").json()["profiles"][0]["id"]
    s = Session(browser, fresh_server)
    page = s.open("#/settings/ai")
    who = _token_dialog(page)
    assert who.input_value() == alex
    assert who.locator("option:checked").inner_text() == "Only Alex's records"
    everyone = who.locator("option[value='']").inner_text()
    assert "including people added later" in everyone and "Your records" not in everyone
    with page.expect_request(lambda r: r.url.endswith("/api/agents/tokens") and r.method == "POST") as sent:
        page.click("[data-step=create]")
    assert sent.value.post_data_json["profile_id"] == alex
    page.keyboard.press("Escape")
    # With two people, the one open is chosen; "everyone" still says what it means.
    sam = c.post("/api/profiles", json={"name": "Sam", "relationship": "child"}).json()["id"]
    page.evaluate(f"localStorage.setItem('syntropy-profile', '{sam}')")
    page.reload()
    page = s.open("#/settings/ai")
    who = _token_dialog(page)
    assert who.input_value() == sam
    assert "including people added later" in who.locator("option[value='']").inner_text()
    c.close()
    s.close()


def test_a_visit_question_that_couldnt_be_saved_stays_in_the_box_to_try_again(browser, fresh_server):
    c = seed(fresh_server, simulated=False)
    alex = c.get("/api/profiles").json()["profiles"][0]["id"]
    s = Session(browser, fresh_server)
    page = s.open("#/prepare")
    failing = lambda route: route.fulfill(status=500, json={"detail": "The disk is full."}) if route.request.method == "PUT" else route.fallback()
    page.route("**/api/report/preferences", failing)
    page.fill("#prep-question", "Should I keep taking the iron?")
    page.click("#prep-form button[type=submit]")
    page.locator(".toast", has_text="Couldn't save").wait_for()
    assert page.input_value("#prep-question") == "Should I keep taking the iron?"
    assert page.locator("#prep-questions li").count() == 0
    page.unroute("**/api/report/preferences")
    page.click("#prep-form button[type=submit]")
    page.locator("#prep-questions li", has_text="iron").wait_for()
    assert page.input_value("#prep-question") == ""
    assert c.get("/api/report/preferences", params={"profile": alex}).json()["questions"] == ["Should I keep taking the iron?"]
    # Taking one off that can't be saved leaves it on the list too.
    page.route("**/api/report/preferences", failing)
    page.click("[data-remove-question='0']")
    page.locator(".toast", has_text="Couldn't save").last.wait_for()
    page.wait_for_timeout(200)
    assert page.locator("#prep-questions li", has_text="iron").count() == 1
    c.close()
    s.close()


def test_a_missing_backup_is_mentioned_once_and_stays_dismissed(browser, two_people):
    """It's about the server, so it's with the owner's own alerts and isn't said again for each person looked after."""
    server, _, sam = two_people
    s = Session(browser, server)

    def never_backed_up(route):
        answer = route.fetch()
        route.fulfill(response=answer, json={**answer.json(), "never_backed_up": True})

    s.ctx.route("**/api/status", never_backed_up)
    page = s.open("#/overview")
    page.wait_for_selector(".topbar .alerts-btn .count-badge:not([hidden])")
    page.click(".topbar .alerts-btn")
    item = page.locator(".alert-item", has_text="No backup yet")
    item.locator("a").click()
    page.wait_for_function("""() => { const r = document.querySelector('[data-action=backup]')?.getBoundingClientRect();
                                      return r && r.top >= 0 && r.bottom <= innerHeight; }""")
    page.click(".topbar .alerts-btn")
    item.locator("[data-dismiss]").click()
    item.wait_for(state="detached")
    page.keyboard.press("Escape")
    s.settle()
    page.reload()
    page.wait_for_selector("#view:not([aria-busy])")
    s.settle()
    left = _bell(page)
    assert "Potassium" in left and "No backup yet" not in left
    _switch_to(page, sam)
    s.settle()
    assert "No backup yet" not in _bell(page)
    assert s.errors == []
    s.close()


def test_your_people_doesnt_say_nothing_is_new_before_it_has_counted(browser, server):
    s = Session(browser, server)

    def answer(route):
        res = route.fetch()
        route.fulfill(response=res, json={"people": [{**p, "new_records": None, "new_since": None} for p in res.json()["people"]]})
    s.page.route("**/api/profiles/at-a-glance*", answer)
    said = s.open("#/people").locator("#people-list").inner_text()
    assert "Alex" in said and "Nothing new" not in said and "null" not in said
    s.close()
