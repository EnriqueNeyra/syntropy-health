"""The steps of .github/workflows/issues.yml. Each is one job, or part of one, with only the access it needs:

    look      nothing secret, reads only     is there anything to do, and does it hold private details?
    fetch     nothing secret, reads only     the issue's text, into a file the next step reads
    read      Claude only                    the text becomes a checked form; then the form is checked against the code
    answer    may write to issues            labels and one reply, or takes down what's private
    fix       Claude only                    a change to a copy of the code, as a patch
    check     nothing                        the tests, with the change and without it
    review    Claude only                    a second model's opinion of the change
    propose   may write to the repository    the pull request. Runs nothing from the patch

What passes between them is in results.py. How far it all goes is in policy.py. Run from the repository's folder:

    python3 -m scripts.issues.desk try tests/fixtures/issues/*.json

reads issues from files with your own Claude sign-in, shows what it would do, and changes nothing. With --fix it also
tries the fix, the tests and the review (a Mac only, which has a sandbox for the tests), and --at COMMIT does all of it
to an older version of the code.
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
from datetime import UTC, datetime, timedelta
from pathlib import Path

from . import claude, guard, lead, policy, replies, results, text
from .github import GitHub, Problem, when, who

ROOT = Path(__file__).resolve().parents[2]
OUT = "issue-fix"            # the folder that carries a fix from job to job: fix.patch and fix.json

APP_FEEDBACK = "app feedback"
LABELS = {
    "needs info": ("fbca04", "Waiting for an answer from whoever reported it"),
    "needs owner": ("d93f0b", "Waiting for the owner"),
    lead.LABEL: ("1d76db", "A fault for the project to find, before it's the owner's"),
    "phone app": ("c5def5", "In the iPhone or Android app"),
    "private details removed": ("5319e7", "Had something private in it. Delete the issue to remove its history too"),
    "automatic fix": ("0e8a16", "Made by the issue automation"),
    "fix ready": ("0e8a16", "Has a pull request from the issue automation"),
    "fixed on main": ("006b75", "Merged, and not in a release yet"),
    "released": ("006b75", "In a release"),
    "try again": ("ededed", "The automation couldn't finish, and tries once more by itself"),
    "hold": ("000000", "The automation leaves this alone"),
    APP_FEEDBACK: ("c5def5", "Sent from inside the app, by someone who can't be answered here"),
}


# ---------------------------------------------------------------------------
# GitHub's side of a step
# ---------------------------------------------------------------------------
def env(name: str) -> str:
    return os.environ.get(name, "")


def output(**values: object) -> None:
    """Outputs for the jobs after this one. Each is one line, so none of them can add another."""
    lines = []
    for name, value in values.items():
        value = value if isinstance(value, str) else json.dumps(value)
        lines.append(f"{name}={value.replace(chr(13), ' ').replace(chr(10), ' ')}\n")
    if where := env("GITHUB_OUTPUT"):
        with open(where, "a", encoding="utf-8") as f:
            f.writelines(lines)
    else:
        sys.stdout.writelines(lines)


def note(*lines: str) -> None:
    """The run's own record, on its summary page. Anyone can read it, so it never holds the issue's text."""
    for line in lines:
        print(line, flush=True)
    if where := env("GITHUB_STEP_SUMMARY"):
        with open(where, "a", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n\n")


def run_url() -> str:
    return f"{env('GITHUB_SERVER_URL')}/{env('GITHUB_REPOSITORY')}/actions/runs/{env('GITHUB_RUN_ID')}"


def labels_of(issue: dict) -> set[str]:
    return {label["name"] for label in issue.get("labels", [])}


def ours(comment: dict) -> bool:
    """A comment this automation wrote. The mark alone is nothing: anyone can type it."""
    return who(comment) == replies.BOT and "<!-- syntropy-issues:" in (comment.get("body") or "")


def from_app(issue: dict) -> bool:
    """An issue feedback.py made. Nobody else's: only this repository's workflows write as this name, and only people with
    access here can add a label."""
    return who(issue) == replies.BOT and APP_FEEDBACK in labels_of(issue)


def make_labels(hub: GitHub, names: list[str]) -> None:
    for name in names:
        if name in LABELS:
            colour, meaning = LABELS[name]
            try:
                hub.call("POST", "labels", {"name": name, "color": colour, "description": meaning})
            except Problem:
                pass      # it's there already


def add_labels(hub: GitHub, number: int, names: list[str]) -> None:
    make_labels(hub, names)
    hub.label(number, *names)
    if "needs owner" in names:
        hub.assign(number, policy.OWNER)      # which is what makes GitHub tell the owner


# ---------------------------------------------------------------------------
# look
# ---------------------------------------------------------------------------
def look(event_name: str, event: dict, setting: str, hub: GitHub, now: datetime, run: int) -> dict:
    """What to do about an event: {"go": "read" | "private" | "no", ...}. Reads who did what from GitHub's own fields, and
    never from the text. `run` is this run's own number."""
    level = policy.level(setting)
    if event_name == "workflow_dispatch":      # the owner, or the daily follow-up trying again
        given = event.get("inputs") or {}
        dry = str(given.get("dry_run", "true")) != "false"
        number = int(given["issue"])
        if level == "off" and not dry:
            return {"go": "no", "why": "the automation is off"}
        issue = hub.issue(number)
        if "pull_request" in issue:
            return {"go": "no", "why": "that's a pull request"}
        if not dry and (issue["state"] != "open" or "hold" in labels_of(issue)):
            return {"go": "no", "why": "it's closed, or on hold"}
        sure, _ = text.private_details(f"{issue['title']}\n{issue.get('body') or ''}")
        if sure and who(issue) != policy.OWNER:
            return {"go": "private", "where": "issue", "what": sure, "number": number, "level": level, "dry": dry}
        return {"go": "read", "number": number, "level": level, "dry": dry, "digest": text.digest(issue["title"], issue.get("body") or ""),
                "fixes_left": (feedback_before(hub, issue, now) < policy.FEEDBACK_FIX_PER_DAY if from_app(issue) else
                               came_before(hub, issue, None, now, run)[0] < policy.FIX_PER_DAY)}

    if level == "off":
        return {"go": "no", "why": "the automation is off"}
    issue, sender = event["issue"], event["sender"]
    number, base = issue["number"], {"number": issue["number"], "level": level, "dry": False}
    if sender.get("type") == "Bot" or sender["login"].endswith("[bot]"):
        return {"go": "no", "why": "a bot did that"}

    comment = event.get("comment")
    written = (comment.get("body") or "") if comment else f"{issue['title']}\n{issue.get('body') or ''}"
    writer = who(comment or issue)
    if writer != policy.OWNER:
        sure, _ = text.private_details(written)
        if sure:
            return {"go": "private", "where": "comment" if comment else "issue", "what": sure, "comment": comment["id"] if comment else 0, **base}
    if "pull_request" in issue or issue["state"] != "open" or "hold" in labels_of(issue):
        return {"go": "no", "why": "it's a pull request, closed, or on hold"}
    if event["action"] == "edited":
        return {"go": "no", "why": "an edit is only checked for private details"}
    if comment and (writer != who(issue) or "needs info" not in labels_of(issue)):
        return {"go": "no", "why": "only an answer from whoever reported it, to something they were asked, is read"}

    if comment and sum(ours(c) for c in hub.comments(number)) >= policy.ANSWERS_PER_ISSUE:
        return {"go": "owner", "why": f"it's had {policy.ANSWERS_PER_ISSUE} automatic replies already", **base}
    everyones, theirs = came_before(hub, issue, comment, now, run)
    kind, most, most_theirs, fixes = (("comments", policy.COMMENTS_PER_DAY, policy.COMMENTS_PER_PERSON, policy.FIX_AFTER_ANSWER) if comment else
                                      ("issues", policy.READ_PER_DAY, policy.READ_PER_PERSON, policy.FIX_PER_DAY))
    if everyones >= most:
        return {"go": "owner", "why": f"{most} {kind} or more came in before it within a day", **base}
    if writer != policy.OWNER and theirs >= most_theirs:
        return {"go": "owner", "why": f"{most_theirs} {kind} or more came from one person before it within a day", **base}
    return {"go": "read", "digest": text.digest(issue["title"], issue.get("body") or ""), "fixes_left": everyones < fixes, **base}


def came_before(hub: GitHub, issue: dict, comment: dict | None, now: datetime, run: int) -> tuple[int, int]:
    """How many issues came in before this one in the last 24 hours, everyone's and its writer's own. For an answer, how many
    comments did, anywhere here, so that many old issues can't all be answered at once. Going by their numbers gives the same
    count to each of several that arrive together. More of them than can be listed counts as over any limit.

    A comment can be deleted by whoever wrote it, but each one started a run of this workflow, which only the owner can delete.
    So comments are counted both ways and the higher count is taken. (An issue can only be deleted by the owner.)"""
    path = "issues/comments?sort=created&direction=desc" if comment else "issues?state=all&sort=created&direction=desc"
    recent, whole = hub.lately(path, now - timedelta(days=1))
    if not whole:
        return 10**6, 10**6
    number, writer = ("id", who(comment)) if comment else ("number", who(issue))
    before = [i for i in recent if "pull_request" not in i and i[number] < (comment or issue)[number]
              and (i.get("user") or {}).get("type") != "Bot" and (not comment or who(i) != policy.OWNER)]
    everyones, theirs = len(before), sum(who(i) == writer for i in before)
    if not comment:
        return everyones, theirs
    runs, whole = hub.lately("actions/workflows/issues.yml/runs?event=issue_comment", now - timedelta(days=1))
    if not whole:
        return 10**6, 10**6
    by = [who({"user": r["actor"]}) for r in runs if r["id"] < run and (r["actor"] or {}).get("type") != "Bot" and not r["display_title"].endswith(", edited")]
    return max(everyones, sum(person != policy.OWNER for person in by)), max(theirs, by.count(writer))


def feedback_before(hub: GitHub, issue: dict, now: datetime) -> int:
    """How many issues made from feedback came before this one in the last 24 hours. They're counted apart from everyone
    else's, so neither kind can use up what the other has."""
    recent, whole = hub.lately("issues?state=all&sort=created&direction=desc", now - timedelta(days=1))
    return sum(from_app(i) and i["number"] < issue["number"] for i in recent) if whole else 10**6


# ---------------------------------------------------------------------------
# fetch and read
# ---------------------------------------------------------------------------
def fetch(hub: GitHub, number: int, digest: str, fixes_left: bool, now: datetime) -> dict:
    issue = hub.issue(number)
    title, body = issue["title"], issue.get("body") or ""
    if text.digest(title, body) != digest:
        raise SystemExit("::error::The issue changed after it was checked for private details. The edit is checked by its own run.")
    person, sent = who(issue), from_app(issue)
    # The writer of one that came from the app is this automation, and what it added is its own replies.
    added = [] if sent else [c.get("body") or "" for c in hub.comments(number) if who(c) == person][-3:]
    if any(text.private_details(c)[0] for c in added):
        raise SystemExit("::error::A comment has private details in it. Its own run takes it down.")
    everything = hub.issues(state="all", sort="created", direction="desc")
    waiting = [i for i in hub.call("GET", "pulls?state=open&per_page=100") if "automatic fix" in labels_of(i)]
    return {
        "number": number, "title": title, "body": body, "added": added,
        "alike": text.alike(title, [{"number": i["number"], "title": i["title"]} for i in everything if i["number"] != number]),
        "fixes_left": fixes_left, "waiting": len(waiting), "from_app": sent,
        "new_account": not sent and person != policy.OWNER and when(hub.person(person)["created_at"]) > now - timedelta(days=policy.NEW_ACCOUNT_DAYS)}


def material(issue: dict) -> tuple[str, set[str]]:
    """The issue as the reading stage gets it: cleaned, and between marker lines nobody could have written in advance."""
    title, found = text.clean(issue["title"])
    body, more = text.clean(issue["body"])
    added = [text.clean(a) for a in issue.get("added", [])]
    found |= more.union(*(f for _, f in added))
    _, maybe = text.private_details("\n".join([issue["title"], issue["body"], *issue.get("added", [])]))
    mark = f"ISSUE-{secrets.token_hex(12)}"
    parts = [f"The issue is between the two {mark} lines.", mark, f"Title: {title}", "", body]
    for a, _ in added:
        parts += ["", "Added later by the same person:", a]
    parts += [mark, "", "Earlier issues it might repeat (their titles are strangers' words too): "
              + json.dumps(issue.get("alike", []), ensure_ascii=False)]
    if found - {"picture"}:
        parts.append("Taken out before you saw it: " + ", ".join(sorted(found - {"picture"})) + ".")
    if maybe:
        parts.append("Look carefully at whether these are a real person's: " + ", ".join(maybe) + ".")
    return "\n".join(parts), found


def read(issue: dict, level: str, code: Path, ask=None) -> dict:
    """The whole reading: the form, and what the code says about it."""
    ask = ask or claude.run
    given, found = material(issue)
    whole = "\n".join([issue["title"], issue["body"], *issue.get("added", [])])
    steering = text.steering(whole) or bool(found & {"hidden characters", "hidden comment", "encoded text"})
    out = {"number": issue["number"], "state": "read", "level": level, "picture": "picture" in found, "steering": steering, "form": None, "finding": None,
           "fix": False, "not_fixed_because": [], "from_app": issue.get("from_app", False), "new_account": issue.get("new_account", False),
           # Which version was read, when all of it was (lead.py). A picture is the one thing that can be missing: most reports have one.
           "read": [] if found - {"picture"} else [text.digest(issue["title"], issue["body"]), text.digest(*issue.get("added", []))]}
    with claude.scratch() as empty:
        form = ask("read", given, Path(empty))
    if form["repeat_of"] not in {a["number"] for a in issue.get("alike", [])}:
        form["repeat_of"] = 0
    out["form"] = form
    if form["private_details"]:
        return {**out, "state": "private", "form": None, "advice": form["asks_for_medical_advice"] is True}      # its words may hold some of it
    if form["security_problem"]:
        return {**out, "state": "security", "form": None}
    if form["asks_for_medical_advice"]:
        return out
    if form["kind"] in ("bug", "question", "something-else") and form["product"] != "website" and not form["repeat_of"]:
        shown = {k: form[k] for k in ("kind", "product", "area", "title", "summary", "steps", "expected", "actual", "messages", "places",
                                      "version", "installed_as")}
        diagnosis = ask("diagnose", shown, code)
        if diagnosis["security_problem"]:
            return {**out, "state": "security", "form": None}
        out["finding"] = diagnosis
        out["not_fixed_because"] = why_not_fix(form, diagnosis, issue, level, steering)
        out["fix"] = not out["not_fixed_because"]
    return out


def why_not_fix(form: dict, found: dict, issue: dict, level: str, steering: bool) -> list[str]:
    """Why this one isn't fixed from here. Decided by code, from choices and file names: no sentence a model wrote counts."""
    why = []
    if not policy.reaches(level, "pull-request"):
        why.append("fixing is off")
    if form["tries_to_instruct_an_ai"]:
        why.append("it tells an AI what to do")
    if form["kind"] != "bug" or found["verdict"] != "bug" or found["sure"] == "low":
        why.append("no cause was found for certain")
    for area in dict.fromkeys((form["area"], found["area"])):
        if not policy.AREAS[area]:
            why.append(f"{area} is the owner's to change")
    for path in found["files"]:
        if reason := policy.owners_only(path):
            why.append(f"{path} is the owner's to change ({reason})")
    if not found["files"]:
        why.append("no files were named")
    if issue.get("new_account"):
        why.append(f"the account that reported it is under {policy.NEW_ACCOUNT_DAYS} days old")
    if not issue.get("fixes_left", True):
        why.append("enough came in before it within a day")
    most = policy.FEEDBACK_OPEN_FIXES if issue.get("from_app") else policy.OPEN_FIXES
    if issue.get("waiting", 0) >= most:
        why.append(f"{most} automatic fixes are waiting for the owner")
    return why


# ---------------------------------------------------------------------------
# answer
# ---------------------------------------------------------------------------
TAKEN_DOWN = "The text of this issue was removed because it may have included private details."
MOVED = "The details of this report were moved out of public view."


def take_down(hub: GitHub, looked: dict) -> None:
    number = int(looked["number"])
    # Whoever posts something private again and again doesn't get a page of replies out of it.
    told = sum(ours(c) and replies.MARK.format("private") in c["body"] for c in hub.comments(number)) >= policy.TAKE_DOWNS_TOLD
    if looked.get("where") == "comment":
        hub.delete_comment(looked["comment"])      # an edit would leave the old words in its history
        if not told:
            hub.comment(number, replies.private("comment", looked["what"]))
        return
    hub.edit(number, title="Private details removed", body=TAKEN_DOWN)
    if not told:
        hub.comment(number, replies.private("issue", looked["what"], advice=looked.get("advice", False)))
    add_labels(hub, number, ["private details removed", "needs owner"])
    note(f"The text of #{number} is down, but its history isn't. The owner removes both with `gh issue delete {number}`.")


def answer(hub: GitHub | None, result: dict | None, number: int, *, again: bool) -> str:
    """Says what was found, in one comment, and labels the issue. Returns the comment, for a dry run to show."""
    labels: list[str]
    if not result:      # Claude couldn't be reached, or a limit was hit. Nothing is said about that in public.
        body, labels = "", (["needs owner"] if again else ["try again"])
    elif result["state"] == "private":
        if hub:
            take_down(hub, {"where": "issue", "what": [], "number": number, "advice": result["advice"]})
        return replies.private("issue", [], advice=result["advice"])
    elif result["state"] == "security":
        body, labels = replies.security(), ["needs owner"]
        if hub:
            hub.edit(number, title="Moved to a private report", body=MOVED)
    elif result["form"]["repeat_of"]:
        body, labels = replies.repeat(result["form"]["repeat_of"]), ["duplicate"]
    else:
        body, labels = (replies.looked_into(result["finding"], will_try=result["fix"]) if result.get("from_app") else
                        replies.answer(result["form"], result["finding"], will_try=result["fix"], picture=result["picture"]))
        if result["form"]["tries_to_instruct_an_ai"]:
            labels = list(dict.fromkeys([*labels, "needs owner"]))
        elif "needs owner" in labels and lead.for_a_session(result):
            labels, body = [lead.LABEL if label == "needs owner" else label for label in labels], f"{body}\n{lead.write(result)}"
    if hub:
        if body:
            hub.comment(number, body)
        for old in ("needs info", "try again", lead.LABEL):
            if old not in labels:
                hub.unlabel(number, old)
        add_labels(hub, number, labels)
    note(f"Labels: {', '.join(labels) or 'none'}. Replied: {'yes' if body else 'no'}.")
    return body


# ---------------------------------------------------------------------------
# fix, check and review
# ---------------------------------------------------------------------------
def copy_of(checkout: Path, to: Path) -> Path:
    """The files of a checkout and nothing else: no .git, no remotes, nothing untracked."""
    to.mkdir(parents=True, exist_ok=True)
    archive = subprocess.run(["git", "archive", "--format=tar", "HEAD"], cwd=checkout, check=True, capture_output=True).stdout
    subprocess.run(["tar", "-x", "-C", str(to)], input=archive, check=True)
    return to


def reset(checkout: Path) -> None:
    guard.git(checkout, "reset", "--quiet", "--mixed", "HEAD")


def run_tests(folder: Path, *args: str) -> tuple[int, str]:
    """pytest in a folder, where it can reach neither the network nor anything outside. What it says is only as true as the
    code it ran, so nothing rests on it alone: GitHub's own checks run again on the pull request."""
    return shut_in(folder, "-m", "pytest", "-q", "-rfE", "--tb=short", "-p", "no:cacheprovider", *(["-n", "auto"] if args == ("tests",) else []), *args)


def run_lint(folder: Path) -> tuple[int, str]:
    return shut_in(folder, "-m", "ruff", "check", "--no-cache", "app", "tests")


def shut_in(folder: Path, *python: str) -> tuple[int, str]:
    if env("GITHUB_ACTIONS") == "true":
        call = ["bash", str(ROOT / "scripts/issues/sandbox.sh"), "tests", str(folder), "2400", "/opt/issues/venv/bin/python", *python]
    else:
        call = [*local_sandbox(folder), env("ISSUES_PYTHON") or sys.executable, *python]
    clean = {k: v for k, v in os.environ.items() if k in ("PATH", "HOME", "LANG", "TMPDIR")}
    try:
        done = subprocess.run(call, cwd=folder, env=clean, capture_output=True, timeout=2500)
    except subprocess.TimeoutExpired:
        return 124, "The tests took too long."
    return done.returncode, done.stdout.decode("utf-8", "replace")[-60_000:]


def failures(said: str) -> set[str]:
    """The tests pytest's summary names as failed, without what's in a parametrized one's brackets."""
    return set(re.findall(r"^(?:FAILED|ERROR) (tests/[\w./-]+(?:::\w+)*)", said, re.M))


def suite_passes(fixed: Path, before: Path, test) -> bool:
    """Whether everything passes with a fix that passed without it. A few tests look for a network or a home folder that
    the sandbox doesn't have, so a failure counts only when the same test passes without the fix, and fails twice."""
    code, said = test(fixed, "tests")
    if code != 1:
        return code == 0
    new = failures(said) - failures(test(before, "tests")[1])
    return bool(failures(said)) and (not new or test(fixed, *sorted(new))[0] == 0)


def local_sandbox(folder: Path) -> list[str]:
    """On a Mac, for a try by hand: no network but this computer's own, and writes only to the copy and temporary files."""
    if sys.platform != "darwin":
        raise SystemExit("Trying a fix by hand runs what it wrote, and there's no sandbox for that here. Use a Mac, or the workflow.")
    folder = folder.resolve()
    home = Path.home()
    profile = f"""(version 1)(allow default)
        (deny network*)(allow network* (local ip "localhost:*"))(allow network* (remote ip "localhost:*"))(allow network* (remote unix-socket))
        (deny file-write*)(allow file-write* (subpath "{folder}") (subpath "/private/tmp") (subpath "/private/var/folders") (subpath "/dev"))
        (deny file-read* (subpath "{home}/.ssh") (subpath "{home}/.claude") (subpath "{home}/.aws") (subpath "{home}/.config")
          (subpath "{home}/Library/Keychains") (subpath "{home}/Library/Application Support") (subpath "{home}/Documents")
          (subpath "{home}/Desktop") (subpath "{home}/Downloads"))"""
    return ["/usr/bin/sandbox-exec", "-p", profile]


GAVE_UP, TESTS = "it was given up", "its tests didn't pass"


def fix(result: dict, checkout: Path, work: Path, ask=None, test=None, lint=None) -> tuple[dict | None, bytes, list[str]]:
    """Tries a fix in a copy, and tries again with what the tests said. Returns its form, the patch, and why there's none."""
    ask, test, lint = ask or claude.run, test or run_tests, lint or run_lint
    copy, tested = copy_of(checkout, work), work.with_name(work.name + "-tested")
    base = {k: result["finding"][k] for k in ("cause", "files", "plan", "area")} | {"problem": result["form"]["summary"], "steps": result["form"]["steps"]}
    said, why = None, ["it wasn't tried"]
    for attempt in range(policy.FIX_ATTEMPTS):
        given = base if attempt == 0 else {**base, "your_last_try": why, "note": "Your last change is still in the files."}
        said = ask("fix", given, copy)
        if not said["done"]:
            return said, b"", [f"{GAVE_UP}: {said['not_done_because']}"]
        reset(checkout)
        odd = guard.stage_folder(checkout, copy)
        seen = guard.look(checkout)
        if stops := odd + seen.stops:
            return said, b"", stops      # not another try: what it did there is a reason to stop, not to argue
        tests = [p for p in seen.paths if p.startswith("tests/")]
        if not tests:
            why = ["There's no test. Add one that fails without the fix."]
            continue
        shutil.rmtree(tested, ignore_errors=True)
        shutil.copytree(copy, tested, symlinks=True)      # so that nothing the tests leave behind gets into the fix
        for name, (code, tail) in (("ruff", lint(tested)), ("pytest", test(tested, *tests))):
            if code:
                why = [f"{name} ended with {code}:", tail[-5000:]]
                break
        else:
            return said, guard.patch(checkout), []
    return said, b"", [TESTS]


def check(checkout: Path, work: Path, patch: bytes, test=None) -> dict:
    """Whether everything passes with the fix, and whether its tests fail without it."""
    test = test or run_tests
    guard.stage_patch(checkout, patch)
    seen = guard.look(checkout)
    if seen.stops:
        raise SystemExit("::error::The patch isn't one that can go on: " + "; ".join(seen.stops))
    fixed, before = copy_of(checkout, work / "fixed"), copy_of(checkout, work / "before")
    tests = [p for p in seen.paths if p.startswith("tests/")]
    for path in seen.paths:
        content = guard.git(checkout, "show", f":{path}")
        for folder in (fixed, before) if path in tests else (fixed,):
            (folder / path).parent.mkdir(parents=True, exist_ok=True)
            (folder / path).write_bytes(content)
    # 1 is a failing test. 2 to 5 are pytest not running it, which proves nothing.
    proved = bool(tests) and test(before, *tests)[0] == 1 and test(fixed, *tests)[0] == 0
    return {"passed": suite_passes(fixed, before, test), "proved": proved}


def review(result: dict, said: dict, patch: bytes, code: Path, ask=None) -> dict:
    given = {"fault": {"problem": result["form"]["summary"], "cause": result["finding"]["cause"]},
             "what_its_writer_says": {k: said[k] for k in ("title", "explanation", "changelog")},
             "change": patch.decode("utf-8", "replace")}
    seen = (ask or claude.run)("review", given, code)
    if seen["verdict"] == "approve" and not all(seen[c] for c in results.CHECKS):
        seen["verdict"] = "owner"
    return seen


# ---------------------------------------------------------------------------
# propose
# ---------------------------------------------------------------------------
def went_in(hub: GitHub) -> int:
    """How many of the latest fixes from here the owner merged just as they were proposed, back to the last one they changed or closed."""
    count = 0
    for listed in hub.call("GET", "pulls?state=closed&sort=created&direction=desc&per_page=100"):
        if "automatic fix" not in labels_of(listed) or not listed["head"]["ref"].startswith("fix/issue-"):
            continue
        pull = hub.call("GET", f"pulls/{listed['number']}")
        if not pull["merged_at"] or pull["commits"] != 1:
            break
        # GitHub makes and signs the automation's commits itself. One that was changed by hand and pushed over it isn't that one.
        if (hub.call("GET", f"commits/{pull['head']['sha']}")["committer"] or {}).get("login") != "web-flow":
            break
        count += (pull["merged_by"] or {}).get("login") == policy.OWNER
        if count == policy.PROVEN:
            break
    return count


def with_changelog(changelog: str, entry: str, number: int) -> str:
    """The changelog with a line under Unreleased, which is added when it isn't there."""
    entry = f"- {entry.rstrip('.')}. (#{number})\n"
    if m := re.search(r"^## Unreleased\n+", changelog, re.M):
        after = re.search(r"^## ", changelog[m.end():], re.M)
        end = m.end() + (after.start() if after else len(changelog[m.end():]))
        return changelog[:end].rstrip("\n") + "\n" + ("" if changelog[m.end():end].strip() else "\n") + entry + "\n" + changelog[end:]
    first = re.search(r"^## ", changelog, re.M)
    return changelog[:first.start()] + f"## Unreleased\n\n{entry}\n" + changelog[first.start():]


_WORDS = {"fixes_what_the_summary_says": "It fixes what was reported", "changes_nothing_else": "It changes nothing else",
          "keeps_every_protection": "Every protection stays as strong", "tests_would_fail_without_it": "Its tests would catch this again",
          "shows_the_same_medical_facts": "Records show the same facts"}


def description(number: int, result: dict, said: dict, checked: dict, seen: dict, look_: guard.Look, waits: list[str]) -> str:
    """The pull request's own text."""
    def yes(value: bool) -> str:
        return "yes" if value else "**no**"
    return "\n".join([
        f"Fixes #{number}", "",
        f"Made automatically from {'feedback sent in the app' if result.get('from_app') else 'a public report'}. The report was written by a stranger, and the "
        "change by an AI.", "",
        "## What was wrong", "", result["finding"]["cause"], "",
        "## What this changes", "", said["explanation"], "", *(f"- `{path}`" for path in look_.paths), "",
        "## What was checked", "", "| | |", "|---|---|",
        f"| Its tests fail without the fix | {yes(checked['proved'])} |", f"| The whole suite passes on Linux | {yes(checked['passed'])} |",
        *(f"| {words}, says a second model | {yes(seen[name])} |" for name, words in _WORDS.items()), "",
        *(["The second model's concerns:", "", *(f"- {c}" for c in seen["concerns"]), ""] if seen["concerns"] else []),
        *(["## Why it waits for you", "", *(f"- {w}" for w in waits), ""] if waits else
          ["It's small, only about how a page looks, and merges by itself once the required checks pass.", ""]),
        f"[The run that made it]({run_url()}). To stop these: `gh variable set ISSUE_AUTOMATION --body off`.",
    ])


_COMMIT = "mutation($input: CreateCommitOnBranchInput!) { createCommitOnBranch(input: $input) { commit { oid } } }"
_AUTO_MERGE = "mutation($id: ID!) { enablePullRequestAutoMerge(input: {pullRequestId: $id, mergeMethod: SQUASH}) { clientMutationId } }"


def propose(hub: GitHub, writer: GitHub | None, checkout: Path, result: dict, said: dict | None, patch: bytes, checked: dict | None,
            seen: dict | None, level: str, gave_up: bool = False) -> tuple[str, str]:
    """Opens the pull request, through GitHub's API and from what's in the index, so nothing of the patch is ever run where
    the token is. `hub` may write to issues, `writer` to the repository. Without them it only says what it would do. `gave_up` is that
    no fix was found or its tests didn't pass, and not that a check or the second model wouldn't have it."""
    number = int(result["number"])
    problem = ""
    looked = guard.Look()
    if not (said and patch and checked and seen):
        problem = "there's no fix that held up"
    else:
        guard.stage_patch(checkout, patch)
        looked = guard.look(checkout)
        if looked.stops:
            problem = "; ".join(looked.stops)
        elif seen["verdict"] == "reject":
            problem = "the second model turned it down"
        elif not checked["passed"]:
            problem, gave_up = "the tests don't all pass", seen["verdict"] == "approve" and not looked.notes
    issue = hub.issue(number) if writer else {"state": "open", "labels": []}
    if issue["state"] != "open" or "hold" in labels_of(issue):
        note("The issue was closed or put on hold meanwhile, so nothing was proposed.")
        return "", ""
    if problem:
        note(f"No pull request: {problem}.")
        if writer:
            found = gave_up and lead.for_a_session(result)      # the rest is the owner's: whoever looks next wouldn't know what was wrong with it
            hub.comment(number, replies.fix_not_made() + (f"\n{lead.write(result)}" if found else ""))
            add_labels(hub, number, [lead.LABEL if found else "needs owner"])
        return "", replies.fix_not_made()

    # Nobody stands behind what's sent from the app, not even with an account, so a fix for it waits at every level.
    notes = [*looked.notes, *(["it came from the app, with no account behind it"] if result.get("from_app") else [])]
    waits = policy.may_be_merged(current=level, paths=looked.paths, lines=looked.lines, notes=notes, proved=checked["proved"],
                                 tests_passed=checked["passed"], approved=seen["verdict"] == "approve", suspicious=result["steering"],
                                 went_in=went_in(writer) if writer and policy.reaches(level, "merge") else 0)
    body = description(number, result, said, checked, seen, looked, waits)
    note(f"{len(looked.paths)} files, {looked.lines} lines. " + ("Waits for the owner: " + "; ".join(waits) if waits else "Merges by itself."))
    if not writer:
        return body, replies.fix_ready(0, merges_itself=not waits)

    base = guard.git(checkout, "rev-parse", "HEAD").decode().strip()
    branch = f"fix/issue-{number}-{env('GITHUB_RUN_ID')}"
    files = [{"path": p, "contents": base64.b64encode(guard.git(checkout, "show", f":{p}")).decode()} for p in looked.paths]
    changelog = with_changelog(guard.git(checkout, "show", "HEAD:CHANGELOG.md").decode(), said["changelog"], number)
    files.append({"path": "CHANGELOG.md", "contents": base64.b64encode(changelog.encode()).decode()})
    writer.call("POST", "git/refs", {"ref": f"refs/heads/{branch}", "sha": base})
    writer.graphql(_COMMIT, input={
        "branch": {"repositoryNameWithOwner": writer.repository, "branchName": branch}, "expectedHeadOid": base,
        "message": {"headline": said["title"], "body": f"{said['explanation']}\n\nFixes #{number}\n\nCo-Authored-By: Claude <noreply@anthropic.com>"},
        "fileChanges": {"additions": files}})
    pull = writer.call("POST", "pulls", {"title": said["title"], "head": branch, "base": "main", "body": body})
    add_labels(writer, pull["number"], ["automatic fix"])
    if waits:
        writer.call("POST", f"pulls/{pull['number']}/requested_reviewers", {"reviewers": [policy.OWNER]})
    else:
        writer.graphql(_AUTO_MERGE, id=pull["node_id"])
    hub.comment(number, replies.fix_ready(pull["number"], merges_itself=not waits))
    add_labels(hub, number, ["fix ready"])
    return body, replies.fix_ready(pull["number"], merges_itself=not waits)


# ---------------------------------------------------------------------------
# The commands
# ---------------------------------------------------------------------------
def _record(result: dict) -> None:
    """The decisions of a reading, without its words."""
    form, found = result["form"], result["finding"]
    rows = [("Outcome", result["state"]), ("Tries to steer an AI", "yes" if result["steering"] or (form and form["tries_to_instruct_an_ai"]) else "no")]
    if form:
        rows += [("Kind", form["kind"]), ("About", f"{form['product']}, {form['area']}")]
    if found:
        rows += [("Verdict", f"{found['verdict']} (sure: {found['sure']})"), ("Fix it", "yes" if result["fix"] else "no: " + "; ".join(result["not_fixed_because"]))]
    note(f"### Issue #{result['number']}", "", "| | |", "|---|---|", *(f"| {a} | {b} |" for a, b in rows))


def _load(name: str) -> dict | None:
    return json.loads(env(name)) if env(name).strip() else None


def _reading() -> dict | None:
    """The reading from an earlier job, its forms checked again."""
    result = _load("RESULT")
    for field, stage in (("form", "read"), ("finding", "diagnose")):
        if result and result[field]:
            result[field] = results.checked(stage, {k: v for k, v in result[field].items() if k != "_cost"})
    return result


def _carried() -> tuple[dict | None, bytes]:
    """The fix from an earlier job, its form checked again."""
    folder = Path(OUT)
    if not (folder / "fix.json").is_file():
        return None, b""
    said = json.loads((folder / "fix.json").read_text(encoding="utf-8"))
    said.pop("_cost", None)
    return results.checked("fix", said), (folder / "fix.patch").read_bytes()


def _failed(problem: claude.Failed) -> int:
    """Claude being out of reach or over a limit isn't a fault in here, so the run stays green: the next job sees that
    there's no result, and the issue's label says what happens next. A key that's refused, or part of one in an answer, is
    another matter."""
    red = isinstance(problem, claude.GaveAway | claude.Locked)
    print(f"::{'error' if red else 'warning'}::{problem}", flush=True)
    return int(red)


def main(args: list[str]) -> int:
    step, *rest = args or [""]
    now = datetime.now(UTC)
    hub = GitHub(env("GITHUB_REPOSITORY"))
    dry = env("DRY") == "true"
    level = "pull-request" if dry and not policy.reaches(env("LEVEL"), "pull-request") else policy.level(env("LEVEL"))      # a dry run shows a fix too

    if step == "look":
        event = json.loads(Path(env("GITHUB_EVENT_PATH")).read_text(encoding="utf-8"))
        out = look(env("GITHUB_EVENT_NAME"), event, env("ISSUE_AUTOMATION"), hub, now, int(env("GITHUB_RUN_ID")))
        note(f"Go: {out['go']}." + (f" Because {out['why']}." if out.get("why") else ""))
        output(**{"what": [], "where": "issue", "comment": 0, "digest": "", "number": 0, "level": "off", "dry": False, "fixes_left": False, **out})
    elif step == "take-down":
        looked = {"number": env("NUMBER"), "where": env("WHERE"), "comment": env("COMMENT"), "what": json.loads(env("WHAT"))}
        if dry:
            note("Dry run: something private would be taken down.")
        else:
            take_down(hub, looked)
    elif step == "owner":
        add_labels(hub, int(env("NUMBER")), ["needs owner"])
    elif step == "fetch":
        Path(rest[0]).write_text(json.dumps(fetch(hub, int(env("NUMBER")), env("DIGEST"), env("FIXES_LEFT") == "true", now)), encoding="utf-8")
    elif step == "read":
        issue = json.loads(Path(rest[0]).read_text(encoding="utf-8"))
        code = copy_of(ROOT, Path(rest[1]))
        try:
            result = read(issue, level, code)
        except claude.Failed as problem:
            return _failed(problem)
        _record(result)
        output(result=result, fix=result["fix"])
    elif step == "answer":
        body = answer(None if dry else hub, _reading(), int(env("NUMBER")), again=env("GITHUB_EVENT_NAME") == "workflow_dispatch")
        if dry:
            note("### The reply it would post", "", body or "(none)")
    elif step == "fix":
        try:
            said, patch, why = fix(_reading(), ROOT, Path(rest[0]))
        except claude.Failed as problem:
            return _failed(problem)
        if why:
            note("No fix: " + why[0][:300])
        else:
            Path(OUT).mkdir(exist_ok=True)
            Path(OUT, "fix.patch").write_bytes(patch)
            Path(OUT, "fix.json").write_text(json.dumps(said), encoding="utf-8")
        output(made=not why, gave_up=bool(why) and (why == [TESTS] or why[0].startswith(GAVE_UP)))
    elif step == "check":
        done = check(ROOT, Path(rest[0]), _carried()[1])
        note(f"With the fix, the tests {'pass' if done['passed'] else 'fail'}. Its own tests {'fail' if done['proved'] else 'do not clearly fail'} without it.")
        output(checked=done)
    elif step == "review":
        said, patch = _carried()
        try:
            seen = review(_reading(), said, patch, copy_of(ROOT, Path(rest[0])))
        except claude.Failed as problem:
            return _failed(problem)
        note(f"Second model: {seen['verdict']}.")
        output(review=seen)
    elif step == "propose":
        said, patch = _carried()
        writer = None if dry else GitHub(env("GITHUB_REPOSITORY"), env("WRITER_TOKEN"))
        body, reply = propose(hub, writer, ROOT, _reading(), said, patch, _load("CHECKED"), _load("REVIEW"), level, env("GAVE_UP") == "true")
        if dry:
            note("### The pull request it would open", "", body or "(none)", "", "### And its reply", "", reply or "(none)")
    elif step == "try":
        return try_out(rest)
    else:
        print(__doc__)
        return 2
    return 0


def try_out(args: list[str]) -> int:
    """Real readings of issues from files, on this computer. Nothing is sent to GitHub."""
    options = argparse.ArgumentParser(prog="desk try")
    options.add_argument("--fix", action="store_true")
    options.add_argument("--at", default="HEAD")
    options.add_argument("files", nargs="+")
    given = options.parse_args(args)
    with tempfile.TemporaryDirectory(prefix="issues-") as folder:
        checkout = Path(folder).resolve() / "checkout"
        at = guard.git(ROOT, "rev-parse", "--verify", given.at + "^{commit}").decode().strip()
        guard.git(ROOT, "clone", "--quiet", "--shared", "--no-checkout", str(ROOT), str(checkout))
        guard.git(checkout, "checkout", "--quiet", "--detach", at)
        code = copy_of(checkout, checkout.with_name("code"))
        for name in given.files:
            issue = {"number": 0, "added": [], "alike": [], **json.loads(Path(name).read_text(encoding="utf-8"))}
            print(f"\n{'=' * 100}\n{Path(name).stem}")
            sure, _ = text.private_details(f"{issue['title']}\n{issue['body']}")
            if sure:
                print(f"Taken down before any model saw it: {', '.join(sure)}\n\n{replies.private('issue', sure)}")
                continue
            try:
                result = read(issue, "pull-request", code)
            except claude.Failed as problem:
                print(f"No result: {problem}")
                continue
            _record(result)
            print(answer(None, result, issue["number"], again=False) or "(no reply)")
            if given.fix and result["fix"]:
                try_fix(result, checkout, Path(tempfile.mkdtemp(dir=checkout.parent)))
    return 0


def try_fix(result: dict, checkout: Path, work: Path) -> None:
    try:
        said, patch, why = fix(result, checkout, work / "code")
        reset(checkout)
        if why:
            return print("No fix: " + "\n".join(why))
        print(patch.decode("utf-8", "replace"))
        checked = check(checkout, work, patch)
        reset(checkout)
        print(f"Tests with the fix: {'pass' if checked['passed'] else 'FAIL'}. Its own fail without it: {checked['proved']}.")
        seen = review(result, said, patch, copy_of(checkout, work / "before-review"))
    except claude.Failed as problem:
        return print(f"No fix: {problem}")
    said.pop("_cost", None)
    print("\n".join(["", said["title"], "", *propose(GitHub(""), None, checkout, result, said, patch, checked, seen, "merge")]))
    reset(checkout)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
