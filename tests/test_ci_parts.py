"""How the Windows tests are shared out (scripts/ci_parts.py). That the job's parts leave no file out is in
test_deployment_files.py."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from scripts import ci_parts

ROOT = Path(__file__).resolve().parents[1]


def test_a_file_nobody_has_timed_is_run_too_and_the_slow_ones_are_shared_out():
    files = [*ci_parts.SECONDS, "test_new.py", "test_newer.py"]
    parts = ci_parts.parts(files, 3)
    assert sorted(sum(parts, [])) == sorted(files)
    taken = [sum(ci_parts.SECONDS.get(f, ci_parts.OTHERS) for f in part) for part in parts]
    assert max(taken) - min(taken) <= max(ci_parts.OTHERS, min(ci_parts.SECONDS.values()))


def test_bash_can_read_the_list_on_windows():
    out = subprocess.run([sys.executable, str(ROOT / "scripts" / "ci_parts.py"), "0", "3"], check=True, capture_output=True).stdout
    assert out.startswith(b"tests/test_") and b"\r" not in out
