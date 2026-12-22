"""Decides when a release that's on trial is offered to everyone, and takes one back (.github/workflows/rollout.yml).

desktop.yml publishes a release as a pre-release: it's there to download and to try, and no app, installer or
`:latest` image is offered it. It's offered to everyone once
    its trial passed: the release's own files took over the last release's data
    WAIT has gone by, which is the time in which anyone can say stop
    nobody held it back
A newer release on trial takes the place of an older one. Nothing is kept anywhere but on GitHub's own release: it's a
pre-release or it isn't, and its title says when it was held back (nobody was offered it) or taken back (they were).
So every step can be run again, and ends where it should.

    python -m scripts.rollout decide            what's due, as promote=TAG
    python -m scripts.rollout now TAG           the same without the wait: for a fix that people are waiting for
    python -m scripts.rollout promote TAG       after :latest has moved
    python -m scripts.rollout hold TAG
    python -m scripts.rollout image             the release that :latest should be, as image=TAG
    python -m scripts.rollout from TAG          the releases that people may come to TAG from
"""
from __future__ import annotations

import os
import re
import sys
from datetime import UTC, datetime, timedelta

from scripts.issues.github import GitHub, Problem, when

WAIT = timedelta(hours=24)
TRIAL_LATE = timedelta(hours=3)      # it takes a quarter of an hour
HELD, TAKEN = " (held back)", " (taken back)"
TAG = re.compile(r"v(\d+)\.(\d+)\.(\d+)")


def number(tag: str) -> tuple[int, ...]:
    match = TAG.fullmatch(tag)
    return tuple(int(n) for n in match.groups()) if match else ()


def newest(releases: list[dict], *, trial: bool) -> dict | None:
    """The newest that's on trial, or the newest that everyone is offered."""
    of_kind = [r for r in releases if number(r["tag_name"]) and not r["draft"] and bool(r["prerelease"]) == trial]
    return max(of_kind, key=lambda r: number(r["tag_name"]), default=None)


def held(release: dict) -> bool:
    return (release["name"] or "").endswith((HELD, TAKEN))


def last(releases: list[dict]) -> dict:
    """The newest of them all, on trial or not."""
    return max((r for r in releases if number(r["tag_name"]) and not r["draft"]), key=lambda r: number(r["tag_name"]))


def decide(releases: list[dict], runs: list[dict], latest: str, now: datetime, *, hurry: str = "") -> tuple[str, str, bool]:
    """The release to offer to everyone, or "", why, and whether it needs someone to look at it."""
    on_trial, public = newest(releases, trial=True), newest(releases, trial=False)
    if public and public["tag_name"] != latest:
        # Offering it stopped halfway, or someone made an older one the latest by hand, and only they know which.
        why = f"{public['tag_name']} is for everyone, and {latest} is the latest. Hold it, or offer it again with `now`"
        return (public["tag_name"], "It's offered again.", False) if hurry == public["tag_name"] else ("", why, True)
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


def look(hub: GitHub) -> tuple[list[dict], list[dict], str]:
    return (hub.call("GET", "releases?per_page=50"),
            hub.call("GET", "actions/workflows/rollout.yml/runs?event=workflow_dispatch&per_page=100")["workflow_runs"],
            hub.call("GET", "releases/latest")["tag_name"])


def named(releases: list[dict], tag: str) -> dict:
    if found := next((r for r in releases if r["tag_name"] == tag and number(tag)), None):
        return found
    raise Problem(f"There's no release {tag[:40]!r}.")


def make_latest(hub: GitHub, release: dict) -> None:
    # Two calls: GitHub doesn't let a pre-release be the latest, so it has to have stopped being one. If the second fails,
    # `decide` says that a release is for everyone and isn't the latest.
    if release["prerelease"]:
        hub.call("PATCH", f"releases/{release['id']}", {"prerelease": False, "make_latest": "false"})
    hub.call("PATCH", f"releases/{release['id']}", {"make_latest": "true"})


def hold(hub: GitHub, tag: str) -> bool:
    """Stops a release, and says whether anyone had been offered it, which is when :latest has to follow."""
    releases = hub.call("GET", "releases?per_page=50")
    release, public = named(releases, tag), newest(releases, trial=False)
    name = release["name"] or tag
    offered = not release["prerelease"] or name.endswith(TAKEN)
    back = newest([r for r in releases if r["tag_name"] != tag], trial=False)
    if release is public and not back:
        raise Problem(f"There's no release before {tag} to go back to.")
    hub.call("PATCH", f"releases/{release['id']}", {"prerelease": True, "name": name.removesuffix(HELD).removesuffix(TAKEN) + (TAKEN if offered else HELD)})
    make_latest(hub, back)      # the newest that everyone may have, whichever was held: the same again when it already is
    return offered


def promote(hub: GitHub, tag: str) -> None:
    release = named(hub.call("GET", "releases?per_page=50"), tag)
    if held(release):
        raise Problem(f"{tag} was held back a moment ago.")
    make_latest(hub, release)
    if held(named(hub.call("GET", "releases?per_page=50"), tag)):      # between the two looks
        hold(hub, tag)
        raise Problem(f"{tag} was held back while it was going out, so it's back.")


def migrations(hub: GitHub, tag: str) -> set[str]:
    return {f["name"] for f in hub.call("GET", f"contents/app/core/migrations?ref={tag}")}


def image(hub: GitHub, releases: list[dict]) -> str:
    """What :latest is: the latest release, or one that was taken back if it changed the database. A server that has pulled that one
    can't open its data with an older version, and would be down until the next. Nobody chooses which version `docker compose pull` brings."""
    public = newest(releases, trial=False)
    taken = [r for r in ahead(releases) if migrations(hub, r["tag_name"]) != migrations(hub, public["tag_name"])]
    return max([public, *taken], key=lambda r: number(r["tag_name"]))["tag_name"]


def ahead(releases: list[dict]) -> list[dict]:
    """Releases that some people have although everyone else is offered an older one."""
    public = newest(releases, trial=False)
    return [r for r in releases if (r["name"] or "").endswith(TAKEN) and number(r["tag_name"]) > number(public["tag_name"])]


def come_from(releases: list[dict], tag: str) -> list[str]:
    """The latest, and any that was taken back: whoever has that one needs the next more than anyone."""
    return [r["tag_name"] for r in (newest(releases, trial=False), *ahead(releases)) if not tag or number(r["tag_name"]) < number(tag)]


def main(args: list[str]) -> int:
    hub = GitHub(os.environ.get("GITHUB_REPOSITORY") or "EnriqueNeyra/syntropy-health")
    what, tag = args[0], (args[1] if len(args) > 1 else "")
    out = ""
    if what in ("decide", "now"):
        if what == "now" and not number(tag):
            raise Problem("Say which release, like v1.2.3.")
        due, why, look_at_it = decide(*look(hub), datetime.now(UTC), hurry=tag)
        if look_at_it and what == "now":
            raise Problem(why)
        print(f"::warning::{why}" if look_at_it else why)
        out = f"promote={due}"
    elif what == "promote":
        promote(hub, tag)
    elif what == "hold":
        out = "offered=yes" if hold(hub, tag) else "offered="
    elif what == "image":
        print(out := f"image={image(hub, hub.call('GET', 'releases?per_page=50'))}")
    elif what == "from":
        print("\n".join(come_from(hub.call("GET", "releases?per_page=50"), tag)))
    else:
        raise Problem(f"There's no {what[:20]!r}.")
    if out and (path := os.environ.get("GITHUB_OUTPUT")):
        with open(path, "a", encoding="utf-8") as file:
            file.write(out + "\n")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except Problem as problem:
        sys.exit(f"::error::{problem}")
