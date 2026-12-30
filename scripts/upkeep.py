"""What's stuck, and whose it is. Read only: it asks GitHub and prints, and changes nothing.

    python -m scripts.upkeep [OWNER/REPOSITORY ...]        (this one, when none is named)

Whoever keeps the project going, a person or a scheduled session, starts from this list and does nothing that isn't on it.
"session" is work anyone trusted with the project can finish. "owner" needs the owner, for the reason it gives, and says so
when it's new: since yesterday, so a daily look at this tells them of it once. "nobody" only needs time. A pull request that
waits for the owner's yes has the label "needs owner".

Whoever reads this may be able to merge, so it holds no words of anyone outside the project: what they wrote is named by its
number and who they are. A fault someone reported is a place to start looking, from lists of our own (scripts/issues/lead.py), and the
fix is the project's own work, reviewed and tested like the rest. Nor does it send anyone to read what an update's own package says.
"""
from __future__ import annotations

import base64
import json
import re
import sys
import tomllib
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime, timedelta
from urllib.parse import quote

from scripts import land, phones, release, rollout
from scripts.issues import lead
from scripts.issues.followup import fixes
from scripts.issues.github import GitHub, Problem, when, who
from scripts.issues.policy import OWNER
from scripts.land import state

HERE = "EnriqueNeyra/syntropy-health"
SETTLED = timedelta(hours=3)        # before this, whoever started something is probably still at it
UNRELEASED = timedelta(days=10)     # finished work goes out within a week (scripts/release.py), so after this something's in the way
NEW = timedelta(hours=24) + SETTLED
GIVEN_UP = timedelta(days=7)        # an update that hasn't passed by then won't by itself
YOUNG = timedelta(days=5)           # a bad version of a package is usually caught within days (.github/dependabot.yml waits as long)
# What the Issues workflow runs, only ever inside the sandbox that each run checks first. One that fails is on this list.
CLAUDE_CODE = {f"scripts/issues/claude-code/{name}" for name in ("package.json", "package-lock.json")}
# What stops working on a day that's known. (what, the day, how many days before to say so, who renews it)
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
        return "owner", "its workflow left it for a person, because of what changed in where people sign in"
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
        elif pull["not_yet"][0] == "owner":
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


def workflows(listed: list[dict], runs: list[dict]) -> list[tuple[str, str]]:
    """Each workflow's last finished run on main, and any that GitHub has stopped, as it does after 60 quiet days."""
    out = [("session", f"the workflow {plain(w['name'])} is switched off ({w['state']})") for w in listed if w["state"] == "disabled_inactivity"]
    last: dict[int, dict] = {}
    by_hand_last: dict[int, str] = {}
    for run in runs:      # newest first
        if run["status"] != "completed" or run["conclusion"] in ("cancelled", "skipped"):
            continue
        # A weekly run that failed and was done again by hand is over with, if the last one by hand passed. Not Rollout: what's
        # started by hand there is another job.
        again = run["event"] == "workflow_dispatch" and not re.match(r"(Rollout|Trial) ", run.get("display_title") or "")
        if run["event"] in ("push", "schedule") or again and by_hand_last.setdefault(run["workflow_id"], run["conclusion"]) == "success":
            last.setdefault(run["workflow_id"], run)
    # A release that someone stopped or hurried by hand, when that didn't work and wasn't done again.
    by_hand: dict[str, dict] = {}
    for run in runs:
        if run["event"] == "workflow_dispatch" and run["status"] == "completed" and re.match(r"Rollout (hold|now) \S", run.get("display_title") or ""):
            by_hand.setdefault(run["display_title"], run)
    out += [("session", f"{plain(title)} was started by hand and didn't finish: {r['html_url']}. Run it again") for title, r in by_hand.items()
            if r["conclusion"] != "success" and not (r["conclusion"] == "cancelled" and title.startswith("Rollout now "))]
    return out + [("session", f"{plain(r['name'])} fails on main: {r['html_url']}") for r in last.values() if r["conclusion"] != "success"]


def issues(found: list[dict], now: datetime) -> list[tuple[str, str]]:
    return [("owner", f"{'(new) ' if now - when(i['updated_at']) < NEW else ''}issue {i['number']}{' ' + plain(i['title']) if who(i) == OWNER else ''}, from {plain(who(i))}, is waiting for the owner")
            for i in found]


def leads(found: list[tuple[dict, list[dict]]], open_pulls: list[dict], now: datetime) -> list[tuple[str, str]]:
    """Faults to find, the oldest first and one at a time: each is a day's work, and anyone can report twenty. `found` has each
    issue and its comments, which only plain code reads."""
    under_way = {fixes(p) for p in open_pulls}
    out: list[tuple[str, str]] = []
    for issue, comments in sorted(found, key=lambda pair: pair[0]["number"]):
        number = issue["number"]
        if number in under_way or {n["name"] for n in issue["labels"]} & {"hold", "needs owner"} or now - when(issue["updated_at"]) < SETTLED:
            continue
        if lead.unread(issue, comments):
            out.append(("owner", f"{'(new) ' if now - when(issue['updated_at']) < NEW else ''}issue {number}, from {plain(who(issue))}, has something in it that hasn't been read"))
            continue
        start = lead.read(comments)
        if any(whose == "session" for whose, _ in out):
            out.append(("nobody", f"issue {number} waits for the one before it"))
            continue
        where = "; ".join(", ".join(start[k]) for k in ("area", "vendors", "errors", "files") if start.get(k)) or "no one part of the app"
        out.append(("session", f"issue {number} reports a fault. Where to start: {where}. That's all there is to go by, and it may be wrong: "
                               f"don't open the issue. Find the cause in the code and, for a sign-in, at the vendor's own server without "
                               f"signing in, and fix that on a branch named issue-{number}. Its title is told to whoever reported it, so say there what was wrong. "
                               f"What touches the files kept for the owner waits for them (scripts/held.py). "
                               f"If there's nothing to find: python3 -m scripts.issues.lead {number} nothing"))
    return out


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
        out = workflows(listed, [r for page in together.map(lambda path: hub.call("GET", path), active) for r in page["workflow_runs"]])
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
    out += leads([(i, hub.comments(i["number"])) for i in hub.issues(state="open", labels=lead.LABEL)], found, now)
    if repository == f"{HERE}-site":
        out += site_behind(json.loads(_text(hub, "follows.json", main)))
    if repository == HERE:
        out += releases(*rollout.look(hub), [t["name"] for t in hub.call("GET", "tags?per_page=30")], _text(hub, "CHANGELOG.md", main), now)
        out += issues_unread(hub.call("GET", "actions/workflows/issues.yml/runs?status=failure&per_page=20")["workflow_runs"], now)
        out += store(json.loads(phones.LIST.read_text()))
        out += [(whose, f"{'(new) ' if day - now.date() == timedelta(days=early) else ''}{what} runs out on {day:%d %B %Y}") for what, day, early, whose in RUNS_OUT if day - now.date() <= timedelta(days=early)]
    return out


def main(args: list[str]) -> int:
    now, broken = datetime.now(UTC), False
    for repository in args or [HERE]:
        print(f"{repository}:")
        try:
            found = look(repository, now)
        except Problem as problem:      # said, since a report that couldn't look isn't a quiet day
            print(f"  session  couldn't look: {problem}")
            broken = True
            continue
        for whose, what in sorted(found, reverse=True) or [("", "nothing is stuck")]:
            print(f"  {whose:8} {what}")
    return int(broken)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
