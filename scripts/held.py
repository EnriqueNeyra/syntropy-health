"""What the daily check may merge of its own work, decided by code from what a pull request changes. scripts/land.py asks it before
merging, and scripts/upkeep.py puts what it holds on the owner's part of the list.

It's for work that nobody asked for by name: a fix for something the check found (a branch claude/...), or for a fault someone
reported (issue-NUMBER). It may go in when it's small and touches ordinary parts of the app. Whatever touches the files that
scripts/issues/policy.py keeps for the owner, or a line near passwords, permissions or whose records they are, waits for them.

Once they said yes, whoever they said it to puts the label "owner approved" on it and merges it. Never the check itself: in the
cloud, where it runs, the label counts for nothing.
"""
from __future__ import annotations

import os
import re

from scripts.issues import guard, policy

ALONE = re.compile(r"(?:claude/.+|issue-\d+(?:-[\w-]+)?)")
APPROVED = "owner approved"
SERVER = policy.OWNER + "/syntropy-health"

# Prose about the project and its changes, in the server's repository. The rest there goes by policy.py.
WORDS = ("CHANGELOG.md", "README.md", ".github/CONTRIBUTING.md")
AUTOMATION = (".github/*", ".claude/*", "CLAUDE.md", "AGENTS.md", "scripts/*", "*/scripts/*", ".gitignore")
ELSEWHERE = {
    f"{SERVER}-mobile": {
        "how it's checked, built and signed": (*AUTOMATION, "*.gradle*", "*/gradle/*", "*gradlew*", "*.plist", "*.pbxproj", "*.xcworkspacedata", "*.pro", "*/Package.swift", "*.entitlements"),
        "what it may ask the phone for, and says about privacy": ("*AndroidManifest.xml", "*.xcprivacy", "*Privacy*"),
        "pairing, keys and the app lock": (
            "*AppLock*", "*Keychain*", "*DeviceIdentity*", "*Server*", "*Pair*", "*Invitation*", "*JoinForm*", "*Connect*", "*Scanner*", "*PlainHttp*", "*Door*", "*.pem",
            "*SyntropyClient*", "*WebBridge*", "*WebData*", "*WebLaunch*", "*WebLinks*", "*WebScreen*", "*/Support.kt", "*Delivery*", "*MQTT*", "*Edition*"),
    },
    f"{SERVER}-site": {
        "how it's checked and published": (*AUTOMATION, "_headers", "_redirects", "_routes.json", "functions/*", "test/*"),
        "sign-in's way back": ("callback/*",),
        "legal pages": ("privacy/*", "terms/*", "LICENSE*"),
        "code that every page runs": ("*.js",),
    },
}
# Lines that nothing found by itself should change without the owner, in a file that's otherwise ordinary.
_ADDED = {why: pattern for kind in (guard._STOPS, guard._FOR_THE_OWNER) for why, pattern in kind.items()
          if why in ("a check turned off", "a way to run a program", "code made from text", "it's near passwords, keys or permissions", "it quiets a warning or skips a test")}
_ASSERTS = re.compile(r"^\s*(?:assert\b|def test_|with pytest\.raises|expect\()")
# What the app asks a vendor for: all of what it reads, or less. More, or anything else in that file, is about keys and addresses.
_SCOPES = re.compile(r'\s*"scopes": USCDI_SCOPES(?:\.replace\(" [\w./*]+", ""\))*,\s*')


def _lines(file: dict) -> tuple[list[str], list[str]] | None:
    """The lines a file gains and loses, or None when GitHub left them out."""
    if not file.get("patch"):
        return None if file["additions"] or file["deletions"] or file["status"] not in ("added", "modified") else ([], [])
    lines = [line for line in file["patch"].split("\n") if not line.startswith("@@")]
    return [x[1:] for x in lines if x.startswith("+")], [x[1:] for x in lines if x.startswith("-")]


def _only_scopes(file: dict) -> bool:
    lines = _lines(file)
    return file["filename"] == "app/directory.py" and bool(lines) and all(re.match(r"\s*#", x) or not x.strip() or _SCOPES.fullmatch(x) for x in lines[0] + lines[1])


def _passed_over(file: dict) -> set[str] | None:
    """The one vulnerability report that this change to the audit passes over, when it does nothing else. CLAUDE.md allows that: no
    fixed version yet, in code the app doesn't use, with the reason beside it."""
    lines = _lines(file)
    if file["filename"] not in (".github/workflows/ci.yml", ".github/workflows/supply-chain.yml") or not lines or file["status"] != "modified":
        return None
    after = [line[1:] for line in file["patch"].split("\n") if line[:1] in "+ "]
    for at, line in enumerate(after):      # a comment counts as one only above a step: inside a command it could cut it short
        if re.match(r"\s*#", line) and not re.match(r"\s*(?:#|- (?:run|name|uses):)", (after[at + 1:] or [""])[0]) and "+" + line in file["patch"].split("\n"):
            return None
    def words(side: list[str]) -> list[str]:      # noqa: E306
        return [w for x in side if not re.match(r"\s*#", x) for w in x.split() if w != ">-"]
    more, less = words(lines[0]), words(lines[1])
    ids = [w for before, w in zip(more, more[1:]) if before == "--ignore-vuln" and w not in less]
    if len(ids) != 1 or not re.fullmatch(r"(?:GHSA(?:-\w{4}){3}|CVE-\d{4}-\d+|PYSEC-\d{4}-\d+)", ids[0]):
        return None
    at = more.index(ids[0])
    return {ids[0]} if more[:at - 1] + more[at + 1:] == less else None


def why(repository: str, pull: dict, files: list[dict]) -> str:
    """Why this one waits for the owner although it's the project's own, or nothing. `files` are GitHub's, up to a hundred."""
    if not ALONE.fullmatch(pull["head"]["ref"]):
        return ""
    if APPROVED in {label["name"].lower() for label in pull["labels"]} and os.environ.get("CLAUDE_CODE_REMOTE") != "true":
        return ""
    if not files or len(files) >= 100:
        return "it's too big to be looked through here" if files else "it changes nothing that can be seen here"
    ignored = [found for f in files if (found := _passed_over(f))]
    one = bool(ignored) and len(set().union(*ignored)) == 1
    size = 0
    for file in files:
        name, kinds = file["filename"], ELSEWHERE.get(repository)
        for path in filter(None, (name, file.get("previous_filename"))):
            if one and _passed_over(file) or _only_scopes(file) or repository == SERVER and path in WORDS:
                continue
            reason = policy.owners_only(path) if repository == SERVER else next((r for r, patterns in kinds.items() if policy._matches(path.lower(), tuple(p.lower() for p in patterns))), "") if kinds else "nobody said what may change there"
            if reason:
                return f"it changes {_name(path)} ({reason})"
        lines = _lines(file)
        if file["status"] == "removed" or lines is None:
            return f"it removes {_name(name)}, or changes it in a way that can't be read here"
        if repository == SERVER and name in WORDS or one and _passed_over(file) or _only_scopes(file):
            continue
        size += len(lines[0]) + len(lines[1])
        if repository != SERVER:
            continue
        if name.startswith("tests/"):
            if sum(bool(_ASSERTS.match(x)) for x in lines[1]) > sum(bool(_ASSERTS.match(x)) for x in lines[0]) or any(_ADDED["it quiets a warning or skips a test"].search(x) for x in lines[0]):
                return f"it takes something out of a test ({_name(name)})"
            continue
        if found := next((what for what, pattern in _ADDED.items() if any(pattern.search(x) for x in lines[0])), ""):
            return f"{found} ({_name(name)})" if found.startswith("it") else f"it has {found} ({_name(name)})"
        if any(guard._GUARDS.search(x) for x in lines[1]):
            return f"it takes away or rewrites a line that guards something ({_name(name)})"
    if len(files) > policy.MOST_FILES or size > policy.MOST_LINES:
        return f"it's a big change ({len(files)} files, {size} lines)"
    return ""


def _name(path: str) -> str:
    return guard._name(path)
