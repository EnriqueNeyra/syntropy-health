"""Upgrades a server full of made-up records from one version to another, and back, and checks that every record is still there.

    python scripts/upgrade_trial.py --old PYTHON[@FOLDER] --new PYTHON[@FOLDER]

PYTHON is an interpreter, or a virtual environment, that has that version installed, or can import it from FOLDER. CI runs this on every pull request with
the last published release as the old one (.github/workflows/ci.yml), and rollout.yml with a release's own published files before
anyone is offered it. It works in a temporary folder with its own key, and touches nothing else on the computer.

    1. The old version starts on an empty folder, is set up, and is given two people's charts and an Apple Health export.
    2. The new version opens that folder. It has to start, every row of WATCHED has to be there and say the same, and the
       database has to be sound.
    3. The new version starts once more, as it does the day after.
    4. The old version puts back the copy made before the upgrade, as the apps do when a new version won't start
       (desktop/updater.py), and everything has to be as it was before step 2.

A release that changes a watched column on purpose says so in EXPECTED, where whoever reviews the change sees it.
"""
from __future__ import annotations

import argparse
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
import urllib.request
import uuid
import zipfile
from pathlib import Path

# What a person would miss, or be misled by, if an upgrade changed it. A row is named by its first column or columns.
WATCHED = {
    "clinical_records": ["id", "profile_id", "resource_type", "title", "effective_at", "status", "value_num", "value_text", "unit", "ref_low", "ref_high",
                         "ref_text", "interpretation", "raw_json"],
    "biometric_samples": ["id", "profile_id", "metric_type", "value", "unit", "start_date", "end_date"],
    "biometric_daily": ["profile_id", "day", "metric_type", "source_name", "value", "unit"],
    "workouts": ["id", "profile_id", "activity_type", "start_date", "end_date", "duration_s", "distance_m"],
    "profiles": ["id", "name", "relationship", "birth_date", "sex"],
    "accounts": ["id", "profile_id", "role", "password_hash"],
    "profile_access": ["account_id", "profile_id", "level"],
    "connections": ["id", "profile_id", "kind", "provider"],
}
KEYS = {"biometric_daily": 4, "profile_access": 2}
# {the last release without the change: {"table.column", ...}}, or "table" for rows that are added. Once there's a newer
# release it no longer counts, so a line here excuses one upgrade and never the next.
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
       "loose": len(conn.execute("PRAGMA foreign_key_check").fetchall()), "tables": {}}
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
    for table, old in before["tables"].items():
        new = after["tables"].get(table)
        if new is None:
            found.append(f"{table} is gone")
            continue
        many = KEYS.get(table, 1)
        rows = {tuple(r[:many]): r for r in new["rows"]}
        lost = [r for r in old["rows"] if tuple(r[:many]) not in rows]
        if lost:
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


class Version:
    def __init__(self, given: str, data: Path):
        python, _, folder = given.partition("@")
        at = Path(python).absolute()
        if at.is_dir():
            at = next(p for p in (at / "bin/python", at / "Scripts/python.exe") if p.exists())
        self.python, self.folder = str(at), folder or str(data.parent)
        self.data = data
        self.env = {k: v for k, v in os.environ.items() if not k.startswith(("SYNTROPY_", "PYTHONPATH"))} | {
            "SYNTROPY_DATA_DIR": str(data), "SYNTROPY_KEY_FILE": str(data.parent / "key"), "SYNTROPY_NO_DOTENV": "1", "PYTHONDONTWRITEBYTECODE": "1"}

    def run(self, code: str, *args: str) -> str:
        done = subprocess.run([self.python, "-c", code, *args], cwd=self.folder, env=self.env, capture_output=True, text=True, timeout=600)
        if done.returncode:
            raise Wrong(f"{self.python} ended with {done.returncode}: {done.stderr.strip()[-1500:]}")
        return done.stdout

    def look(self) -> dict:
        return json.loads(self.run(_LOOK, json.dumps(WATCHED)))

    def serve(self) -> "Server":
        return Server(self)


class Server:
    """A version running, as `syntropy-health serve` runs it, on this computer only."""

    def __init__(self, version: Version):
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.port = s.getsockname()[1]
        self.log = open(version.data.parent / f"server-{time.time_ns()}.log", "w+", encoding="utf-8")
        self.process = subprocess.Popen([version.python, "-c", "from app.cli import main; main()", "serve", "--host", "127.0.0.1", "--port", str(self.port)],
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
        raise Wrong(f"it didn't start: {self.log.read()[-3000:]}")

    def __exit__(self, *_: object) -> None:
        self.process.terminate()
        try:
            self.process.wait(30)
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.process.wait()

    def call(self, method: str, path: str, body: dict | None = None, file: tuple[str, bytes] | None = None, **form: str) -> dict:
        headers = {"X-Requested-With": "syntropy"}
        data = None
        if file:
            mark = uuid.uuid4().hex
            parts = [f'--{mark}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode() for k, v in form.items()]
            parts.append(f'--{mark}\r\nContent-Disposition: form-data; name="file"; filename="{file[0]}"\r\nContent-Type: application/octet-stream\r\n\r\n'.encode())
            data = b"".join([*parts, file[1], f"\r\n--{mark}--\r\n".encode()])
            headers["Content-Type"] = f"multipart/form-data; boundary={mark}"
        elif body is not None:
            data, headers["Content-Type"] = json.dumps(body).encode(), "application/json"
        with self.open(urllib.request.Request(f"http://localhost:{self.port}{path}", data, headers, method=method), timeout=120) as answer:
            return json.loads(answer.read() or b"{}")


def fill(old: Version) -> None:
    folder = old.data.parent
    old.run(_CHARTS, str(folder) + os.sep)
    with old.serve() as server:
        server.call("POST", "/api/setup", {"passphrase": secrets.token_urlsafe(18), "profile_name": "Alex"})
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
        settle(old)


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


def trial(old_given: str, new_given: str, folder: Path) -> dict:
    data = folder / "data"
    data.mkdir()
    old, new = Version(old_given, data), Version(new_given, data)
    fill(old)
    before = old.look()
    counts = {table: len(t["rows"]) for table, t in before["tables"].items()}
    print(f"{before['version']}, schema {before['schema']}: {counts}", flush=True)
    if min(counts.get(t, 0) for t in ("clinical_records", "biometric_samples", "biometric_daily", "workouts", "profiles")) < 2:
        raise Wrong("too little was put in for this to prove anything")

    began = time.time() - 1
    wrong = []
    for start in ("first", "second"):
        with new.serve():
            after = settle(new)
        wrong += [f"after the {start} start, {w}" for w in compare(before, after, EXPECTED.get(before["version"], set()))]
    print(f"{after['version']}, schema {after['schema']}: {'the same' if not wrong else wrong}", flush=True)

    if after["schema"] != before["schema"]:
        old.run(_GO_BACK, str(began))
    with old.serve():
        back = settle(old)
    wrong += [f"after going back, {w}" for w in compare(before, back)]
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
    given = options.parse_args(args)
    with tempfile.TemporaryDirectory(prefix="upgrade-trial-", ignore_cleanup_errors=True) as folder:
        try:
            done = trial(given.old, given.new, Path(folder).resolve())
        except Wrong as problem:
            print(f"::error::The upgrade isn't safe: {str(problem)[:1500]}".replace("\n", " "))
            return 1
    print(f"Every record survived from {done['from']} to {done['to']}, and back.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
