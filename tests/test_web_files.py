"""The web app's own files: kept by the browser for good, sent packed, and never a mix of two versions."""
from __future__ import annotations

import gzip
import os
import re
import shutil

import httpx
import pytest
from fastapi import FastAPI

from app.core.web_files import FOR_GOOD, WebFiles
from app.main import STATIC_DIR

LISTED = re.compile(r'(?:href|src)="(/static/[^"]+)"')


def _named(html: str) -> list[str]:
    return LISTED.findall(html)


def test_the_page_names_its_files_where_they_can_be_kept_for_good(client):
    page = client.get("/")
    assert page.headers["cache-control"] == "no-cache"
    named = _named(page.text)
    assert len(named) > 20 and all(re.match(r"/static/v-[0-9a-f]{16}/", name) for name in named)
    for name in named:
        got = client.get(name)
        assert got.status_code == 200, name
        assert got.headers["cache-control"] == FOR_GOOD, name
        assert got.headers["x-content-type-options"] == "nosniff" and "content-security-policy" in got.headers


def test_an_address_the_app_makes_up_gets_the_same_page(client):
    assert client.get("/somewhere").text == client.get("/").text


def test_every_script_the_first_screen_needs_is_listed_with_all_it_imports(client):
    listed = re.findall(r'rel="modulepreload" href="/static/v-\w+/([^"]+)"', client.get("/").text)
    assert listed[0] == "js/app.js" and "js/views/overview.js" in listed and len(listed) == len(set(listed))
    for name in listed:
        source = (STATIC_DIR / name).read_text(encoding="utf-8")
        for wanted in re.findall(r'^(?:import|export)[^"\';]*["\'](\.{1,2}/[^"\']+\.js)["\']', source, re.M):
            target = ((STATIC_DIR / name).parent / wanted).resolve().relative_to(STATIC_DIR.resolve()).as_posix()
            assert target in listed, f"{name} imports {target}, which would be found out about late"


def test_scripts_and_styles_are_sent_packed_to_browsers_that_take_it(client):
    for name in ("js/app.js", "css/app.css"):
        body = (STATIC_DIR / name).read_bytes()
        with client.stream("GET", f"/static/{name}", headers={"Accept-Encoding": "gzip"}) as packed:
            raw = b"".join(packed.iter_raw())
        assert packed.headers["content-encoding"] == "gzip" and packed.headers["vary"] == "Accept-Encoding"
        assert gzip.decompress(raw) == body and len(raw) < len(body) / 2.5
        plain = client.get(f"/static/{name}", headers={"Accept-Encoding": "identity"})
        assert "content-encoding" not in plain.headers and plain.content == body
    assert client.get("/static/js/app.js").headers["content-type"].startswith("text/javascript")
    assert client.get("/static/css/app.css").headers["content-type"].startswith("text/css")


def test_a_plain_address_is_asked_about_each_time_and_answered_cheaply(client):
    first = client.get("/static/js/app.js")
    assert first.headers["cache-control"] == "no-cache"
    again = client.get("/static/js/app.js", headers={"If-None-Match": first.headers["etag"]})
    assert again.status_code == 304 and not again.content
    assert client.get("/static/fonts/Satoshi-Variable.woff2").headers["cache-control"] == FOR_GOOD


@pytest.mark.parametrize("name", ["../main.py", "../../app/main.py", "%2e%2e/main.py", "js/nothing.js", "js", "", "js/app.js%00.js", "%00.js",
                                  f"js/{'x' * 300}.js"])
def test_nothing_outside_the_folder_and_nothing_missing(client, name):
    version = re.search(r"/static/(v-\w+)/", client.get("/").text)[1]
    for base in ("/static/", f"/static/{version}/"):
        got = client.get(base + name)
        assert got.status_code == 404 or "Syntropy Health" in got.text and "def create_app" not in got.text, base + name
        assert "import FastAPI" not in got.text


async def test_files_that_change_get_a_new_address_and_the_old_one_is_no_longer_kept(tmp_path):
    root = tmp_path / "static"
    shutil.copytree(STATIC_DIR, root)
    app = FastAPI()
    files = WebFiles(root)
    app.mount("/static", files)
    before = _named(files.page())
    assert files.page() == files.page()
    (root / "js" / "ui.js").write_bytes((root / "js" / "ui.js").read_bytes() + b"\n// new\n")
    after = _named(files.page())
    assert set(before).isdisjoint(after)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://here") as here:
        old = await here.get(next(n for n in before if n.endswith("/js/ui.js")))
        new = await here.get(next(n for n in after if n.endswith("/js/ui.js")))
    assert old.text == new.text and new.text.endswith("// new\n")       # what's here now, to both
    assert new.headers["cache-control"] == FOR_GOOD and "immutable" not in old.headers.get("cache-control", "")
    # The page hasn't been looked at since this one changed, so the address it's asked for at still stands for the old one.
    (root / "js" / "app.js").write_bytes((root / "js" / "app.js").read_bytes() + b"\n// newer\n")
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://here") as here:
        early = await here.get(next(n for n in after if n.endswith("/js/app.js")))
        other = await here.get(next(n for n in after if n.endswith("/js/ui.js")))
    assert early.text.endswith("// newer\n") and "immutable" not in early.headers.get("cache-control", "")
    assert other.headers["cache-control"] == FOR_GOOD


@pytest.mark.skipif(os.name == "nt" or getattr(os, "geteuid", lambda: 1)() == 0, reason="needs a file this user can't read")
async def test_a_file_that_cannot_be_read_does_not_take_the_page_with_it(tmp_path):
    root = tmp_path / "static"
    shutil.copytree(STATIC_DIR, root)
    app = FastAPI()
    files = WebFiles(root)
    app.mount("/static", files)
    (root / "js" / "stray.js").write_text("// left behind")
    (root / "js" / "stray.js").chmod(0)
    version = re.search(r"/static/(v-\w+)/", files.page())[1]
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://here") as here:
        assert (await here.get(f"/static/{version}/js/stray.js")).status_code == 404
        assert (await here.get(f"/static/{version}/js/app.js")).headers["cache-control"] == FOR_GOOD


def test_a_file_is_held_once_however_its_name_is_written(client):
    from app.core.web_files import WebFiles
    client.get("/")
    files = next(route.app for route in client.app.routes if isinstance(getattr(route, "app", None), WebFiles))
    client.get("/static/js/app.js")
    held = len(files._files)
    for name in ("JS/app.js", "js/APP.js", "js/./app.js", "js//app.js"):
        client.get(f"/static/{name}")
    assert len(files._files) == held
