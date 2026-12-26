"""Runs a pull request's tests on this Mac, and says on GitHub how they went.

    python -m scripts.mac_tests NUMBER

GitHub is often short of Macs, so CI doesn't wait for one before a pull request merges (ci.yml, app-mac). This is what's run
instead, on the owner's own Mac, before merging: the same suite, in a checkout of its own of the very commit. On main GitHub's Mac
runs it all again, with the installer and the packaged app, and no release is made before that has passed.

Tests are programs, and this Mac is somebody's own: only the owner's pull requests from this repository are run here. One from
outside, from a bot or from the issue automation (whose fixes start from what a stranger wrote) is left to GitHub's machines.
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from scripts.issues.github import GitHub, who
from scripts.issues.policy import OWNER

SERVER = "EnriqueNeyra/syntropy-health"
ROOT = Path(__file__).resolve().parents[1]
CONTEXT = "Mac tests"


def why_not(pull: dict, repository: str = SERVER) -> str:
    """Why this one isn't run here, or nothing when it can be."""
    if pull["state"] != "open":
        return "it isn't open"
    if (pull["head"].get("repo") or {}).get("full_name") != repository:
        return "it comes from outside the project"
    if who(pull) != OWNER or "automatic fix" in {label["name"].lower() for label in pull["labels"]}:
        return "the owner didn't write it"
    if not re.fullmatch(r"[0-9a-f]{40}", pull["head"]["sha"]):
        return "its commit has no proper name"
    return ""


def workers(cores: int, load: float) -> int:
    """As many as the Mac has room for beside what it's doing already."""
    return max(2, min(6, int(cores - load)))


def in_words(output: str) -> str:
    """pytest's last line: "5120 passed, 31 skipped"."""
    found = re.findall(r"^(?:=+ )?((?:\d+ (?:passed|failed|skipped|errors?|warnings?|deselected|xfailed|xpassed)(?:, )?)+)", output, re.M)
    return found[0].rstrip(", ") if found else "no summary"


def main(number: int) -> int:
    hub = GitHub(SERVER)
    pull = hub.call("GET", f"pulls/{number}")
    if why := why_not(pull):
        print(f"Not run here: {why}.")
        return 2
    sha = pull["head"]["sha"]

    def say(state: str, words: str) -> None:
        hub.call("POST", f"statuses/{sha}", {"state": state, "context": CONTEXT, "description": words[:140]})

    # Nothing of this session's reaches the tests but where programs are.
    env = {k: v for k, v in os.environ.items() if k in ("PATH", "HOME", "LANG", "TMPDIR", "USER", "SHELL")}
    with tempfile.TemporaryDirectory(prefix="mac-tests-") as folder:
        there, began = Path(folder) / "code", time.monotonic()
        subprocess.run(["git", "fetch", "-q", "origin", sha], cwd=ROOT, check=True)
        subprocess.run(["git", "worktree", "add", "-q", "--detach", str(there), sha], cwd=ROOT, check=True)
        say("pending", "Running on the owner's Mac")
        passed = False
        try:
            subprocess.run(["uv", "sync", "-q", "--frozen", "--python", "3.12", "--group", "dev"], cwd=there, env=env, check=True)
            beside = str(workers(os.cpu_count() or 4, os.getloadavg()[0]))
            run = subprocess.run(["nice", "-n", "10", "uv", "run", "-q", "--frozen", "--no-sync", "python", "scripts/ci_tests.py", "-q", "-n", beside,
                                  "tests"], cwd=there, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
            print(run.stdout[-6000:])
            passed, words = run.returncode == 0, in_words(run.stdout)
        except subprocess.CalledProcessError as e:
            words = f"couldn't be prepared: {e}"
        finally:
            say("success" if passed else "failure", f"{words}, in {round((time.monotonic() - began) / 60)} min" if passed else "Didn't pass")
            subprocess.run(["git", "worktree", "remove", "--force", str(there)], cwd=ROOT, check=False)
    print(f"{sha[:8]}: {'passed' if passed else 'did not pass'}. {words}")
    return 0 if passed else 1


if __name__ == "__main__":
    if len(sys.argv) != 2 or not sys.argv[1].isdigit():
        sys.exit(__doc__)
    sys.exit(main(int(sys.argv[1])))
