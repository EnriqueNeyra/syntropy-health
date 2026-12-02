"""The Mac window with a real WKWebView (tests/desktop_pin_harness.py), opening a joined server's door: HTTPS with a key
nothing vouches for, trusted for the key this computer paired with and no other."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

if sys.platform != "darwin":
    pytest.skip("the Mac window", allow_module_level=True)
pytest.importorskip("webview")
pytest.importorskip("WebKit")
pytest.importorskip("Security")

HARNESS = Path(__file__).with_name("desktop_pin_harness.py")


@pytest.fixture(scope="module")
def seen(tmp_path_factory) -> dict:
    out = tmp_path_factory.mktemp("pinning") / "result.json"
    proc = subprocess.run([sys.executable, str(HARNESS), str(out)], capture_output=True, text=True, timeout=120, check=False)
    assert out.exists(), f"The window's test run ended early:\n{proc.stdout}\n{proc.stderr}"
    return {**json.loads(out.read_text()), "log": proc.stderr}


def story(seen) -> str:
    return "\n".join([*(json.dumps(step) for step in seen["trace"]), str(seen.get("error")), seen["log"][-4000:]])


def test_the_joined_server_opens_by_its_pinned_key(seen):
    assert seen["pinned_ok"] is True, story(seen)
    assert seen["refused_so_far"] == 0


def test_another_server_nothing_vouches_for_is_still_refused(seen):
    # Not the joined server: the system's own checks, which refuse a certificate like this one.
    assert seen["other_served"] == [], story(seen)
    assert (seen["other_page"].get("m") or {}).get("who") != "other"
    assert seen["refused_after_other"] == 0          # nothing to do with the pin, so nothing to say about it


def test_the_sign_in_sheet_comes_back_to_the_joined_server_by_the_same_pin(seen):
    assert seen["sheet_pinned_ok"] is True, story(seen)


def test_another_key_at_the_joined_servers_address_is_refused_and_said(seen):
    assert seen["refused_in_sheet"] >= 1 and seen["refused_in_window"] >= 1, story(seen)
    assert (seen["sheet_after_swap"].get("m") or {}).get("who") != "impostor"
    assert (seen["swapped"].get("m") or {}).get("who") != "impostor"
    assert seen["impostor_served"] == [], story(seen)       # it never got a request: refused before one was sent


def test_leaving_the_joined_server_forgets_what_the_window_kept_for_it_alone(seen):
    assert "127.0.0.1:__Host-syntropy_screen" in seen["cookies_before"], story(seen)
    assert not any(c.endswith("__Host-syntropy_screen") for c in seen["cookies_after"]), story(seen)
    assert "localhost:elsewhere" in seen["cookies_after"]
