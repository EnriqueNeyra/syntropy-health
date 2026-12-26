"""The Mac and Windows apps' updater (desktop/updater.py): what it downloads is checked before anything is installed, it
leaves the person's window alone, and an update that doesn't take is undone and reported instead of retried."""

from __future__ import annotations

import base64
import errno
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "desktop"))
import updater  # noqa: E402

from app.core import db, windows  # noqa: E402
from app.services import updates  # noqa: E402

APP = b"the new app"
WHEEL = f"{'0' * 64}  {updates.wheel_name('9.1.0')}\n"
SUMS_OK = f"{hashlib.sha256(APP).hexdigest()}  {updates.MAC_ASSET}\n{WHEEL}"
KEY = Ed25519PrivateKey.generate()       # stands in for the one that signs releases
DMG_URL, SUMS_URL, SIG_URL = "https://github.com/x/mac.dmg", "https://github.com/x/SHA256SUMS", "https://github.com/x/SHA256SUMS.sig"


def _release(sums: str = SUMS_OK, signature: bytes | None = None, signed: bool = True) -> dict:
    assets = {updates.MAC_ASSET: DMG_URL, updates.CHECKSUMS_ASSET: f"mem:{sums}"}
    if signed:
        signature = KEY.sign(sums.encode()) if signature is None else signature
        assets[updates.SIGNATURE_ASSET] = "sig:" + base64.b64encode(signature).decode()
    return {"version": "9.1.0", "url": "https://example.test/release", "assets": assets}


def _from_memory(url, dest, limit=updater.MAX_DOWNLOAD):
    if url == DMG_URL:
        dest.write_bytes(APP)
    elif url.startswith("mem:"):
        dest.write_bytes(url[4:].encode())       # as from the network: text mode would write \r\n on Windows
    else:
        dest.write_bytes(base64.b64decode(url[4:]))


@pytest.fixture
def mac(monkeypatch, tmp_path):
    """An updater on a "Mac" whose downloads come from memory and whose install steps only record what they got."""
    public = KEY.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    monkeypatch.setattr(updates, "RELEASE_PUBLIC_KEY", base64.b64encode(public).decode())
    monkeypatch.setattr(updater, "_download", _from_memory)
    monkeypatch.setattr(updater.sys, "platform", "darwin")
    monkeypatch.setattr(updater, "WAIT_TICK", 0.01)
    monkeypatch.setattr(updates, "auto_on", lambda: True)
    state = SimpleNamespace(hidden=False, staged=[], swapped=[], progress=[], quit=threading.Event(), discarded=[], on_stage=None,
                            once_waiting=[])

    def stage(self, file):
        state.staged.append(file.read_bytes())
        self.staged = file
        if state.on_stage:
            state.on_stage()

    monkeypatch.setattr(updater.Updater, "_stage_mac", stage)
    monkeypatch.setattr(updater.Updater, "_swap_mac", lambda self, background: state.swapped.append(background))
    monkeypatch.setattr(updater.Updater, "_discard_staged", lambda self: state.discarded.append(True))

    def progress(s, _d):
        state.progress.append(s)
        if s == "waiting":
            while state.once_waiting:
                threading.Thread(target=state.once_waiting.pop(0)).start()

    return updater.Updater(tmp_path / "updates", lambda: state.hidden, state.quit.set, progress), state


def _once_waiting(state, fn):
    """Does it from another thread, as the window or the owner would, once the updater says it's waiting. A timer here
    raced the download: on a machine that stalled, the window was already closed by the time the updater looked, and
    it never waited at all."""
    state.once_waiting.append(fn)


def test_installs_a_checked_download(mac):
    u, state = mac
    u(_release(), False)
    assert state.staged == [APP] and state.swapped == [False]
    assert state.progress == ["downloading", "installing"]
    assert state.quit.wait(3)
    attempt = json.loads((u.folder / updater.ATTEMPT).read_text())
    assert attempt["version"] == "9.1.0" and attempt["at"] <= time.time()


def test_automatic_updates_wait_for_the_window_to_close(mac):
    u, state = mac
    _once_waiting(state, lambda: setattr(state, "hidden", True))
    u(_release(), True)
    assert state.progress == ["downloading", "waiting", "installing"]
    assert state.swapped == [True]       # reopens in the background, as it was


def test_turning_automatic_updates_off_cancels_the_wait(mac, monkeypatch):
    u, state = mac
    _once_waiting(state, lambda: monkeypatch.setattr(updates, "auto_on", lambda: False))
    u(_release(), True)
    assert state.progress == ["downloading", "waiting", None]
    assert not state.staged and not state.swapped and not state.quit.is_set()


def test_turning_them_off_during_the_download_counts_with_the_window_closed_too(mac, monkeypatch):
    u, state = mac
    state.hidden = True
    monkeypatch.setattr(updates, "auto_on", lambda: False)
    u(_release(), True)
    assert state.progress == ["downloading", None]
    assert not state.staged and not state.swapped and not state.quit.is_set()


def test_asking_to_install_now_ends_the_wait(mac):
    u, state = mac
    _once_waiting(state, u.install_now)
    u(_release(), True)
    assert state.swapped == [False]      # the window is open, so it comes back with its window
    assert state.quit.wait(3)


def test_reopening_the_window_while_it_prepares_goes_back_to_waiting(mac):
    u, state = mac
    state.hidden = True

    def reopened():
        state.hidden = False
        _once_waiting(state, lambda: setattr(state, "hidden", True))

    state.on_stage = reopened
    u(_release(), True)
    assert state.progress == ["downloading", "installing", "waiting", "installing"]
    assert state.swapped == [True]


def test_reopening_and_turning_it_off_throws_the_prepared_copy_away(mac, monkeypatch):
    u, state = mac
    state.hidden = True

    def reopened():
        state.hidden = False
        monkeypatch.setattr(updates, "auto_on", lambda: False)

    state.on_stage = reopened
    u(_release(), True)
    assert state.discarded == [True] and not state.swapped and not state.quit.is_set()


@pytest.mark.parametrize("press", [True, False])
def test_a_download_waiting_for_the_window_is_dropped_once_another_release_is_out(mac, fresh_state, monkeypatch, press):
    """A newer one, or the one before when this was taken back: neither closing the window nor Install puts it in."""
    from app.core import settings
    u, state = mac
    release = _release()
    settings.set("updates.latest", release)
    monkeypatch.setattr(updates, "_taking", release["version"])

    def another_comes_out():
        settings.set("updates.latest", {**release, "version": "99.9.9"})
        u.install_now() if press else setattr(state, "hidden", True)

    _once_waiting(state, another_comes_out)
    u(release, True)
    assert state.progress == ["downloading", "waiting", None] and not state.swapped and not state.quit.is_set()


def test_the_menus_update_goes_in_whatever_this_computers_own_database_remembers(mac, fresh_state):
    """An app that opens another computer's server asks GitHub itself. Its own database still has what was out before it joined."""
    from app.core import settings
    u, state = mac
    release = _release()
    settings.set("updates.latest", {**release, "version": "1.0.0"})
    u(release, False)
    assert state.progress == ["downloading", "installing"] and state.swapped == [False]


def test_refuses_a_download_that_doesnt_match(mac):
    u, state = mac
    with pytest.raises(updater.UpdateError, match="checksum"):
        u(_release(f"{'0' * 64}  {updates.MAC_ASSET}\n{WHEEL}"), False)
    with pytest.raises(updater.UpdateError, match="checksum"):
        u(_release(WHEEL), False)       # no entry for this file
    assert not state.staged and not state.quit.is_set()


def test_a_release_without_this_computers_app(mac):
    u, _ = mac
    with pytest.raises(updater.UpdateError, match="no app for this computer"):
        u({"version": "9.1.0", "url": "https://example.test/release", "assets": {}}, False)


# ---------------------------------------------------------------------------
# The release key
# ---------------------------------------------------------------------------

def test_the_app_has_the_release_key():
    # The apps people have trust only this one: with any other here, none of them could ever update again.
    assert updates.RELEASE_PUBLIC_KEY == "TqpPoBhrShtwDPtEGjf50TzfKN+QQlKfqb5Jt1QcLwI="


def test_without_a_signature_nothing_installs(mac):
    u, state = mac
    with pytest.raises(updater.UpdateError, match="isn't signed"):
        u(_release(signed=False), False)
    assert not state.staged


@pytest.mark.parametrize("bad", [b"", b"x" * 64, None])
def test_a_wrong_signature_stops_it_before_the_app_is_even_downloaded(mac, bad):
    u, state = mac
    other = Ed25519PrivateKey.generate().sign(SUMS_OK.encode())
    with pytest.raises(updater.UpdateError, match="signature isn't valid"):
        u(_release(signature=bad if bad is not None else other), False)
    assert not state.staged and not (u.folder / updates.MAC_ASSET).exists()


def test_a_signature_for_other_checksums_is_refused(mac):
    u, _ = mac
    forged = f"{'0' * 64}  {updates.MAC_ASSET}\n"
    with pytest.raises(updater.UpdateError, match="signature isn't valid"):
        u(_release(forged, signature=KEY.sign(SUMS_OK.encode())), False)


def test_an_old_signed_release_cant_pose_as_a_new_one(mac):
    # Someone able to publish, but without the key, reattaching version 9.1.0's signed files to a release called 9.2.0.
    u, state = mac
    with pytest.raises(updater.UpdateError, match="aren't those of version 9.2.0"):
        u({**_release(), "version": "9.2.0"}, False)
    assert not state.staged


def test_a_build_without_a_key_needs_no_signature(mac, monkeypatch):
    monkeypatch.setattr(updates, "RELEASE_PUBLIC_KEY", "")       # a fork's
    u, state = mac
    u(_release(signed=False), False)
    assert state.staged == [APP]


def test_a_broken_built_in_key_fails_closed():
    assert not updates.signature_is_valid(b"x", b"y" * 64, "not base64!")
    assert not updates.signature_is_valid(b"x", b"y" * 64, base64.b64encode(b"short").decode())


@pytest.fixture
def key_maker(tmp_path, monkeypatch):
    """scripts/new_release_key.py with a home folder and a `gh` of its own, which writes down what it's asked and given."""
    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    import new_release_key
    home, code, tools = tmp_path / "home", tmp_path / "updates.py", tmp_path / "bin"
    home.mkdir()
    tools.mkdir()
    code.write_text('A = 1\nRELEASE_PUBLIC_KEY = ""\n')
    (tools / "gh").write_text(f"""#!{sys.executable}
import json, os, sys
here = {str(tmp_path)!r}
with open(here + "/asked", "a") as f:
    f.write(json.dumps([sys.argv[1:], any("PRIVATE" in value for value in os.environ.values())]) + "\\n")
if sys.argv[1:3] == ["secret", "list"]:
    print(open(here + "/secrets").read())
if sys.argv[1:3] == ["secret", "set"]:
    open(here + "/given", "wb").write(sys.stdin.buffer.read())
    if os.path.exists(here + "/fails"):
        sys.exit(open(here + "/fails").read())
""")
    (tools / "gh").chmod(0o755)
    (tmp_path / "secrets").write_text('[{"name": "APPLE_ID"}]')
    monkeypatch.setenv("PATH", str(tools))
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setattr(new_release_key, "CODE", code)
    return SimpleNamespace(run=new_release_key.main, at=tmp_path, file=home / new_release_key.FILE, code=code)


@pytest.mark.skipif(sys.platform == "win32", reason="its owner has a Mac")
def test_the_key_maker_makes_a_key_that_works_and_never_shows_it(key_maker, capfd):
    old = os.umask(0)      # whatever the computer's own setting is
    try:
        key_maker.run()
    finally:
        os.umask(old)
    out, err = capfd.readouterr()
    given = (key_maker.at / "given").read_bytes()
    assert given == key_maker.file.read_bytes() and key_maker.file.stat().st_mode & 0o777 == 0o600
    private = serialization.load_pem_private_key(given, None)
    public = re.search(r'^RELEASE_PUBLIC_KEY = "(.+)"$', out, re.M).group(1)
    assert updates.signature_is_valid(b"sums", private.sign(b"sums"), public)
    asked = (key_maker.at / "asked").read_text()
    for part in [line for line in given.decode().splitlines() if line and "-----" not in line] + ["PRIVATE KEY"]:
        assert part not in out + err + asked, "it's on the screen or in a command"
    assert str(key_maker.file) in out and "password manager" in out
    commands, in_environment = zip(*map(json.loads, asked.splitlines()))
    assert not any(in_environment) and commands[-1] == ["secret", "set", "RELEASE_SIGNING_KEY", "--repo", "EnriqueNeyra/syntropy-health", "--env", "release"] and len(commands) == 2


@pytest.mark.skipif(sys.platform == "win32", reason="its owner has a Mac")
@pytest.mark.parametrize("before, says", [
    (lambda k: (k.at / "secrets").write_text('[{"name": "RELEASE_SIGNING_KEY"}]'), "exists already"),
    (lambda k: k.code.write_text('RELEASE_PUBLIC_KEY = "abc="\n'), "a public key in app/services/updates.py already"),
    (lambda k: k.code.write_text("RELEASE_PUBLIC_KEY = key()\n"), "isn't where it's expected"),
    (lambda k: k.file.write_text("the one from before"), "is there already"),
    (lambda k: (k.at / "secrets").write_text("Not Found"), "couldn't be asked"),
    (lambda k: (k.at / "bin/gh").unlink(), "couldn't be asked"),
    (lambda k: (k.at / "fails").write_text('failed to set secret "X": HTTP 403: Resource not accessible'), "GitHub refused it")])
def test_the_key_maker_makes_none_when_there_may_be_one(key_maker, capfd, before, says):
    before(key_maker)
    had = key_maker.file.read_bytes() if key_maker.file.exists() else None
    with pytest.raises(SystemExit) as stopped:
        key_maker.run()
    assert says in str(stopped.value) and "PRIVATE" not in str(stopped.value) + "".join(capfd.readouterr())
    assert (key_maker.file.read_bytes() if key_maker.file.exists() else None) == had, "a key nothing uses is left behind"
    assert (key_maker.at / "given").exists() == ("refused" in says)


@pytest.mark.skipif(sys.platform == "win32", reason="its owner has a Mac")
@pytest.mark.parametrize("how", ["HTTP 502: Bad Gateway", "HTTP 408: Request Timeout", "read: connection reset by peer", "ctrl-c"])
def test_a_key_github_may_have_is_kept(key_maker, capfd, monkeypatch, how):
    """It could be the only copy of what signs every release from then on."""
    if how == "ctrl-c":
        import new_release_key
        run = subprocess.run

        def interrupted(call, **given):
            done = run(call, **given)
            if "set" in call:
                raise KeyboardInterrupt
            return done
        monkeypatch.setattr(new_release_key, "subprocess", SimpleNamespace(run=interrupted))
    else:
        (key_maker.at / "fails").write_text(how)
    with pytest.raises(SystemExit) as stopped:
        key_maker.run()
    said = str(stopped.value)
    assert key_maker.file.read_bytes() == (key_maker.at / "given").read_bytes() and key_maker.file.stat().st_mode & 0o777 == 0o600
    assert "isn't known" in said and str(key_maker.file) in said and "gh secret list --repo" in said and "PRIVATE" not in said + "".join(capfd.readouterr())
    public = re.search(r'^RELEASE_PUBLIC_KEY = "(.+)"$', said, re.M).group(1)
    assert updates.signature_is_valid(b"sums", serialization.load_pem_private_key(key_maker.file.read_bytes(), None).sign(b"sums"), public)
    with pytest.raises(SystemExit, match="from an earlier run. If `gh secret list") as again:      # as after the terminal was closed on it
        key_maker.run()
    assert f'RELEASE_PUBLIC_KEY = "{public}"' in str(again.value) and "PRIVATE" not in str(again.value)


@pytest.mark.skipif(sys.platform == "win32", reason="its owner has a Mac")
def test_a_secret_whose_key_nobody_has_can_go(key_maker):
    (key_maker.at / "secrets").write_text('[{"name": "RELEASE_SIGNING_KEY"}]')
    with pytest.raises(SystemExit, match="If nobody has it.* no app trusts it yet.*`gh secret delete RELEASE_SIGNING_KEY --repo EnriqueNeyra/syntropy-health --env release`"):
        key_maker.run()


def test_the_release_workflow_can_read_the_key_from_the_code():
    # desktop.yml reads this line with sed, and fails a release when the key's there and the secret isn't.
    text = (ROOT / "app/services/updates.py").read_text()
    assert re.search(r'^RELEASE_PUBLIC_KEY = "[^"]*"$', text, re.M)
    workflow = (ROOT / ".github/workflows/desktop.yml").read_text()
    assert "app/services/updates.py" in workflow and "openssl pkeyutl -sign -rawin" in workflow and "::error::The apps check" in workflow


# ---------------------------------------------------------------------------
# Where downloads may come from
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("url,ok", [
    ("https://github.com/EnriqueNeyra/syntropy-health/releases/download/v1/x.dmg", True),
    ("https://objects.githubusercontent.com/x", True), ("https://release-assets.githubusercontent.com/x", True),
    ("http://github.com/x", False), ("https://github.com.evil.example/x", False), ("https://evilgithub.com/x", False),
    ("https://evilgithubusercontent.com/x", False), ("https://example.test/x", False), ("file:///etc/passwd", False),
    ("https://[bad/", False), ("", False)])
def test_only_github_over_https(url, ok):
    assert updates.trusted_asset_url(url) is ok


@pytest.fixture
def local_site():
    """GitHub serves release files through a redirect."""
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            if self.path == "/release/mac.dmg":
                self.send_response(302)
                self.send_header("Location", "/storage/mac.dmg")
                self.end_headers()
            elif self.path == "/storage/mac.dmg":
                self.send_response(200)
                self.send_header("Content-Length", str(len(APP)))
                self.end_headers()
                self.wfile.write(APP)
            else:
                self.send_error(404)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()


def test_download_follows_the_release_redirect(tmp_path, local_site, monkeypatch):
    monkeypatch.setattr(updates, "trusted_asset_url", lambda url: True)
    updater._download(f"{local_site}/release/mac.dmg", tmp_path / "mac.dmg")
    assert (tmp_path / "mac.dmg").read_bytes() == APP
    with pytest.raises(updater.UpdateError, match="couldn't be downloaded"):
        updater._download(f"{local_site}/missing", tmp_path / "missing")


def test_download_refuses_an_address_elsewhere(tmp_path):
    with pytest.raises(updater.UpdateError, match="other than GitHub"):
        updater._download("http://example.test/mac.dmg", tmp_path / "mac.dmg")


def test_download_refuses_a_redirect_elsewhere(tmp_path, local_site, monkeypatch):
    monkeypatch.setattr(updates, "trusted_asset_url", lambda url: url.endswith("/release/mac.dmg"))
    with pytest.raises(updater.UpdateError, match="other than GitHub"):
        updater._download(f"{local_site}/release/mac.dmg", tmp_path / "mac.dmg")


def test_download_stops_at_the_limit(tmp_path, local_site, monkeypatch):
    monkeypatch.setattr(updates, "trusted_asset_url", lambda url: True)
    with pytest.raises(updater.UpdateError, match="far larger"):
        updater._download(f"{local_site}/release/mac.dmg", tmp_path / "mac.dmg", limit=3)


# ---------------------------------------------------------------------------
# Signatures on a Mac
# ---------------------------------------------------------------------------

def _done(code=0, stdout="", stderr=""):
    return subprocess.CompletedProcess([], code, stdout, stderr)


@pytest.mark.parametrize("result,answer", [
    (_done(stderr="Identifier=x\nTeamIdentifier=RJ2YA2S2C8\n"), "RJ2YA2S2C8"),
    (_done(stderr="Identifier=x\nSignature=adhoc\nTeamIdentifier=not set\n"), None),
    (_done(1, stderr="/x: code object is not signed at all\n"), None)])
def test_who_signed_this_app(monkeypatch, result, answer):
    monkeypatch.setattr(updater, "_run", lambda cmd: result)
    assert updater.Updater._signed_by(Path("/x")) == answer


@pytest.mark.parametrize("result", [_done(1, stderr="codesign: something went wrong"), _done(stderr="TeamIdentifier=<a lie>\n"), _done(127)])
def test_if_codesign_cant_say_nothing_installs(monkeypatch, result):
    monkeypatch.setattr(updater, "_run", lambda cmd: result)
    if result.returncode == 0 and "lie" not in result.stderr:
        pytest.fail("bad test")
    with pytest.raises(updater.UpdateError, match="couldn't be read"):
        updater.Updater._signed_by(Path("/x"))


@pytest.fixture
def stage(monkeypatch, tmp_path):
    """_stage_mac with the system's tools stood in for: a bundle someone renamed, and a disk image holding the usual name."""
    bundle = tmp_path / "Apps" / "Renamed.app"
    (bundle / "Contents" / "MacOS").mkdir(parents=True)
    exe = bundle / "Contents" / "MacOS" / "Syntropy Health"
    exe.write_text("")
    monkeypatch.setattr(updater.sys, "executable", str(exe))
    mount = tmp_path / "mount"
    (mount / updater.APP_BUNDLE).mkdir(parents=True)
    monkeypatch.setattr(updater.tempfile, "mkdtemp", lambda prefix: str(mount))
    ran = []
    answers = {"team": "RJ2YA2S2C8", "verify": 0, "require": 0}

    def run(cmd):
        ran.append(cmd)
        if cmd[0] == "codesign" and cmd[1] == "-dv":
            return _done(stderr=f"TeamIdentifier={answers['team']}\n")
        if cmd[0] == "codesign":
            return _done(answers["require"] if any(c.startswith("-R=") for c in cmd) else answers["verify"])
        if cmd[0] == "ditto":
            Path(cmd[2]).mkdir()
        return _done()

    monkeypatch.setattr(updater, "_run", run)
    u = updater.Updater(tmp_path / "updates", lambda: False, lambda: None, lambda s, d: None)
    dmg = tmp_path / "update.dmg"
    dmg.write_bytes(APP)
    return SimpleNamespace(u=u, dmg=dmg, ran=ran, answers=answers, bundle=bundle, mount=mount)


def test_a_signed_app_requires_the_same_developer_and_app(stage):
    stage.u._stage_mac(stage.dmg)
    require = next(c for cmd in stage.ran for c in cmd if c.startswith("-R="))
    assert 'identifier "io.syntropyhealth.desktop"' in require and 'leaf[subject.OU] = "RJ2YA2S2C8"' in require and "anchor apple generic" in require
    assert stage.u.staged == stage.bundle.with_name(".Renamed.app.update") and stage.u.staged.exists()


def test_a_renamed_app_still_finds_the_new_one(stage):
    # A bundle renamed Syntropy.app could never update, and blamed the download.
    stage.u._stage_mac(stage.dmg)
    assert ["ditto", str(stage.mount / updater.APP_BUNDLE), str(stage.u.staged)] in stage.ran


def test_another_developers_app_is_refused(stage):
    stage.answers["require"] = 3
    with pytest.raises(updater.UpdateError, match="same developer"):
        stage.u._stage_mac(stage.dmg)
    assert stage.u.staged is None
    assert any(cmd[:2] == ["hdiutil", "detach"] for cmd in stage.ran)


def test_a_broken_signature_is_refused(stage):
    stage.answers["verify"] = 1
    with pytest.raises(updater.UpdateError, match="isn't valid"):
        stage.u._stage_mac(stage.dmg)


@pytest.mark.parametrize("newest, installs", [(-1, False), (0, True), (1, True)])
def test_a_release_that_doesnt_know_the_database_yet_is_refused_before_anything_is_replaced(stage, newest, installs):
    """The version here is a build from before its own release, and has upgraded the database further than the release can read."""
    from app.core import db
    folder = stage.mount / updater.APP_BUNDLE / "Contents/Resources/app/core/migrations"
    folder.mkdir(parents=True)
    for number in (1, db.newest_schema() + newest):
        (folder / f"{number:03d}_something.sql").write_text("")
    if installs:
        stage.u._stage_mac(stage.dmg)
        assert stage.u.staged
        return
    with pytest.raises(updater.UpdateError, match="can't open your records yet"):
        stage.u._stage_mac(stage.dmg)
    assert stage.u.staged is None and not any(cmd[0] == "ditto" for cmd in stage.ran)
    assert any(cmd[:2] == ["hdiutil", "detach"] for cmd in stage.ran)


def test_a_download_without_the_app_is_refused(stage):
    shutil.rmtree(stage.mount / updater.APP_BUNDLE)
    with pytest.raises(updater.UpdateError, match="doesn't contain"):
        stage.u._stage_mac(stage.dmg)


# ---------------------------------------------------------------------------
# Signatures on Windows
# ---------------------------------------------------------------------------

def _windows_signatures(monkeypatch, current, new):
    monkeypatch.setattr(updater.sys, "executable", "C:/App/Syntropy Health.exe")
    monkeypatch.setattr(updater.Updater, "_signature", staticmethod(lambda path: new if "setup" in str(path) else current))
    return updater.Updater(Path("."), lambda: True, lambda: None, lambda s, d: None)


@pytest.mark.parametrize("current,new", [(("NotSigned", None), ("NotSigned", None)), (("NotSigned", None), ("Valid", "AB")), (("Valid", "AB"), ("Valid", "AB"))])
def test_windows_signature_passes(monkeypatch, current, new):
    _windows_signatures(monkeypatch, current, new)._check_windows(Path("C:/x/setup.exe"))


@pytest.mark.parametrize("current,new", [
    (("Valid", "AB"), ("NotSigned", None)), (("Valid", "AB"), ("Valid", "CD")), (("Valid", "AB"), ("HashMismatch", "AB")), (("Valid", "AB"), ("Unknown", None)),
    (("Unknown", None), ("Valid", "AB")), (("HashMismatch", "AB"), ("HashMismatch", "AB"))])
def test_windows_signature_fails_closed(monkeypatch, current, new):
    # PowerShell returning nothing used to skip the check.
    with pytest.raises(updater.UpdateError):
        _windows_signatures(monkeypatch, current, new)._check_windows(Path("C:/x/setup.exe"))


def test_a_pc_that_doesnt_allow_powershell_is_told_how_to_update(monkeypatch):
    with pytest.raises(updater.UpdateError, match="Download the new version from https://health.syntropylabs.io and open it"):
        _windows_signatures(monkeypatch, ("Unknown", None), ("Unknown", None))._check_windows(Path("C:/x/setup.exe"))


@pytest.mark.parametrize("output,answer", [("Valid|AB12\n", ("Valid", "AB12")), ("NotSigned|\n", ("NotSigned", None)), ("", ("Unknown", None))])
def test_windows_signature_is_read(monkeypatch, output, answer):
    monkeypatch.setattr(updater, "_run", lambda cmd, env=None: _done(stdout=output))
    assert updater.Updater._signature(Path("C:/x")) == answer


def test_windows_signature_gets_its_path_in_a_way_powershell_reads(monkeypatch):
    # powershell.exe joins everything after -Command into one command and leaves $args empty: a path passed after it was
    # a parse error, so no signature could ever be read, and every Windows update was refused once that counted.
    path = Path("C:/Users/O'Brien [x]/Syntropy Health.exe")
    monkeypatch.setenv("PSModulePath", r"C:\Program Files\PowerShell\7\Modules")      # started from PowerShell 7
    seen = {}
    monkeypatch.setattr(updater, "_run", lambda cmd, env=None: seen.update(cmd=cmd, env=env) or _done(stdout="Valid|AB12\n"))
    updater.Updater._signature(path)
    command = seen["cmd"][seen["cmd"].index("-Command") + 1:]
    assert len(command) == 1 and str(path) not in command[0] and "$args" not in command[0]
    assert seen["env"][re.search(r"-LiteralPath \$env:(\w+)", command[0]).group(1)] == str(path)
    assert seen["env"]["PATH"] == os.environ["PATH"]
    assert not any(k.upper() == "PSMODULEPATH" for k in seen["env"])


@pytest.mark.parametrize("failure", [FileNotFoundError("powershell"), subprocess.TimeoutExpired("powershell", 300)])
def test_windows_signature_without_powershell_is_no_answer(monkeypatch, failure):
    def fails(cmd, env=None):
        raise failure
    monkeypatch.setattr(updater, "_run", fails)
    assert updater.Updater._signature(Path("C:/x")) == ("Unknown", None)


@pytest.mark.skipif(sys.platform != "win32", reason="the real PowerShell")
def test_windows_signature_of_real_programs(tmp_path):
    system = Path(os.environ["ComSpec"])
    status, signer = updater.Updater._signature(system)
    assert status == "Valid" and signer
    awkward = tmp_path / "O'Brien [x] é" / "Syntropy Health.exe"
    awkward.parent.mkdir()
    shutil.copy(system, awkward)
    assert updater.Updater._signature(awkward)[0] in ("Valid", "NotSigned")


def test_the_windows_build_runs_the_signature_check_on_the_real_app():
    # Every other test stands in for PowerShell, which is how a check that could never succeed went unnoticed.
    workflow = (ROOT / ".github/workflows/apps.yml").read_text()
    assert "_check_windows" in workflow and "_signature" in workflow


class FakeScript:
    """Popen's answer for the update script: ``runs`` says whether it gets as far as its first line."""

    def __init__(self, folder, runs=True, returncode=None):
        self.folder, self.runs, self.returncode = folder, runs, returncode
        self.killed = False

    def __call__(self, args, **kw):
        self.args, self.kw = args, kw
        if self.runs:
            (self.folder / updater.RUNNING_MARK).write_text("1234")
        return self

    def poll(self):
        return self.returncode

    def kill(self):
        self.killed = True


def _windows_updater(monkeypatch, tmp_path, script, name=updater.WINDOWS_APP):
    monkeypatch.setattr(updater.sys, "executable", str(tmp_path / "O'Brien" / name))
    monkeypatch.setattr(updater.subprocess, "Popen", script)
    script.folder.mkdir(exist_ok=True)
    return updater.Updater(script.folder, lambda: True, lambda: None, lambda s, d: None)


def test_windows_update_starts_its_script_with_paths_as_parameters(monkeypatch, tmp_path):
    started = FakeScript(tmp_path / "updates")
    _windows_updater(monkeypatch, tmp_path, started)._start_windows(tmp_path / "setup.exe", True)
    args = started.args
    assert args[:2] == ["powershell", "-NoProfile"] and "-File" in args
    assert args[args.index("-Relaunch") + 1] == "background"
    assert args[args.index("-AppPid") + 1] == str(os.getpid())
    assert args[args.index("-AppDir") + 1] == str(tmp_path / "O'Brien")
    script = (tmp_path / "updates" / "apply-update.ps1").read_bytes()
    assert script.startswith(b"\xef\xbb\xbf")                       # PowerShell 5 needs the mark for anything not ASCII
    assert b"O'Brien" not in script


def test_windows_update_script_keeps_a_console(monkeypatch, tmp_path):
    """Without one, PowerShell on Windows 11 ended at once and said it had worked: the app quit for the update and never came back."""
    monkeypatch.setattr(updater.subprocess, "DETACHED_PROCESS", 0x8, raising=False)
    monkeypatch.setattr(updater.subprocess, "CREATE_NO_WINDOW", 0x08000000, raising=False)
    started = FakeScript(tmp_path / "updates")
    _windows_updater(monkeypatch, tmp_path, started)._start_windows(tmp_path / "setup.exe", True)
    assert started.kw["creationflags"] & 0x08000000 and not started.kw["creationflags"] & 0x8
    assert "PSMODULEPATH" not in {k.upper() for k in started.kw["env"]}


@pytest.mark.parametrize("returncode", [0, 1, None], ids=["ended, saying it worked", "ended with an error", "never got going"])
def test_the_app_stays_when_the_windows_script_doesnt_run(monkeypatch, tmp_path, returncode):
    monkeypatch.setattr(updater, "SCRIPT_WAIT", 0.3)
    script = FakeScript(tmp_path / "updates", runs=False, returncode=returncode)
    u = _windows_updater(monkeypatch, tmp_path, script)
    (u.folder / updater.RUNNING_MARK).write_text("left by the last update")
    with pytest.raises(updater.UpdateError, match="nothing was changed"):
        u._start_windows(tmp_path / "setup.exe", False)
    assert script.killed == (returncode is None)


def test_an_update_that_cant_start_leaves_the_app_open_and_says_so(monkeypatch, tmp_path):
    quit_app = threading.Event()
    u = _windows_updater(monkeypatch, tmp_path, FakeScript(tmp_path / "updates", runs=False, returncode=0))
    u.quit_app = quit_app.set
    monkeypatch.setattr(updater.sys, "platform", "win32")
    monkeypatch.setattr(updater.Updater, "_check_checksums", lambda self, *a: None)
    monkeypatch.setattr(updater.Updater, "_check_windows", lambda self, file: None)
    release = {"version": "9.9.9", "url": "x", "assets": {updates.WINDOWS_ASSET: "x", updates.CHECKSUMS_ASSET: "x"}}
    with pytest.raises(updater.UpdateError):
        u(release, False)
    assert not quit_app.wait(1.3)       # it quits a second after the script has started
    assert not (u.folder / updater.ATTEMPT).exists()        # so the next start doesn't report an update that never began


def test_an_update_with_no_room_for_its_copy_leaves_the_app_open_and_says_so(monkeypatch, tmp_path):
    # The script found out only once the app had closed, and could do nothing but open it again.
    quit_app, script = threading.Event(), FakeScript(tmp_path / "updates")
    u = _windows_updater(monkeypatch, tmp_path, script)
    u.quit_app = quit_app.set
    (tmp_path / "O'Brien").mkdir()
    (tmp_path / "O'Brien" / updater.WINDOWS_APP).write_bytes(b"x" * 1_000_000)
    monkeypatch.setattr(updater.sys, "platform", "win32")
    monkeypatch.setattr(updater.Updater, "_check_checksums", lambda self, *a: None)
    monkeypatch.setattr(updater.Updater, "_check_windows", lambda self, file: None)
    release = {"version": "9.9.9", "url": "x", "assets": {updates.WINDOWS_ASSET: "x", updates.CHECKSUMS_ASSET: "x"}}
    monkeypatch.setattr(updater.shutil, "disk_usage", lambda folder: SimpleNamespace(free=100_999_999))
    with pytest.raises(updater.UpdateError, match="takes 101 MB of free room"):
        u(release, False)
    assert not hasattr(script, "args") and not (u.folder / updater.ATTEMPT).exists() and not quit_app.wait(1.3)
    monkeypatch.setattr(updater.shutil, "disk_usage", lambda folder: SimpleNamespace(free=101_000_000))
    u(release, False)
    assert script.args and quit_app.wait(3)


@pytest.mark.parametrize("code, says", [(errno.ENOSPC, "enough room on the disk"), (errno.EIO, None)])
def test_a_download_the_disk_has_no_room_for_says_so(monkeypatch, tmp_path, code, says):
    class Full(io.BytesIO):
        def write(self, _data):
            raise OSError(code, os.strerror(code))
    served = httpx.MockTransport(lambda request: httpx.Response(200, content=b"the new app"))
    real = httpx.Client
    monkeypatch.setattr(updater.httpx, "Client", lambda **kw: real(transport=served, **kw))
    monkeypatch.setattr(updater, "open", lambda *a: Full(), raising=False)
    dest = tmp_path / "setup.exe"
    dest.write_bytes(b"as far as it got")
    with pytest.raises(updater.UpdateError if says else OSError, match=says):
        updater._download("https://github.com/x/setup.exe", dest)
    assert dest.exists() is (says is None)


@pytest.mark.skipif(sys.platform != "win32", reason="the real PowerShell")
def test_the_windows_script_really_starts(monkeypatch, tmp_path):
    monkeypatch.setattr(updater.sys, "executable", str(tmp_path / updater.WINDOWS_APP))
    first_lines, rest = updater.WINDOWS_SCRIPT.split("function Note(", 1)
    monkeypatch.setattr(updater, "WINDOWS_SCRIPT", first_lines)      # as far as saying that it runs, and no further
    updater.Updater(tmp_path, lambda: True, lambda: None, lambda s, d: None)._start_windows(tmp_path / "setup.exe", True)
    assert (tmp_path / updater.RUNNING_MARK).exists() and "Wait-Process" in rest


def test_windows_refuses_to_update_a_copy_setup_didnt_install(monkeypatch, tmp_path):
    monkeypatch.setattr(updater.sys, "executable", str(tmp_path / "python.exe"))
    u = updater.Updater(tmp_path, lambda: True, lambda: None, lambda s, d: None)
    with pytest.raises(updater.UpdateError, match="wasn't installed"):
        u._start_windows(tmp_path / "setup.exe", False)


def test_windows_script_keeps_a_copy_and_goes_back():
    script = updater.WINDOWS_SCRIPT
    copy, setup, reopen = script.index("Copy-Over $AppDir $previous"), script.index("Start-Process -FilePath $Setup"), script.rindex("Open-App\n$waited")
    assert copy < setup < reopen
    assert "/LOG=" in script and "/RELAUNCH" not in script and "$run.ExitCode -ne 0" in script
    assert "'update-ok'" in script and "'update-bad'" in script and "'update-result.json'" in script
    assert "Copy-Over $previous $AppDir" in script and "'rolled-back'" in script
    assert (updater.OK_MARK, updater.BAD_MARK, updater.RESULT) == ("update-ok", "update-bad", "update-result.json")
    assert "LASTEXITCODE -lt 8" in script       # robocopy's way of saying it worked


@pytest.mark.parametrize("rest, is_the_app", [("", True), (" ", True), (" --background", True), (" serve --port 8000", False), (" mcp", False),
                                              (" backup C:\\copies", False), (" --background serve", False)])
def test_windows_script_knows_the_app_from_its_server_and_commands(rest, is_the_app):
    """They're the same program. Counted as the app, a server kept the script waiting 25 minutes for a new version that had closed."""
    before, after = re.search(r"\$alone = '(.+?)' \+ \[regex\]::Escape\(\$exe\) \+ '(.+?)'\n", updater.WINDOWS_SCRIPT).groups()
    exe = "C:\\Users\\a b\\AppData\\Local\\Programs\\Syntropy Health\\Syntropy Health.exe"
    for written in (f'"{exe}"', exe):       # Windows keeps a command line as whoever started it wrote it
        assert bool(re.search(before + re.escape(exe) + after, written + rest)) is is_the_app


# A computer for the update script to run on: what's running, what setup and the new version do, and no waiting.
PRETEND_WINDOWS = r"""
$plan = $env:PRETEND | ConvertFrom-Json
$program = "$AppDir\Syntropy Health.exe"
$server = [pscustomobject]@{ ExecutablePath = $program; CommandLine = "`"$program`" serve --port 8000" }
$mcp = [pscustomobject]@{ ExecutablePath = $program; CommandLine = "`"$program`" mcp" }
$theirs = [pscustomobject]@{ ExecutablePath = $null; CommandLine = $null }        # how another person's programs look
$new = [pscustomobject]@{ ExecutablePath = $program; CommandLine = $(if ($plan.cannot_read) { $null } else { "`"$program`" --background" }) }
$script:runs = @($mcp, $theirs) + @(if ($plan.server) { $server })
$script:seconds = 0
$script:opened = 0
function Say($what) { Add-Content -LiteralPath (Join-Path $Folder 'said.txt') -Value "$script:seconds $what" }
function Wait-Process { }
function robocopy { $global:LASTEXITCODE = 1 }
function Get-CimInstance { if ($plan.no_cim) { throw 'Not available' }; $script:runs }
function Get-Process { $script:runs | ForEach-Object { [pscustomobject]@{ Path = $_.ExecutablePath } } }
function Stop-Process { $script:runs = @($theirs) }
function Start-Sleep($Seconds) {
  $script:seconds += $Seconds
  if ($plan.works_after -and $script:seconds -ge $plan.works_after) { Set-Content -LiteralPath (Join-Path $Folder 'update-ok') -Value 'ok' }
}
function Start-Process($FilePath, $ArgumentList, [switch]$Wait, [switch]$PassThru) {
  if ($FilePath -eq $Setup) { return [pscustomobject]@{ ExitCode = 0 } }        # with the server started again, if it has a task
  Say 'app'
  $script:opened += 1
  if ($script:opened -eq 1 -and $plan.works_after) { $script:runs += $new }
}
"""


@pytest.mark.skipif(sys.platform != "win32", reason="the real PowerShell")
@pytest.mark.parametrize("plan, outcome, said", [
    # The new version closes as soon as it opens: back within a minute, whatever else runs from the same program.
    (dict(server=True), "rolled-back", ["app", "app"]),
    (dict(server=False), "rolled-back", ["app", "app"]),
    # It takes its time and then works.
    (dict(server=True, works_after=100), None, ["app"]),
    # What runs can't be told, so it isn't taken for closed.
    (dict(server=False, works_after=100, cannot_read=True), None, ["app"]),
    (dict(server=False, works_after=100, no_cim=True), None, ["app"]),
], ids=["closes, with a server", "closes, no server", "slow", "slow, command lines hidden", "slow, no word from Windows"])
def test_the_windows_script_goes_back_only_from_a_version_that_closed(tmp_path, plan, outcome, said):
    updates_folder, script = tmp_path / "updates", tmp_path / "script.ps1"
    updates_folder.mkdir()
    first, rest = updater.WINDOWS_SCRIPT.split("[int]$GoneSeconds)\n", 1)
    script.write_text(f"{first}[int]$GoneSeconds)\n{PRETEND_WINDOWS}{rest}", encoding="utf-8-sig")
    r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(script), "-AppPid", "1",
                        "-Setup", str(tmp_path / "setup.exe"), "-AppDir", str(tmp_path / "Syntropy Health"), "-Relaunch", "background",
                        "-Folder", str(updates_folder), "-WatchSeconds", str(updater.WATCH_SECONDS), "-GoneSeconds", str(updater.GONE_SECONDS)],
                       env=windows.powershell_env({"PRETEND": json.dumps(plan)}), capture_output=True, text=True, timeout=120)
    lines = [line.split(" ", 1) for line in (updates_folder / "said.txt").read_text().splitlines()]
    assert [what for _, what in lines] == said, r.stderr
    result = updater._read_json(updates_folder / updater.RESULT)
    assert (result and result["outcome"]) == outcome
    if outcome:
        assert "closed as soon as it opened" in result["detail"] and int(lines[1][0]) < 60


def test_windows_installer_handles_updates():
    text = (ROOT / "desktop/installer.iss").read_text()
    assert "MinVersion=10.0" in text
    assert 'Type: filesandordirs; Name: "{app}\\_internal"' in text
    run_value = next(line for line in text.splitlines() if "Tasks: startup" in line)
    assert "Check: not WizardSilent" in run_value       # a silent update would turn Open at Login back on
    assert "function PrepareToInstall" in text and "procedure DeinitializeSetup" in text
    # Updates stop what runs from the app's folder; only uninstalling removes its server task.
    prepare = text[text.index("function PrepareToInstall"):text.index("procedure CurStepChanged")]
    assert "StopProcesses" in prepare and "Unregister" not in prepare and "StopWhatRunsFromApp" not in prepare
    assert "WizardSilent" not in prepare        # going through it by hand got stuck on the app, which hides when asked to close
    # Versions already out there still pass /RELAUNCH.
    assert "Check: Relaunch('background')" in text and "Check: Relaunch('window')" in text


def test_a_release_with_a_bad_mac_signature_fails_the_workflow():
    workflow = (ROOT / ".github/workflows/apps.yml").read_text()
    assert 'certificate leaf[subject.OU] = "RJ2YA2S2C8"' in workflow
    assert "xcrun stapler validate" in workflow and "spctl -a -t open" in workflow


# ---------------------------------------------------------------------------
# Going back when an update doesn't take: the real script, with stand-ins for `open` and a real process for the app
# ---------------------------------------------------------------------------

@pytest.mark.skipif(sys.platform != "darwin", reason="the Mac's swap script")
class TestMacSwap:
    @pytest.fixture
    def app(self, monkeypatch, tmp_path):
        monkeypatch.setattr(updater, "GONE_SECONDS", 4)
        monkeypatch.setattr(updater, "WATCH_SECONDS", 12)
        bundle = tmp_path / "Apps" / "Syntropy Health.app"
        exe = bundle / "Contents" / "MacOS" / "Syntropy Health"
        exe.parent.mkdir(parents=True)
        shutil.copy("/bin/cat", exe)        # a command line that's exactly the app's, as `running` looks for
        subprocess.run(["codesign", "--force", "--sign", "-", str(exe)], check=True, capture_output=True)   # or macOS kills the copy
        (bundle / "version").write_text("old")
        staged = bundle.with_name(".Syntropy Health.app.update")
        (staged / "Contents" / "MacOS").mkdir(parents=True)
        shutil.copy("/bin/cat", staged / "Contents" / "MacOS" / "Syntropy Health")
        subprocess.run(["codesign", "--force", "--sign", "-", str(staged / "Contents" / "MacOS" / "Syntropy Health")], check=True, capture_output=True)
        (staged / "version").write_text("new")
        folder = tmp_path / "updates"
        folder.mkdir()
        stubs = tmp_path / "bin"
        stubs.mkdir()
        opens = tmp_path / "opens.log"
        (stubs / "open").write_text(f'#!/bin/sh\necho "$@" >> {opens}\n')
        (stubs / "open").chmod(0o755)
        monkeypatch.setenv("PATH", f"{stubs}:{os.environ['PATH']}")
        monkeypatch.setattr(updater.sys, "executable", str(exe))
        gone = subprocess.Popen(["/usr/bin/true"])
        gone.wait()
        monkeypatch.setattr(updater.os, "getpid", lambda: gone.pid)     # this app has quit, as far as the script can tell
        u = updater.Updater(folder, lambda: True, lambda: None, lambda s, d: None)
        u.staged = staged
        launched = []
        yield SimpleNamespace(u=u, bundle=bundle, exe=exe, folder=folder, opens=opens, launched=launched)
        subprocess.run(["chflags", "-R", "nouchg", str(bundle.parent)], check=False)
        for proc in launched:
            proc.terminate()

    @staticmethod
    def _until(check, seconds=25):
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            if check():
                return True
            time.sleep(0.1)
        return False

    def _new_version_running(self, app):
        app.launched.append(subprocess.Popen([str(app.exe)], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL))

    def test_success_throws_the_copy_away_once_the_new_version_says_so(self, app):
        app.u._swap_mac(False)
        assert self._until(lambda: app.opens.exists())
        assert (app.bundle / "version").read_text() == "new"
        old = app.bundle.with_name(".Syntropy Health.app.old")
        assert (old / "version").read_text() == "old"     # kept until it's known to work
        self._new_version_running(app)
        (app.folder / updater.OK_MARK).write_text("ok")
        assert self._until(lambda: not old.exists())
        assert not (app.folder / updater.RESULT).exists()
        assert (app.bundle / "version").read_text() == "new"
        assert app.launched[0].poll() is None

    def test_a_new_version_that_closes_is_replaced_by_the_old_one(self, app):
        app.u._swap_mac(True)
        assert self._until(lambda: (app.folder / updater.RESULT).exists())
        assert (app.bundle / "version").read_text() == "old"
        result = json.loads((app.folder / updater.RESULT).read_text())
        assert result["outcome"] == "rolled-back" and "closed as soon as it opened" in result["detail"]
        assert self._until(lambda: len(app.opens.read_text().splitlines()) == 2)
        lines = app.opens.read_text().splitlines()
        assert len(lines) == 2 and all(line.startswith("-g ") and line.endswith("--background") for line in lines)

    def test_a_new_version_that_cant_use_the_data_says_why(self, app):
        app.u._swap_mac(False)
        assert self._until(lambda: app.opens.exists())
        self._new_version_running(app)
        (app.folder / updater.BAD_MARK).write_text('Couldn\'t "upgrade" \\ the database\nat all')
        assert self._until(lambda: (app.folder / updater.RESULT).exists())
        result = json.loads((app.folder / updater.RESULT).read_text())
        assert result["outcome"] == "rolled-back" and "upgrade" in result["detail"]
        assert (app.bundle / "version").read_text() == "old"
        assert self._until(lambda: app.launched[0].poll() is not None, 5)      # the new version doesn't linger

    def test_a_locked_app_is_left_alone_and_reported(self, app):
        subprocess.run(["chflags", "uchg", str(app.bundle)], check=True)
        app.u._swap_mac(False)
        assert self._until(lambda: app.opens.exists())
        subprocess.run(["chflags", "nouchg", str(app.bundle)], check=True)
        result = json.loads((app.folder / updater.RESULT).read_text())
        assert result["outcome"] == "swap-failed" and "couldn't replace itself" in result["detail"]
        assert (app.bundle / "version").read_text() == "old"
        assert len(app.opens.read_text().splitlines()) == 1


def _attempt(folder: Path, version: str = "99.0.0", at: float | None = None) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / updater.ATTEMPT).write_text(json.dumps({"version": version, "from": "1.0.0", "at": time.time() if at is None else at}))


@pytest.fixture
def fresh_state(isolated_data):
    updates.set_progress(None)
    yield isolated_data / "updates"
    updates.set_progress(None)
    updates.set_installer(None)


def test_nothing_on_file_only_clears_old_installers(fresh_state):
    folder = fresh_state
    folder.mkdir()
    (folder / updates.WINDOWS_ASSET).write_bytes(b"old installer")
    (folder / "previous").mkdir()
    updater.review_last_attempt(folder)
    assert list(folder.iterdir()) == [] and updates.failed_update() is None


@pytest.mark.parametrize("attempt,left", [(False, False), (True, True)])
def test_copies_a_restarted_computer_left_behind_are_removed_once_nothing_waits(fresh_state, monkeypatch, tmp_path, attempt, left):
    apps = tmp_path / "Applications"
    exe = apps / "Syntropy Health.app" / "Contents" / "MacOS" / "Syntropy Health"
    exe.parent.mkdir(parents=True)
    exe.write_text("x")
    (apps / "Another.app").mkdir()
    for name in (".Syntropy Health.app.old", ".Syntropy Health.app.update"):
        (apps / name).mkdir()
    monkeypatch.setattr(updater.sys, "platform", "darwin")
    monkeypatch.setattr(updater.sys, "frozen", True, raising=False)
    monkeypatch.setattr(updater.sys, "executable", str(exe))
    fresh_state.mkdir()
    if attempt:
        _attempt(fresh_state, version="0.0.1")      # this is the new version, and its script may still need the copy
    updater.review_last_attempt(fresh_state)
    assert (apps / ".Syntropy Health.app.old").exists() is left and (apps / ".Syntropy Health.app.update").exists() is left
    assert exe.exists() and (apps / "Another.app").exists()


def test_what_setup_said_reaches_the_app_log_before_its_file_goes(fresh_state, caplog):
    folder = fresh_state
    _attempt(folder)
    (folder / "setup.log").write_text("Log opened\nDeleteFile failed; code 5. Access is denied.\n")
    with caplog.at_level("ERROR", logger="syntropy.desktop.update"):
        updater.review_last_attempt(folder)
    assert "Access is denied" in caplog.text and not (folder / "setup.log").exists()


def test_a_swap_that_failed_is_reported_and_not_retried_for_a_day(fresh_state, client):
    folder = fresh_state
    _attempt(folder)
    (folder / updater.RESULT).write_text(json.dumps({"outcome": "swap-failed", "detail": "It couldn't replace itself: Operation not permitted"}))
    updater.review_last_attempt(folder)
    failed = updates.failed_update()
    assert failed["version"] == "99.0.0" and "Operation not permitted" in failed["detail"]
    assert updates.status()["progress"]["state"] == "failed" and "Operation not permitted" in updates.status()["progress"]["detail"]
    assert updates.failed_lately("99.0.0") and not updates.failed_lately("99.0.1")
    assert any("Operation not permitted" in p["text"] for p in updates.problems())
    assert not list(folder.iterdir())

    # A later run of the app, with its memory empty, doesn't start the loop again.
    updates.set_progress(None)
    from app.core import settings
    settings.set("updates.latest", {"version": "99.0.0", "url": "x", "notes": "", "published_at": None, "assets": {}})
    settings.set("updates.checked_at", time.time())
    settings.set("updates.auto", True)
    installs = []
    updates.set_installer(lambda release, automatic: installs.append(release))
    import asyncio
    asyncio.run(updates.tick())
    time.sleep(0.05)
    assert installs == []

    # A day later it tries again, and the owner can ask at any time.
    updates.note_failed_update("99.0.0", "x")
    failed = updates.failed_update()
    updates._failed_file().write_text(json.dumps({**failed, "at": time.time() - updates.RETRY_FAILED_AFTER - 1}))
    asyncio.run(updates.tick())
    assert _until_true(lambda: installs)


def _until_true(check, seconds=3.0):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if check():
            return True
        time.sleep(0.02)
    return False


def test_an_attempt_with_no_word_from_its_script_still_counts_as_failed(fresh_state):
    # Windows: setup never ran or stopped early, and the app is on the old version: the comparison says so.
    folder = fresh_state
    _attempt(folder)
    updater.review_last_attempt(folder)
    assert "didn't finish installing" in updates.failed_update()["detail"]


def test_going_back_puts_the_database_as_it_was(fresh_state, monkeypatch):
    folder = fresh_state
    _attempt(folder, at=123.0)
    (folder / updater.RESULT).write_text(json.dumps({"outcome": "rolled-back", "detail": "The new version closed as soon as it opened."}))
    asked = []
    replaced = folder.parent / db.PRE_UPGRADE_DIR
    for name in ("replaced-20260101-000000", "replaced-20260301-120000", "20260301-115900"):
        (replaced / name).mkdir(parents=True)
    monkeypatch.setattr(db, "restore_pre_upgrade", lambda since: asked.append(since) or "the copy")
    updater.review_last_attempt(folder)
    assert asked == [123.0]
    # What was saved between the update and going back is only there, so the person is told where.
    said = updates.problems()[0]["text"]
    assert "closed as soon" in said and str(replaced / "replaced-20260301-120000") in said


def test_going_back_without_an_upgrade_names_no_copy(fresh_state, monkeypatch):
    folder = fresh_state
    _attempt(folder)
    (folder / updater.RESULT).write_text(json.dumps({"outcome": "rolled-back", "detail": "It closed."}))
    monkeypatch.setattr(db, "restore_pre_upgrade", lambda since: None)
    updater.review_last_attempt(folder)
    assert updates.failed_update()["detail"] == "It closed."


def test_powershell_results_are_read(fresh_state):
    folder = fresh_state
    _attempt(folder)
    (folder / updater.RESULT).write_bytes(b"\xef\xbb\xbf" + json.dumps({"outcome": "stuck", "detail": "from PowerShell"}).encode())
    updater.review_last_attempt(folder)
    assert updates.failed_update()["detail"] == "from PowerShell"


def test_the_new_version_leaves_the_attempt_for_itself(fresh_state):
    folder = fresh_state
    _attempt(folder, version="0.0.1")      # this version or older: this is what was being installed
    updater.review_last_attempt(folder)
    assert (folder / updater.ATTEMPT).exists() and updates.failed_update() is None

    (folder / updates.WINDOWS_ASSET).write_bytes(b"used installer")
    updater.started_fine(folder)
    assert [p.name for p in folder.iterdir()] == [updater.OK_MARK]


def test_a_new_version_that_cant_work_asks_to_go_back(fresh_state):
    folder = fresh_state
    _attempt(folder, version="0.0.1")
    assert updater.started_badly(folder, "upgrade_failed", "It couldn't upgrade") is True
    assert (folder / updater.BAD_MARK).read_text() == "It couldn't upgrade"


def test_with_nobody_to_go_back_to_it_stays_and_explains(fresh_state):
    folder = fresh_state
    assert updater.started_badly(folder, "other", "x") is False                     # no attempt at all
    _attempt(folder, version="0.0.1", at=time.time() - updater.WATCH_SECONDS - 1)
    assert updater.started_badly(folder, "other", "x") is False                     # its script has given up
    assert not (folder / updater.BAD_MARK).exists()


def test_an_old_version_cant_ask_to_go_back(fresh_state):
    folder = fresh_state
    _attempt(folder, version="99.0.0")
    assert updater.started_badly(folder, "other", "x") is False


def test_installing_while_waiting_wakes_the_installer(fresh_state):
    from app.core import settings
    settings.set("updates.latest", {"version": "99.0.0", "url": "x", "notes": "", "published_at": None, "assets": {}})
    woken = []

    class Installer:
        def __call__(self, release, automatic):
            pass

        def install_now(self):
            woken.append(True)

    settings.set("updates.checked_at", time.time())
    updates.set_installer(Installer())
    updates.set_progress("waiting")
    updates.install(automatic=True)
    assert not woken
    updates.install()
    assert woken == [True]
    updates.set_progress("downloading")      # by itself: once it's here, it doesn't wait for the window
    updates.install()
    assert woken == [True, True]


def test_asking_clears_the_failure(fresh_state):
    from app.core import settings
    settings.set("updates.latest", {"version": "99.0.0", "url": "x", "notes": "", "published_at": None, "assets": {}})
    settings.set("updates.checked_at", time.time())
    updates.note_failed_update("99.0.0", "x")
    updates.set_installer(lambda release, automatic: None)
    updates.install()
    assert updates.failed_update() is None
