"""What's left after a reply, a few times a day (.github/workflows/issues-followup.yml). Plain code, no model:

    an issue that Claude couldn't be reached for is read once more
    an issue that got no answer at all, because its run broke, is given to the owner
    whoever reported a fault is told when its fix is merged, and again when everyone is offered a release that has it
    a fix that may be for another fault than the one reported leaves the issue open, for the owner (lead.is_it)
"""
from __future__ import annotations

import base64
import re
import sys
from datetime import UTC, datetime, timedelta
from urllib.parse import quote

from . import lead, policy, replies
from .desk import APP_FEEDBACK, LABELS, add_labels, env, from_app, labels_of, note, ours
from .github import GitHub, Problem, when, who

BRANCH = re.compile(r"fix/issue-(\d+)-\d+")
OUR_BRANCH = re.compile(r"(?:claude/)?issue-(\d+)(?:-[\w-]+)?")      # a fix the project made itself, from a lead (lead.py)


def fixes(pull: dict) -> int | None:
    """The issue a pull request is the fix for. Anyone can name a branch, so only the automation's and the owner's count."""
    match = BRANCH.fullmatch(pull["head"]["ref"]) if "automatic fix" in labels_of(pull) else OUR_BRANCH.fullmatch(pull["head"]["ref"]) if who(pull) == policy.OWNER else None
    return int(match[1]) if match else None


def said_since(comments: list[dict]) -> bool:
    """Whether someone wrote something after the last thing the automation or the owner did. No one has read that."""
    ours_last = max((c["created_at"] for c in comments if who(c) in (replies.BOT, policy.OWNER)), default="")
    return any(max(c["created_at"], c.get("updated_at") or "") > ours_last for c in comments if who(c) not in (replies.BOT, policy.OWNER))


def with_unread(hub: GitHub, issue: dict, body: str) -> str:
    """A reply, marked when it goes under something nobody has read, so that the daily list still says so (upkeep.py)."""
    comments = hub.comments(issue["number"])
    looked_into = lead.LABEL in labels_of(issue)
    return f"{body}\n{replies.UNREAD}" if said_since(comments) or looked_into and lead.unread(issue, comments) else body


def try_again(hub: GitHub) -> list[int]:
    """Reads again what couldn't be read, once: a second failure is given to the owner by that run."""
    numbers = [i["number"] for i in hub.issues(state="open", labels="try again")][:3]
    for number in numbers:
        hub.unlabel(number, "try again")
        hub.call("POST", "actions/workflows/issues.yml/dispatches",
                 {"ref": "main", "inputs": {"issue": str(number), "dry_run": "false"}})
    return numbers


def missed(hub: GitHub, now: datetime) -> list[int]:
    """Issues from the last three days that nothing was done about, which is what a broken run looks like from outside. So does one that
    was told of a fix and then heard no more."""
    found = []
    for issue in hub.issues(state="open", sort="created", direction="desc"):
        age = now - when(issue["created_at"])
        if not timedelta(hours=2) < age < timedelta(days=3) or (who(issue) in (policy.OWNER, replies.BOT) and not from_app(issue)):
            continue
        said = [c for c in hub.comments(issue["number"]) if ours(c)]
        stopped = bool(said) and replies.TRYING in said[-1]["body"] and now - when(said[-1]["created_at"]) > timedelta(hours=4)
        if labels_of(issue) & {*LABELS, "invalid"} - {APP_FEEDBACK, "bug" if stopped else ""} or said and not stopped:
            continue
        add_labels(hub, issue["number"], ["needs owner"])
        found.append(issue["number"])
    return found


def found_it(hub: GitHub, number: int, pull: dict) -> bool:
    """Whether what was merged for an issue is in the functions that the reading of it named."""
    def source(path: str) -> str:
        return base64.b64decode(hub.call("GET", f"contents/{quote(path)}?ref={pull['merge_commit_sha']}")["content"]).decode()
    start = lead.read(hub.comments(number))
    return bool(start.get("functions")) and lead.is_it(start, hub.call("GET", f"pulls/{pull['number']}/files?per_page=100"), source)


def tell_reporters(hub: GitHub) -> list[tuple[int, str]]:
    told = []
    for issue in hub.issues(state="all", labels="fix ready"):
        number = issue["number"]
        pulls = hub.call("GET", "pulls?state=closed&sort=updated&direction=desc&per_page=100")
        from_here = [p for p in pulls if "automatic fix" in labels_of(p) and fixes(p) == number]
        if not from_here:
            continue
        hub.unlabel(number, "fix ready")
        if merged := next((p for p in from_here if p["merged_at"]), None):
            hub.comment(number, with_unread(hub, issue, replies.merged()))
            hub.unlabel(number, lead.LABEL)
            add_labels(hub, number, ["fixed on main"])
            told.append((number, f"merged in #{merged['number']}"))
        else:
            add_labels(hub, number, ["needs owner"])      # the owner closed it, so what's next is the owner's to say
            told.append((number, "closed without merging"))
    if looked_into := hub.issues(state="all", labels=lead.LABEL):
        last: dict[int, dict] = {}
        for pull in hub.call("GET", "pulls?state=closed&sort=updated&direction=desc&per_page=100"):
            if pull["base"]["ref"] == "main" and "automatic fix" not in labels_of(pull) and (number := fixes(pull)):
                last[number] = max(last.get(number, pull), pull, key=lambda p: p["closed_at"])
        under_way = {fixes(p) for p in hub.call("GET", "pulls?state=open&per_page=100")}
        for issue in [i for i in looked_into if i["number"] in last]:
            number, pull = issue["number"], last[issue["number"]]
            # Asked for again since that one was merged or closed, or its next one is open: what counts is still to come.
            asked = [e["created_at"] for e in hub.events(number) if e["event"] == "labeled" and e["label"]["name"] == lead.LABEL]
            if number in under_way or not asked or max(asked) > pull["closed_at"]:
                continue
            is_it = bool(pull["merged_at"]) and found_it(hub, number, pull)      # asked first: if GitHub doesn't answer, nothing was done yet
            hub.unlabel(number, lead.LABEL)
            if pull["merged_at"] and not is_it:
                hub.comment(number, with_unread(hub, issue, replies.another(pull["number"], pull["title"])))
                add_labels(hub, number, ["needs owner"])
                # "Fixes #120" in what was merged closes it at once, and a closed one is on nobody's list.
                if issue["state"] == "closed" and abs(when(issue["closed_at"]) - when(pull["merged_at"])) < timedelta(minutes=2):
                    hub.edit(number, state="open")
                told.append((number, f"#{pull['number']} may be for another fault"))
            elif pull["merged_at"]:
                hub.comment(number, with_unread(hub, issue, replies.looked_for(pull["number"], pull["title"])))
                add_labels(hub, number, ["fixed on main"])
                told.append((number, f"merged in #{pull['number']}"))
            else:
                add_labels(hub, number, ["needs owner"])      # turned down, so what's next is the owner's to say
                told.append((number, "closed without merging"))
    waiting = hub.issues(state="all", labels="fixed on main")
    if waiting:
        latest = hub.call("GET", "releases/latest")
        out = pulls_in(hub, latest["tag_name"])
        for issue in waiting:
            if issue["number"] in out:
                hub.comment(issue["number"], with_unread(hub, issue, replies.released(latest["tag_name"].lstrip("v"))))
                hub.unlabel(issue["number"], "fixed on main")
                add_labels(hub, issue["number"], ["released"])
                told.append((issue["number"], latest["tag_name"]))
    return told


def pulls_in(hub: GitHub, tag: str) -> set[int]:
    """The issues whose fix is in a release. With more than one, the last counts: the ones before it weren't it."""
    last: dict[int, dict] = {}
    for pull in hub.call("GET", "pulls?state=closed&sort=updated&direction=desc&per_page=100"):
        if (number := fixes(pull)) and pull["merged_at"] and pull["base"]["ref"] == "main":
            last[number] = max(last.get(number, pull), pull, key=lambda p: p["merged_at"])
    return {n for n, pull in last.items() if hub.call("GET", f"compare/{pull['merge_commit_sha']}...{tag}")["status"] in ("ahead", "identical")}


def main(args: list[str]) -> int:
    hub, level, now = GitHub(env("GITHUB_REPOSITORY")), policy.level(env("ISSUE_AUTOMATION")), datetime.now(UTC)
    if level == "off":
        note("The automation is off.")
    else:
        note(f"Missed: {missed(hub, now) or 'none'}.", f"Read again: {try_again(hub) or 'none'}.", f"Told: {tell_reporters(hub) or 'none'}.")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except Problem as problem:
        sys.exit(f"::error::{problem}")
