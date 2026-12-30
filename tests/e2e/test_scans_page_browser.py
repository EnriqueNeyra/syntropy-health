"""A scan's own page and what's done with it, used in the browser: how it opens, going through its pictures, its report, its
bookmarks, what's said before its picture goes to an AI, and whose it is."""
from __future__ import annotations

import time

import pytest

from tests import dicom_phantom as phantom
from tests.e2e.conftest import PASSWORD, Session, seed
from tests.e2e.test_scans_browser import BRIGHT, _choices
from tests.e2e.test_sources_settings import _until
from tests.local_ai import LocalAI
from tests.test_scans import _records_in, _report

# At every frame from now on, in window.__seen: whether there's a picture to look at, the series' small one or the slice.
WATCH = f"""() => {{ const bright = {BRIGHT}; window.__seen = [];
  const look = () => {{ const held = document.querySelector('.scan-held');
    if (document.querySelector('.scan-canvas')) window.__seen.push(Boolean(held && !held.hidden && held.naturalWidth) || bright() > 1);
    requestAnimationFrame(look); }}; look(); }}"""
# Where the middle of what's on screen lies, in pixels, and how bright it all is.
MIDDLE = """() => { const c = document.querySelector('.scan-canvas'), d = c.getContext('2d').getImageData(0, 0, c.width, c.height).data;
  let sum = 0, across = 0, down = 0;
  for (let i = 0; i < d.length; i += 4) { const p = i / 4; sum += d[i]; across += d[i] * (p % c.width); down += d[i] * Math.floor(p / c.width); }
  return [across / sum, down / sum, sum / (c.width * c.height)]; }"""


def _add(c, data: bytes, name: str = "scans.zip") -> list[dict]:
    r = c.post("/api/imports/imaging", files={"file": (name, data, "application/zip")})
    assert r.status_code == 200, r.text
    for _ in range(1200):
        job = c.get(f"/api/imports/{r.json()['job_id']}").json()
        if job["status"] not in ("queued", "running"):
            break
        time.sleep(0.05)
    assert job["status"] == "completed", job
    return job["result"]["studies"]


@pytest.fixture(scope="module")
def scans(server):
    """A head CT with a sharpened copy and the radiologist's report in its files, a chest CT, a survey of X-rays, a back MRI
    nothing here can draw, and a volume large enough to have a small copy."""
    head, chest = phantom.study("CT HEAD WO CONTRAST", "20240311", "A-1"), phantom.study("CT CHEST", "20240312", "A-2")
    survey, back = phantom.study("XR SURVEY", "20240313", "A-3"), phantom.study("MRI LUMBAR SPINE", "20240314", "A-4")
    views = [("W Chest A.P.", "CHEST"), ("W Skull Lat.", "SKULL"), ("X Knee A.P.", "KNEE"), ("T Pelvis A.P.", "PELVIS")]
    c = server.client()
    assert c.post("/api/auth/login", json={"password": PASSWORD}).status_code == 200
    _add(c, phantom.disc(phantom.ct_series(head, 2, "AXIAL SOFT", slices=48), phantom.ct_series(head, 3, "AXIAL BONE", kernel="BONE", slices=48), phantom.text_report(head),
                         phantom.ct_series(chest, 2, "AXIAL", slices=48), phantom.undrawable(phantom.mr_series(back, 3, "SAG T2 TSE")),
                         *[phantom.xray(survey, k, view, body=body) for k, (view, body) in enumerate(views, 1)]))
    large = _add(c, phantom.folder_zip({"large.nii.gz": phantom.nifti(phantom.egg(200, 260))}))
    found = {{"2024-03-11": "head", "2024-03-12": "chest", "2024-03-13": "survey", "2024-03-14": "undrawn"}.get(s["date"], "large"): s["id"]
             for s in c.get("/api/scans").json()["studies"]}
    assert found["large"] == large[0]["id"] and len(found) == 5
    c.close()
    return found


@pytest.fixture
def open_scan(browser, server, scans):
    sessions = []

    def go(which: str, *, wait: bool = True, before=None, **context) -> Session:
        s = Session(browser, server, **context)
        sessions.append(s)
        if before:                                             # its files are held back: the network doesn't come to rest
            before(s.page)
            s.page.goto(f"{server.url}/#/scans/{scans[which]}")
        else:
            s.open(f"#/scans/{scans[which]}")
        if wait:
            s.page.wait_for_function(f"() => ({BRIGHT})() > 1")
            assert s.page.get_by_text("For viewing, not diagnosis").is_visible()        # whatever is open, at every width
        return s
    yield go
    for s in sessions:
        errors = s.errors
        s.close()
        assert not errors


def _count(page) -> str:
    return page.locator(".scan-count").inner_text()


def test_a_large_scan_is_there_at_once_and_sharpened_where_it_is(open_scan):
    """Its small picture, then its small copy, then the whole of it: with nothing black between them, and nothing moved."""
    whole, small = [], []

    def before(page):
        page.route("**/volume?level=phone", lambda route: small.append(route))
        page.route("**/volume?level=full", lambda route: whole.append(route))
        page.add_init_script(f"addEventListener('DOMContentLoaded', () => ({WATCH})())")
    page = open_scan("large", wait=False, before=before).page
    page.wait_for_function("() => window.__seen.some(Boolean)")
    _until(page, lambda: small)
    page.wait_for_selector(".scan-line")                       # how far it has come is a line, over the picture
    small[0].continue_()
    page.wait_for_function(f"() => ({BRIGHT})() > 1")
    _until(page, lambda: whole)
    page.wait_for_selector(".scan-held", state="hidden")
    page.keyboard.press("ArrowDown")                           # it can be used already
    page.wait_for_timeout(200)
    rough, where = page.evaluate(MIDDLE), _count(page)
    assert where.endswith("/ 200") and where != "101 / 200"
    page.wait_for_selector(".scan-line")
    whole[0].continue_()
    page.wait_for_selector(".scan-line", state="hidden")
    page.wait_for_timeout(100)
    fine = page.evaluate(MIDDLE)
    assert _count(page) == where
    assert abs(rough[0] - fine[0]) < 0.5 and abs(rough[1] - fine[1]) < 0.5 and abs(rough[2] - fine[2]) < 2, (rough, fine)
    seen = page.evaluate("() => window.__seen")
    assert all(seen[seen.index(True):])


def test_an_x_ray_s_pictures_are_gone_through_one_after_another(open_scan):
    """By key, with where in them it is, and the list keeps up."""
    page = open_scan("survey", has_touch=True, width="phone").page
    assert _count(page) == "1 / 4"
    page.keyboard.press("ArrowRight")
    _until(page, lambda: _count(page) == "2 / 4")
    page.keyboard.press("End")
    _until(page, lambda: _count(page) == "4 / 4")
    page.wait_for_function(f"() => ({BRIGHT})() > 1")


def test_an_x_ray_s_pictures_are_gone_through_by_swiping(browser, open_scan):
    if browser.browser_type.name != "chromium":
        pytest.skip("Only Chrome can be told to swipe")
    s = open_scan("survey", has_touch=True, width="phone")
    page = s.page
    page.keyboard.press("End")
    _until(page, lambda: _count(page) == "4 / 4")
    cdp = s.ctx.new_cdp_session(page)
    box = page.locator(".scan-canvas").bounding_box()

    def swipe(by: int) -> None:
        x, y = box["x"] + box["width"] / 2 - by / 2, box["y"] + box["height"] / 2
        cdp.send("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": [{"x": x, "y": y}]})
        for k in range(1, 6):
            cdp.send("Input.dispatchTouchEvent", {"type": "touchMove", "touchPoints": [{"x": x + by * k / 5, "y": y + k}]})
        cdp.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})
    swipe(140)
    _until(page, lambda: _count(page) == "3 / 4")
    swipe(-140)
    _until(page, lambda: _count(page) == "4 / 4")
    page.wait_for_function(f"() => ({BRIGHT})() > 1")

    page = open_scan("survey").page
    names = page.locator(".scan-series b").all_text_contents()
    assert names == ["Chest · Front view", "Head · Side view", "Knee · Front view", "Pelvis · Front view"]
    for k in (1, 2):
        page.keyboard.press("ArrowDown")
        _until(page, lambda: page.locator(".scan-series[aria-pressed=true] b").text_content() == names[k])
    page.locator(".scan-series").first.click()
    _until(page, lambda: _count(page) == "1 / 4")


def connected_again(s):
    """What was still being tried reaches the server, and the browser's own notes on what didn't aren't faults."""
    s.page.unroute_all(behavior="ignoreErrors")
    s.page.wait_for_load_state("networkidle")
    assert all("ERR_FAILED" in e for e in s.errors)
    s.errors.clear()


def test_a_picture_or_3d_that_never_reached_the_server_says_so(open_scan):
    """Not that the picture is broken, or that the scan has no 3D: both open once the server is back."""
    lost = "Can't reach Syntropy Health."
    s = open_scan("survey")
    s.page.route("**/*", lambda route: route.abort())
    s.page.keyboard.press("End")
    s.page.get_by_text(lost).first.wait_for()
    connected_again(s)

    s = open_scan("head")
    if "3D" not in _choices(s.page, "View"):
        pytest.skip("This browser has no WebGL 2")
    s.page.route("**/*", lambda route: route.abort())
    s.page.get_by_role("button", name="3D", exact=True).first.click()
    s.page.get_by_text(lost).first.wait_for()
    connected_again(s)


def test_two_taps_on_a_slice_zoom_in_and_two_more_zoom_out(open_scan):
    """An iPhone's web view says nothing of a double click, and an Android phone says it as well as the taps."""
    page = open_scan("head", has_touch=True, width="phone").page
    at = page.locator(".scan-canvas").bounding_box()
    middle = at["x"] + at["width"] / 2, at["y"] + at["height"] / 2
    reset = page.locator(".scan-reset")
    assert not reset.count()
    for zoomed in (True, False):
        page.touchscreen.tap(*middle)
        page.touchscreen.tap(*middle)
        reset.wait_for(state="attached" if zoomed else "detached")
        page.wait_for_timeout(700)
        assert bool(reset.count()) is zoomed         # a double click told of as well doesn't undo it


def test_a_sheet_pulled_down_by_its_top_closes(open_scan):
    page = open_scan("head", width="phone").page
    page.click(".scan-room [data-action=ask]")
    sheet = page.locator(".scan-sheet")
    page.locator("#scan-ask > :not(.scan-ask-wait)").first.wait_for()          # it's taller, and its top higher, once this is in it
    page.evaluate("""async () => {                           // and until all of it is
      const top = () => document.querySelector('.scan-sheet').getBoundingClientRect().top;
      for (let was; was !== top();) { was = top(); await new Promise((r) => setTimeout(r, 300)); }
    }""")

    def pull(by: int) -> None:
        top = sheet.locator("h2").first.bounding_box()
        page.mouse.move(top["x"] + 10, top["y"] + 5)
        page.mouse.down()
        page.mouse.move(top["x"] + 10, top["y"] + 5 + by, steps=5)
        page.wait_for_function("by => Math.abs(new DOMMatrix(getComputedStyle(document.querySelector('.scan-sheet')).transform).m42 - by) < 2", arg=by)
        page.wait_for_timeout(500)          # held, so it's how far that counts
        page.mouse.up()
    pull(30)
    page.wait_for_timeout(300)
    assert sheet.is_visible() and sheet.evaluate("e => getComputedStyle(e).transform") == "none"
    pull(100)
    sheet.wait_for(state="hidden")
    page.click(".scan-room [data-action=ask]")
    sheet.wait_for()
    assert sheet.evaluate("e => getComputedStyle(e).transform") == "none"


def test_how_to_move_through_is_said_until_someone_has(open_scan):
    page = open_scan("head").page
    hint = page.locator(".scan-hint")
    hint.wait_for()
    hint.wait_for(state="hidden", timeout=9000)
    page.mouse.move(600, 400)
    page.mouse.wheel(0, 40)
    page.wait_for_function("() => localStorage.getItem('syntropy-scan-moved')")


@pytest.mark.parametrize("which", ["head", "survey"])
def test_where_in_the_scan_it_is_stands_in_the_corner(open_scan, which):
    page = open_scan(which).page
    stage, count = page.locator(".scan-stage").bounding_box(), page.locator(".scan-count").bounding_box()
    right, below = stage["x"] + stage["width"] - count["x"] - count["width"], stage["y"] + stage["height"] - count["y"] - count["height"]
    assert 0 <= right < 40 and 0 <= below < 40, (stage, count)


def test_a_sharpened_series_doesn_t_offer_the_brain(open_scan):
    page = open_scan("head").page
    assert _choices(page, "Show") == ["Brain", "Bone"]
    page.click("#scan-rail .scan-also")
    page.locator("#scan-rail .scan-series", has_text="Bone detail").click()
    _until(page, lambda: "Brain" not in page.locator(".scan-room-bar").inner_text())
    page.locator("#scan-rail .scan-series").first.click()
    _until(page, lambda: _choices(page, "Show") == ["Brain", "Bone"])


def test_3d_offers_a_chest_no_skin(open_scan):
    page = open_scan("chest").page
    if "3D" not in _choices(page, "View"):
        pytest.skip("This browser has no WebGL 2")
    page.click(".scan-room-bar [data-view='3d']")
    page.wait_for_selector(".scan-solid:not(.coming)", timeout=60000)
    # Without a graphics card it's drawn as the bones alone, and there's nothing to choose.
    assert _choices(page, "Show") in (["Soft tissue", "Bone"], [])


def test_all_three_views_are_offered_where_they_fit(open_scan):
    for width, which, offered in (("desktop", "head", True), ("phone", "head", False), ("desktop", "survey", False)):
        page = open_scan(which, width=width).page
        page.click("[data-action=more]")
        page.wait_for_selector("[role=menuitem]")
        assert ("All three views" in page.locator("[role=menu]").inner_text()) is offered


@pytest.mark.parametrize("width", ["desktop", "phone"])
def test_a_scan_that_can_t_be_drawn_says_so(open_scan, width):
    page = open_scan("undrawn", wait=False, width=width).page
    page.locator(".scan-stage", has_text="This series can't be shown here. Its original files are kept.").wait_for()
    # Dark all the way to the window's edge, whatever the theme: a scrollbar on the right would otherwise be a white strip.
    assert max(int(n) for n in page.evaluate("getComputedStyle(document.documentElement).backgroundColor").strip("rgba()").split(",")[:3]) < 40


@pytest.mark.parametrize("dark", [False, True])
def test_the_written_report_can_be_read_in_both_themes(open_scan, dark):
    page = open_scan("head", dark=dark).page
    if page.locator(".scan-also").count():
        page.click(".scan-also")
    page.locator(".scan-series", has_text="eport").click()
    page.wait_for_selector(".scan-text h3")
    # How far apart text and what's behind it are, as WCAG counts it.
    contrast = page.evaluate("""() => { const lum = (c) => { const [r, g, b] = c.match(/[\\d.]+/g).map(Number).map((v) => (v /= 255) <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4);
        return 0.2126 * r + 0.7152 * g + 0.0722 * b; };
      const behind = (el) => { for (; el; el = el.parentElement) { const c = getComputedStyle(el).backgroundColor, a = c.match(/[\\d.]+/g).map(Number)[3]; if (a !== 0) return c; } return 'rgb(255,255,255)'; };
      return [...document.querySelectorAll('.scan-text h3, .scan-text p, .scan-text li, .scan-text dd, .scan-text dt, .scan-text div')].filter((e) => e.textContent.trim()).map((e) => {
        const [a, b] = [lum(getComputedStyle(e).color), lum(behind(e))].sort((x, y) => y - x); return (a + 0.05) / (b + 0.05); }); }""")
    assert len(contrast) > 1 and min(contrast) > 4.5, contrast


def test_a_notch_of_the_wheel_is_a_slice_whichever_way_it_was_going(open_scan):
    page = open_scan("head").page
    page.mouse.move(640, 400)
    at = lambda: int(_count(page).split(" /")[0])      # noqa: E731
    start = at()
    for by, wanted in ((4, 1), (-4, 0), (4, 1)):               # a Mac says a notch is a few pixels, and little after a pause
        page.mouse.wheel(0, by)
        _until(page, lambda: abs(at() - start) == wanted)
        page.wait_for_timeout(200)


def test_enter_saves_a_bookmark_and_a_note_being_typed_outlives_the_session(open_scan):
    s = open_scan("chest")
    page = s.page
    page.keyboard.press("Home")
    page.click(".scan-room-bar [data-action=mark]")
    page.fill("[data-note]", "Here")
    page.keyboard.press("Enter")
    page.wait_for_selector(".scan-room-bar [data-action=mark][aria-pressed=true]")
    page.wait_for_selector(".overlay", state="detached")
    assert not page.locator(".toast").count()
    page.keyboard.press("End")
    page.wait_for_selector(".scan-room-bar [data-action=mark][aria-pressed=false]")
    page.click(".scan-room-bar [data-action=mark]")
    page.fill("[data-note]", "Typed for a while")
    s.ctx.clear_cookies()
    page.click(".overlay [data-save]")                         # not saved: it was signed out meanwhile
    page.wait_for_selector("#l-pass")
    page.fill("#l-pass", PASSWORD)
    page.keyboard.press("Enter")
    page.wait_for_selector(".overlay [data-note]")
    assert page.input_value("[data-note]") == "Typed for a while"
    page.click(".overlay [data-save]")
    page.wait_for_selector(".overlay", state="detached")
    _until(page, lambda: "Typed for a while" in page.locator("#scan-rail").inner_text())
    s.errors[:] = [e for e in s.errors if "401" not in e]


@pytest.fixture
def cloud(server):
    """An AI program on this computer that passes what it's asked on to somewhere else, and nobody has agreed to that yet."""
    ai = LocalAI("ollama", model="small-cloud", answer=lambda messages, tools: {"text": "A made-up answer."})
    c = server.client()
    c.post("/api/auth/login", json={"password": PASSWORD})
    assert c.post("/api/ai/local/check", json={"base_url": f"{ai.url}/v1"}).status_code == 200
    assert c.put("/api/ai/config", json={"provider": "local", "base_url": f"{ai.url}/v1", "model": ai.model}).status_code == 200
    assert c.put("/api/scans/ai", json={"on": True}).status_code == 200
    yield c, ai
    c.put("/api/scans/ai", json={"on": False})
    c.close()


def test_it_s_said_that_a_scan_s_picture_goes_out_before_it_does(open_scan, cloud):
    """A promise about privacy: who gets it, and that it's the picture too, before anything is sent; and nothing is without a yes."""
    _, ai = cloud
    pictures = lambda: [body for _, body in ai.asked if "image" in str(body.get("messages"))]      # noqa: E731
    page = open_scan("head").page
    page.click("[data-action=ask]")
    page.wait_for_selector("[data-question]")
    assert "The picture on screen goes to Ollama Cloud with your question." in page.locator(".scan-ask-foot").first.inner_text()
    page.fill("[data-question]", "What is this?")
    page.keyboard.press("Enter")
    said = page.locator(".modal", has_text="Ollama Cloud").inner_text()
    assert "Ollama Cloud will see your questions, the picture on screen, your name and birth date, and the health records" in said
    page.keyboard.press("Escape")
    page.wait_for_selector(".modal", state="detached")
    page.wait_for_timeout(300)
    assert not pictures() and page.input_value("[data-question]") == "What is this?"
    page.locator("[data-question]").press("Enter")
    page.click("button:has-text('I understand')")
    page.locator(".scan-ask-a", has_text="A made-up answer.").wait_for()
    assert len(pictures()) == 1
    page.locator(".scan-ask-foot a", has_text="Change what AI sees").click()
    page.wait_for_selector("[data-scan-ai]")


def test_settings_say_a_scan_s_picture_goes_out_while_it_may(open_scan, cloud):
    page = open_scan("head").open("#/settings/ai")
    picture = "and so does the picture on screen when you ask from a scan"
    hint = page.locator(".ai-default .set-hint", has_text="go to Ollama Cloud").first
    _until(page, lambda: hint.count() and picture in hint.inner_text())
    page.locator("label:has([data-scan-ai])").click()
    _until(page, lambda: picture not in hint.inner_text())
    page.locator("label:has([data-scan-ai])").click()
    _until(page, lambda: picture in hint.inner_text())
    # The page is drawn again while a choice is on its way (another part of it has come): the switch still says what was chosen.
    page.evaluate("""() => { const real = window.fetch; window.fetch = async (url, options) => {
      if (options?.method === 'PUT' && String(url).endsWith('/api/scans/ai')) { const box = document.querySelector('[data-scan-ai]'), again = box.cloneNode();
        again.checked = true; await real(url, options).then((r) => { window.__answer = r; }); box.replaceWith(again); return window.__answer; }
      return real(url, options); }; }""")
    page.locator("label:has([data-scan-ai])").click()
    _until(page, lambda: picture not in hint.inner_text())
    assert not page.locator("[data-scan-ai]").is_checked()


def test_only_types_there_are_for_a_part_of_the_body_are_offered(browser, server, scans):
    s = Session(browser, server)
    page = s.open("#/scans")
    kinds = lambda: page.evaluate("""async () => { document.querySelector('[data-action=filter-kind]').click(); await new Promise((d) => setTimeout(d, 100));
      return [...document.querySelectorAll('[role=menu] [role^=menuitem]')].map((e) => e.textContent.trim()); }""")      # noqa: E731
    page.wait_for_selector("[data-action=filter-kind]")
    assert set(kinds()) == {"Any type", "CT", "MRI", "X-ray", "Other"}
    page.keyboard.press("Escape")
    page.locator(".figure-label", has_text="Head").first.click()
    page.wait_for_selector("[data-action=filter-kind]", state="detached")          # one type: nothing to choose
    s.close()


def _put(page, data: bytes) -> None:
    page.set_input_files("#scan-files", {"name": "disc.zip", "mimeType": "application/zip", "buffer": data})


def test_the_list_stays_where_it_is_while_scans_come_in(browser, fresh_server):
    """What waits is counted, and a server that can't be reached is said until it can."""
    c = seed(fresh_server, simulated=False)
    _add(c, phantom.disc(phantom.back_mri()[1], junk=False))
    s = Session(browser, fresh_server)
    page = s.open("#/scans")
    page.wait_for_selector(".scan-tile")
    top = page.locator(".scan-tile").first.bounding_box()["y"]
    sent, lost = [], []
    page.route("**/api/imports/imaging", lambda route: sent.append(route))
    _put(page, phantom.disc(phantom.chest_xray()[1], junk=False))
    page.locator("#scan-import", has_text="Uploading").wait_for()
    assert "more waiting" not in page.locator("#scan-import").inner_text()
    _put(page, phantom.disc(phantom.head_ct()[1], junk=False))
    page.locator("#scan-import", has_text="1 more waiting").wait_for()
    assert page.locator(".scan-tile").first.bounding_box()["y"] == top
    page.set_viewport_size({"width": 390, "height": 780})       # a phone's: above its bar of pages
    page.locator(".mobile-nav").wait_for()
    ends = lambda: (lambda box: box["y"] + box["height"])(page.locator("#scan-import").bounding_box())      # noqa: E731
    _until(page, lambda: ends() <= page.locator(".mobile-nav").bounding_box()["y"])
    page.set_viewport_size({"width": 1280, "height": 860})
    page.route("**/api/imports/*", lambda route: route.abort() if not lost else route.fallback())
    page.unroute("**/api/imports/imaging")
    sent[0].continue_()
    page.locator("#scan-import, .toast", has_text="Can't reach Syntropy Health").first.wait_for(timeout=60000)
    lost.append("back")
    _until(page, lambda: len(c.get("/api/scans").json()["studies"]) == 3)
    page.wait_for_function("() => document.querySelectorAll('.scan-tile').length === 3")
    page.wait_for_function("() => !document.body.innerText.includes(\"Can't reach Syntropy Health\")")
    assert page.locator(".scan-tile").last.bounding_box()["y"] >= top and not page.locator("#scan-import .scan-progress").count()
    s.close()
    c.close()


def test_another_person_s_disc_goes_to_them(browser, fresh_server):
    """The one whose name and birth date are on it is chosen already, and it's said where it went."""
    c = seed(fresh_server, simulated=False)
    rivera = c.post("/api/profiles", json={"name": "Alex Rivera", "relationship": "parent"}).json()["id"]
    me = next(p["id"] for p in c.get("/api/profiles").json()["profiles"] if p["id"] != rivera)
    assert c.patch(f"/api/profiles/{rivera}", json={"birth_date": "1981-03-04"}).status_code == 200
    assert c.patch(f"/api/profiles/{me}", json={"name": "Jordan", "birth_date": "1979-05-05"}).status_code == 200
    s = Session(browser, fresh_server)
    page = s.open("#/scans")
    disc = phantom.disc(phantom.back_mri()[1], junk=False)
    _put(page, disc)
    person = page.locator(".modal [data-field=person]")
    person.wait_for()
    assert person.input_value() == rivera and not page.locator(".modal [data-named]:visible").count()
    person.select_option(me)
    page.locator(".modal [data-named]:visible", has_text="in the name of Alex Rivera").first.wait_for()
    person.select_option(rivera)
    assert not page.locator(".modal [data-named]:visible").count()
    page.locator(".modal .btn-primary").click()
    page.locator(".toast", has_text="Moved to Alex Rivera's scans.").wait_for()
    assert len(c.get("/api/scans", params={"profile": rivera}).json()["studies"]) == 1
    _put(page, disc)
    page.locator("#scan-import, .toast", has_text="Alex Rivera already has this scan.").first.wait_for()
    assert not page.locator(".modal").count() and c.get("/api/scans", params={"profile": me}).json()["studies"] == []
    s.close()
    c.close()


def test_the_report_beside_a_scan_is_chosen_in_its_details(browser, fresh_server):
    c = seed(fresh_server, simulated=False)
    study = _add(c, phantom.disc(phantom.head_ct()[1], junk=False))[0]
    _records_in(c, _report("r1", "CT Head without contrast", "2024-03-11"), _report("r2", "CT Head addendum", "2024-03-20"))
    for _ in range(600):
        if len(c.get(f"/api/scans/{study['id']}/reports").json()["reports"]) == 2:
            break
        time.sleep(0.1)
    s = Session(browser, fresh_server)
    page = s.open(f"#/scans/{study['id']}")

    def choose(title: str) -> None:
        page.click("[data-action=more]")
        page.get_by_role("menuitem", name="Edit details").click()
        page.locator(".modal [data-field=report]").select_option(label=title)
        page.locator(".modal .btn-primary").click()
        page.wait_for_selector(".modal", state="detached")
    page.click("[data-action=report]")
    assert page.locator(".scan-report > h2").inner_text() == "CT Head without contrast"
    page.click("[data-action=more]")
    page.get_by_role("menuitem", name="Edit details").click()
    page.wait_for_selector(".modal [data-field=report]")
    options = page.locator(".modal [data-field=report] option").all_text_contents()
    assert options[0] == "None" and [o.split(",")[0] for o in options[1:]] == ["CT Head without contrast", "CT Head addendum"]
    page.keyboard.press("Escape")
    choose(options[2])
    page.click("[data-action=report]")
    _until(page, lambda: page.locator(".scan-report > h2").inner_text() == "CT Head addendum")
    choose("None")
    page.wait_for_selector("[data-action=report]", state="detached")
    page.reload()
    page.wait_for_selector("[data-action=ask]")
    assert not page.locator("[data-action=report]").count()
    s.close()
    c.close()


def test_an_open_scan_stays_unless_there_is_something_new_to_show(open_scan, scans):
    """Coming back to the app asks for fresh data. The scan began again each time, and with no network it was gone."""
    s = open_scan("head")
    page = s.page
    again = "async () => (await import(document.querySelector('script[type=module]').src)).redrawPage()"
    same = lambda: page.locator("#view[data-same] .scan-canvas, #view[data-same] .scan-count").count() > 0  # noqa: E731
    page.evaluate("document.querySelector('#view').dataset.same = 'yes'")
    page.keyboard.press("ArrowDown")
    at = _count(page)
    page.evaluate(again)
    page.wait_for_timeout(600)
    assert same() and _count(page) == at
    page.click(".scan-room-bar [data-action=mark]")         # what was just done on it isn't news
    page.click(".overlay [data-save]")
    page.wait_for_selector(".scan-room-bar [data-action=mark][aria-pressed=true]")
    page.evaluate(again)
    page.wait_for_timeout(600)
    assert same() and _count(page) == at
    page.route("**/*", lambda route: route.abort() if "/api/" in route.request.url or "/health" in route.request.url else route.fallback())
    page.evaluate(again)
    page.locator(".toast").get_by_text("Can't reach Syntropy Health").wait_for()
    assert same() and _count(page) == at
    page.unroute("**/*")
    said = page.evaluate("""async (id) => { const to = (path, body) => fetch(`/api/scans/${id}${path}`, { method: 'POST', body: JSON.stringify(body),
      headers: { 'X-Requested-With': 'syntropy', 'Content-Type': 'application/json' } });
      const { series_list: [first] } = await (await fetch(`/api/scans/${id}`)).json();
      return (await to('/marks', { series_id: first.id, plane: 'axial', position: 3 })).status; }""", scans["head"])
    assert said == 200
    page.evaluate(again)
    page.wait_for_selector("#view:not([data-same]):not([aria-busy]) .scan-count")
    s.errors.clear()        # the requests that were turned away above


@pytest.mark.parametrize("views", [True, False])
def test_a_scan_thats_not_in_3d_keeps_its_buttons_together_on_a_phone(browser, server, scans, views):
    """"Not in 3D" stood beside the looks and pushed the last button, the bookmark, onto a line alone."""
    s = Session(browser, server, width="phone", has_touch=True)
    page = s.page

    def thin(route) -> None:
        study = route.fetch().json()
        for series in study["series_list"]:
            series.update(three_d={}, **({} if views else {"kind": "stack", "slice_mm": 5}))
        route.fulfill(json=study)
    page.route(f"**/api/scans/{scans['chest']}*", thin)
    s.open(f"#/scans/{scans['chest']}")
    page.wait_for_function(f"() => ({BRIGHT})() > 1")
    rows = page.locator("#scan-bar > :not(.grow)").evaluate_all("(parts) => parts.map((b) => { const r = b.getBoundingClientRect(); return [b.className, Math.round((r.top + r.height / 2) / 4)]; })")
    assert page.locator(".scan-flat").is_visible() and page.locator(".scan-views").count() == views
    assert len({at for _, at in rows}) == 2 and len({at for name, at in rows if "scan-flat" not in name and "scan-views" not in name}) == 1, rows
    s.close()
