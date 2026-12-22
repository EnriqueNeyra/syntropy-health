"""What's stuck, and whose it is. Read only: it asks GitHub and prints, and changes nothing.

    python -m scripts.upkeep [OWNER/REPOSITORY ...]        (this one, when none is named)

Whoever keeps the project going, a person or a scheduled session, starts from this list and does nothing that isn't on it.
"session" is work anyone trusted with the project can finish. "owner" needs the owner, for the reason it gives.
"""
from __future__ import annotations

import base64
import re
import sys
from datetime import UTC, date, datetime, timedelta
from urllib.parse import quote

from scripts import rollout
from scripts.issues.github import GitHub, Problem, when, who
from scripts.issues.policy import OWNER

HERE = "EnriqueNeyra/syntropy-health"
SETTLED = timedelta(hours=3)        # before this, whoever started something is probably still at it
UNRELEASED = timedelta(days=7)      # finished work waits this long at most for a release
# What stops working on a day that's known. (what, the day, how many days before to say so, who renews it)
RUNS_OUT = [
    ("the Mac app's Developer ID certificate", date(2027, 2, 1), 45, "owner"),
    ("the iPhone app's development certificate", date(2027, 9, 29), 45, "owner"),
]
_PULLS = """query($owner: String!, $name: String!) { repository(owner: $owner, name: $name) { pullRequests(states: OPEN, first: 50) { nodes {
  number title isDraft updatedAt mergeable author { login } labels(first: 20) { nodes { name } } autoMergeRequest { enabledAt }
  commits(last: 1) { nodes { commit { statusCheckRollup { state } } } } } } } }"""


def plain(text: str) -> str:
    """A title anyone may have written, as one short line that can't pass for part of the report."""
    return repr(re.sub(r"[^\w .,:/()'-]", "", text)[:70])


def pulls(found: list[dict], now: datetime) -> list[tuple[str, str]]:
    out = []
    for pull in found:
        if now - when(pull["updatedAt"]) < SETTLED:
            continue
        by, labels = (pull["author"] or {}).get("login", "ghost"), {n["name"] for n in pull["labels"]["nodes"]}
        rollup = pull["commits"]["nodes"][0]["commit"]["statusCheckRollup"]
        state, name = rollup["state"] if rollup else "NONE", f"pull request {pull['number']} {plain(pull['title'])}"
        if "automatic fix" in labels:
            out.append(("owner", f"{name}: a fix for someone's issue, for the owner to merge or close"))
        elif by not in (OWNER, "dependabot", "github-actions"):
            out.append(("owner", f"{name}: from {plain(by)}, outside the project. Its code hasn't been trusted by anyone"))
        elif pull["mergeable"] == "CONFLICTING":
            out.append(("session", f"{name}: conflicts with main"))
        elif state in ("FAILURE", "ERROR"):
            out.append(("session", f"{name}: a check failed"))
        elif pull["isDraft"]:
            if now - when(pull["updatedAt"]) > timedelta(days=2):
                out.append(("session", f"{name}: a draft nobody has touched for {(now - when(pull['updatedAt'])).days} days"))
        elif state == "SUCCESS":
            out.append(("session", f"{name}: passed and isn't merged"))
        else:
            out.append(("session", f"{name}: its checks are {state.lower()}, for over {SETTLED.seconds // 3600} hours"))
    return out


def workflows(listed: list[dict], runs: list[dict]) -> list[tuple[str, str]]:
    """Each workflow's last finished run on main, and any that GitHub has stopped, as it does after 60 quiet days."""
    out = [("session", f"the workflow {plain(w['name'])} is switched off ({w['state']})") for w in listed if w["state"] == "disabled_inactivity"]
    last: dict[int, dict] = {}
    for run in runs:      # newest first
        if run["status"] == "completed" and run["conclusion"] not in ("cancelled", "skipped") and run["event"] in ("push", "schedule"):
            last.setdefault(run["workflow_id"], run)
    return out + [("session", f"{plain(r['name'])} fails on main: {r['html_url']}") for r in last.values() if r["conclusion"] != "success"]


def releases(found: list[dict], runs: list[dict], tags: list[str], changelog: str, now: datetime) -> list[tuple[str, str]]:
    out = []
    _, why, look_at_it = rollout.decide(found, runs, now)
    if look_at_it or "held back" in why:
        out.append(("session", why))
    known = [r for r in found if rollout.number(r["tag_name"])]
    newest = max(known, key=lambda r: rollout.number(r["tag_name"]), default=None)
    tag = max((t for t in tags if rollout.number(t)), key=rollout.number, default=None)
    if tag and (not newest or rollout.number(tag) > rollout.number(newest["tag_name"])):
        out.append(("session", f"{tag} is tagged and has no release, so its Release run is still going or broke"))
    elif newest and now - when(newest["published_at"]) > UNRELEASED and re.search(r"^## Unreleased\n+(?!## )\S", changelog, re.M):
        if "<!-- not yet" not in changelog.split("\n## ")[1]:
            out.append(("session", f"what's under Unreleased in the changelog has waited since {newest['tag_name']}, {(now - when(newest['published_at'])).days} days"))
    return out


def look(repository: str, now: datetime) -> list[tuple[str, str]]:
    hub = GitHub(repository)
    owner, name = repository.split("/")
    branch = hub.call("GET", f"/repos/{repository}")["default_branch"]
    out = workflows(hub.call("GET", "actions/workflows?per_page=100")["workflows"],
                    hub.call("GET", f"actions/runs?branch={quote(branch)}&per_page=100")["workflow_runs"])
    out += pulls(hub.graphql(_PULLS, owner=owner, name=name)["repository"]["pullRequests"]["nodes"], now)
    out += [("owner", f"issue {i['number']} {plain(i['title'])}, from {plain(who(i))}, is waiting for the owner") for i in hub.issues(state="open", labels="needs owner")]
    if repository == HERE:
        out += releases(*rollout.look(hub), [t["name"] for t in hub.call("GET", "tags?per_page=30")],
                        base64.b64decode(hub.call("GET", "contents/CHANGELOG.md")["content"]).decode(), now)
        out += [(whose, f"{what} runs out on {day:%d %B %Y}") for what, day, early, whose in RUNS_OUT if day - now.date() <= timedelta(days=early)]
    return out


def main(args: list[str]) -> int:
    now, broken = datetime.now(UTC), False
    for repository in args or [HERE]:
        print(f"{repository}:")
        try:
            found = look(repository, now)
        except Problem as problem:      # said, since a report that couldn't look isn't a quiet day
            print(f"  session  couldn't look: {problem}")
            broken = True
            continue
        for whose, what in sorted(found, reverse=True) or [("", "nothing is stuck")]:
            print(f"  {whose:8} {what}")
    return int(broken)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
