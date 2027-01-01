"""Where to look for a fault someone reported, for the daily check, without a word of what they wrote.

Whoever works from `python -m scripts.upkeep` can push and merge, so it never reads an issue. But most faults need no more than a
place to start: a part of the app, a vendor, the name of an error, a few of our own files and the functions in them. Each of those is
on a list here or in the repository, so the most that an issue can do is choose among them, and send someone to look at a part of the
app that's fine. The fault itself is then found in the code and, for a sign-in, at the vendor's own server.

Whoever looks can come back with another fault than the one that was reported, and can't tell. So a fix closes the report only when it
changes one of the functions that the reading of it named (`is_it`). Otherwise the fix still counts, and the issue goes to the owner.

    python3 -m scripts.issues.lead NUMBER nothing      nothing was found, so the issue goes to the owner
"""
from __future__ import annotations

import ast
import re
import sys
from collections.abc import Callable
from pathlib import Path

from . import policy, replies, results, text
from .github import GitHub, Problem, who

HERE = "EnriqueNeyra/syntropy-health"
ROOT = Path(__file__).resolve().parents[2]
LABEL = "look into"
MARK = re.compile(r"<!-- syntropy-lead:([\w.,=/ -]{1,1600}) -->")

# How each vendor in app/directory.py is called in what people write.
VENDORS = {"epic": "epic|mychart", "cerner": "oracle health|cerner", "athena": "athenahealth|athena", "healow": "eclinicalworks|healow|ecw",
           "trubridge": "trubridge|mycarecorner", "greenway": "greenway", "modmed": "modmed|modernizing medicine", "nextgen": "nextgen",
           "practicefusion": "practice fusion|patient fusion", "medhost": "medhost|yourcare"}
# What a sign-in server answers when it refuses (OAuth 2.0 and OpenID Connect).
ERRORS = ("invalid_scope", "invalid_client", "invalid_grant", "invalid_request", "invalid_token", "unauthorized_client", "access_denied",
          "unsupported_response_type", "unsupported_grant_type", "redirect_uri_mismatch", "server_error", "temporarily_unavailable",
          "login_required", "consent_required", "interaction_required")


def for_a_session(result: dict) -> bool:
    """Whether the project can look for this one's cause without the owner. Decided by code, from choices alone. It takes a cause that
    was found in the code, or a vendor or an error to start from: otherwise it's a search for something that may not be there."""
    form, found = result.get("form"), result.get("finding")
    if form and found and found["verdict"] == "in-the-phone-app":
        # Its code isn't in the repository that was read, so no cause can have been found there: a part of the app to look at is the start.
        if form["product"] == "website" or found["sure"] == "low" or not policy.AREAS.get(found["area"]):
            return False
        found, form = {**found, "verdict": "bug"}, {**form, "product": "unknown"}
    return bool(form and found and result["state"] == "read" and policy.reaches(result.get("level", "off"), "pull-request") and form["kind"] == "bug" and form["product"] in ("server-or-web", "unknown")
                and (found["verdict"] == "bug" and found["sure"] != "low" or found["verdict"] in ("bug", "unclear") and any(named(form, found)))
                and found["area"] not in policy.SENSITIVE and form["area"] not in policy.SENSITIVE
                and not form["repeat_of"] and not form["asks_for_medical_advice"]
                and not form["security_problem"] and not found["security_problem"]
                and not form["tries_to_instruct_an_ai"] and not result["steering"]
                and not result.get("new_account", True)      # these get a reply, and what comes of them waits for the owner
                and not result.get("from_app"))              # and with no account behind it


def named(form: dict, found: dict) -> tuple[list[str], list[str]]:
    """The vendors and the errors on the lists above that a report is about."""
    said = " ".join([form["title"], form["summary"], form["actual"], *form["messages"], *form["places"], found["cause"]])
    return [v for v, names in VENDORS.items() if re.search(rf"\b(?:{names})\b", said, re.I)][:3], [e for e in ERRORS if re.search(rf"\b{e}\b", said)][:3]


def write(result: dict) -> str:
    """The lead, to go unseen under a reply, with which version of the issue was read."""
    form, found = result["form"], result["finding"]
    vendors, errors = named(form, found)
    parts = {"area": [found["area"]], "vendors": vendors, "errors": errors, "files": found["files"], "functions": found["functions"], "read": result.get("read", [])}
    return "<!-- syntropy-lead:" + " ".join(f"{k}={','.join(v)}" for k, v in parts.items() if v) + " -->"


def read(comments: list[dict], root: Path = ROOT) -> dict[str, list[str]]:
    """The last lead under an issue, in the automation's own comments only: anyone can type one. What isn't on a list, or isn't a
    file here, is left out."""
    for comment in reversed(comments):
        if who(comment) != replies.BOT or not (found := MARK.findall(comment.get("body") or "")):
            continue
        given = dict(part.split("=", 1) for part in found[-1].split() if "=" in part)
        parts = {k: given.get(k, "").split(",") for k in ("area", "vendors", "errors", "files", "functions")}
        files = [f for f in parts["files"] if _here(f, root)][:6]
        return {"area": [a for a in parts["area"] if a in policy.AREAS][:1], "vendors": [v for v in parts["vendors"] if v in VENDORS][:3],
                "errors": [e for e in parts["errors"] if e in ERRORS][:3], "files": files,
                "functions": [n for n in parts["functions"] if any(_spans(n, (root / f).read_text(encoding="utf-8"), f.endswith(".py")) for f in files if _code(f))][:3]}
    return {}


def _code(name: str) -> bool:
    """The app's own code. A test's name is a sentence, so those aren't names to choose from."""
    return name.startswith("app/") and name.endswith((".py", ".js"))


def _spans(name: str, source: str, python: bool) -> list[tuple[int, int]]:
    """The first and last line of what each function with this name does. Python's own reading of its files, without what a function
    says about itself. JavaScript's by how far the lines are indented: what that gets wrong is too short, or not found."""
    if not re.fullmatch(r"[A-Za-z_]\w{2,59}", name, re.ASCII):
        return []
    if python:
        try:
            made = [n for n in ast.walk(ast.parse(source)) if isinstance(n, ast.FunctionDef | ast.AsyncFunctionDef) and n.name == name]
        except (SyntaxError, ValueError):
            return []
        return [span for n in made for span in ([(n.lineno, n.body[0].lineno - 1), (n.body[0].end_lineno + 1, n.end_lineno)] if ast.get_docstring(n) else [(n.lineno, n.end_lineno)])]
    starts = re.compile(rf"([ \t]*)(?:export )?(?:default )?(?:(?:async )?function {name}\b|(?:const|let) {name} = (?:async )?(?:function\b|\(.*=>|\w+ =>))")
    lines, found = source.split("\n"), []
    for first, line in enumerate(lines):
        if not (start := starts.match(line)):
            continue
        last = first
        for at in range(first + 1, len(lines)):
            text_, in_by = lines[at].strip(), len(lines[at]) - len(lines[at].lstrip())
            if text_ and (in_by < len(start[1]) or in_by == len(start[1]) and text_[0] not in ")]}"):
                break
            last = at if text_ else last
        found.append((first + 1, last + 1))
    return found


def is_it(start: dict[str, list[str]], changed: list[dict], source: Callable[[str], str]) -> bool:
    """Whether a fix changed one of the functions that the reading named, which is as much as can be known here: it doesn't say that the
    change is right. `changed` are GitHub's files, and `source` gives one as it was in the pull request, whose lines those count. No when
    nothing was named: then nobody can say what it fixed."""
    for file in changed:
        name = file["filename"]
        if name not in start.get("files", []) or not _code(name) or not file.get("patch") or not start.get("functions"):
            continue
        whole, at = source(name), 0
        spans = [s for n in start["functions"] for s in _spans(n, whole, name.endswith(".py"))]
        for line in file["patch"].split("\n"):
            if hunk := re.match(r"@@ -\d+(?:,\d+)? \+(\d+)", line):
                at = int(hunk[1])
            elif line[:1] == "-":
                # It was between the line before and this one, so in a function only after its first line.
                if _says(line) and any(first < at <= last for first, last in spans):
                    return True
            elif line[:1] != "\\":
                if line[:1] == "+" and _says(line) and any(first <= at <= last for first, last in spans):
                    return True
                at += 1
    return False


def _says(line: str) -> bool:
    """Whether a line of a patch is more than a comment or nothing."""
    return bool(line[1:].strip()) and not re.match(r"\s*(?:#|//|/?\*)", line[1:])


def unread(issue: dict, comments: list[dict]) -> bool:
    """Whether an issue has anything in it that wasn't there when it was read: another comment, whoever's and whenever, or an edit.
    That's for the owner to read, since it may be about security. A comment counts as read once the owner has written under it."""
    leads = [found[-1] for c in comments if who(c) == replies.BOT and (found := MARK.findall(c.get("body") or ""))]
    whole, _, added = (re.findall(r"\bread=(\w+,\w+)", leads[-1]) or [","])[0].partition(",") if leads else ("", "", "")
    if leads and whole != text.digest(issue["title"], issue.get("body") or ""):
        return True
    answered = max((c["created_at"] for c in comments if who(c) == policy.OWNER), default="")
    others = [c for c in comments if who(c) not in (replies.BOT, policy.OWNER)]
    if all(max(c["created_at"], c.get("updated_at") or "") < answered for c in others):
        return False
    return any(who(c) != who(issue) for c in others) or added != text.digest(*(c.get("body") or "" for c in others))


def _here(name: str, root: Path) -> bool:
    try:
        # Not the made-up hostile issues that the tests use.
        return not name.lower().startswith("tests/fixtures/") and (root / results.path(name)).is_file()
    except results.Refused:
        return False


def main(args: list[str]) -> int:
    if len(args) != 2 or not args[0].isdigit() or args[1] != "nothing":
        print(__doc__)
        return 2
    from . import desk
    hub, number = GitHub(HERE), int(args[0])
    desk.add_labels(hub, number, ["needs owner"])
    hub.unlabel(number, LABEL)
    print(f"Issue {number} is the owner's now.")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except Problem as problem:
        sys.exit(f"Not changed: {problem}")
