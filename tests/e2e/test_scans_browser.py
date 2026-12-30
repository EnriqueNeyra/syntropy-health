"""Scans, used in the browser: every scan the same, only the choices that do something for the one that's open, and never
an empty picture between one and the next."""
from __future__ import annotations

import time

import pytest
from playwright.sync_api import expect

from tests import dicom_phantom as phantom
from tests.e2e.conftest import PASSWORD, Session, seed
from tests.e2e.test_bridge import STAND_IN, UA
from tests.e2e.test_sources_settings import _sign_in, _until
from tests.e2e.test_web_review import SLOW

# How bright the slice on screen is, on average, as it's seen: its pixels, times how see-through its canvas is.
BRIGHT = """() => { const c = document.querySelector('.scan-canvas'); if (!c || !c.width || c.hidden) return 0;
  const small = document.createElement('canvas'); small.width = small.height = 40;
  const pen = small.getContext('2d'); pen.drawImage(c, 0, 0, 40, 40);
  const d = pen.getImageData(0, 0, 40, 40).data; let sum = 0; for (let i = 0; i < d.length; i += 4) sum += d[i];
  return sum / 1600 * Number(getComputedStyle(c).opacity); }"""
# The same at every frame from now on, in window.__seen, once there's a picture.
WATCH = f"""() => {{ const bright = {BRIGHT}; window.__seen = [];
  const look = () => {{ if (document.querySelector('.scan-canvas')) window.__seen.push(bright()); window.__watch = requestAnimationFrame(look); }}; look(); }}"""


@pytest.fixture(scope="module")
def scans(server):
    """A head CT with slices close enough for 3D, in two copies; a back MRI whose slices are 4 mm apart; an X-ray."""
    c = server.client()
    st = phantom.study("CT HEAD WO CONTRAST", "20240311", "ACC-CT-3D")
    head = phantom.ct_series(st, 2, "AXIAL SOFT", slices=48) + phantom.ct_series(st, 3, "AXIAL BONE", kernel="BONE", slices=48)
    data = phantom.disc(head, phantom.back_mri()[1], phantom.chest_xray()[1])
    r = c.post("/api/auth/login", json={"password": "correct horse battery"})
    assert r.status_code == 200, r.text
    r = c.post("/api/imports/imaging", files={"file": ("scans.zip", data, "application/zip")})
    assert r.status_code == 200, r.text
    for _ in range(600):
        job = c.get(f"/api/imports/{r.json()['job_id']}").json()
        if job["status"] not in ("queued", "running"):
            break
        time.sleep(0.05)
    assert job["status"] == "completed", job
    found = {s["kind"]: s["id"] for s in c.get("/api/scans").json()["studies"]}
    c.close()
    return found


@pytest.fixture
def open_scan(browser, server, scans):
    sessions = []

    def go(kind: str | None = None, **context) -> Session:
        s = Session(browser, server, **context)
        sessions.append(s)
        s.page.add_init_script(SLOW)
        s.open(f"#/scans/{scans[kind]}" if kind else "#/scans")
        if kind:
            s.page.wait_for_function(f"() => ({BRIGHT})() > 1")
        return s
    yield go
    for s in sessions:
        errors = s.errors
        s.close()
        assert not errors


def _choices(page, name: str) -> list[str]:
    return page.locator(f".scan-room-bar [role=group][aria-label='{name}'] button").all_inner_texts()


def test_every_scan_in_the_list_is_the_same_size(open_scan):
    page = open_scan().page
    page.wait_for_selector(".scan-tile")
    sizes = page.eval_on_selector_all(".scan-tile", "els => els.map((e) => [e.offsetWidth, e.offsetHeight])")
    assert len(sizes) == 3 and len({tuple(s) for s in sizes}) == 1


def test_a_scan_offers_only_what_it_can_show(open_scan):
    page = open_scan("CT").page
    assert _choices(page, "View") == ["Cross-section", "Front", "Side", "3D"] or _choices(page, "View") == ["Cross-section", "Front", "Side"]
    assert _choices(page, "Show") == ["Brain", "Bone"]
    # The sharpened copy of the same slices comes with the rest, closed until it's asked for.
    assert page.locator("#scan-rail .scan-series").count() == 1
    page.click("#scan-rail .scan-also")
    assert "Bone detail" in page.locator("#scan-rail").inner_text()

    page = open_scan("MRI").page
    assert not page.locator(".scan-room-bar [role=group]").count()
    assert "Not in 3D" in page.locator(".scan-room-bar").inner_text()
    page.click(".scan-flat .info-tip")
    assert "4 mm apart" in page.locator("#info-pop").inner_text()

    page = open_scan("X-ray").page
    assert "3D" not in page.locator(".scan-room-bar").inner_text() and not page.locator(".scan-room-bar [role=group]").count()


def test_reset_is_there_once_there_is_something_to_put_back(open_scan):
    page = open_scan("CT").page
    assert not page.locator(".scan-reset").count()
    page.click(".scan-room-bar >> text=Adjust")
    where = page.locator(".scan-room-bar >> text=Adjust").bounding_box()
    page.locator("[data-dial=zoom]").fill("20")
    page.wait_for_selector(".scan-reset")
    assert page.locator(".scan-room-bar >> text=Adjust").bounding_box() == where       # nothing else moved for it
    page.locator("[data-dial=brightness]").fill("40")
    assert page.locator(".scan-room-bar [data-look=Brain]").get_attribute("aria-pressed") == "true"      # still the brain, brighter
    page.click(".scan-reset")
    page.wait_for_selector(".scan-reset", state="detached")
    assert [page.locator(f"[data-dial={d}]").input_value() for d in ("zoom", "brightness", "contrast")] == ["-100", "0", "0"]


def test_another_series_takes_the_place_of_the_one_on_screen_with_nothing_between(open_scan):
    page = open_scan("MRI").page
    before = page.evaluate(BRIGHT)
    page.evaluate("() => window.__slow.push(['/volume', 150])")
    page.evaluate(WATCH)
    page.locator("#scan-rail .scan-series").nth(1).click()
    page.wait_for_timeout(900)
    seen = page.evaluate("() => window.__seen")
    assert len(seen) > 10 and min(seen) > before * 0.5


def test_a_scan_opened_from_its_tile_doesn_t_dim_once_it_has_landed(open_scan):
    page = open_scan(reduced_motion="no-preference").page
    page.wait_for_selector(".scan-tile img")
    page.evaluate(WATCH)
    page.locator(".scan-tile", has_text="Head CT").click()
    page.wait_for_selector(".scan-flight", state="attached")
    page.wait_for_selector(".scan-flight", state="detached")
    page.wait_for_timeout(500)
    seen = page.evaluate("() => window.__seen")
    landed = next(i for i, v in enumerate(seen) if v > 1)
    assert min(seen[landed:]) > max(seen) * 0.95           # there in full from the first frame it's there at all
    assert not page.locator(".scan-dark").count()
    page.keyboard.press("Escape")
    page.wait_for_selector(".scan-tile")
    page.wait_for_selector(".scan-dark", state="detached")


def test_a_head_opens_on_its_brain_in_3d(open_scan):
    s = open_scan("CT")
    page = s.page
    if "3D" not in _choices(page, "View"):
        pytest.skip("This browser has no WebGL 2")
    page.click(".scan-room-bar [data-view='3d']")
    page.wait_for_selector(".scan-solid:not(.coming)", timeout=60000)
    page.set_default_timeout(30000)      # with no graphics card (CI) the processor draws it, and a click waits for that
    assert _choices(page, "Show") == ["Brain", "Bone", "Skin"]
    assert page.locator(".scan-room-bar [data-look=Brain]").get_attribute("aria-pressed") == "true"
    cut = page.locator(".scan-rail").get_attribute("aria-valuenow")
    assert not page.locator(".scan-reset").count()                    # opened like that: there's nothing to put back
    page.mouse.move(640, 400)
    page.mouse.wheel(0, -300)
    page.wait_for_selector(".scan-reset")
    assert page.locator(".scan-rail").get_attribute("aria-valuenow") == cut         # the wheel comes closer; it doesn't cut
    page.click(".scan-reset")
    page.wait_for_selector(".scan-reset", state="detached")
    page.mouse.move(640, 400)
    page.mouse.down()
    page.mouse.move(720, 380, steps=4)
    page.mouse.up()
    page.click(".scan-reset")                                        # turned by hand: that can be put back too
    page.wait_for_selector(".scan-reset", state="detached")
    # What's picked in 3D is what the slices go on with, where they have it.
    page.click(".scan-room-bar [data-look=Bone]")
    page.wait_for_selector(".scan-room-bar [data-look=Bone][aria-pressed=true]")
    page.click(".scan-room-bar [data-view=coronal]")
    page.wait_for_selector(".scan-room-bar [data-look=Bone][aria-pressed=true]")
    assert _choices(page, "Show") == ["Brain", "Bone"]
    page.wait_for_function(f"() => ({BRIGHT})() > 1")


def test_a_bookmark_is_on_the_slider_and_goes_back_to_its_slice(open_scan):
    page = open_scan("MRI").page
    page.keyboard.press("Home")
    page.click(".scan-room-bar [data-action=mark]")
    page.fill("[data-note]", "Here")
    page.click(".overlay [data-save]")
    page.wait_for_selector(".scan-room-bar [data-action=mark][aria-pressed=true]")
    assert page.locator(".scan-rail-marks i").count() == 1
    assert "Bookmarks" in page.locator("#scan-rail").inner_text()
    page.locator("#scan-rail .scan-series").nth(1).click()
    page.wait_for_function("() => !document.querySelector('.scan-rail-marks i')")
    page.click("#scan-rail .scan-mark-go")
    page.wait_for_selector(".scan-room-bar [data-action=mark][aria-pressed=true]")
    assert page.locator(".scan-rail-marks i").count() == 1 and page.locator(".scan-count").inner_text().startswith("1 /")


def test_settings_says_whether_ai_may_see_scans(open_scan):
    page = open_scan().page
    page.evaluate("location.hash = '#/settings/ai'")
    page.wait_for_selector("[data-scan-ai]")
    on = lambda: page.evaluate("async () => (await (await fetch('/api/scans/ai')).json()).on")  # noqa: E731
    assert on() is False
    for wanted in (True, False):
        with page.expect_response(lambda r: r.request.method == "PUT" and r.url.endswith("/api/scans/ai")) as said:
            page.locator("label:has([data-scan-ai])").click()
        assert said.value.ok and on() is wanted and page.locator("[data-scan-ai]").is_checked() is wanted


def test_the_body_s_labels_never_lie_on_each_other(open_scan):
    """However many parts of the body have scans, on a phone's short figure."""
    page = open_scan(width="phone").page
    page.wait_for_selector(".scan-figure")
    tops = page.evaluate("""async () => {
      const { createFigure } = await appModule('scan-figure.js');
      const box = document.createElement('div');
      box.className = 'scan-figure';
      box.style.cssText = 'position:fixed;inset:auto;left:0;top:0;width:330px;height:236px';
      document.querySelector('#view').append(box);
      const figure = createFigure(box, { labels: true, oneSide: true });
      figure.setLabels([['head'], ['neck'], ['chest'], ['lower_back'], ['wrist', 'left'], ['hand', 'right'], ['knee', 'right'], ['ankle', 'left'],
        ['foot', 'left'], ['shoulder', 'left'], ['elbow', 'right']].map(([area, side]) => ({ area, side: side || null, name: area, count: 1 })));
      await new Promise((done) => setTimeout(done, 200));
      const tops = [...box.querySelectorAll('.figure-label')].map((l) => l.getBoundingClientRect().top).sort((a, b) => a - b);
      figure.destroy(); box.remove();
      return tops; }""")
    assert len(tops) == 11 and min(b - a for a, b in zip(tops, tops[1:])) >= 15, tops


@pytest.mark.parametrize("width, height", [(420, 420), (700, 560), (330, 236)])
def test_the_body_s_labels_point_at_what_they_name(open_scan, width, height):
    """Where each line ends, as a share of the body's height: at the middle of the part it names, however close the labels are."""
    page = open_scan().page
    page.wait_for_selector(".scan-figure")
    ends = page.evaluate("""async ([width, height]) => {
      const { createFigure } = await appModule('scan-figure.js');
      const box = document.createElement('div');
      box.className = 'scan-figure';
      box.style.cssText = `position:fixed;inset:auto;left:0;top:0;width:${width}px;height:${height}px`;
      document.querySelector('#view').append(box);
      const figure = createFigure(box, { labels: true });
      const parts = [['head'], ['chest'], ['lower_back'], ['hip', 'left'], ['knee', 'right'], ['ankle', 'left']];
      figure.setLabels(parts.map(([area, side]) => ({ area, side: side || null, name: area, count: 1 })));
      await new Promise((done) => setTimeout(done, 200));
      const lines = [...box.querySelectorAll('.figure-lines line[data-key]:not(.under)')], body = box.querySelector('svg:not(.figure-lines)').getBoundingClientRect();
      const top = box.getBoundingClientRect().top;
      const ends = lines.map((l) => [l.dataset.key.split(/[^a-z_]/)[0], (Number(l.getAttribute('y2')) + top - body.top) / body.height]);
      figure.destroy(); box.remove();
      return Object.fromEntries(ends); }""", [width, height])
    middles = {"head": 0.084, "chest": 0.285, "lower_back": 0.42, "hip": 0.515, "knee": 0.724, "ankle": 0.94}
    assert ends.keys() == middles.keys() and all(abs(ends[part] - at) < 0.02 for part, at in middles.items()), ends


def test_scans_still_being_sent_are_counted_and_go_on_after_the_page_is_left(browser, fresh_server):
    """An iPhone app keeps the page until it's told there's nothing more to send, and a browser asks before it closes. The
    second disc counts from when it's added, though it waits for the first."""
    c = seed(fresh_server, simulated=False)
    s = Session(browser, fresh_server, width="phone", user_agent=UA)
    s.ctx.add_init_script(STAND_IN.replace('"menu"]', '"menu", "unsent"]'))
    page = s.open("#/scans")
    told = lambda: [m["count"] for m in page.evaluate("window.__sent") if m["type"] == "unsent"]      # noqa: E731
    asks = lambda: page.evaluate("!window.dispatchEvent(new Event('beforeunload', { cancelable: true }))")      # noqa: E731
    assert told() == [] and asks() is False
    sent = []
    page.route("**/api/imports/imaging", lambda route: sent.append(route))
    for study in (phantom.back_mri()[1], phantom.chest_xray()[1]):
        page.set_input_files("#scan-files", {"name": "disc.zip", "mimeType": "application/zip", "buffer": phantom.disc(study)})
    _until(page, lambda: sent)
    assert told() == [1, 2] and asks() is True and len(sent) == 1
    s.open("#/journal")
    assert page.locator("#scan-files").count() == 0
    sent[0].continue_()
    _until(page, lambda: len(sent) == 2)
    assert told() == [1, 2, 1] and asks() is True
    sent[1].continue_()
    _until(page, lambda: len(c.get("/api/scans").json()["studies"]) == 2)
    _until(page, lambda: told() == [1, 2, 1, 0])
    assert asks() is False
    s.close()
    c.close()


def test_scans_waiting_when_the_session_ends_are_never_sent(browser, fresh_server):
    """Not by whoever signs in next, and the page isn't held up by them. The one who added them is told, once they're back."""
    c = seed(fresh_server, simulated=False)
    s = Session(browser, fresh_server)
    page = s.open("#/scans")
    asks = lambda: page.evaluate("!window.dispatchEvent(new Event('beforeunload', { cancelable: true }))")      # noqa: E731
    sent = []
    page.route("**/api/imports/imaging", lambda route: sent.append(route))
    for study in (phantom.back_mri()[1], phantom.chest_xray()[1]):
        page.set_input_files("#scan-files", {"name": "disc.zip", "mimeType": "application/zip", "buffer": phantom.disc(study)})
    _until(page, lambda: sent)
    assert asks() is True
    s.ctx.clear_cookies()
    page.evaluate("location.hash = '#/records'")        # found out by another page, with the first still on its way
    page.wait_for_selector("#login-form")
    assert asks() is False
    sent[0].abort()
    page.wait_for_timeout(300)
    assert page.locator(".toast").count() == 0
    _sign_in(page, "Alex", PASSWORD)
    page.locator(".toast", has_text="You were signed out before your scans were added").wait_for()
    page.wait_for_timeout(1000)
    assert len(sent) == 1 and page.locator(".toast").count() == 1
    s.close()
    c.close()


def test_a_scan_too_large_for_the_servers_memory_says_so_instead_of_3d(open_scan):
    """And its slices are still there to go back to."""
    s = open_scan("CT")
    page = s.page
    if "3D" not in _choices(page, "View"):
        pytest.skip("This browser has no WebGL 2")
    why = "There isn't enough free memory for 3D on the computer Syntropy Health runs on. Close other programs there, then try again."
    page.route("**/api/scans/**/volume?level=3d*", lambda route: route.fulfill(status=503, json={"detail": why}))
    page.route("**/api/scans/**/mesh?*", lambda route: route.fulfill(status=503, json={"detail": why}))
    page.click(".scan-room-bar [role=group][aria-label='View'] >> text=3D")
    page.locator(".scan-room-viewer", has_text="There isn't enough free memory for 3D").wait_for()
    page.click(".scan-room-bar [role=group][aria-label='View'] >> text=Front")
    page.wait_for_function(f"() => ({BRIGHT})() > 1")
    assert "free memory" not in page.locator(".scan-room-viewer").inner_text()
    s.errors[:] = [e for e in s.errors if "503" not in e]


def test_an_import_a_restart_cut_off_is_said_in_scans_until_it_s_put_away(open_scan):
    page = open_scan().page
    job = {"id": "job_made_up", "kind": "imaging", "filename": "scans.zip", "status": "interrupted", "processed": 90, "finished_at": time.time() - 60,
           "error": "This import stopped when Syntropy Health was closed. Add the file again."}
    page.route("**/api/imports?*", lambda route: route.fulfill(json={"imports": [job]}))
    page.reload()
    page.locator("#view", has_text=job["error"]).wait_for()
    page.click("[data-action=said]")
    page.locator("#view", has_text=job["error"]).wait_for(state="detached")
    page.click(".scan-tile")
    page.keyboard.press("Escape")
    page.wait_for_selector(".scan-tile")
    page.wait_for_timeout(300)
    assert job["error"] not in page.locator("#view").inner_text()


def test_what_went_wrong_with_one_disc_stays_while_the_next_comes_in(open_scan):
    page = open_scan().page
    page.route("**/api/imports/imaging", lambda route: route.fulfill(json={"job_id": "job_" + ("two" if page.evaluate("window.sent = (window.sent || 0) + 1") > 1 else "one")}))
    ask = {"job_one": {"status": "error", "error": "No scans were found in the first."}, "job_two": {"status": "running", "processed": 3, "result": {"total": 9}}}
    page.route("**/api/imports/job_*", lambda route: route.fulfill(json=ask[route.request.url.rsplit("/", 1)[1].split("?")[0]]))
    box = page.locator("#scan-import")
    for name in ("one.zip", "two.zip"):
        page.set_input_files("#scan-files", {"name": name, "mimeType": "application/zip", "buffer": b"PK made up"})
    box.get_by_text("Reading 3 of 9 images").wait_for()
    assert "No scans were found in the first." in box.inner_text()
    ask["job_two"] = {"status": "completed", "result": {"studies": [], "files": 9, "not_images": 0, "unreadable": 0, "already_here": 9}}
    box.get_by_text("These scans are already here.").wait_for()
    assert "No scans were found in the first." in box.inner_text() and not page.locator(".scan-progress").count()
    page.locator("[data-action=said]").first.click()
    page.wait_for_function("() => !document.querySelector('#scan-import').innerText.trim()")


def test_a_disc_a_restart_cut_off_is_said_when_a_later_one_came_in(open_scan):
    page = open_scan().page
    ago = lambda n, **job: {"id": f"job_{n}", "kind": "imaging", "processed": 9, "finished_at": time.time() - n, **job}       # noqa: E731
    cut = {"filename": "first.zip", "status": "interrupted", "error": "This import stopped when Syntropy Health was closed. Add the file again."}
    jobs = [ago(60, filename="second.zip", status="completed"), ago(120, **cut)]
    page.route("**/api/imports?*", lambda route: route.fulfill(json={"imports": jobs}))
    page.reload()
    page.locator("#scan-import", has_text=cut["error"]).wait_for()
    jobs.insert(0, ago(30, filename="first.zip", status="completed"))           # added again since
    page.reload()
    page.wait_for_selector(".scan-tile")
    page.wait_for_timeout(300)
    assert cut["error"] not in page.locator("#view").inner_text()


@pytest.mark.parametrize("where", ["settings", "the dialog that deletes everything"])
def test_a_download_that_stopped_partway_says_so_on_the_page(browser, server, where):
    s = Session(browser, server)
    page = s.open("#/settings/data")
    page.route("**/api/export/archive*", lambda r: r.fulfill(status=200, headers={"Content-Disposition": "attachment; filename=all.zip"}, body="PK"))
    page.route("**/api/export/left-out/*", lambda r: r.fulfill(json={"made": False, "left_out": None, "stopped": True}))
    link = page.locator("#view a[href*='/export/archive']")
    if where != "settings":
        page.click("[data-action=wipe]")
        link = page.locator(".modal a[href*='/export/archive']")
    with page.expect_download():
        link.click()
    said = page.get_by_role("dialog", name="The download didn't finish")
    said.locator("[data-ok]").click()
    expect(said).to_have_count(0)
    s.close()


def test_a_download_missing_a_damaged_file_says_so_on_the_page(browser, tmp_path):
    from tests.e2e.conftest import Server
    server = Server(tmp_path)
    try:
        c = seed(server, simulated=False)
        st = phantom.study("CT HEAD", "20240311", "ACC-1")
        r = c.post("/api/imports/imaging", files={"file": ("scans.zip", phantom.disc(phantom.ct_series(st, 2, "AXIAL"), junk=False), "application/zip")})
        s = Session(browser, server)
        _until(s.page, lambda: c.get(f"/api/imports/{r.json()['job_id']}").json()["status"] == "completed")
        for file in (tmp_path / "imaging" / "objects").glob("??/*"):
            file.write_bytes(file.read_bytes()[:-20])
        page = s.open("#/settings/data")
        with page.expect_download():
            page.click("a[href*='/export/archive']")
        said = page.locator(".modal", has_text="Some files of Head CT, Mar 11, 2024 are damaged")
        said.wait_for()
        said.locator("[data-ok]").click()
        # Beforehand, the dialog says what scheduled backups take; afterwards, the page says what they're missing.
        page.click("[data-action=schedule]")
        room = page.locator("#sc-room")
        eight = room.inner_text()
        assert eight.startswith("Needs about ") and eight.endswith("each, and one more while it's made.")
        page.fill("#sc-keep", "100")
        assert room.inner_text() != eight
        page.fill("#sc-folder", str(tmp_path / "drive"))
        page.fill("#bk-pass", "a long backup passphrase")
        page.fill("#bk-pass2", "a long backup passphrase")
        page.click("[data-save]")
        page.locator(".warn-text", has_text="Some files of Head CT, Mar 11, 2024 are damaged").wait_for()
        assert not s.errors
        s.close()
        c.close()
    finally:
        server.stop()
