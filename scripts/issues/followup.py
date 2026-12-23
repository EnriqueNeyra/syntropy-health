"""What's left after a reply, a few times a day (.github/workflows/issues-followup.yml). Plain code, no model:

    an issue that Claude couldn't be reached for is read once more
    an issue that got no answer at all, because its run broke, is given to the owner
    whoever reported a fault is told when its fix is merged, and again when everyone is offered a release that has it
    faults in the phone apps are listed for whoever works on those, and their reporters told when a store has the fix

The phone apps' code is private, and nobody who can write to it reads what strangers write here. What crosses over is a
number and what our own public answer said was found, in a file on a branch of its own (HANDOVER). What comes back is a
number too: "fixes" on a version in tests/fixtures/phone_apps.json.
"""
from __future__ import annotations

import base64
import json
import re
import sys
from datetime import UTC, datetime, timedelta

from .. import phones
from . import policy, replies
from .desk import LABELS, add_labels, env, labels_of, note, ours
from .github import GitHub, Problem, when, who

BRANCH = re.compile(r"fix/issue-(\d+)-\d+")
HANDOVER, LISTED = "handover", "phone-app.json"


def try_again(hub: GitHub) -> list[int]:
    """Reads again what couldn't be read, once: a second failure is given to the owner by that run."""
    numbers = [i["number"] for i in hub.issues(state="open", labels="try again")][:3]
    for number in numbers:
        hub.unlabel(number, "try again")
        hub.call("POST", "actions/workflows/issues.yml/dispatches",
                 {"ref": "main", "inputs": {"issue": str(number), "dry_run": "false"}})
    return numbers


def missed(hub: GitHub, now: datetime) -> list[int]:
    """Issues from the last three days that nothing was done about, which is what a broken run looks like from outside."""
    found = []
    for issue in hub.issues(state="open", sort="created", direction="desc"):
        age = now - when(issue["created_at"])
        if not timedelta(hours=2) < age < timedelta(days=3) or who(issue) in (policy.OWNER, replies.BOT):
            continue
        if labels_of(issue) & {*LABELS, "invalid"} or any(ours(c) for c in hub.comments(issue["number"])):
            continue
        add_labels(hub, issue["number"], ["needs owner"])
        found.append(issue["number"])
    return found


def tell_reporters(hub: GitHub) -> list[tuple[int, str]]:
    told = []
    for issue in hub.issues(state="all", labels="fix ready"):
        number = issue["number"]
        pulls = hub.call("GET", "pulls?state=closed&sort=updated&direction=desc&per_page=100")
        from_here = [p for p in pulls if "automatic fix" in labels_of(p) and (m := BRANCH.fullmatch(p["head"]["ref"])) and int(m[1]) == number]
        if not from_here:
            continue
        hub.unlabel(number, "fix ready")
        if merged := next((p for p in from_here if p["merged_at"]), None):
            hub.comment(number, replies.merged())
            add_labels(hub, number, ["fixed on main"])
            told.append((number, f"merged in #{merged['number']}"))
        else:
            add_labels(hub, number, ["needs owner"])      # the owner closed it, so what's next is the owner's to say
            told.append((number, "closed without merging"))
    waiting = hub.issues(state="all", labels="fixed on main")
    if waiting:
        latest = hub.call("GET", "releases/latest")
        out = pulls_in(hub, latest["tag_name"])
        for issue in waiting:
            if issue["number"] in out:
                hub.comment(issue["number"], replies.released(latest["tag_name"].lstrip("v")))
                hub.unlabel(issue["number"], "fixed on main")
                add_labels(hub, issue["number"], ["released"])
                told.append((issue["number"], latest["tag_name"]))
    return told


def pulls_in(hub: GitHub, tag: str) -> set[int]:
    """The issues whose automatic fix is in a release."""
    found = set()
    for pull in hub.call("GET", "pulls?state=closed&sort=updated&direction=desc&per_page=100"):
        match = BRANCH.fullmatch(pull["head"]["ref"])
        if match and pull["merged_at"] and "automatic fix" in labels_of(pull):
            compared = hub.call("GET", f"compare/{pull['merge_commit_sha']}...{tag}")
            if compared["status"] in ("ahead", "identical"):
                found.add(int(match[1]))
    return found


def handover(hub: GitHub) -> list[int]:
    """Writes the open faults in the phone apps where whoever works on those looks (scripts/upkeep.py)."""
    found = []
    for issue in hub.issues(state="open", labels="phone app"):
        if labels_of(issue) & {"needs owner", "needs info", "hold", "released"}:
            continue
        said = next((f for c in reversed(hub.comments(issue["number"])) if ours(c) and (f := replies.finding_in(c["body"]))), "")
        if said:
            found.append({"issue": issue["number"], "found": said})
    text = json.dumps(sorted(found, key=lambda f: f["issue"]), indent=1) + "\n"
    try:
        there = hub.call("GET", f"contents/{LISTED}?ref={HANDOVER}")
    except Problem as problem:
        if "404" not in str(problem):
            raise
        there = None
    if there and base64.b64decode(there["content"]).decode() == text or not there and not found:
        return [f["issue"] for f in found]
    if not there:       # a branch with no history but this file: nothing of main's is on it
        tree = hub.call("POST", "git/trees", {"tree": [{"path": LISTED, "mode": "100644", "type": "blob", "content": text}]})
        commit = hub.call("POST", "git/commits", {"message": "Faults in the phone apps", "tree": tree["sha"], "parents": []})
        hub.call("POST", "git/refs", {"ref": f"refs/heads/{HANDOVER}", "sha": commit["sha"]})
    else:
        hub.call("PUT", f"contents/{LISTED}", {"message": "Faults in the phone apps", "branch": HANDOVER, "sha": there["sha"],
                                                 "content": base64.b64encode(text.encode()).decode()})
    return [f["issue"] for f in found]


def tell_phones(hub: GitHub) -> list[tuple[int, str]]:
    """Whoever reported a fault in the iPhone app, once the App Store has the version that fixes it."""
    waiting = {i["number"] for i in hub.issues(state="all", labels="phone app") if "released" not in labels_of(i)}
    fixes = [(app["version"], n) for app in json.loads(phones.LIST.read_text())["stores"] if app["app"] == "iphone" for n in app.get("fixes", []) if n in waiting]
    if not fixes:
        return []
    try:
        now, _ = phones.in_the_app_store()
    except (OSError, ValueError, KeyError, IndexError) as broke:
        note(f"The App Store couldn't be asked: {type(broke).__name__}.")
        return []
    told = []
    for version, number in fixes:
        if phones.number(now) >= phones.number(version):
            hub.comment(number, replies.in_the_store(version))
            add_labels(hub, number, ["released"])
            told.append((number, version))
    return told


def main(args: list[str]) -> int:
    hub, level, now = GitHub(env("GITHUB_REPOSITORY")), policy.level(env("ISSUE_AUTOMATION")), datetime.now(UTC)
    if level == "off":
        note("The automation is off.")
    else:
        note(f"Missed: {missed(hub, now) or 'none'}.", f"Read again: {try_again(hub) or 'none'}.", f"Told: {tell_reporters(hub) or 'none'}.",
             f"In the phone apps: {handover(hub) or 'none'}. Told: {tell_phones(hub) or 'none'}.")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except Problem as problem:
        sys.exit(f"::error::{problem}")
