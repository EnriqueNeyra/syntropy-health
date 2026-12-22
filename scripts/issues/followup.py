"""What's left after a reply, a few times a day (.github/workflows/issues-followup.yml). Plain code, no model:

    an issue that Claude couldn't be reached for is read once more
    an issue that got no answer at all, because its run broke, is given to the owner
    whoever reported a fault is told when its fix is merged, and again when a release has it
    at the level "release", main is released when all that's new on it came from here, or from Dependabot
"""
from __future__ import annotations

import base64
import json
import re
import sys
from datetime import UTC, datetime, timedelta

from scripts import rollout

from . import guard, policy, replies
from .desk import LABELS, ROOT, add_labels, env, labels_of, note, ours
from .github import GitHub, Problem, when, who

QUIET_HOURS = 48             # with nothing merged, before a release goes out by itself
SIGN_IN_CHECK_DAYS = 18      # a release refuses one over 21 days old, and takes an hour or two to get there
BRANCH = re.compile(r"fix/issue-(\d+)-\d+")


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


def why_not_release(*, level: str, new: list[dict], quiet_since: datetime, main_passed: bool, sign_in_checked: datetime,
                    changelog: str, now: datetime) -> list[str]:
    """`new` is the pull requests merged since the last release."""
    why = []
    if not policy.reaches(level, "release"):
        why.append("automatic releases are off")
    if not any("automatic fix" in labels_of(p) for p in new):
        why.append("there's no automatic fix to release")
    if others := [p["number"] for p in new if "automatic fix" not in labels_of(p) and who(p) != "dependabot[bot]"
                  and p["head"]["ref"] != "directory-refresh"]:
        why.append("main has the owner's own work on it: " + ", ".join(f"#{n}" for n in others))
    if now - quiet_since < timedelta(hours=QUIET_HOURS):
        why.append(f"something was merged in the last {QUIET_HOURS} hours")
    if not main_passed:
        why.append("CI hasn't passed on main")
    if now - sign_in_checked > timedelta(days=SIGN_IN_CHECK_DAYS):
        why.append("the sign-in check is too old for a release")
    if not re.search(r"^## Unreleased\n+(?!## )\S", changelog, re.M):
        why.append("the changelog has nothing under Unreleased")
    return why


def next_version(current: str) -> str:
    major, minor, patch = (int(n) for n in current.split("."))
    return f"{major}.{minor}.{patch + 1}"


def release(hub: GitHub, writer: GitHub | None, level: str, now: datetime) -> str:
    releases = hub.call("GET", "releases?per_page=50")
    on_trial, public = rollout.newest(releases, trial=True), rollout.newest(releases, trial=False)
    last = max((r for r in (on_trial, public) if r), key=lambda r: rollout.number(r["tag_name"]))
    if last is on_trial:
        return f"{last['tag_name']} is on trial, or held back, and what's next waits for it"
    compared = hub.call("GET", f"compare/{last['tag_name']}...main")
    shas = {c["sha"] for c in compared["commits"]}
    new = [p for p in hub.call("GET", "pulls?state=closed&base=main&sort=updated&direction=desc&per_page=100")
           if p["merged_at"] and p["merge_commit_sha"] in shas]
    if not new:
        return "nothing new on main"
    head = guard.git(ROOT, "rev-parse", "HEAD").decode().strip()
    runs = hub.call("GET", f"actions/workflows/ci.yml/runs?head_sha={head}&branch=main&event=push")["workflow_runs"]
    changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    checked = json.loads((ROOT / "app/data/sign_in_status.json").read_text(encoding="utf-8"))["checked"]
    why = why_not_release(
        level=level, new=new, quiet_since=max(when(p["merged_at"]) for p in new), now=now, changelog=changelog,
        main_passed=any(r["conclusion"] == "success" for r in runs), sign_in_checked=when(checked + "T00:00:00Z" if len(checked) == 10 else checked))
    if why or not writer:
        return "; ".join(why) or "a release is due, and there's no token to make it with"
    config = (ROOT / "app/core/config.py").read_text(encoding="utf-8")
    current = re.search(r'^APP_VERSION = "([\d.]+)"$', config, re.M)[1]
    version = next_version(current)
    files = {"app/core/config.py": config.replace(f'APP_VERSION = "{current}"', f'APP_VERSION = "{version}"', 1),
             "CHANGELOG.md": changelog.replace("## Unreleased\n", f"## {version}\n", 1)}
    branch = f"release-{version}"
    writer.call("POST", "git/refs", {"ref": f"refs/heads/{branch}", "sha": head})
    writer.graphql("mutation($input: CreateCommitOnBranchInput!) { createCommitOnBranch(input: $input) { commit { oid } } }", input={
        "branch": {"repositoryNameWithOwner": writer.repository, "branchName": branch}, "expectedHeadOid": head,
        "message": {"headline": f"Release {version}"},
        "fileChanges": {"additions": [{"path": p, "contents": base64.b64encode(t.encode()).decode()} for p, t in files.items()]}})
    pull = writer.call("POST", "pulls", {"title": f"Release {version}", "head": branch, "base": "main",
                                         "body": "Made automatically: " + ", ".join(f"#{p['number']}" for p in new) + "."})
    writer.graphql("mutation($id: ID!) { enablePullRequestAutoMerge(input: {pullRequestId: $id, mergeMethod: SQUASH}) { clientMutationId } }",
                   id=pull["node_id"])
    return f"release {version} is #{pull['number']}"


def main(args: list[str]) -> int:
    hub, level, now = GitHub(env("GITHUB_REPOSITORY")), policy.level(env("ISSUE_AUTOMATION")), datetime.now(UTC)
    if level == "off":
        note("The automation is off.")
    elif args == ["release"]:
        note("Release: " + release(hub, GitHub(env("GITHUB_REPOSITORY"), env("WRITER_TOKEN")) if env("WRITER_TOKEN") else None, level, now))
    else:
        note(f"Missed: {missed(hub, now) or 'none'}.", f"Read again: {try_again(hub) or 'none'}.", f"Told: {tell_reporters(hub) or 'none'}.")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except Problem as problem:
        sys.exit(f"::error::{problem}")
