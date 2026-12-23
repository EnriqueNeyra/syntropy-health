"""Merges a pull request of ours in any of the three repositories, or says what it's waiting for.

    python -m scripts.land OWNER/REPOSITORY NUMBER

Only what passed is merged: the very commit that was checked, once its checks are done. On GitHub's free plan a private
repository has no rules of its own, so in the phone apps' and the website's this is what keeps main working. Everyone who
merges there, a session or the daily check, does it with this. One that has to wait for something else stays a draft.
"""
from __future__ import annotations

import re
import sys
import urllib.error
import urllib.request
from urllib.parse import quote

from scripts.issues.github import GitHub, Problem, who
from scripts.issues.policy import OWNER

SERVER = "EnriqueNeyra/syntropy-health"
# The one check in each that stands for all of them.
GATE = {SERVER: "CI passed", f"{SERVER}-mobile": "CI passed", f"{SERVER}-site": "Site passed"}


def checks(runs: list[dict], statuses: list[dict]) -> str:
    results = [r["conclusion"] if r["status"] == "completed" else None for r in runs] + [{"pending": None}.get(s["state"], s["state"]) for s in statuses]
    if any(r not in (None, "success", "neutral", "skipped") for r in results):
        return "failed"
    return "missing" if not results else "unfinished" if None in results else "passed"


def state(hub: GitHub, sha: str) -> tuple[str, list[dict]]:
    runs = hub.call("GET", f"commits/{sha}/check-runs?per_page=100")["check_runs"]
    return checks(runs, hub.call("GET", f"commits/{sha}/status?per_page=100")["statuses"]), runs


class _Stay(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *_args, **_kwargs):
        return None


def offered() -> str:
    """The version everyone is offered: where the releases page sends people. Asked there and not of GitHub's API, which
    the daily check of the private repositories can't use for this one."""
    try:
        urllib.request.build_opener(_Stay).open(f"https://github.com/{SERVER}/releases/latest", timeout=20)
    except urllib.error.HTTPError as answer:
        if found := re.search(r"/releases/tag/v(\d+\.\d+\.\d+)$", answer.headers.get("Location") or ""):
            return found[1]
    raise ValueError("the releases page didn't say")


def why_not(pull: dict, how: str, runs: list[dict], repository: str) -> str:
    """Why this one isn't merged now, or nothing when it can be."""
    labels = {label["name"] for label in pull["labels"]}
    if pull["state"] != "open":
        return "it's merged already" if pull.get("merged_at") else "it's closed"
    if (pull["head"].get("repo") or {}).get("full_name") != repository or who(pull) != OWNER and who(pull) != "dependabot[bot]":
        return "it comes from outside the project, so it's the owner's to merge"
    if labels & {"needs owner", "automatic fix"}:
        return "it waits for the owner's yes"
    if pull["draft"]:
        return "it's a draft"
    if how == "failed":
        return "a check failed: " + ", ".join(sorted({r["name"] for r in runs if r["conclusion"] not in (None, "success", "neutral", "skipped")})[:5])
    gate = GATE.get(repository)
    if how != "passed" or gate and not any(r["name"] == gate and r["conclusion"] == "success" for r in runs):
        return "its checks aren't done"
    if not pull["mergeable"]:
        return "it conflicts with main" if pull["mergeable"] is False else "GitHub is still working out whether it can be merged: ask again in a moment"
    return ""


def main(args: list[str]) -> int:
    if len(args) != 2 or args[0] not in GATE or not args[1].isdigit():
        print(__doc__)
        return 2
    repository, number = args[0], int(args[1])
    hub = GitHub(repository)
    pull = hub.call("GET", f"pulls/{number}")
    sha = pull["head"]["sha"]
    how, runs = state(hub, sha)
    if why := why_not(pull, how, runs, repository):
        print(f"Not merged: {why}.")
        return 1
    # `sha` makes GitHub refuse if anything was pushed since it was looked at.
    done = hub.call("PUT", f"pulls/{number}/merge", {"merge_method": "squash", "sha": sha})
    print(f"Merged {repository}#{number} as {done['sha'][:7]}.")
    branch = pull["head"]["ref"]
    try:
        hub.call("DELETE", f"git/refs/heads/{quote(branch)}")
    except Problem:
        pass        # GitHub removes merged branches by itself where that's switched on
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except Problem as problem:
        sys.exit(f"Not merged: {problem}")
