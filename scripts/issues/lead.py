"""Where to look for a fault someone reported, for the daily check, without a word of what they wrote.

Whoever works from `python -m scripts.upkeep` can push and merge, so it never reads an issue. But most faults need no more than a
place to start: a part of the app, a vendor, the name of an error, a few of our own files. Each of those is on a list here or in
the repository, so the most that an issue can do is choose among them, and send someone to look at a part of the app that's fine.
The fault itself is then found in the code and, for a sign-in, at the vendor's own server.

    python3 -m scripts.issues.lead NUMBER nothing      nothing was found, so the issue goes to the owner
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

from . import policy, replies, results, text
from .github import GitHub, Problem, who

HERE = "EnriqueNeyra/syntropy-health"
ROOT = Path(__file__).resolve().parents[2]
LABEL = "look into"
MARK = re.compile(r"<!-- syntropy-lead:([\w.,=/ -]{1,1200}) -->")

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
    parts = {"area": [found["area"]], "vendors": vendors, "errors": errors, "files": found["files"], "read": result.get("read", [])}
    return "<!-- syntropy-lead:" + " ".join(f"{k}={','.join(v)}" for k, v in parts.items() if v) + " -->"


def read(comments: list[dict], root: Path = ROOT) -> dict[str, list[str]]:
    """The last lead under an issue, in the automation's own comments only: anyone can type one. What isn't on a list, or isn't a
    file here, is left out."""
    for comment in reversed(comments):
        if who(comment) != replies.BOT or not (found := MARK.findall(comment.get("body") or "")):
            continue
        given = dict(part.split("=", 1) for part in found[-1].split() if "=" in part)
        parts = {k: given.get(k, "").split(",") for k in ("area", "vendors", "errors", "files")}
        return {"area": [a for a in parts["area"] if a in policy.AREAS][:1], "vendors": [v for v in parts["vendors"] if v in VENDORS][:3],
                "errors": [e for e in parts["errors"] if e in ERRORS][:3], "files": [f for f in parts["files"] if _here(f, root)][:6]}
    return {}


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
