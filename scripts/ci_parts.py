"""Which test files one part of the Windows tests runs, so that the parts take about as long as each other.

    python scripts/ci_parts.py 0 3      # the first of three, one file a line

Every file in tests/ is in exactly one part. SECONDS is roughly what the slowest ones take there, from CI's own timings;
one that isn't listed, such as a new one, counts as OTHERS. The figures only decide who runs what, so they needn't be exact:
change one when a part takes minutes longer than the rest.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OTHERS = 20
SECONDS = {
    "test_scans.py": 850,
    "test_issue_automation.py": 370,
    "test_mcp_tools.py": 310,
    "test_restore_put_back.py": 310,
    "test_local_models.py": 280,
    "test_wearable_corrections.py": 280,
    "test_labs_entry.py": 250,
    "test_directory_refresh.py": 220,
    "test_desktop_joining.py": 200,
    "test_rollout.py": 190,
    "test_record_rules.py": 170,
    "test_ai_providers.py": 170,
    "test_records_review.py": 140,
    "test_ehr_connect.py": 140,
    "test_normalize_results.py": 130,
    "test_lab_report.py": 130,
    "test_database_encryption.py": 100,
    "test_feedback_automation.py": 90,
    "test_visit_summary.py": 90,
    "test_update_command.py": 80,
    "test_robustness.py": 80,
    "test_windows_firewall.py": 70,
    "test_wearable_redirect.py": 70,
    "test_desktop_updater.py": 70,
    "test_migrations.py": 70,
    "test_directory_search.py": 70,
    "test_desktop_app.py": 70,
    "test_feedback.py": 70,
    "test_windows_window.py": 70,
    "test_mcp_access.py": 60,
    "test_lab_layouts.py": 60,
    "test_archive_import.py": 60,
    "test_mcp_protocol.py": 60,
    "test_record_search.py": 60,
}


def parts(files: list[str], count: int) -> list[list[str]]:
    """The slowest file first, each to the part with the least so far."""
    out: list[list[str]] = [[] for _ in range(count)]
    taken = [0] * count
    for f in sorted(files, key=lambda f: (-SECONDS.get(f, OTHERS), f)):
        least = taken.index(min(taken))
        out[least].append(f)
        taken[least] += SECONDS.get(f, OTHERS)
    return [sorted(p) for p in out]


def main(args: list[str]) -> int:
    part, count = int(args[0]), int(args[1])
    files = [f.name for f in (ROOT / "tests").glob("test_*.py")]
    sys.stdout.reconfigure(newline="\n")        # bash reads this, on Windows too
    print("\n".join(f"tests/{f}" for f in parts(files, count)[part]))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
