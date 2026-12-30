"""Decides when a release that's on trial is offered to everyone, and takes one back (.github/workflows/rollout.yml).

desktop.yml publishes a release as a pre-release: it's there to download and to try, and no app, installer or
`:latest` image is offered it. It's offered to everyone once
    its trial passed: the release's own files took over the last release's data
    WAIT has gone by, which is the time in which anyone can say stop
    nobody held it back, and it puts right whatever was wrong in one that was
A newer release on trial takes the place of an older one. Nothing is kept anywhere but on GitHub's own release: it's a
pre-release or it isn't, and its title says when it was held back (nobody was offered it) or taken back (they were).
So every step can be run again, and ends where it should.

    python -m scripts.rollout decide            what's due, as promote=TAG
    python -m scripts.rollout now TAG REASON    the same without the wait, for one of the REASONS below, which the run keeps
    python -m scripts.rollout promote TAG       after :latest has moved
    python -m scripts.rollout hold TAG          and what :latest has to be then, as image=TAG or image=
    python -m scripts.rollout stray             the same, if :latest is one that was stopped
    python -m scripts.rollout image             the release that :latest should be, as image=TAG
    python -m scripts.rollout back IMAGE        an earlier image of that same release, to move :latest back to, as image=VERSION[-refreshed-DATE]
    python -m scripts.rollout from TAG          the releases that people may come to TAG from
"""
from __future__ import annotations

import json
import os
import re
import sys
import urllib.error
import urllib.request
from datetime import UTC, datetime, timedelta

from scripts.issues.github import GitHub, Problem, when

WAIT = timedelta(hours=24)
REASONS = ("records at risk", "security", "broken for everyone", "the owner asked")      # to skip it. Nothing else is one
TRIAL_LATE = timedelta(hours=3)      # it takes a quarter of an hour
HELD, TAKEN = " (held back)", " (taken back)"
IMAGE = "enriqueneyra/syntropy-health"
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


def put_right(notes: str) -> set[str]:
    """The releases that notes say they put right: "Puts right v1.2.3 and v1.2.4: ...". The versions come straight after the words."""
    found = re.findall(r"puts right((?:\s|,|and\b|v?\d+\.\d+\.\d+)+)", notes, re.I)
    return {f"v{version}" for part in found for version in re.findall(r"\d+\.\d+\.\d+", part)}


def still_wrong(releases: list[dict], notes: str = "", upto: str = "") -> list[str]:
    """Releases that were stopped, newer than what everyone has, and that nothing since says it puts right. What was wrong in them
    is in everything made after them. `notes` are the next one's, or `upto` is the one that's asked about."""
    public = newest([r for r in releases if r["tag_name"] != upto], trial=False)
    known = [r for r in releases if number(r["tag_name"]) and (not upto or number(r["tag_name"]) <= number(upto))]
    stopped = [r["tag_name"] for r in known if held(r) and r["tag_name"] != upto and (not public or number(r["tag_name"]) > number(public["tag_name"]))]
    return [tag for tag in stopped if tag not in put_right(notes).union(*(put_right(r.get("body") or "") for r in known if number(r["tag_name"]) > number(tag)))]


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
    if wrong := still_wrong(releases, upto=tag):
        return "", f"{', '.join(wrong)} was stopped, and {tag} was made after it. Hold {tag} too, or if it puts that right, say so in its notes on GitHub: \"Puts right {wrong[-1]}\"", True
    # Only main's workflow counts, since a branch's could say anything. Newest first, so a trial that was run again counts.
    tried = [r for r in runs if r["display_title"] == f"Trial {tag}" and r["head_branch"] == "main"]
    if not tried or tried[0]["status"] != "completed":
        return "", f"{tag}'s trial hasn't finished.", bool(hurry) or age > TRIAL_LATE
    if tried[0]["conclusion"] != "success":
        return "", f"{tag} failed its trial: {tried[0]['html_url']} . If the release is at fault, hold it, or nothing newer is made", True
    if age < WAIT and not hurry:
        return "", f"{tag} passed its trial. Everyone is offered it from {when(on_trial['published_at']) + WAIT:%A %H:%M} UTC.", False
    return tag, f"{tag} passed its trial" + (" and is going out without the wait." if hurry else " and its wait is over."), False


def published(hub: GitHub) -> list[dict]:
    """Not the drafts, which GitHub lists for those who can push: a release is one while it's being put together (desktop.yml)."""
    return [r for r in hub.call("GET", "releases?per_page=50") if not r["draft"]]


def look(hub: GitHub) -> tuple[list[dict], list[dict], str]:
    return (published(hub),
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


def _registry(path: str, about: str, method: str = "GET"):
    """The registry's answer, asked the way `docker pull` asks, or None when there's no such thing."""
    try:
        with urllib.request.urlopen(f"https://ghcr.io/token?scope=repository:{IMAGE}:pull", timeout=30) as answer:
            token = json.load(answer)["token"]
        kinds = "application/vnd.oci.image.index.v1+json, application/vnd.docker.distribution.manifest.list.v2+json"
        ask = urllib.request.Request(f"https://ghcr.io/v2/{IMAGE}/{path}", method=method, headers={"Authorization": f"Bearer {token}", "Accept": kinds})
        with urllib.request.urlopen(ask, timeout=30) as answer:
            return answer.headers, answer.read()
    except urllib.error.HTTPError as problem:
        if problem.code == 404:
            return None
        raise Problem(f"The image registry answered {problem.code} about {about}.") from None
    except (OSError, KeyError, ValueError) as problem:
        raise Problem(f"The image registry didn't answer about {about}: {type(problem).__name__}.") from None


def digest(tag: str) -> str:
    """Which image a tag is, or "" when there's no such tag."""
    answer = _registry(f"manifests/{tag}", tag, "HEAD")
    return answer[0]["Docker-Content-Digest"] if answer else ""


def refreshed(version: str) -> list[str]:
    """The same release on newer base images: each weekly refresh keeps a tag of its own (docker-refresh.yml)."""
    names, last = [], ""
    for _ in range(20):
        answer = _registry(f"tags/list?n=1000{last}", "its tags")
        page = json.loads(answer[1])["tags"] or [] if answer else []
        names += page
        if not page or "rel=\"next\"" not in (answer[0]["Link"] or ""):
            break
        last = f"&last={page[-1]}"
    return sorted((n for n in names if re.fullmatch(re.escape(version) + r"-refreshed-\d{8}", n)), reverse=True)


def back_to(tag: str, wanted: str) -> str:
    """A rebuild can be what's wrong, and not the release. Another release isn't gone back to like this: hold() does that."""
    version = tag.removeprefix("v")
    there = [*refreshed(version), version]
    if wanted not in there:
        raise Problem(f"That isn't an image of {tag}, which everyone is offered. These are: {', '.join(there)}.")
    return wanted


def is_latest_image(release: dict) -> bool:
    version = release["tag_name"].removeprefix("v")
    return bool(now := digest("latest")) and (digest(version) == now or any(digest(tag) == now for tag in refreshed(version)))


def hold(hub: GitHub, tag: str) -> str:
    """Stops a release, and says what :latest has to be now, or "" when it's right as it is."""
    releases = published(hub)
    release, public = named(releases, tag), newest(releases, trial=False)
    name = release["name"] or tag
    had = not release["prerelease"] or name.endswith(TAKEN)
    back = newest([r for r in releases if r["tag_name"] != tag], trial=False)
    if release is public and not back:
        raise Problem(f"There's no release before {tag} to go back to.")
    plain = name.removesuffix(HELD).removesuffix(TAKEN)
    hub.call("PATCH", f"releases/{release['id']}", {"prerelease": True, "name": plain + (TAKEN if had else HELD)})
    make_latest(hub, back)      # the newest that everyone may have, whichever was held: the same again when it already is
    if number(back["tag_name"]) > number(tag):
        print(f"::warning::Everyone is offered {back['tag_name']}, which was made after {tag}. If it has the same fault, hold it too.")
    # Asked after it's stopped, which mustn't wait for the registry. :latest moves first when a release goes out, so it may have
    # got that far and no further.
    if not had and is_latest_image(release):
        had = True
        hub.call("PATCH", f"releases/{release['id']}", {"name": plain + TAKEN})
    to = image(hub, published(hub))
    return to if had and to != tag else ""


def stopped(releases: list[dict], tag: str) -> bool:
    """It was held, or it was made after one that was and doesn't put that right."""
    return held(named(releases, tag)) or bool(still_wrong(releases, upto=tag))


def promote(hub: GitHub, tag: str) -> None:
    releases = published(hub)
    if stopped(releases, tag):
        raise Problem(f"{tag}, or one before it, was held back a moment ago.")
    make_latest(hub, named(releases, tag))
    if stopped(published(hub), tag):      # between the two looks
        hold(hub, tag)
        raise Problem(f"{tag}, or one before it, was held back while it was going out, so it's back.")


def stray(hub: GitHub, releases: list[dict]) -> str:
    """What :latest has to be when it's a release that was stopped, however that came about: a hold at the same moment, a run that
    was cancelled, a registry that didn't answer. "" when it's right as it is."""
    to = image(hub, releases)
    on_it = next((r for r in releases if number(r["tag_name"]) and r["prerelease"] and r["tag_name"] != to and stopped(releases, r["tag_name"]) and is_latest_image(r)), None)
    return to if on_it else ""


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
    """The latest, and any that was taken back: whoever has that one needs the next more than anyone. For a release that everyone
    is offered already, the one before it."""
    older = [r for r in releases if not tag or number(r["tag_name"]) < number(tag)]
    return [r["tag_name"] for r in (newest(older, trial=False), *ahead(releases)) if r in older]


def main(args: list[str]) -> int:
    hub = GitHub(os.environ.get("GITHUB_REPOSITORY") or "EnriqueNeyra/syntropy-health")
    what, tag = args[0], (args[1] if len(args) > 1 else "")
    out = ""
    if what in ("decide", "now"):
        if what == "now" and not number(tag):
            raise Problem("Say which release, like v1.2.3.")
        seen, now = look(hub), datetime.now(UTC)
        due, why, look_at_it = decide(*seen, now, hurry=tag)
        if look_at_it and what == "now":
            raise Problem(why)
        early = what == "now" and due and (made := named(seen[0], due))["prerelease"] and now - when(made["published_at"]) < WAIT
        if early and (reason := args[2] if len(args) > 2 else "") not in REASONS:
            raise Problem(f"The wait is only skipped for a reason: {', '.join(REASONS)}. Without one, it's offered a day after it came out.")
        print(f"::warning::{why}" if look_at_it else why)
        if early and (path := os.environ.get("GITHUB_STEP_SUMMARY")):
            with open(path, "a", encoding="utf-8") as file:
                file.write(f"{due} goes out without the day's wait. Why: {reason}.\n")
        out = f"promote={due}"
    elif what == "promote":
        promote(hub, tag)
    elif what == "hold":
        print(out := f"image={hold(hub, tag)}")
    elif what == "stray":
        print(out := f"image={stray(hub, published(hub))}")
    elif what == "image":
        print(out := f"image={image(hub, published(hub))}")
    elif what == "back":
        print(out := f"image={back_to(image(hub, published(hub)), tag)}")
    elif what == "from":
        print("\n".join(come_from(published(hub), tag)))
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
