"""How often Syntropy Health was downloaded, for the README's badge and the website (.github/workflows/downloads.yml).

GitHub counts every download of a release's files, and that's all this adds up: nothing in the app or on the website
counts anyone. The Mac app is its .dmg, the Windows app its setup file, and Linux the install command, which fetches
install.sh once. Whoever uses that command on a Mac is under Linux as well, since GitHub can't tell. The apps' own
updates download the same files, so they're in it. Our trials of each release (rollout.yml) are left out. The Python package isn't counted, since CI downloads it for every change, and neither is
Docker, whose number GitHub gives nowhere but on a page.

    python -m scripts.downloads            what it comes to
    python -m scripts.downloads publish    the same, and puts it on the `stats` branch when it changed
"""
from __future__ import annotations

import base64
import json
import os
import sys
from collections import Counter

from scripts.issues.github import GitHub, Problem

BRANCH = "stats"
SYSTEMS = {"mac": ".dmg", "windows": "-setup.exe", "linux": "install.sh"}
TRIED = ("mac", "windows")      # what a trial downloads once each


def pages(hub: GitHub, path: str, key: str = "", most: int = 20) -> list[dict]:
    """A whole list, however many releases there are by then."""
    found: list[dict] = []
    for page in range(1, most + 1):
        got = hub.call("GET", f"{path}{'&' if '?' in path else '?'}per_page=100&page={page}")
        got = got[key] if key else got
        found += got
        if len(got) < 100:
            break
    return found


def count(releases: list[dict], runs: list[dict]) -> dict[str, int]:
    """Downloads by system, without our own."""
    trials = Counter()
    for run in runs:
        if run["display_title"].startswith("Trial "):
            trials[run["display_title"].removeprefix("Trial ")] += run.get("run_attempt") or 1
    totals = dict.fromkeys(SYSTEMS, 0)
    for release in releases:
        if release["draft"]:
            continue
        for system, ending in SYSTEMS.items():
            got = sum(a["download_count"] for a in release["assets"] if a["name"].endswith(ending))
            totals[system] += max(0, got - (trials[release["tag_name"]] if system in TRIED else 0))
    return {"total": sum(totals.values()), **totals}


def short(n: int) -> str:
    """1234 as "1.2k", as badges have it, and never more than there are."""
    if n < 1000:
        return str(n)
    unit, of = ("k", 1000) if n < 1_000_000 else ("M", 1_000_000)
    return f"{n // of}{unit}" if n >= 10 * of else f"{n * 10 // of / 10:g}{unit}"


def files(counted: dict[str, int]) -> dict[str, str]:
    badge = {"schemaVersion": 1, "label": "downloads", "message": short(counted["total"]), "color": "blue"}      # as shields.io reads it
    return {"downloads.json": json.dumps(counted) + "\n", "badge.json": json.dumps(badge) + "\n"}


def publish(hub: GitHub, wanted: dict[str, str]) -> bool:
    """On a branch that holds nothing else, so main's history stays about the code. One commit a day at most, when it changed."""
    def there_is(path: str) -> dict:
        try:
            return hub.call("GET", path)
        except Problem as problem:
            if "404" not in str(problem):
                raise
            return {}

    parent = there_is(f"git/ref/heads/{BRANCH}").get("object", {}).get("sha", "")
    there = {name: base64.b64decode(there_is(f"contents/{name}?ref={BRANCH}").get("content", "")).decode() for name in wanted if parent}
    if there == wanted:
        return False
    tree = hub.call("POST", "git/trees", {"tree": [{"path": n, "mode": "100644", "type": "blob", "content": c} for n, c in wanted.items()]})
    commit = hub.call("POST", "git/commits", {"message": "Downloads so far", "tree": tree["sha"], "parents": [parent] if parent else []})
    if parent:
        hub.call("PATCH", f"git/refs/heads/{BRANCH}", {"sha": commit["sha"]})
    else:
        hub.call("POST", "git/refs", {"ref": f"refs/heads/{BRANCH}", "sha": commit["sha"]})
    return True


def main(argv: list[str]) -> int:
    hub = GitHub(os.environ.get("GITHUB_REPOSITORY", "EnriqueNeyra/syntropy-health"))
    counted = count(pages(hub, "releases"),
                    pages(hub, "actions/workflows/rollout.yml/runs?event=workflow_dispatch", "workflow_runs"))
    print(json.dumps(counted))
    if argv[1:] == ["publish"]:
        print("Published." if publish(hub, files(counted)) else "Nothing new.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
