"""Decides when a release that's on trial is offered to everyone, and takes one back (.github/workflows/rollout.yml).

desktop.yml publishes a release as a pre-release: it's there to download and to try, and no app, installer or
`:latest` image is offered it. It's offered to everyone once
    its trial passed: the release's own files, installed on Linux, a Mac and Windows, took over the last release's data
    WAIT has gone by, which is the time in which anyone can say stop
    nobody held it back
A newer release on trial takes the place of an older one. Nothing is kept anywhere but on GitHub's own release: it's a
pre-release or it isn't, and one that's held back says so in its title.

    python -m scripts.rollout decide            what's due, as promote=TAG
    python -m scripts.rollout now TAG           the same without the wait: for a fix that people are waiting for
    python -m scripts.rollout promote TAG       after :latest has moved
    python -m scripts.rollout before TAG        the release that everyone goes back to if TAG is held back
    python -m scripts.rollout hold TAG
"""
from __future__ import annotations

import os
import re
import sys
from datetime import UTC, datetime, timedelta

from scripts.issues.github import GitHub, Problem, when

WAIT = timedelta(hours=24)
TRIAL_LATE = timedelta(hours=3)      # it takes a quarter of an hour
HELD = " (held back)"
TAG = re.compile(r"v(\d+)\.(\d+)\.(\d+)")


def number(tag: str) -> tuple[int, ...]:
    match = TAG.fullmatch(tag)
    return tuple(int(n) for n in match.groups()) if match else ()


def newest(releases: list[dict], *, trial: bool) -> dict | None:
    """The newest that's on trial, or the newest that everyone is offered."""
    of_kind = [r for r in releases if number(r["tag_name"]) and not r["draft"] and bool(r["prerelease"]) == trial]
    return max(of_kind, key=lambda r: number(r["tag_name"]), default=None)


def held(release: dict) -> bool:
    return (release["name"] or "").endswith(HELD)


def decide(releases: list[dict], runs: list[dict], now: datetime, *, hurry: str = "") -> tuple[str, str, bool]:
    """The release to offer to everyone, or "", why, and whether it needs someone to look at it."""
    on_trial, public = newest(releases, trial=True), newest(releases, trial=False)
    if not on_trial or (public and number(public["tag_name"]) > number(on_trial["tag_name"])):
        return "", "Nothing is on trial.", bool(hurry)
    tag, age = on_trial["tag_name"], now - when(on_trial["published_at"])
    if hurry and hurry != tag:
        return "", f"{tag} is what's on trial, not {hurry}.", True
    if held(on_trial):
        return "", f"{tag} is held back.", bool(hurry)
    # Only main's workflow counts, since a branch's could say anything. Newest first, so a trial that was run again counts.
    tried = [r for r in runs if r["display_title"] == f"Trial {tag}" and r["head_branch"] == "main"]
    if not tried or tried[0]["status"] != "completed":
        return "", f"{tag}'s trial hasn't finished.", bool(hurry) or age > TRIAL_LATE
    if tried[0]["conclusion"] != "success":
        return "", f"{tag} failed its trial: {tried[0]['html_url']}", True
    if age < WAIT and not hurry:
        return "", f"{tag} passed its trial. Everyone is offered it from {when(on_trial['published_at']) + WAIT:%A %H:%M} UTC.", False
    return tag, f"{tag} passed its trial" + (" and is going out without the wait." if hurry else " and its wait is over."), False


def look(hub: GitHub) -> tuple[list[dict], list[dict]]:
    return (hub.call("GET", "releases?per_page=50"),
            hub.call("GET", "actions/workflows/rollout.yml/runs?event=workflow_dispatch&per_page=100")["workflow_runs"])


def named(releases: list[dict], tag: str) -> dict:
    if found := next((r for r in releases if r["tag_name"] == tag and number(tag)), None):
        return found
    raise Problem(f"There's no release {tag[:40]!r}.")


def before(releases: list[dict], tag: str) -> str:
    """The release everyone goes back to when this one is held back, or "" when nobody was offered it."""
    if named(releases, tag)["prerelease"]:
        return ""
    older = [r for r in releases if number(r["tag_name"]) and number(r["tag_name"]) < number(tag)]
    back = newest(older, trial=False)
    if not back:
        raise Problem(f"There's no release before {tag} to go back to.")
    return back["tag_name"]


def make_latest(hub: GitHub, release: dict) -> None:
    # Two calls: GitHub doesn't let a pre-release be the latest, so it has to have stopped being one.
    if release["prerelease"]:
        hub.call("PATCH", f"releases/{release['id']}", {"prerelease": False, "make_latest": "false"})
    hub.call("PATCH", f"releases/{release['id']}", {"make_latest": "true"})


def hold(hub: GitHub, releases: list[dict], tag: str) -> None:
    release, back = named(releases, tag), before(releases, tag)
    hub.call("PATCH", f"releases/{release['id']}", {"prerelease": True, "name": (release["name"] or tag).removesuffix(HELD) + HELD})
    if back:
        make_latest(hub, named(releases, back))


def main(args: list[str]) -> int:
    hub = GitHub(os.environ["GITHUB_REPOSITORY"])
    what, tag = args[0], (args[1] if len(args) > 1 else "")
    out = ""
    if what in ("decide", "now"):
        if what == "now" and not number(tag):
            raise Problem("Say which release, like v1.2.3.")
        due, why, look_at_it = decide(*look(hub), datetime.now(UTC), hurry=tag)
        print(f"::error::{why}" if look_at_it and what == "now" else f"::warning::{why}" if look_at_it else why)
        if look_at_it and what == "now":
            return 1
        out = f"promote={due}\n"
    else:
        releases = hub.call("GET", "releases?per_page=50")
        if what == "promote":
            if held(named(releases, tag)):
                raise Problem(f"{tag} was held back a moment ago.")
            make_latest(hub, named(releases, tag))
        elif what == "before":
            out = f"back={before(releases, tag)}\n"
        elif what == "hold":
            hold(hub, releases, tag)
        else:
            raise Problem(f"There's no {what[:20]!r}.")
    if out and (path := os.environ.get("GITHUB_OUTPUT")):
        with open(path, "a", encoding="utf-8") as file:
            file.write(out)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except Problem as problem:
        sys.exit(f"::error::{problem}")
