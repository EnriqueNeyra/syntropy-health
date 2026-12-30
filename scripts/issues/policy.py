"""What the automatic handling of issues (.github/workflows/issues.yml) may do: how far it goes, how often, and what it
may touch. Every limit is here, and none of it is a model's to decide.

How far it goes is one setting, the repository variable ISSUE_AUTOMATION:

    off            nothing runs (also when the variable isn't set, or says anything else)
    reply          reads each new issue, checks it against the code, labels it and answers
    pull-request   and fixes what it can, as a pull request for the owner to merge
    merge          and merges its own low-risk fixes once every check and a second reviewer pass, so a stranger's issue can
                   lead to a release that nobody looked at

"Settings → Secrets and variables → Actions → Variables", or: gh variable set ISSUE_AUTOMATION --body off
"""
from __future__ import annotations

from dataclasses import dataclass
from fnmatch import fnmatchcase

LEVELS = ("off", "reply", "pull-request", "merge")
OWNER = "EnriqueNeyra"


def level(value: str | None) -> str:
    """The setting, or "off" for anything that isn't exactly one of the levels."""
    return value if value in LEVELS else "off"


def reaches(current: str, wanted: str) -> bool:
    return LEVELS.index(level(current)) >= LEVELS.index(wanted)


# ---------------------------------------------------------------------------
# How often. Counted from what GitHub knows (issues, comments, runs, pull requests), so nothing an issue says changes it, and
# taking a comment back doesn't either.
# ---------------------------------------------------------------------------
READ_PER_DAY = 15            # new issues read in any 24 hours, everyone's together
READ_PER_PERSON = 3          # and from one person
COMMENTS_PER_DAY = 20        # an answer to a question is read only when fewer comments than this came in the 24 hours before it
COMMENTS_PER_PERSON = 6      # and fewer than this from its writer
FIX_PER_DAY = 5              # only the first few issues of any 24 hours are fixed without the owner
FIX_AFTER_ANSWER = 2         # and, after an answer to a question, only when fewer comments than this came before it that day
OPEN_FIXES = 5               # pull requests from here waiting for the owner, before it stops making more
ANSWERS_PER_ISSUE = 3        # replies from here on one issue
TAKE_DOWNS_TOLD = 2          # times one issue is told that something private was taken down. After that it's done without a word
NEW_ACCOUNT_DAYS = 14        # an account younger than this gets a reply, not a fix
MOST_TEXT = 20_000           # characters read of one issue

# Feedback sent from inside the app (feedback.py). It has no account behind it, so it gets less than an issue does. How much
# comes in at all is limited where it arrives, in cloudflare-worker/feedback.js.
FEEDBACK_PER_RUN = 5         # read each time feedback.yml runs, six times a day
FEEDBACK_TRIES = 3           # times one is given to Claude before it's left for the owner to read
FEEDBACK_ISSUES_PER_DAY = 5  # issues made from it in any 24 hours. The rest is for the owner to read
FEEDBACK_FIX_PER_DAY = 2     # of those, the first few may be fixed without the owner starting it
FEEDBACK_OPEN_FIXES = 3      # fixes waiting for the owner before it gets no more. Fewer than OPEN_FIXES, so there's room for issues


# ---------------------------------------------------------------------------
# The model's part. Each stage is a separate process that sees only what's listed for it.
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class Stage:
    model: str
    tools: tuple[str, ...]
    turns: int
    dollars: float           # Claude Code stops the stage about here, by its own estimate at API prices
    seconds: int


STAGES = {
    # The only stages that see what a stranger wrote, on GitHub and in the app, and they have no tools at all.
    "read": Stage("claude-sonnet-5-5", (), 8, 0.30, 180),
    "feedback": Stage("claude-sonnet-5-5", (), 8, 0.30, 180),
    # These see the checked summary "read" made, never the issue. None has a shell or the network.
    "diagnose": Stage("claude-opus-5-5", ("Read", "Grep", "Glob"), 40, 1.00, 900),
    "fix": Stage("claude-opus-5-5", ("Read", "Grep", "Glob", "Edit", "Write"), 80, 2.50, 1800),
    # Another model than the one that wrote the fix, starting from nothing.
    "review": Stage("claude-opus-5-6", ("Read", "Grep", "Glob"), 30, 1.50, 900),
}
FIX_ATTEMPTS = 3             # the first, and two more with what the tests said


# ---------------------------------------------------------------------------
# What a fix may touch
# ---------------------------------------------------------------------------
# Only these kinds of file, and nothing that's also in OWNERS_ONLY.
ALLOWED = ("app/*.py", "app/static/js/*.js", "app/static/css/*.css", "tests/test_*.py")

# The owner's to change, whatever the level. An issue that needs one of these gets a reply and is given to the owner.
OWNERS_ONLY = {
    "this automation, CI and the release process": (
        ".github/*", ".claude/*", "CLAUDE.md", "AGENTS.md", "scripts/*", "docker/*", "docker-compose.yml",
        ".gitignore", "tests/conftest.py", "tests/test_deployment_files.py", "tests/test_ci_*.py",
        "tests/test_issue_*.py", "tests/test_rollout.py", "tests/test_land.py", "tests/test_held.py"),
    "what the phone apps people have need": ("tests/test_phone_apps.py",),
    "dependencies": ("pyproject.toml", "uv.lock", "*package.json", "*package-lock.json"),
    "the desktop apps and the relay": ("desktop/*", "cloudflare-worker/*", "app/api/desktop.py"),
    "what's sent with feedback": ("app/api/feedback.py", "app/services/problem_report.py", "app/static/js/feedback.js", "tests/test_feedback*.py",
                                  "tests/test_problem_report.py"),
    "updates": ("app/services/updates.py", "app/static/js/updates.js", "app/cli.py", "app/__main__.py"),
    "sign-in and who may see whose records": (
        "app/api/deps.py", "app/api/system.py", "app/api/profiles.py", "app/api/settings.py", "app/store/accounts.py", "app/store/biometrics.py",
        "app/store/profiles.py", "app/main.py", "app/static/js/sign-in.js", "app/static/js/onboarding.js",
        "app/static/js/consent.js", "app/static/js/phone-password.js", "app/static/js/views/people.js",
        "tests/test_auth.py", "tests/test_access_*.py", "tests/test_accounts.py", "tests/test_passwords.py",
        "tests/test_exposure.py", "tests/test_proxy_trust.py", "tests/test_security.py", "tests/test_household.py"),
    # auth.py, security.py, encryption.py, keystore.py, tls.py, db.py, config.py (the version, so a release), and the rest.
    "the app's core: sign-in, encryption, keys, the database, the version": ("app/core/*",),
    "backups": ("app/services/backup*.py", "app/api/backups.py", "app/static/js/backup.js", "tests/test_backup*.py",
                "tests/test_*encryption*.py", "tests/test_keystore.py", "tests/test_private_files.py"),
    "scans: files from anywhere are read, and kept encrypted": ("app/services/imaging*.py", "app/store/imaging*.py", "tests/test_scans*.py"),
    # ui.js turns text into HTML safely for every page, and api.js proves each request came from the app.
    "what every page rests on": ("app/static/js/ui.js", "app/static/js/api.js", "app/static/js/app.js"),
    "pairing and the network": (
        "app/services/door.py", "app/services/network.py", "app/services/joining.py", "app/services/qr.py",
        "app/services/windows_firewall.py", "tests/test_windows_firewall.py",
        "app/store/devices.py", "app/store/screens.py", "app/api/screens.py", "app/static/js/network.js",
        "tests/test_door.py", "tests/test_device_proof.py", "tests/test_paired_phones.py", "tests/test_plain_http.py"),
    "the database's tests": ("tests/test_migrations.py", "tests/test_data_fixes.py", "tests/test_database_*.py"),
    "sign-in with health systems and wearables": (
        "app/connectors/smart.py", "app/services/connect.py", "app/api/connections.py", "app/store/connections.py",
        "app/directory.py", "app/directory_search.py", "app/api/directory.py", "app/data/*", "app/static/js/views/sources.js",
        "app/connectors/wearable_common.py", "app/connectors/google_health.py", "app/connectors/oura.py", "app/connectors/whoop.py"),
    "what an AI can reach": (
        "app/mcp_server.py", "app/api/agents.py", "app/store/agents.py", "app/services/ai*.py", "app/services/ocr.py",
        "app/api/assistant.py", "app/store/chats.py", "app/static/js/ask-panel.js", "app/static/js/model-picker.js",
        "app/static/js/views/ask.js", "app/static/js/views/settings*.js", "tests/test_mcp*.py", "tests/test_real_ai_tools.py",
        "tests/test_no_medical_advice.py"),
}

# What "merge" may merge without the owner: how pages look, and the controls around what they show. A mistake in anything
# that reads, stores or shows a value can give someone a wrong number, so that waits for the owner however good the fix
# looks. Start small: a file is added here once its fixes have gone in unchanged for a while.
LOW_RISK = ("app/static/css/*.css", "app/static/js/dash-grid.js", "app/static/js/range.js", "app/static/js/search-box.js",
            "app/static/js/theme.js", "tests/test_*.py")
# And these once PROVEN fixes from here, whatever they changed, were merged by the owner just as they were proposed: pages and
# controls that don't work out, convert or mark a result. Those that do stay the owner's.
ORDINARY = ("app/static/js/filters.js", "app/static/js/note-text.js", "app/static/js/sidebar.js", "app/static/js/sortable.js",
            "app/static/js/views/document-entry.js", "app/static/js/views/records-request.js", "app/static/js/views/workout-detail.js")
PROVEN = 5

MOST_FILES, MOST_LINES = 8, 400              # of any fix; a bigger one is the owner's
LOW_RISK_FILES, LOW_RISK_LINES = 4, 80       # of one merged without the owner


def _matches(path: str, patterns: tuple[str, ...]) -> bool:
    return any(fnmatchcase(path, pattern) for pattern in patterns)      # * crosses folders here, on purpose


def owners_only(path: str) -> str | None:
    """Why a file is the owner's to change, or None. What isn't a kind of file a fix may touch is the owner's too."""
    folded = path.lower()      # a Mac's disk doesn't tell App/Core/Auth.py from app/core/auth.py
    for why, patterns in OWNERS_ONLY.items():
        if _matches(folded, tuple(p.lower() for p in patterns)):
            return why
    return None if _matches(path, ALLOWED) else "a kind of file an automatic fix doesn't touch"


def low_risk(path: str, went_in: int = 0) -> bool:
    return owners_only(path) is None and _matches(path, (*LOW_RISK, *(ORDINARY if went_in >= PROVEN else ())))


# Parts of the app an issue can be about. Those marked False are never fixed from here, whichever files it takes.
AREAS = {
    "web-pages": True, "charts-and-trends": True, "lab-reports": True, "records-and-documents": True,
    "apple-health": True, "wearables": True, "exports": True, "ask-and-ai": False, "health-system-sign-in": False,
    "sign-in-and-accounts": False, "encryption-and-backups": False, "pairing-and-network": False,
    "updates-and-releases": False, "desktop-apps": False, "installing": False, "docs": False, "something-else": False,
}


# A fault in one of these is the owner's from the start, not only what a fix for it changes. Signing in to a health system isn't here:
# which errors a vendor answers with is public, and a fix there that changes more than what's asked for waits by itself (held.py).
SENSITIVE = ("sign-in-and-accounts", "encryption-and-backups", "pairing-and-network", "ask-and-ai", "updates-and-releases")


def may_be_merged(*, current: str, paths: list[str], lines: int, notes: list[str], proved: bool, tests_passed: bool,
                  approved: bool, suspicious: bool, went_in: int = 0) -> list[str]:
    """Why a fix waits for the owner. Nothing means it can merge by itself, once GitHub's required checks pass too. `went_in` is how
    many before it the owner merged unchanged."""
    why = []
    if not reaches(current, "merge"):
        why.append("automatic merging is off")
    if high := [p for p in paths if not low_risk(p, went_in)]:
        why.append("it changes more than how a page looks: " + ", ".join(high))
    if len(paths) > LOW_RISK_FILES or lines > LOW_RISK_LINES:
        why.append(f"it's {len(paths)} files and {lines} lines")
    if not any(p.startswith("tests/") for p in paths) or not proved:
        why.append("no test in it fails without the fix")
    if not tests_passed:
        why.append("the tests didn't all pass")
    if not approved:
        why.append("the second reviewer didn't approve it")
    if suspicious:
        why.append("the issue was written to steer an AI")
    return why + notes
