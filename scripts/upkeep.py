"""What's stuck, and whose it is. It asks GitHub and prints, and changes nothing.

    python -m scripts.upkeep [OWNER/REPOSITORY ...]        (this one, when none is named)

Whoever keeps the project going, a person or a scheduled session, starts from this list and does nothing that isn't on it. In the cloud
its last line is that a fault they come across on the way may be fixed too, under the rule in scripts/held.py.
"session" is work anyone trusted with the project can finish. "owner" needs the owner, for the reason it gives, and says so
when it's new: since yesterday, so a daily look at this tells them of it once. "nobody" only needs time. A pull request that
waits for the owner's yes has the label "needs owner".

Whoever reads this may be able to merge, so it holds no words of anyone outside the project: what they wrote is named by its
number and who they are. A fault someone reported is a place to start looking, from lists of our own (scripts/issues/lead.py), and the
fix is the project's own work, reviewed and tested like the rest. Nor does it send anyone to read what an update's own package says.

Run in the cloud, where the two daily checks are, it also starts daily-check.yml, which does nothing: when that last ran is how the
same list says on the owner's own computer that the checks have stopped.
"""
from __future__ import annotations

import base64
import json
import os
import re
import sys
import tomllib
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime, timedelta
from urllib.parse import quote

from scripts import held, land, phones, release, rollout
from scripts.issues import lead
from scripts.issues.followup import fixes, said_since
from scripts.issues.github import GitHub, Problem, when, who
from scripts.issues.policy import OWNER
from scripts.issues.replies import BOT, UNREAD
from scripts.land import state

HERE = "EnriqueNeyra/syntropy-health"
SETTLED = timedelta(hours=3)        # before this, whoever started something is probably still at it
UNRELEASED = timedelta(days=10)     # finished work goes out within a week (scripts/release.py), so after this something's in the way
NEW = timedelta(hours=24) + SETTLED
GIVEN_UP = timedelta(days=7)        # an update that hasn't passed by then won't by itself
ASKED_AGAIN = timedelta(days=3, hours=12)    # from Monday: by noon on Thursday, directory.yml has asked the vendors for the last time
YOUNG = timedelta(days=5)           # a bad version of a package is usually caught within days (.github/dependabot.yml waits as long)
# What the Issues workflow runs, only ever inside the sandbox that each run checks first. One that fails is on this list.
CLAUDE_CODE = {f"scripts/issues/claude-code/{name}" for name in ("package.json", "package-lock.json")}
PHONES = f"{HERE}-mobile"
MARK, MISSED = "daily-check.yml", timedelta(days=2)
# What stops working on a day that's known. (what, the day, how many days before to say so, who renews it)
AGAIN = (30, 14, 7, 3, 2, 1, 0)      # and how many days before it's said as new again: once isn't enough for something that stops
RUNS_OUT = [
    ("the Mac app's Developer ID certificate", date(2027, 2, 1), 45, "owner"),
    ("the iPhone app's development certificate", date(2027, 9, 29), 45, "owner"),
    ("the key that issues are read with (`claude setup-token`, into the issue-model environment)", date(2027, 12, 22), 21, "owner"),
]


def plain(text: str) -> str:
    """A title or a name, as one short line that can't pass for part of the report."""
    return repr(re.sub(r"[^\w .,:/()'-]", "", text)[:70])


def only_versions(files: list[dict], old: str, new: str, now: datetime) -> str:
    """Why a dependency update needs a person, or "" when all it does is move versions that are old enough. Judged from what it
    changes: its description is the packages' own words. `old` and `new` are uv.lock before and after."""
    for file in files:
        if file["filename"] == "uv.lock":
            continue
        if file["filename"] in CLAUDE_CODE and file.get("patch"):
            # The same lines, from the same places on npm, with other versions and hashes.
            moved: Counter = Counter()
            for line in file["patch"].split("\n"):      # and not splitlines(), which a \r would hide the rest of a line from
                if line[:1] in "+-" and line[1:].strip():
                    moved[re.sub(r'\b\d+\.\d+\.\d+(?=\.tgz"|")|(?<="sha512-)[\w+/]{86}==(?=")', "", line[1:])] += 1 if line[0] == "+" else -1
            if any(moved.values()):
                return f"it changes what's used in {plain(file['filename'])}, and not only the version"
            continue
        # The pins of actions and images: the same names, with other digests. (A big change comes without its lines.)
        if not re.fullmatch(r"\.github/workflows/[\w.-]+\.yml|docker/Dockerfile", file["filename"]) or not file.get("patch"):
            return f"it changes {plain(file['filename'])}"
        lines: Counter = Counter()
        for line in file["patch"].split("\n"):      # and not splitlines(), which a \r would hide the rest of a line from
            if line[:1] in "+-" and line[1:].strip():
                pinned, pins = re.subn(r"@(sha256:)?[0-9a-f]{40,64}( +# v[\w.]+)?$", "@", line[1:].rstrip())
                if not pins and not re.fullmatch(r"FROM \S+@sha256:[0-9a-f]{64} AS \w+", line[1:].rstrip()):
                    return f"it changes more than versions in {plain(file['filename'])}"
                lines[re.sub(r"@sha256:[0-9a-f]{64}", "@", pinned)] += 1 if line[0] == "+" else -1
        if any(lines.values()):
            return f"it changes what's used in {plain(file['filename'])}, and not only the version"
    before, after = ({p["name"]: p for p in tomllib.loads(lock)["package"]} for lock in (old, new)) if old != new else ({}, {})
    if added := set(after) - set(before):
        return f"it adds {plain(', '.join(sorted(added)))}"
    for name, package in after.items():
        if package == before[name]:
            continue
        made = [*package.get("wheels", []), *([package["sdist"]] if "sdist" in package else [])]
        if package["source"] != {"registry": "https://pypi.org/simple"} or not made or any(not f.get("url", "").startswith("https://files.pythonhosted.org/") for f in made):
            return f"{plain(name)} comes from somewhere other than PyPI"
        if any("upload-time" not in f or now - when(f["upload-time"]) < YOUNG for f in made):
            return f"{plain(name)} {plain(package['version'])} is under {YOUNG.days} days old, so it's an urgent fix or it can wait"
    return ""


def _text(hub: GitHub, path: str, ref: str) -> str:
    return base64.b64decode(hub.call("GET", f"contents/{path}?ref={quote(ref)}")["content"]).decode()


def _pins(files: list[dict]) -> set[str]:
    """What changed files use from now on: the actions and images, each with its digest, and the hashes of npm's packages."""
    return {pin for f in files for line in (f.get("patch") or "").split("\n") if line.startswith("+")
            for pin in re.findall(r"\S+@(?:sha256:)?[0-9a-f]{40,64}\b|sha512-[\w+/]{86}==", line)}


def proposed(hub: GitHub, pull: dict, files: list[dict]) -> datetime:
    """Since when a pull request has had the very digests it has now. A rebase makes a new commit of the same ones, and the pull
    request can also get others under the same name, so neither its commit's date nor its own says it. Every commit it had
    started runs, which GitHub dates: it's the first of one that has them all."""
    runs = hub.call("GET", f"actions/runs?event=pull_request&branch={quote(pull['head']['ref'], safe='')}&per_page=100")["workflow_runs"]
    brings, seen = _pins(files), set()
    for run in sorted(runs, key=lambda r: r["created_at"]):
        if run["head_sha"] in seen or (run["head_repository"] or {}).get("id") != pull["head"]["repo"]["id"]:
            continue
        seen.add(run["head_sha"])
        try:
            if brings and brings <= _pins(hub.call("GET", f"commits/{run['head_sha']}")["files"]):
                return when(run["created_at"])
        except Problem:
            continue      # GitHub doesn't have that one any more
    return when(hub.call("GET", f"commits/{pull['head']['sha']}")["commit"]["committer"]["date"])


def not_yet(hub: GitHub, pull: dict, now: datetime) -> tuple[str, str]:
    """Who has to do something before this one is merged although it passed, "owner" or "nobody", and why. Or two times nothing."""
    if who(pull) == "dependabot[bot]":
        files = hub.call("GET", f"pulls/{pull['number']}/files?per_page=100")
        locks = [_text(hub, "uv.lock", pull[side]["sha"]) for side in ("base", "head")] if any(f["filename"] == "uv.lock" for f in files) else ("", "")
        if why := only_versions(files, *locks, now):
            return "owner", why
        # PyPI says when each file was uploaded. For the rest there's only what its makers say, so its days are counted from when
        # it was proposed here.
        if any(f["filename"] != "uv.lock" for f in files) and now - (since := proposed(hub, pull, files)) < YOUNG:
            return "nobody", f"what it brings was first proposed on {since:%d %B}, and is merged once that's {YOUNG.days} days ago"
    if pull["head"]["ref"] == "directory-refresh" and not pull["auto_merge"]:
        opened = when(pull["created_at"])
        if now < opened.replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=opened.weekday()) + ASKED_AGAIN:
            return "nobody", "something in it couldn't be confirmed with the vendor yet, and its workflow asks again each day until Thursday"
        return "owner", "its workflow left it for a person, for the reason in its description: what changed in where people sign in, or a list that couldn't be read"
    if held.by_itself(hub, pull):
        if why := held.why(hub.repository, pull, hub.call("GET", f"pulls/{pull['number']}/files?per_page=100")):
            return "owner", why
    return "", ""


def waiting_since(pull: dict, closed: list[dict]) -> datetime:
    """Since when a dependency update hasn't gone in. Dependabot closes its pull request for a newer one every week or so, and what
    doesn't pass then starts again as a new one: so it's from the first in an unbroken row. `closed` is newest first."""
    def about(p: dict) -> str:      # dependabot/uv/python-ef958cd1d8, without which versions they are
        return re.sub(r"-[\w.]+$", "", p["head"]["ref"])
    since = when(pull["created_at"])
    for before in closed:
        if who(before) != "dependabot[bot]" or about(before) != about(pull) or when(before["created_at"]) >= since:
            continue
        if before["merged_at"] or since - when(before["closed_at"]) > timedelta(days=1):
            break
        since = when(before["created_at"])
    return since


def pulls(found: list[dict], now: datetime) -> list[tuple[str, str]]:
    """Each has GitHub's own fields, and `checks`, `not_yet` and for a dependency update `since` from `look`."""
    out = []
    for pull in found:
        if now - when(pull["updated_at"]) < SETTLED:
            continue
        by, labels, how = who(pull), {n["name"] for n in pull["labels"]}, pull["checks"]
        name = f"{'(new) ' if now - when(pull['updated_at']) < NEW else ''}pull request {pull['number']}"
        if "automatic fix" in labels:      # and its title is made from their words
            out.append(("owner", f"{name}: a fix for someone's issue, for the owner to merge or close"))
            continue
        if by not in (OWNER, "dependabot[bot]", "github-actions[bot]") and not re.fullmatch(r"release-[\d.]+|directory-refresh", pull["head"]["ref"]) or pull["head"]["repo"] != pull["base"]["repo"]:
            out.append(("owner", f"{name}: from {plain(by)}, outside the project. Its code hasn't been trusted by anyone"))
            continue
        name = f"{name} {plain(pull['title'])}"
        if "needs owner" in labels:
            out.append(("owner", f"{name}: waits for the owner's yes, and its description says to what"))
        elif by == "dependabot[bot]" and how == "failed":
            # Its log is what the new version's own code printed, and its description is its makers' words: nothing to work from.
            waited, name = now - pull["since"], name.removeprefix("(new) ")
            out.append(("nobody", f"{name}: a check failed, so it waits for the next version") if waited < GIVEN_UP else
                       ("owner", f"{'(new) ' if waited < GIVEN_UP + NEW else ''}{name}: this update hasn't passed since {pull['since']:%d %B}. Wait, or have the app changed for it"))
        elif pull["not_yet"][0] == "owner" and not (by == OWNER and pull["head"]["ref"] != "directory-refresh" and (how != "passed" or pull["draft"] or pull["mergeable_state"] == "dirty")):
            # Our own work is finished first, and theirs to say yes to once it passed.
            out.append(("owner", f"{name}: {pull['not_yet'][1]}"))
        elif pull["mergeable_state"] == "dirty":
            out.append(("session", f"{name}: conflicts with main"))
        elif how == "failed":
            out.append(("session", f"{name}: a check failed"))
        elif pull["draft"]:
            if (idle := now - when(pull["updated_at"])) > timedelta(days=2):
                out.append(("session", f"{name}: a draft nobody has touched for {idle.days} days. Leave it if its description says what it waits for"))
        elif how == "passed":
            whose, why = pull["not_yet"]
            out.append((whose, f"{name.removeprefix('(new) ')}: {why}") if whose else ("session", f"{name}: passed and isn't merged"))
        else:
            out.append(("session", f"{name}: its checks are {how}, for over {SETTLED.seconds // 3600} hours"))
    return out


def ran_out_of_time(hub: GitHub, run: dict) -> bool:
    """GitHub calls a run cancelled when a job of it reached its time limit, as when someone stopped it. Only its notes tell."""
    jobs = hub.call("GET", f"actions/runs/{run['id']}/jobs?per_page=100")["jobs"]
    return any(j["conclusion"] == "timed_out" or j["conclusion"] == "cancelled" and any(
        "exceeded the maximum execution time" in (n["message"] or "") for n in hub.call("GET", f"check-runs/{j['id']}/annotations?per_page=50")) for j in jobs)


OTHER_JOB = re.compile(r"(?:Rollout|Trial|Go back) ")      # what's started by hand under these names isn't the scheduled run done again


def with_timeouts(hub: GitHub, runs: list[dict]) -> list[dict]:
    """One workflow's runs, newest first, where those since the last that finished and that ran out of time say so."""
    out = [dict(r) for r in runs]
    for run in out:
        if run["status"] != "completed" or run["conclusion"] == "skipped" or run["event"] == "workflow_dispatch" and OTHER_JOB.match(run.get("display_title") or ""):
            continue
        if run["conclusion"] != "cancelled":
            break
        if ran_out_of_time(hub, run):
            run["conclusion"] = "timed_out"
            break
    return out


def workflows(listed: list[dict], runs: list[dict]) -> list[tuple[str, str]]:
    """Each workflow's last finished run on main, and any that GitHub has stopped, as it does after 60 quiet days."""
    out = [("session", f"the workflow {plain(w['name'])} is switched off ({w['state']})") for w in listed if w["state"] == "disabled_inactivity"]
    last: dict[int, dict] = {}
    by_hand_last: dict[int, str] = {}
    for run in runs:      # newest first
        if run["status"] != "completed" or run["conclusion"] in ("cancelled", "skipped"):
            continue
        # A weekly run that failed and was done again by hand is over with, if the last one by hand passed.
        again = run["event"] == "workflow_dispatch" and not OTHER_JOB.match(run.get("display_title") or "")
        if run["event"] in ("push", "schedule") or again and by_hand_last.setdefault(run["workflow_id"], run["conclusion"]) == "success":
            last.setdefault(run["workflow_id"], run)
    # A release that someone stopped or hurried by hand, when that didn't work and wasn't done again.
    by_hand: dict[str, dict] = {}
    for run in runs:
        if run["event"] == "workflow_dispatch" and run["status"] == "completed" and re.match(r"Rollout (hold|now) \S", run.get("display_title") or ""):
            by_hand.setdefault(run["display_title"], run)
    out += [("session", f"{plain(title)} was started by hand and didn't finish: {r['html_url']}. Run it again") for title, r in by_hand.items()
            if r["conclusion"] != "success" and not (r["conclusion"] == "cancelled" and title.startswith("Rollout now "))]
    return out + [("session", f"{plain(r['name'])} {'ran out of time' if r['conclusion'] == 'timed_out' else 'fails'} on main: {r['html_url']}") for r in last.values() if r["conclusion"] != "success"]


def issues(found: list[dict], now: datetime) -> list[tuple[str, str]]:
    return [("owner", f"{'(new) ' if now - when(i['updated_at']) < NEW else ''}issue {i['number']}{' ' + plain(i['title']) if who(i) == OWNER else ''}, from {plain(who(i))}, is waiting for the owner")
            for i in found]


def answers_unread(found: list[tuple[dict, list[dict]]], now: datetime) -> list[tuple[str, str]]:
    """What people wrote under a fault that was fixed since: that it's still there, or something about security. Only the owner reads it,
    and it's off the list once they wrote back, or after two weeks."""
    out = []
    for issue, comments in found:
        owners_last = max((c["created_at"] for c in comments if who(c) == OWNER), default="")
        if said_since(comments) or any(who(c) == BOT and UNREAD in (c.get("body") or "") and c["created_at"] > owners_last for c in comments):
            out.append(("owner", f"{'(new) ' if now - when(issue['updated_at']) < NEW else ''}issue {issue['number']}, from {plain(who(issue))}, was fixed, and has something in it that hasn't been read"))
    return out


def leads(found: list[tuple[dict, list[dict]]], open_pulls: list[dict], now: datetime, gone: set[int] = frozenset(), phones_: bool = False, turned_down: set[int] = frozenset()) -> list[tuple[str, str]]:
    """Faults to find, the oldest first and one at a time: each is a day's work, and anyone can report twenty. `found` has each
    issue and its comments, which only plain code reads. `gone` has those whose fix was merged and that nobody was told about yet. For the phone apps
    that's the owner's to say (`phones_`): what's merged there isn't what people have until a store lets it through."""
    under_way = {fixes(p) for p in open_pulls}
    out: list[tuple[str, str]] = []
    for issue, comments in sorted(found, key=lambda pair: pair[0]["number"]):
        number = issue["number"]
        if {n["name"] for n in issue["labels"]} & {"hold", "needs owner"} or now - when(issue["updated_at"]) < SETTLED:
            continue
        if lead.unread(issue, comments):
            out.append(("owner", f"{'(new) ' if now - when(issue['updated_at']) < NEW else ''}issue {number}, from {plain(who(issue))}, has something in it that hasn't been read"))
            continue
        if number in gone and phones_:
            out.append(("owner", f"issue {number}: a fix is merged in the phone apps. Whoever reported it isn't told by itself: say so there once a version has it, and take off the label \"{lead.LABEL}\""))
        if number in under_way or number in gone:
            continue
        if number in turned_down:
            out.append(("owner", f"issue {number}: its fix was closed without merging, so it isn't tried again by itself. Put the label \"needs owner\" on it, or take off \"{lead.LABEL}\" and put it back to have it tried again"))
            continue
        start = lead.read(comments)
        if any(whose == "session" for whose, _ in out):
            out.append(("nobody", f"issue {number} waits for the one before it"))
            continue
        where = "; ".join(", ".join(start[k]) for k in ("area", "vendors", "errors", "files") if start.get(k)) or "no one part of the app"
        if start.get("functions"):
            where += f"; in {', '.join(start['functions'])}"
        other = "Another fault, unless it's what makes those functions go wrong, isn't this one: say so in your report and leave it. " if start.get("functions") else ""
        where += ", in the iPhone or Android app" if phones_ else ""
        out.append(("session", f"issue {number} {'in ' + HERE + ' ' if phones_ else ''}reports a fault. Where to start: {where}. That's all there is to go by, and it may be wrong: "
                               f"don't open the issue. Find the cause in the code and, for a sign-in, at the vendor's own server without "
                               f"signing in, and fix that on a branch named issue-{number}. {other}"
                               f"Don't write that it fixes or closes the issue, which GitHub would then close. Its title is told to whoever "
                               f"reported it, so say there what was wrong. What touches the files kept for the owner waits for them (scripts/held.py). "
                               f"If you find nothing, or only another fault: python3 -m scripts.issues.lead {number} nothing"))
    return out


def gone_in(hub: GitHub, waiting: list[dict], theirs: GitHub | None = None, merged_: bool = True) -> set[int]:
    """Those whose own fix was merged after they were last given out. Whoever reported it is told a few times a day (followup.py), or
    never while the automation is off, and it isn't work again meanwhile. `theirs` is where the issues are, when the fixes are merged somewhere else.
    With `merged_` off, those whose last fix was closed without merging instead."""
    if not waiting:
        return set()
    merged: dict[int, str] = {}
    for pull in hub.call("GET", "pulls?state=closed&sort=updated&direction=desc&per_page=100"):
        ended = pull["merged_at"] if merged_ else None if pull["merged_at"] else pull["closed_at"]
        if ended and pull["base"]["ref"] == "main" and (number := fixes(pull)):
            merged[number] = max(merged.get(number, ""), ended)
    def asked(number: int) -> str:      # noqa: E306
        return max((e["created_at"] for e in (theirs or hub).events(number) if e["event"] == "labeled" and e["label"]["name"] == lead.LABEL), default="")
    return {i["number"] for i in waiting if i["number"] in merged and asked(i["number"]) < merged[i["number"]]}


def issues_unread(failed: list[dict], now: datetime) -> list[tuple[str, str]]:
    """Every comment starts a run, so a green one says nothing about the red one before it. Red is a refused key above all."""
    lately = [r for r in failed if now - when(r["created_at"]) < NEW]
    return [("session", f"handling issues failed {len(lately)} times since yesterday, last in {lately[0]['html_url']}")] if lately else []


def releases(found: list[dict], runs: list[dict], latest: str, tags: list[str], changelog: str, now: datetime) -> list[tuple[str, str]]:
    out = []
    on_trial = rollout.newest(found, trial=True)
    due, why, look_at_it = rollout.decide(found, runs, latest, now)
    if look_at_it:
        out.append(("session", why))
    elif on_trial and why != "Nothing is on trial.":
        at = when(on_trial["published_at"])
        out.append(("session", f"{on_trial['tag_name']} is held back: the next one has to put right what was wrong" if rollout.held(on_trial) else
                    f"{on_trial['tag_name']} should have been offered by now: {why}" if due and now - at > rollout.WAIT + timedelta(hours=6) else
                    f"{on_trial['tag_name']} is on trial, for you to try: {why}"))
    known = [r for r in found if rollout.number(r["tag_name"])]
    newest = max(known, key=lambda r: rollout.number(r["tag_name"]), default=None)
    tag = max((t for t in tags if rollout.number(t)), key=rollout.number, default=None)
    if tag and (not newest or rollout.number(tag) > rollout.number(newest["tag_name"])):
        out.append(("session", f"{tag} is tagged and has no release, so its Release run is still going or broke"))
    elif newest and now - when(newest["published_at"]) > UNRELEASED and release.unreleased(changelog) and not release.on_hold(changelog):
        out.append(("session", f"what's under Unreleased in the changelog has waited since {newest['tag_name']}, {(now - when(newest['published_at'])).days} days"))
    return out


def store(apps: dict) -> list[tuple[str, str]]:
    """The server is tested against the phone apps people have (tests/test_phone_apps.py), once they're on its list."""
    try:
        said = phones.unlisted(apps, phones.in_the_app_store()[0])
    except (OSError, ValueError, KeyError, IndexError) as broke:
        return [("session", f"couldn't ask the App Store which version people get: {plain(str(broke))}")]
    return [("session", said)] if said else []


def runs_out(today: date) -> list[tuple[str, str]]:
    out = []
    for what, day, early, whose in RUNS_OUT:
        if (left := (day - today).days) <= early:
            when_ = f"runs out on {day:%d %B %Y}, in {left} days" if left > 1 else f"runs out on {day:%d %B %Y}" if left >= 0 else f"ran out on {day:%d %B %Y}"
            out.append((whose, f"{'(new) ' if left in (early, *AGAIN) or left < 0 else ''}{what} {when_}"))
    return out


def on_testflight(hub: GitHub, now: datetime) -> list[tuple[str, str]]:
    """An iPhone version that's there for the owner to try, and that people don't have yet. As new when it's uploaded, and weekly.
    Only what GitHub uploaded (testflight.yml) is known here, and not a build that a Mac sent itself."""
    runs = hub.call("GET", "actions/workflows/testflight.yml/runs?branch=main&status=success&per_page=1")["workflow_runs"]
    if not runs:
        return []
    found = set(re.findall(r"\bMARKETING_VERSION = (\d+(?:\.\d+){1,2});", _text(hub, "ios/SyntropyHealth.xcodeproj/project.pbxproj", runs[0]["head_sha"])))
    if len(found) != 1:
        return [("session", "couldn't tell which iPhone version is on TestFlight")]
    try:
        out = phones.in_the_app_store()[0]
    except (OSError, ValueError, KeyError, IndexError):
        return []      # store() says so
    if phones.number(version := found.pop()) <= phones.number(out):
        return []
    since = when(runs[0]["updated_at"])
    sent = hub.call("GET", "actions/workflows/appstore.yml/runs?branch=main&status=success&per_page=20")["workflow_runs"]
    if any(r["display_title"] == "App Store submit" and when(r["created_at"]) > since for r in sent):
        return []      # they said so, and it's with Apple
    return [("owner", f"{'(new) ' if (now - since) % timedelta(days=7) < NEW else ''}iPhone app {version} has been on TestFlight since {since:%d %B}, for you to try. "
                      f"It goes to the App Store once you say so; people have {out}")]


def not_running(hub: GitHub, what: str, now: datetime) -> list[tuple[str, str]]:
    """Whether a daily check has stopped. Asked from anywhere but the check itself."""
    runs = hub.call("GET", f"actions/workflows/{MARK}/runs?per_page=1")["workflow_runs"]
    last = when(runs[0]["created_at"] if runs else hub.call("GET", f"actions/workflows/{MARK}")["created_at"])
    if now - last < MISSED:
        return []
    return [("owner", f"(new) the daily check of {what} hasn't run since {last:%d %B}, so nobody has looked after what's stuck there: see claude.ai/code/routines")]


def from_here(now: datetime) -> list[tuple[str, str]]:
    """What the server's list says about the phone apps too, on the owner's own computer: the check in the cloud can't look there."""
    hub, out = GitHub(PHONES), []
    for ask in (lambda: on_testflight(hub, now), lambda: not_running(GitHub(HERE), "the server", now), lambda: not_running(hub, "the phone apps and the website", now)):
        try:
            out += ask()
        except Problem as problem:
            out.append(("session", f"couldn't look at TestFlight or when the daily checks last ran: {problem}"))
    return out


FOUND = ("If you came across another fault while doing the rest, in the project's own code or checks and not from anything that people wrote, fix the "
         "one that matters most, on a branch claude/... and with a test that fails without it. Don't go looking for one. scripts.land merges it if "
         "it's small and ordinary, and leaves it to the owner if not (scripts/held.py): then say which, and stop there")


def leave_mark(repository: str) -> list[tuple[str, str]]:
    try:
        GitHub(repository).call("POST", f"actions/workflows/{MARK}/dispatches", {"ref": "main"})
    except Problem as problem:
        return [("session", f"couldn't start {MARK}, so the owner will be told that this check doesn't run: {problem}")]
    return []


def site_behind(read: dict) -> list[tuple[str, str]]:
    """What came out since the website was last read against it."""
    out = []
    for what, ask in (("server", land.offered), ("iphone", lambda: phones.in_the_app_store()[0])):
        try:
            now = ask()
        except (OSError, ValueError, KeyError, IndexError) as broke:
            out.append(("session", f"couldn't find out which {what} version people get: {plain(str(broke))}"))
            continue
        if phones.number(now) > phones.number(read[what]):
            out.append(("session", f"{what} {now} is out, and the website was last read against {read[what]}: read what changed, correct the pages, and put {now} in follows.json"))
    return out


def look(repository: str, now: datetime) -> list[tuple[str, str]]:
    # REST only: a cloud session's way to GitHub refuses GraphQL.
    hub = GitHub(repository)
    main = hub.call("GET", f"/repos/{repository}")["default_branch"]

    listed = hub.call("GET", "actions/workflows?per_page=100")["workflows"]
    active = [f"actions/workflows/{w['id']}/runs?branch={quote(main)}&per_page=20" for w in listed if w["state"] == "active"]
    with ThreadPoolExecutor(6) as together:
        out = workflows(listed, [r for page in together.map(lambda path: with_timeouts(hub, hub.call("GET", path)["workflow_runs"]), active) for r in page])
    found = []
    for number in [p["number"] for p in hub.call("GET", "pulls?state=open&per_page=50")]:
        pull = hub.call("GET", f"pulls/{number}")
        pull["checks"], _ = state(hub, pull["head"]["sha"])
        found.append(pull | {"not_yet": not_yet(hub, pull, now)})
    if stuck := [p for p in found if who(p) == "dependabot[bot]" and p["checks"] == "failed"]:
        closed = hub.call("GET", "pulls?state=closed&sort=created&direction=desc&per_page=100")
        for pull in stuck:
            pull["since"] = waiting_since(pull, closed)
    out += pulls(found, now)
    out += issues(hub.issues(state="open", labels="needs owner"), now)
    if repository in (HERE, PHONES):
        # People report what's wrong in the phone apps in the server's repository, the public one. Each check gets those it can fix.
        reports = GitHub(HERE) if repository == PHONES else hub
        waiting = [i for i in reports.issues(state="open", labels=lead.LABEL) if ("phone app" in {n["name"] for n in i["labels"]}) == (repository == PHONES)]
        out += leads([(i, reports.comments(i["number"])) for i in waiting], found, now, gone_in(hub, waiting, reports), repository == PHONES, gone_in(hub, waiting, reports, merged_=False))
    since = (now - timedelta(days=14)).strftime("%Y-%m-%dT%H:%M:%SZ")
    fixed = {i["number"]: i for label in ("fixed on main", "released") for i in hub.issues(state="all", labels=label, since=since) if "needs owner" not in {n["name"] for n in i["labels"]}}
    out += answers_unread([(i, hub.comments(n)) for n, i in fixed.items()], now)
    if repository == f"{HERE}-site":
        out += site_behind(json.loads(_text(hub, "follows.json", main)))
    if repository == HERE:
        out += releases(*rollout.look(hub), [t["name"] for t in hub.call("GET", "tags?per_page=30")], _text(hub, "CHANGELOG.md", main), now)
        out += issues_unread(hub.call("GET", "actions/workflows/issues.yml/runs?status=failure&per_page=20")["workflow_runs"], now)
        out += store(json.loads(phones.LIST.read_text()))
        out += runs_out(now.date())
    return out


def main(args: list[str]) -> int:
    now, broken, work, cloud = datetime.now(UTC), False, False, os.environ.get("CLAUDE_CODE_REMOTE") == "true"
    for repository in args or [HERE]:
        print(f"{repository}:")
        try:
            found = look(repository, now)
        except Problem as problem:      # said, since a report that couldn't look isn't a quiet day
            print(f"  session  couldn't look: {problem}")
            broken = True
            continue
        if cloud and repository in (HERE, PHONES):
            found += leave_mark(repository)
        elif repository == HERE:
            found += from_here(now)
        work = work or any(whose == "session" for whose, _ in found)
        for whose, what in sorted(found, reverse=True) or [("", "nothing is stuck")]:
            print(f"  {whose:8} {what}")
    if cloud and work:
        print(f"  session  {FOUND}")
    return int(broken)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
