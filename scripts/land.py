"""Merges a pull request of ours in any of the three repositories, or says what it's waiting for.

    python -m scripts.land OWNER/REPOSITORY NUMBER

Only what passed is merged: the very commit that was checked, once its checks are done. On GitHub's free plan a private
repository has no rules of its own, so in the phone apps' and the website's this is what keeps main working. Everyone who
merges there, a session or the daily check, does it with this.

A piece of work can take changes in more than one repository. Each pull request that has to wait for something says so in
its description, one line for each, and isn't merged before:

    Needs: server 1.10.0                        everyone is offered that version (or a later one)
    Needs: iphone 2.3.0                         the App Store has that version (or a later one)
    Needs: EnriqueNeyra/syntropy-health#123     that pull request is merged

What a phone and a server need from each other is a version people have, not a merge: the first two say that.
"""
from __future__ import annotations

import re
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import quote

from scripts import phones
from scripts.issues.github import GitHub, Problem, who
from scripts.issues.policy import OWNER

ROOT = Path(__file__).resolve().parents[1]
SERVER = "EnriqueNeyra/syntropy-health"
# The one check in each that stands for all of them.
GATE = {SERVER: "CI passed", f"{SERVER}-mobile": "CI passed", f"{SERVER}-site": "Site passed"}
NEEDS = re.compile(r"^[ \t]*[-*]?[ \t]*Needs:[ \t]*(.+?)[ \t]*$", re.I | re.M)
PULL = re.compile(r"(?:https://github\.com/)?([\w.-]+/[\w.-]+)(?:#|/pull/)(\d+)")
VERSION = re.compile(r"(server|iphone) v?(\d+(?:\.\d+){1,2})", re.I)


def checks(runs: list[dict], statuses: list[dict]) -> str:
    results = [r["conclusion"] if r["status"] == "completed" else None for r in runs] + [{"pending": None}.get(s["state"], s["state"]) for s in statuses]
    if any(r not in (None, "success", "neutral", "skipped") for r in results):
        return "failed"
    return "missing" if not results else "unfinished" if None in results else "passed"


def state(hub: GitHub, sha: str) -> tuple[str, list[dict]]:
    runs = hub.call("GET", f"commits/{sha}/check-runs?per_page=100")["check_runs"]
    return checks(runs, hub.call("GET", f"commits/{sha}/status?per_page=100")["statuses"]), runs


def _number(version: str) -> tuple[int, ...]:
    return tuple(int(n) for n in (version.lstrip("vV").split(".") + ["0", "0"])[:3])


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


def merged(repository: str, number: int, hub: GitHub) -> bool:
    try:
        return bool(hub.call("GET", f"/repos/{repository}/pulls/{number}")["merged_at"])
    except Problem:
        if repository != SERVER:
            raise
    # From where the API says nothing about this repository: main's own history names each pull request it took.
    said = subprocess.run(["git", "-C", str(ROOT), "log", "--format=%s", "origin/main"], capture_output=True, text=True, check=True).stdout
    return any(line.endswith(f"(#{number})") or line.startswith(f"Merge pull request #{number} ") for line in said.splitlines())


def waits_for(body: str | None, hub: GitHub) -> list[str]:
    """What a pull request says it needs that isn't there yet. A line that can't be read or looked up is one of them."""
    out = []
    for line in NEEDS.findall((body or "").replace("\r", "")):
        if pull := PULL.fullmatch(line):
            name = f"{pull[1]}#{pull[2]}"
            try:
                if not merged(pull[1], int(pull[2]), hub):
                    out.append(f"{name}, which isn't merged")
            except (Problem, subprocess.CalledProcessError):
                out.append(f"{name}, which can't be seen from here")
        elif version := VERSION.fullmatch(line):
            thing = version[1].lower()
            try:
                now = offered() if thing == "server" else phones.in_the_app_store()[0]
            except (OSError, ValueError, KeyError, IndexError):
                out.append(f"{thing} {version[2]}, which couldn't be looked up")
                continue
            if _number(now) < _number(version[2]):
                out.append(f"{thing} {version[2]}, and people have {now}")
        else:
            out.append("something this can't read: write it as in scripts/land.py")
    return out


def why_not(pull: dict, how: str, runs: list[dict], needs: list[str], repository: str) -> str:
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
    if needs:
        return "it needs " + "; ".join(needs)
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
    if why := why_not(pull, how, runs, waits_for(pull["body"], hub), repository):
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
