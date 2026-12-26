"""The tests as CI runs them, where a test that fails runs once more, on its own, before the job fails.

CI's machines are shared: a Windows one has run at half speed and others have stood still for seconds, and among 4,000
tests running side by side, a rare race in one of them turned whole runs red that had nothing wrong. A test that fails
and then passes on its own doesn't fail the job, and isn't hidden either: it's a warning on the pull request and in the
run's summary, to look into. A test that fails again fails the job, and so does more than a handful failing at once,
which is something broken rather than a slow machine.

    python scripts/ci_tests.py -q -n auto tests --cov --cov-report=

Everything given is passed to pytest for the first run. The second runs only the tests that failed, one process, without
coverage (the first run's figures stand).

The log ends with the slowest tests. One still running after five minutes has where it is written there meanwhile, and
isn't stopped.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

SLOW = ["--durations=25", "-o", "faulthandler_timeout=300"]
MOST = 5      # more failing than this at once isn't a slow machine, so they aren't run again
LAST_FAILED = Path(".pytest_cache/v/cache/lastfailed")      # pytest's record of what failed in the last run


def failed() -> list[str]:
    try:
        return sorted(json.loads(LAST_FAILED.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return []


def to_summary(lines: list[str]) -> None:
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    if path:
        with open(path, "a", encoding="utf-8") as out:
            out.write("\n".join(lines) + "\n")


def main(args: list[str]) -> int:
    LAST_FAILED.unlink(missing_ok=True)
    first = subprocess.run([sys.executable, "-m", "pytest", *SLOW, *args]).returncode
    if first != 1:      # 0 is a pass; 2 to 5 are an interruption, pytest's own error, a bad argument, no tests
        return first
    tests = failed()
    if not tests or len(tests) > MOST:
        return first
    print(f"\n{len(tests)} failed. Running {'it' if len(tests) == 1 else 'them'} again, alone:\n" + "\n".join(tests), flush=True)
    again = subprocess.run([sys.executable, "-m", "pytest", "-q", *tests]).returncode
    if again != 0:
        print(f"::error::Failed again when run on {'its' if len(tests) == 1 else 'their'} own.", flush=True)
        return again
    for test in tests:
        print(f"::warning title=A test failed once::{test} failed, then passed when run again on its own. "
              "Its first failure is in this step's log.", flush=True)
    to_summary(["### Failed once, then passed on their own", "",
                "Each failed in the full run and passed when run again alone. The first failure is in the step's log.", "",
                *(f"- `{test}`" for test in tests)])
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
