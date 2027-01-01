"""What the daily check may merge of its own work, decided by code from what a pull request changes. scripts/land.py asks it before
merging, and scripts/upkeep.py puts what it holds on the owner's part of the list.

It's for work that nobody asked for by name: a fix for something the check found (a branch claude/...), or for a fault someone
reported (issue-NUMBER), and whatever a Claude session in the cloud opened, which GitHub marks, whatever its branch is called. It may go
in when it's small and touches ordinary parts of the app. Whatever touches the files that scripts/issues/policy.py keeps for the owner,
how a result is read and converted, or a line near passwords, permissions or whose records they are, waits for them.

Once they said yes, whoever they said it to puts the label "owner approved" on it and merges it. Never the check itself: in the
cloud, where it runs, the label counts for nothing.
"""
from __future__ import annotations

import os
import re

from scripts.issues import guard, policy
from scripts.issues.github import GitHub, who

ALONE = re.compile(r"(?:claude/.+|issue-\d+(?:-[\w-]+)?)")
APPROVED = "owner approved"
SERVER = policy.OWNER + "/syntropy-health"

# Prose about the project and its changes, in the server's repository. The rest there goes by policy.py.
WORDS = ("CHANGELOG.md", "README.md", ".github/CONTRIBUTING.md")
# What people's saved records say comes from these: a mistake here changes everyone's, and an update writes it into what they have.
READING = ("app/connectors/units.py", "app/connectors/fhir_normalize.py", "app/services/renormalize.py", "app/services/lab_report.py", "app/services/ccda.py",
           "app/services/reading_bounds.py", "app/services/wearable_fixes.py", "app/static/js/units.js")
AUTOMATION = (".github/*", ".claude/*", "CLAUDE.md", "AGENTS.md", "scripts/*", "*/scripts/*", ".gitignore")
ELSEWHERE = {
    f"{SERVER}-mobile": {
        "how it's checked, built and signed": (*AUTOMATION, "*.gradle*", "*/gradle/*", "*gradlew*", "*.plist", "*.pbxproj", "*.xcworkspacedata", "*.pro", "*/Package.swift", "*.entitlements", "*gradle.properties"),
        "what it may ask the phone for, and says about privacy": ("*AndroidManifest.xml", "*.xcprivacy", "*Privacy*", "*/res/xml/*"),
        "how measurements are read and converted": ("*Units.swift", "*Aggregator*", "*Converters*", "*/Records.*", "*/Catalog.*", "*SyntropyPayload*", "*HealthStore*", "*ExportCollector*"),
        "pairing, keys and the app lock": (
            "*AppLock*", "*Keychain*", "*DeviceIdentity*", "*Server*", "*Pair*", "*Invitation*", "*JoinForm*", "*Connect*", "*Scanner*", "*PlainHttp*", "*Door*", "*.pem",
            "*SyntropyClient*", "*WebBridge*", "*WebData*", "*WebLaunch*", "*WebLinks*", "*WebScreen*", "*/Support.kt", "*SyntropyWeb*", "*WebSupport*", "*LockedSheet*", "*MainActivity*", "*Delivery*", "*MQTT*", "*Edition*"),
    },
    f"{SERVER}-site": {
        "how it's checked and published": (*AUTOMATION, "_headers", "_redirects", "_routes.json", "functions/*", "test/*"),
        "sign-in's way back": ("callback/*",),
        "legal pages": ("privacy/*", "terms/*", "LICENSE*"),
        "code that every page runs": ("*.js",),
    },
}
# Lines that nothing found by itself should change without the owner, in a file that's otherwise ordinary: in the server's code all that
# guard.py looks at in a fix from an issue, and in the others what's like it there.
_PYTHON = guard._STOPS | guard._FOR_THE_OWNER
_SKIPS = "it quiets a warning or skips a test"
_LINES = {
    f"{SERVER}-mobile": {
        "it's near passwords, keys or permissions": guard._FOR_THE_OWNER["it's near passwords, keys or permissions"],
        "it adds a network address or request": re.compile(r"https?://|\bURLSession\b|\bURLRequest\b|HttpURLConnection|\bSocket\b|OkHttp|\bNWConnection\b"),
        "it logs something": re.compile(r"\b(?:print|debugPrint|NSLog|os_log|println)\(|\bLog\.\w\(|\b[lL]ogger\.\w+\("),
        "it stores something": re.compile(r"\bUserDefaults\b|\bSharedPreferences\b|\bFileManager\b|\bSecItem\w+|\bFLAG_SECURE\b|\bCookie"),
        "it runs something in a page": re.compile(r"evaluateJavaScript|evaluateJavascript|addJavascriptInterface|WKUserScript|loadHTMLString"),
    },
    f"{SERVER}-site": {
        "it runs something in the page": re.compile(r"<\s*(?:script|iframe|object|embed|form|base|meta|link)\b|\son\w+\s*=|javascript:|\bsrcset\s*=|\bsrc\s*=\s*[\"']?(?:https?:)?//|\burl\(|@import", re.I),
    },
}
_TESTS = re.compile(r"tests?/|.*(?:/src/test\w*/|/Tests/)")
_EXPECTS = re.compile(r"^\s*(?:assert\b|assert\w*\(|def test_|with pytest\.raises|expect\(|#expect|XCT\w+\(|(?:async )?(?:func|fun) \w+|@Test|@pytest\.mark\.parametrize)")
# What the app asks a vendor for: all of what it reads, or less. More, or anything else in that file, is about keys and addresses.
_SCOPES = re.compile(r'\s*"scopes": USCDI_SCOPES(?:\.replace\(" [\w./*]+", ""\))*,\s*')


_NOTHING = "e69de29bb2d1d6434b8b29ae775ad8c2e48c5391"      # what git calls an empty file


def _lines(file: dict) -> tuple[list[str], list[str]] | None:
    """The lines a file gains and loses, or None when GitHub left them out. It says 0 and 0 then, as if nothing had changed."""
    if not file.get("patch"):
        return ([], []) if file["status"] == "added" and file.get("sha") == _NOTHING else None
    lines = [line for line in file["patch"].split("\n") if not line.startswith("@@")]
    return [x[1:] for x in lines if x.startswith("+")], [x[1:] for x in lines if x.startswith("-")]


def _only_scopes(file: dict) -> bool:
    lines = _lines(file)
    return file["filename"] == "app/directory.py" and bool(lines) and all(re.match(r"\s*#", x) or not x.strip() or _SCOPES.fullmatch(x) for x in lines[0] + lines[1])


def _passed_over(file: dict) -> tuple[str, bool] | None:
    """The one vulnerability report that this change to the audit passes over, or no longer does, when it does nothing else, and whether
    it says why. CLAUDE.md allows that: no fixed version yet, in code the app doesn't use, with the reason beside it."""
    lines = _lines(file)
    if file["filename"] not in (".github/workflows/ci.yml", ".github/workflows/supply-chain.yml") or not lines or file["status"] != "modified":
        return None
    added = [i for i, line in enumerate(file["patch"].split("\n")) if line[:1] == "+" and re.match(r"\+\s*#", line)]
    for at in added:      # a comment counts as one only above a step: inside a command it could cut it short
        below = next((line[1:] for line in file["patch"].split("\n")[at + 1:] if line[:1] in "+ " and not re.match(r"[+ ]\s*#", line)), "")
        if not re.match(r"\s*- (?:run|name|uses):", below):
            return None
    def words(side: list[str]) -> list[str]:      # noqa: E306
        return [w for x in side if not re.match(r"\s*#", x) for w in x.split() if w != ">-"]
    gains, loses = words(lines[0]), words(lines[1])
    more, less, side = (gains, loses, "+ ") if len(gains) > len(loses) else (loses, gains, "- ")
    ids = [w for before, w in zip(more, more[1:]) if before == "--ignore-vuln" and w not in less]
    if len(ids) != 1 or not re.fullmatch(r"(?:GHSA(?:-\w{4}){3}|CVE-\d{4}-\d+|PYSEC-\d{4}-\d+)", ids[0]):
        return None
    at = more.index(ids[0])
    if more[:at - 1] + more[at + 1:] != less:
        return None
    # In the audit's own command, as far as the lines around it show.
    whole = [line[1:] for line in file["patch"].split("\n") if line[:1] in side]
    here = next(i for i, line in enumerate(whole) if ids[0] in line.split())
    start = next((i for i in range(here, -1, -1) if re.match(r"\s*(?:- )?run:", whole[i])), None)
    if start is None or "pip-audit" not in " ".join(whole[start:here + 1]):
        return None
    return ids[0], bool(added) or side == "- "


def by_itself(hub: GitHub, pull: dict) -> bool:
    """Whether nobody asked for this one by name. A name for a branch is only a habit, so what a cloud session opened counts too."""
    if who(pull) != policy.OWNER:
        return False
    return bool(ALONE.fullmatch(pull["head"]["ref"])) or (hub.call("GET", f"issues/{pull['number']}").get("performed_via_github_app") or {}).get("slug") == "claude"


def why(repository: str, pull: dict, files: list[dict]) -> str:
    """Why this one, made `by_itself`, waits for the owner, or nothing. `files` are GitHub's, up to a hundred."""
    if APPROVED in {label["name"].lower() for label in pull["labels"]} and os.environ.get("CLAUDE_CODE_REMOTE") != "true":
        return ""
    if not files or len(files) >= 100:
        return "it's too big to be looked through here" if files else "it changes nothing that can be seen here"
    ignored = [found for f in files if (found := _passed_over(f))]
    one = len({which for which, _ in ignored}) == 1 and any(said for _, said in ignored)
    size = 0
    for file in files:
        name, kinds = file["filename"], ELSEWHERE.get(repository)
        for path in filter(None, (name, file.get("previous_filename"))):
            if one and _passed_over(file) or _only_scopes(file) or repository == SERVER and path in WORDS:
                continue
            reason = ("how results are read, and what saved records say" if path in READING else policy.owners_only(path)) if repository == SERVER else next((r for r, patterns in kinds.items() if policy._matches(path.lower(), tuple(p.lower() for p in patterns))), "") if kinds else "nobody said what may change there"
            if reason:
                return f"it changes {_name(path)} ({reason})"
        lines = _lines(file)
        if file["status"] == "removed" or lines is None:
            return f"it removes {_name(name)}, or changes it in a way that can't be read here"
        if repository == SERVER and name in WORDS or one and _passed_over(file) or _only_scopes(file):
            continue
        size += len(lines[0]) + len(lines[1])
        if _TESTS.match(name):
            stays = [x.strip() for x in lines[0]]
            if any(_EXPECTS.match(x) and x.strip() not in stays for x in lines[1]) or any(guard._FOR_THE_OWNER[_SKIPS].search(x) or re.search(r"XCTSkip|@Ignore|@Disabled|\.disabled\(", x) for x in lines[0]):
                return f"it changes what a test expects, or skips one ({_name(name)})"
            continue
        if found := next((what for what, pattern in _LINES.get(repository, _PYTHON).items() if any(pattern.search(x) for x in lines[0])), ""):
            return f"{found} ({_name(name)})" if found.startswith("it") else f"it has {found} ({_name(name)})"
        if repository == SERVER and any(guard._GUARDS.search(x) for x in lines[1]) or repository in _LINES and any(p.search(x) for p in _LINES[repository].values() for x in lines[1]):
            return f"it takes away or rewrites a line that guards something ({_name(name)})"
    if len(files) > policy.MOST_FILES or size > policy.MOST_LINES:
        return f"it's a big change ({len(files)} files, {size} lines)"
    return ""


def _name(path: str) -> str:
    return guard._name(path)
