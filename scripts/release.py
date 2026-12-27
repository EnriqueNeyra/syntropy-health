"""Makes the next release, when there's something to release (.github/workflows/rollout.yml). Plain code, no model.

    python -m scripts.release

A release is a pull request that moves the version and the changelog's Unreleased heading: once its checks pass it merges
itself, tag-release.yml tags it, desktop.yml publishes it on trial, and rollout.yml offers it to everyone a day later.
Everything merged since the last one goes out together, at most once a week. `why_not` is everything that stops it. A fix
that people can't wait for is a pull request made by hand, like a bigger version (1.10.0).
To hold off, put `<!-- not yet: why -->` under Unreleased. After a release that was held or taken back, nothing goes out until
something there says what was put right, naming it ("Puts right v1.2.3: ..."): what was wrong is still on main until then.
"""
from __future__ import annotations

import base64
import json
import os
import re
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

from scripts import rollout, upgrade_trial
from scripts.issues.github import GitHub, Problem, when

ROOT = Path(__file__).resolve().parents[1]
QUIET = timedelta(hours=3)            # with nothing merged: whoever is merging several things has finished
APART = timedelta(days=6, hours=20)   # so it's once a week, on the same day
SIGN_IN_CHECK = timedelta(days=18)    # a release refuses one over 21 days old, and takes an hour or two to get there


def unreleased(changelog: str) -> str:
    found = re.search(r"^## Unreleased\n(.*?)(?=^## |\Z)", changelog, re.M | re.S)
    return found[1].strip() if found else ""


def on_hold(changelog: str) -> bool:
    return "<!-- not yet" in unreleased(changelog)


def why_not(*, releases: list[dict], merged: list[datetime], main_passed: bool, sign_in_checked: datetime, changelog: str, underway: list[str],
            now: datetime, expected: dict[str, set[str]] | None = None) -> list[str]:
    """`merged` is when each thing since the last release was, and `underway` the release pull requests that are open."""
    last, why = rollout.last(releases), []
    if not merged:
        why.append("there's nothing new on main")
    if not re.search(r"^- \S", unreleased(changelog), re.M):
        why.append("the changelog has nothing under Unreleased")
    if on_hold(changelog):
        why.append("the changelog says not yet")
    if underway:
        why.append("one is underway: " + ", ".join(underway))
    if last["prerelease"] and not rollout.held(last):
        why.append(f"{last['tag_name']} is on trial")
    elif now - when(last["published_at"]) < APART and not rollout.held(last):
        why.append(f"{last['tag_name']} came out in the last week")
    if wrong := rollout.still_wrong(releases, unreleased(changelog)):
        why.append(f"{', '.join(wrong)} was stopped, and nothing under Unreleased says \"Puts right {wrong[-1]}\"")
    if merged and now - max(merged) < QUIET:
        why.append("something was merged in the last three hours")
    if not main_passed:
        why.append("CI hasn't passed on main")
    if now - sign_in_checked > SIGN_IN_CHECK:
        why.append("the sign-in check is too old for a release")
    if any((upgrade_trial.EXPECTED if expected is None else expected).get(tag.lstrip("v")) for tag in rollout.come_from(releases, "")):
        why.append("it changes what people's saved records say (EXPECTED in scripts/upgrade_trial.py), so the owner says when")
    return why


def next_version(current: str) -> str:
    major, minor, patch = (int(n) for n in current.split("."))
    return f"{major}.{minor}.{patch + 1}"


def make(hub: GitHub, writer: GitHub | None, now: datetime) -> str:
    head = hub.call("GET", "commits/main")["sha"]
    if (mine := os.environ.get("GITHUB_SHA")) and mine != head:
        return "main has moved on since this run started, and what stops a release may have changed with it. Start a new one"
    config, changelog = (base64.b64decode(hub.call("GET", f"contents/{path}?ref={head}")["content"]).decode()
                         for path in ("app/core/config.py", "CHANGELOG.md"))
    checked = json.loads(base64.b64decode(hub.call("GET", f"contents/app/data/sign_in_status.json?ref={head}")["content"]))["checked"]
    releases = rollout.published(hub)
    commits = hub.call("GET", f"compare/{rollout.last(releases)['tag_name']}...{head}")["commits"]
    runs = hub.call("GET", f"actions/workflows/ci.yml/runs?head_sha={head}&branch=main&event=push")["workflow_runs"]
    pulls = hub.call("GET", "pulls?state=open&per_page=100")
    why = why_not(releases=releases, merged=[when(c["commit"]["committer"]["date"]) for c in commits], changelog=changelog, now=now,
                  main_passed=any(r["conclusion"] == "success" for r in runs), sign_in_checked=when(checked + "T00:00:00Z" if len(checked) == 10 else checked),
                  underway=[f"#{p['number']}" for p in pulls if p["head"]["repo"] == p["base"]["repo"] and (re.match(r"release[-/ ]", p["head"]["ref"], re.I) or re.match(r"Release \d", p["title"]))])
    if why or not writer:
        return "; ".join(why) or "a release is due, and there's no token to make it with"
    current = re.search(r'^APP_VERSION = "([\d.]+)"$', config, re.M)[1]
    if f"v{current}" != rollout.last(releases)["tag_name"]:
        return f"main says {current} and the last release is {rollout.last(releases)['tag_name']}, so one is still on its way"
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
                                         "body": f"Made by `scripts/release.py`: everything merged since {rollout.last(releases)['tag_name']}."})
    writer.graphql("mutation($id: ID!) { enablePullRequestAutoMerge(input: {pullRequestId: $id, mergeMethod: SQUASH}) { clientMutationId } }",
                   id=pull["node_id"])
    return f"release {version} is #{pull['number']}"


if __name__ == "__main__":
    try:
        repository, token = os.environ.get("GITHUB_REPOSITORY") or "EnriqueNeyra/syntropy-health", os.environ.get("WRITER_TOKEN")
        print("::notice::Release: " + make(GitHub(repository), GitHub(repository, token) if token else None, datetime.now(UTC)))
    except Problem as problem:
        sys.exit(f"::error::{problem}")
