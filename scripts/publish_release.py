"""Publishes a release with all of its files, or not at all. For desktop.yml, on the release's tag:

    python3 -m scripts.publish_release        (in the folder with notes.md and release/, whose files go out)

The release is a draft, which only those who can push are shown, until GitHub has every file as it was made here. Nobody is
watching, so a request that fails doesn't end it: each turn looks at what's on GitHub, which also says whether a failed one
worked after all, and does the next thing. What's published is left as it is, however often this is run.
"""
from __future__ import annotations

import hashlib
import os
import subprocess
import sys
import time
from pathlib import Path

from scripts.issues.github import GitHub, Problem

TURNS = (0, 5, 5, 20, 60, 120, 300, 600)      # seconds before each. Three do when all goes well, and the last only looks
LATE = (0, 5, 15, 30)                         # before each look at a new draft's files: a digest can come after its file


def create(repository: str, tag: str) -> None:
    files = sorted(str(file) for file in Path("release").iterdir())
    try:
        done = subprocess.run(["gh", "release", "create", tag, "--repo", repository, "--verify-tag", "--draft", "--prerelease",
                               "--title", tag, "--notes-file", "notes.md", *files], capture_output=True, text=True, timeout=1800)
    except subprocess.TimeoutExpired:
        raise Problem("the files took over half an hour") from None
    if done.returncode:
        raise Problem(f"the draft wasn't finished: {done.stderr.strip()[:300]}")


def whole(hub: GitHub, draft: dict, made: dict[str, str], looks: tuple[int, ...]) -> bool:
    """Whether a draft has every file, as it was made here, and no other."""
    for pause in looks:
        time.sleep(pause)
        there = {a["name"]: a.get("digest") for a in hub.call("GET", f"releases/{draft['id']}/assets?per_page=100") if a["state"] == "uploaded"}
        if there == made:
            return True
    print("Not as it was made here:", ", ".join(sorted(name for name in made.keys() | there.keys() if made.get(name) != there.get(name))), flush=True)
    return False


def publish(hub: GitHub, tag: str, made: dict[str, str]) -> str:
    """What became of it, or a Problem when it isn't published."""
    asked = new = False      # that it's published, and whether the draft was made in the turn before
    for turn, pause in enumerate(TURNS, 1):
        time.sleep(pause)
        try:
            ours = [r for r in hub.call("GET", "releases?per_page=100") if r["tag_name"] == tag]
            if out := next((r for r in ours if not r["draft"]), None):
                if asked and not out["prerelease"]:
                    raise SystemExit(f"::error::{tag} is out, and not on trial. Hold it (rollout.yml).")
                return "is published, on trial" if asked else "was published already, so its files stay as they are"
            if turn == len(TURNS):
                break
            if new and not ours:
                new = False      # it can take a moment to be listed
                continue
            draft, new = next((r for r in ours if whole(hub, r, made, LATE if new else LATE[:1])), None), False
            others = [r for r in ours if r is not draft]
            if not all(hub.call("GET", f"releases/{r['id']}")["draft"] for r in others):
                continue      # somebody published it while its files were being looked at
            for left in others:
                hub.call("DELETE", f"releases/{left['id']}")
            if draft:
                asked = True
                # A pre-release, so on trial: rollout.yml makes it the latest.
                hub.call("PATCH", f"releases/{draft['id']}", {"draft": False, "prerelease": True, "make_latest": "false"})
            else:
                create(hub.repository, tag)
                new = True
        except Problem as problem:
            print(f"::warning::{' '.join(str(problem).split())}", flush=True)
            if turn == len(TURNS) and asked:
                raise Problem(f"GitHub doesn't say whether {tag} is published. Run this job again: it goes on from what's there.") from None
    raise Problem(f"{tag} isn't published. Run this job again.")


def main() -> int:
    tag = os.environ["GITHUB_REF_NAME"]
    made = {file.name: "sha256:" + hashlib.sha256(file.read_bytes()).hexdigest() for file in Path("release").iterdir()}
    print(f"::notice::{tag} {publish(GitHub(os.environ['GITHUB_REPOSITORY']), tag, made)}.")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Problem as failed:
        sys.exit(f"::error::{failed}")
