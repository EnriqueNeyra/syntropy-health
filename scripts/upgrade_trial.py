"""Upgrades a server full of made-up records from one version to another, and back, and checks that every record is still there.

    python scripts/upgrade_trial.py --old PYTHON[@FOLDER] --new PYTHON[@FOLDER]

PYTHON is an interpreter, or a virtual environment, that has that version installed, or can import it from FOLDER, or docker:IMAGE for
what's in an image (on Linux). CI runs this on every pull request with
the last published release as the old one (.github/workflows/ci.yml), and rollout.yml with a release's own published files before
anyone is offered it. It works in a temporary folder with its own key, and touches nothing else on the computer.

    1. The old version starts on an empty folder, is set up, and is given two people's charts, an Apple Health export, a
       journal, a correction and a saved sign-in. The key is in the data folder, as it is on a home server.
    2. The new version opens that folder, twice, as it does the day after. It has to start, take the same password, show each
       person everything it showed before (SHOWN), and have every row of WATCHED saying the same. No other table may have
       lost rows, no correction of stored data may have failed, and the database has to be sound.
       A phone that was paired before has to find the server it knows, and be let in.
    3. The old version puts back the copy made before the upgrade, as the apps do when a new version won't start
       (desktop/updater.py), and everything has to be as it was before step 2.

--app is the new version's Mac or Windows app, which then does the serving in step 2.

A change that's meant to alter what someone's records say is named in EXPECTED. This can't tell a right correction from a
wrong one, so each line there is the owner's to approve, and a release with one doesn't make itself (scripts/release.py).
"""
from __future__ import annotations

import argparse
import hashlib
import hmac
import http.cookiejar
import io
import json
import os
import secrets
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import uuid
import zipfile
from pathlib import Path

# What a person would miss, or be misled by, if an upgrade changed it. A row is named by its first column or columns.
WATCHED = {
    "clinical_records": ["id", "profile_id", "connection_id", "resource_type", "category", "title", "effective_at", "status", "value_num", "value_text", "unit", "ref_low", "ref_high",
                         "ref_text", "interpretation", "raw_json"],
    "biometric_samples": ["id", "profile_id", "metric_type", "value", "unit", "start_date", "end_date"],
    "biometric_daily": ["profile_id", "day", "metric_type", "source_name", "value", "unit"],
    "workouts": ["id", "profile_id", "activity_type", "start_date", "end_date", "duration_s", "distance_m"],
    "profiles": ["id", "name", "relationship", "birth_date", "sex"],
    "accounts": ["id", "profile_id", "role", "password_hash"],
    "profile_access": ["account_id", "profile_id", "level"],
    "connections": ["id", "profile_id", "kind", "provider", "credentials_enc"],
    "health_events": ["id", "profile_id", "category", "name", "start_date", "value", "note"],
    "record_overrides": ["profile_id", "dedup_key", "state", "note"],
}
KEYS = {"biometric_daily": 4, "profile_access": 2, "record_overrides": 2}
# What each person is shown: a page's data, and what has to be the same about each thing on it.
SHOWN = {
    "/api/records?limit=1000": ("items", ("category", "id", "value_num", "value_text", "unit", "effective_at", "status", "interpretation")),
    "/api/observations?category=labs": ("items", ("title", "latest.value_num", "latest.unit", "latest.effective_at")),
    "/api/timeline?limit=500": ("items", ("id", "effective_at")),
    "/api/biometrics/workouts?days=0": ("workouts", ("id", "start_date", "duration_s", "distance_m")),
    "/api/biometrics/metrics": ("metrics", ("metric_type",)),
    "/api/connections": ("connections", ("id",)),
}
# Tables whose rows come and go by themselves.
PASSING = {"sessions"}
# {the last release without the change: {"table.column", ...}}, or "table" for rows that are added or removed, or an address
# in SHOWN. Once there's a newer release it no longer counts, so a line here excuses one upgrade and never the next.
EXPECTED: dict[str, set[str]] = {}

_CHARTS = """
import json, sys
from app.simulator import generator
for key in ("alex", "jordan"):
    chart = generator.build_chart(key, "trial", "Trial Clinic")
    json.dump({"resourceType": "Bundle", "type": "collection", "entry": [{"resource": r} for r in chart]}, open(sys.argv[1] + key + ".json", "w"))
"""
_LOOK = """
import hashlib, json, sys
from app.core import config, db
watched = json.loads(sys.argv[1])
conn = db.open_connection(config.db_path())
out = {"version": config.APP_VERSION, "schema": conn.execute("PRAGMA user_version").fetchone()[0], "sound": conn.execute("PRAGMA integrity_check").fetchone()[0],
       "loose": len(conn.execute("PRAGMA foreign_key_check").fetchall()), "tables": {}, "migrations": [n for n, _ in db._migration_files()],
       "failed": [r[0] for r in conn.execute("SELECT name FROM data_fixes WHERE state = 'failed'")],
       "counts": {name: conn.execute(f'SELECT COUNT(*) FROM "{name}"').fetchone()[0] for (name,) in conn.execute(
           "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' AND sql NOT LIKE 'CREATE VIRTUAL%'").fetchall()}}
for table, columns in watched.items():
    there = {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}
    if there:
        columns = [c for c in columns if c in there]
        out["tables"][table] = {"columns": columns, "rows": [[v if c in ("id", "value", "unit", "value_num", "profile_id", "day", "metric_type", "account_id", "source_name")
            else hashlib.sha256(repr(v).encode()).hexdigest()[:16] for c, v in zip(columns, row)] for row in conn.execute(f"SELECT {', '.join(columns)} FROM {table}")]}
json.dump(out, sys.stdout)
"""
_GO_BACK = """
import sys
from app.core import db
assert db.restore_pre_upgrade(float(sys.argv[1])), "there was no copy from before the upgrade"
"""
_SAVED_SIGN_IN = """
from app.core import db, security
with db.db() as conn:
    conn.execute("UPDATE connections SET credentials_enc = ?", (security.encrypt_json({"token": "made up"}),))
"""
_READ_SIGN_IN = """
from app.core import config, db, security
rows = db.open_connection(config.db_path()).execute("SELECT credentials_enc FROM connections WHERE credentials_enc IS NOT NULL").fetchall()
assert rows and all(security.decrypt_json(r[0]) == {"token": "made up"} for r in rows), "a saved sign-in can't be read any more"
"""
_EXPORT = """<?xml version="1.0" encoding="UTF-8"?>
<HealthData locale="en_US"><ExportDate value="2026-01-31 08:00:00 -0800"/>
{rows}
</HealthData>"""


class Wrong(Exception):
    """The upgrade isn't one that people should be given."""


def compare(before: dict, after: dict, expected: set[str] = frozenset()) -> list[str]:
    """What an upgrade changed in the watched tables, in words. Nothing means that every row is there and says the same."""
    found = []
    if after["sound"] != "ok":
        found.append(f"the database isn't sound: {after['sound'][:200]}")
    if after["loose"] > before["loose"]:
        found.append(f"{after['loose']} rows point at something that's gone")
    if after["failed"]:
        found.append(f"a correction of stored data failed: {', '.join(after['failed'])}")
    for table, count in before["counts"].items():
        if table not in WATCHED and table not in PASSING and table not in expected and after["counts"].get(table, 0) < count:
            found.append(f"{table}: {count - after['counts'].get(table, 0)} of {count} rows are gone")
    for table, old in before["tables"].items():
        new = after["tables"].get(table)
        if new is None:
            found.append(f"{table} is gone")
            continue
        many = KEYS.get(table, 1)
        rows = {tuple(r[:many]): r for r in new["rows"]}
        lost = [r for r in old["rows"] if tuple(r[:many]) not in rows]
        if lost and table not in expected:
            found.append(f"{table}: {len(lost)} of {len(old['rows'])} rows are gone")
        if len(new["rows"]) > len(old["rows"]) - len(lost) and table not in expected:
            found.append(f"{table}: {len(new['rows']) - len(old['rows']) + len(lost)} rows appeared")
        for n, column in enumerate(old["columns"]):
            if f"{table}.{column}" in expected:
                continue
            if column not in new["columns"]:
                found.append(f"{table}.{column} is gone")
                continue
            at = new["columns"].index(column)
            if changed := sum(rows[tuple(r[:many])][at] != r[n] for r in old["rows"] if tuple(r[:many]) in rows):
                found.append(f"{table}.{column} changed in {changed} of {len(old['rows'])} rows")
    return found


def missing(before: dict, after: dict, expected: set[str] = frozenset()) -> list[str]:
    """What a person was shown and isn't any more, or is now shown of someone else's."""
    found = []
    for (person, page), things in before.items():
        if page in expected:
            continue
        if gone := things - after[person, page]:
            found.append(f"{page} no longer shows {person} {len(gone)} of {len(things)}, such as {sorted(gone)[0]}")
        others = set().union(*(t for (who, where), t in before.items() if where == page and who != person)) - things
        if page != "/api/observations?category=labs" and page != "/api/biometrics/metrics" and (theirs := others & after[person, page]):
            found.append(f"{page} shows {person} {len(theirs)} of someone else's")
    return found


def never_run(old: dict, new: dict) -> list[str]:
    """Migrations that everyone who has the old version would skip: an upgrade starts after the last one it had."""
    late = [n for n in new["migrations"] if n not in old["migrations"] and n <= max(old["migrations"])]
    return [f"migration {n} comes before {max(old['migrations'])}, which people already have, so it would never run for them: number it higher" for n in late]


class Version:
    def __init__(self, given: str, data: Path, app: str = ""):
        self.app = app
        self.data = data
        self.env = {k: v for k, v in os.environ.items() if not k.startswith(("SYNTROPY_", "PYTHONPATH"))}
        ours = {"SYNTROPY_DATA_DIR": str(data), "SYNTROPY_KEY_STORE": "file", "SYNTROPY_NO_DOTENV": "1", "PYTHONDONTWRITEBYTECODE": "1"}
        if given.startswith("docker:"):
            # The image's own Python and app, on this computer's network and with this folder, as whoever runs this.
            self.python, self.folder = ["docker", "run", "--rm", "-i", "--init", "--network", "host", "--user", f"{os.getuid()}:{os.getgid()}", "-v", f"{data.parent}:{data.parent}",
                                        *(part for k, v in (ours | {"HOME": str(data)}).items() for part in ("-e", f"{k}={v}")), "--entrypoint", "python",
                                        given.removeprefix("docker:")], str(data.parent)
            return
        self.env |= ours
        python, _, folder = given.partition("@")
        at = Path(python).absolute()
        if at.is_dir():
            at = next(p for p in (at / "bin/python", at / "Scripts/python.exe") if p.exists())
        self.python, self.folder = [str(at)], folder or str(data.parent)

    def run(self, code: str, *args: str) -> str:
        done = subprocess.run([*self.python, "-c", code, *args], cwd=self.folder, env=self.env, capture_output=True, text=True, timeout=600)
        if done.returncode:
            raise Wrong(f"{self.python[-1]} ended with {done.returncode}: {done.stderr.strip()[-1500:]}")
        return done.stdout

    def look(self) -> dict:
        return json.loads(self.run(_LOOK, json.dumps(WATCHED)))

    def serve(self) -> "Server":
        return Server(self)


def _at(item: dict, name: str) -> object:
    for part in name.split("."):
        item = (item or {}).get(part)
    return item


class Server:
    """A version running, as `syntropy-health serve` runs it, on this computer only."""

    def __init__(self, version: Version):
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.port = s.getsockname()[1]
        self.log = open(version.data.parent / f"server-{time.time_ns()}.log", "w+", encoding="utf-8")
        command = [version.app] if version.app else [*version.python, "-c", "from app.cli import main; main()"]
        self.process = subprocess.Popen([*command, "serve", "--host", "127.0.0.1", "--port", str(self.port)],
                                        cwd=version.folder, env=version.env, stdout=self.log, stderr=subprocess.STDOUT)
        self.open = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar())).open

    def __enter__(self) -> "Server":
        until = time.monotonic() + 180
        while time.monotonic() < until and self.process.poll() is None:
            try:
                if self.call("GET", "/health").get("status") == "ok":
                    return self
            except OSError:
                time.sleep(0.5)
        self.__exit__()
        self.log.seek(0)
        said = [line for line in self.log.read().splitlines() if "/health" not in line]
        raise Wrong("it didn't start: " + " / ".join(said)[-1200:])

    def __exit__(self, *_: object) -> None:
        self.process.terminate()
        try:
            self.process.wait(30)
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.process.wait()
        # An app can be two processes, of which that was one. The next version has to find the database closed.
        for _ in range(60):
            with socket.socket() as s:
                if s.connect_ex(("127.0.0.1", self.port)):
                    return
            time.sleep(0.5)
        raise Wrong("it was still running half a minute after it was told to stop")

    def call(self, method: str, path: str, body: dict | None = None, file: tuple[str, bytes] | None = None, phone: str = "", **form: str) -> dict:
        headers = {"X-Requested-With": "syntropy"} | ({"X-Syntropy-Device-Token": phone} if phone else {})
        data = None
        if file:
            mark = uuid.uuid4().hex
            parts = [f'--{mark}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode() for k, v in form.items()]
            parts.append(f'--{mark}\r\nContent-Disposition: form-data; name="file"; filename="{file[0]}"\r\nContent-Type: application/octet-stream\r\n\r\n'.encode())
            data = b"".join([*parts, file[1], f"\r\n--{mark}--\r\n".encode()])
            headers["Content-Type"] = f"multipart/form-data; boundary={mark}"
        elif body is not None:
            data, headers["Content-Type"] = json.dumps(body).encode(), "application/json"
        try:
            with (urllib.request.urlopen if phone else self.open)(urllib.request.Request(f"http://localhost:{self.port}{path}", data, headers, method=method), timeout=120) as answer:
                return json.loads(answer.read() or b"{}")
        except urllib.error.HTTPError as refused:
            raise OSError(f"{method} {path.split('?')[0]} answered {refused.code}: {refused.read()[:300]!r}") from refused


    def shown(self, password: str, people: dict[str, str]) -> dict[tuple[str, str], set[str]]:
        self.call("POST", "/api/auth/login", {"password": password})
        seen = {}
        for person, profile in people.items():
            for page, (items, names) in SHOWN.items():
                try:
                    answer = self.call("GET", f"{page}{'&' if '?' in page else '?'}profile={profile}")
                except OSError as problem:
                    raise Wrong(f"{page} doesn't open for {person}: {problem}") from problem
                seen[person, page] = {" ".join(str(_at(i, n)) for n in names) for i in answer[items]}
        return seen


def pair(server: Server) -> dict:
    """A phone, paired by whoever is signed in."""
    code = server.call("POST", "/api/devices/pairing-code", {})["code"]
    return server.call("POST", "/api/devices/pair", {"code": code, "device_name": "Alex's phone", "platform": "ios"})


def lost(server: Server, phone: dict) -> list[str]:
    """What a phone paired before finds wrong, in the order it asks: is this the server I know, with the key I keep, and am I let in?"""
    nonce, key = secrets.token_urlsafe(24), hashlib.sha256(phone["device_token"].encode()).hexdigest()
    try:
        said = server.call("POST", "/api/devices/prove", {"device_id": phone["device_id"], "nonce": nonce})
        shown = server.call("POST", "/api/devices/pairing-code", {})["key"]
        server.call("GET", "/api/wearables/summary", phone=phone["device_token"])
    except OSError as problem:
        return [f"a phone that was paired before isn't let in: {problem}"]
    same = said["server_id"] == phone["server_id"] and shown == phone["key"] and said["proof"] == hmac.new(key.encode(), nonce.encode(), hashlib.sha256).hexdigest()
    return [] if same else ["a phone that was paired before takes this for another server, and has to be paired again"]


def fill(old: Version, password: str) -> dict[str, str]:
    """Two people's records, and who they are."""
    folder = old.data.parent
    old.run(_CHARTS, str(folder) + os.sep)
    with old.serve() as server:
        server.call("POST", "/api/setup", {"passphrase": password, "profile_name": "Alex"})
        other = server.call("POST", "/api/profiles", {"name": "Jordan", "relationship": "child"})
        other = other.get("profile", other)["id"]
        server.call("POST", "/api/imports/fhir", file=("alex.json", (folder / "alex.json").read_bytes()))
        server.call("POST", "/api/imports/fhir", file=("jordan.json", (folder / "jordan.json").read_bytes()), profile_id=other)
        rows = "\n".join(f'<Record type="HKQuantityTypeIdentifier{kind}" sourceName="Watch" unit="{unit}" creationDate="2026-01-{day:02} 09:00:00 -0800" '
                         f'startDate="2026-01-{day:02} {hour:02}:00:00 -0800" endDate="2026-01-{day:02} {hour:02}:05:00 -0800" value="{value + day + hour}"/>'
                         for kind, unit, value in (("HeartRate", "count/min", 50), ("StepCount", "count", 300), ("BodyMass", "lb", 150)) for day in range(1, 31) for hour in range(6, 22, 3))
        rows += "\n".join(f'<Workout workoutActivityType="HKWorkoutActivityTypeRunning" duration="{20 + day}" durationUnit="min" totalDistance="{day}" '
                          f'totalDistanceUnit="mi" sourceName="Watch" creationDate="2026-01-{day:02} 19:00:00 -0800" startDate="2026-01-{day:02} 18:00:00 -0800" '
                          f'endDate="2026-01-{day:02} 18:{20 + day}:00 -0800"/>' for day in range(1, 21))
        packed = io.BytesIO()
        with zipfile.ZipFile(packed, "w") as z:
            z.writestr("apple_health_export/export.xml", _EXPORT.replace("{rows}", rows))
        job = server.call("POST", "/api/imports/apple-health", file=("export.zip", packed.getvalue()))["job_id"]
        for _ in range(240):
            state = server.call("GET", f"/api/imports/{job}")
            if state.get("status") not in ("queued", "running", "pending", "processing"):
                break
            time.sleep(0.5)
        first = next(p["id"] for p in server.call("GET", "/api/profiles")["profiles"] if p["id"] != other)
        people = {"Alex": first, "Jordan": other}
        for person, profile in people.items():
            server.call("POST", f"/api/journal?profile={profile}", {"category": "symptoms", "event_type": "headache", "name": f"{person}'s headache", "start": "2026-01-10T08:30:00Z", "note": "made up"})
            server.call("POST", "/api/records/self-reported", {"profile_id": profile, "kind": "allergy", "name": f"Pollen, says {person}", "note": "made up"})
        allergy = server.call("GET", f"/api/records?category=allergies&profile={first}")["items"][0]["id"]
        server.call("PUT", f"/api/records/{allergy}/override", {"state": "wrong", "note": "made up"})
        settle(old)
    old.run(_SAVED_SIGN_IN)
    return people


def settle(version: Version) -> dict:
    """What's in the database once whatever a start does in the background is over."""
    last, same = None, 0
    for _ in range(60):
        now = version.look()
        same = same + 1 if now == last else 0
        if same == 3:
            return now
        last = now
        time.sleep(2)
    raise Wrong("the database was still changing after two minutes")


def trial(old_given: str, new_given: str, folder: Path, app: str = "") -> dict:
    data = folder / "data"
    data.mkdir()
    old, new, password = Version(old_given, data), Version(new_given, data, app), secrets.token_urlsafe(18)
    people = fill(old, password)
    with old.serve() as server:
        showed = server.shown(password, people)
        phone = pair(server)
    before = old.look()
    counts = {table: len(t["rows"]) for table, t in before["tables"].items()}
    print(f"{before['version']}, schema {before['schema']}: {counts}, shown {sum(map(len, showed.values()))}", flush=True)
    if empty := [t for t in WATCHED if t in counts and not counts[t]] + [f"{page} for {who}" for (who, page), things in showed.items()
                                                                        if not things and (who == "Alex" or page.startswith(("/api/records", "/api/timeline")))]:
        raise Wrong(f"this would prove nothing about {', '.join(empty)}, which the old version was given nothing for")
    expected = EXPECTED.get(before["version"], set())

    began, wrong = time.time() - 1, []
    for start in ("first", "second"):
        with new.serve() as server:
            after = settle(new)
            wrong += [f"after the {start} start, {w}" for w in compare(before, after, expected) + missing(showed, server.shown(password, people), expected) + lost(server, phone)]
    try:
        new.run(_READ_SIGN_IN)
    except Wrong:
        wrong.append("a saved sign-in can't be read any more")
    wrong += never_run(before, after)
    print(f"{after['version']}, schema {after['schema']}: {'the same' if not wrong else wrong}", flush=True)

    # With the same schema there's no copy to put back, and none is needed: the old version opens what the new one left.
    upgraded = after["schema"] != before["schema"]
    if upgraded:
        old.run(_GO_BACK, str(began))
    with old.serve() as server:
        back = settle(old)
        still = expected if not upgraded else set()
        wrong += [f"after going back, {w}" for w in compare(before, back, still) + missing(showed, server.shown(password, people), still) + lost(server, phone)]
    if back["schema"] != before["schema"]:
        wrong.append("going back left the new schema")
    print(f"Back on {back['version']}, schema {back['schema']}", flush=True)
    if wrong:
        raise Wrong("; ".join(dict.fromkeys(wrong)))
    return {"from": before["version"], "to": after["version"], "rows": counts}


def main(args: list[str]) -> int:
    options = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    options.add_argument("--old", required=True)
    options.add_argument("--new", required=True)
    options.add_argument("--app", default="", help="the new version's Mac or Windows app, to do the serving")
    given = options.parse_args(args)
    with tempfile.TemporaryDirectory(prefix="upgrade-trial-", ignore_cleanup_errors=True) as folder:
        try:
            done = trial(given.old, given.new, Path(folder).resolve(), given.app)
        except Wrong as problem:
            print(f"::error::The upgrade isn't safe: {str(problem)[:1500]}".replace("\n", " "))
            return 1
    print(f"Every record survived from {done['from']} to {done['to']}, and back.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
