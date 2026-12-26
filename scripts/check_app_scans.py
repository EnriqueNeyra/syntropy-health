#!/usr/bin/env python3
"""Checks that the packaged app draws the scans hospitals hand out: starts it on a data folder of its own (SYNTROPY_DATA_DIR), brings in a
made-up CT that isn't compressed and the same one as JPEG Lossless, JPEG-LS and JPEG 2000, and looks for the same picture each time. On
Windows it also looks at where the decoders' C++ runtime came from: a computer that builds the app has one of its own, a person's may not.
    python scripts/check_app_scans.py "desktop/dist/Syntropy Health.app/Contents/MacOS/Syntropy Health\""""

from __future__ import annotations

import os
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.services import gdcm_runtime  # noqa: E402, F401 - the made-up scans are compressed with GDCM
from tests import dicom_phantom as phantom  # noqa: E402

CSRF = {"X-Requested-With": "syntropy"}


def exams() -> dict[str, bytes]:
    def ct(number: int, **how) -> list[bytes]:
        return phantom.ct_series(phantom.study("CT HEAD", "20240311", f"CHECK-{number}"), 2, "AXIAL", **how)

    return {"not compressed": phantom.disc(ct(1)), "JPEG 2000": phantom.disc(ct(2, jpeg2000=True)),
            "JPEG Lossless": phantom.disc(phantom.recompressed(ct(3), "JPEGLosslessProcess14_1")),
            "JPEG-LS": phantom.disc(phantom.recompressed(ct(4), "JPEGLSLossless"))}


def picture(c: httpx.Client, name: str, disc: bytes) -> bytes:
    r = c.post("/api/imports/imaging", files={"file": ("scans.zip", disc, "application/zip")})
    assert r.status_code == 200, r.text
    for _ in range(600):
        job = c.get(f"/api/imports/{r.json()['job_id']}").json()
        if job["status"] in ("completed", "error", "interrupted"):
            break
        time.sleep(0.2)
    assert job["status"] == "completed", f"{name}: {job}"
    study = c.get(f"/api/scans/{job['result']['studies'][0]['id']}").json()
    series = study["series_list"][0]
    print(f"{name}: {series['kind']}, drawn: {series['volume']}, notes: {series.get('notes')}")
    assert series["volume"], f"The app can't draw a scan that's {name}"
    r = c.get(f"/api/scans/{study['id']}/series/{series['id']}/volume")
    assert r.status_code == 200, r.text
    return r.content


def runtime_is_ours(pid: int, folder: Path) -> None:
    ask = f"(Get-Process -Id {pid}).Modules | Where-Object ModuleName -match '^(msvcp|vcruntime|concrt)140' | ForEach-Object FileName"
    loaded = subprocess.run(["powershell", "-NoProfile", "-Command", ask], capture_output=True, text=True, check=True).stdout.split("\n")
    loaded = [Path(line.strip()) for line in loaded if line.strip()]
    print("runtime:", *loaded, sep="\n  ")
    assert any(p.name.lower() == "msvcp140.dll" for p in loaded), "The decoders' C++ runtime wasn't loaded"
    strays = [str(p) for p in loaded if folder not in p.resolve().parents]
    assert not strays, f"This computer's own runtime was used, which a person's may not have: {strays}"


def main() -> int:
    program = Path(sys.argv[1]).resolve()
    data = os.environ.get("SYNTROPY_DATA_DIR") or tempfile.mkdtemp(prefix="scans-check-")
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    env = {**os.environ, "SYNTROPY_DATA_DIR": data, "SYNTROPY_SCHEDULER": "false", "SYNTROPY_MDNS": "0"}
    server = subprocess.Popen([str(program), "serve", "--port", str(port)], env=env)
    url = f"http://127.0.0.1:{port}"
    try:
        for _ in range(120):
            try:
                if httpx.get(f"{url}/health", timeout=2).status_code == 200:
                    break
            except httpx.HTTPError:
                time.sleep(1)
        else:
            raise SystemExit("The app's server didn't start")
        c = httpx.Client(base_url=url, headers=CSRF, timeout=120)
        r = c.post("/api/setup", json={"password": "correct horse battery", "profile_name": "Check", "accept_terms": True, "timezone": "UTC"})
        assert r.status_code == 200, r.text
        pictures = {name: picture(c, name, disc) for name, disc in exams().items()}
        different = [name for name, found in pictures.items() if found != pictures["not compressed"]]
        assert not different, f"Not the picture it was made from: {different}"
        if sys.platform == "win32":
            runtime_is_ours(server.pid, program.parent)
    finally:
        server.terminate()
        try:
            server.wait(15)
        except subprocess.TimeoutExpired:
            server.kill()
    return 0


if __name__ == "__main__":
    sys.exit(main())
