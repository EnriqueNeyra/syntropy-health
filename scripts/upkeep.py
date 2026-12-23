"""What's stuck, and whose it is. Read only: it asks GitHub and prints, and changes nothing.

    python -m scripts.upkeep [OWNER/REPOSITORY ...]        (this one, when none is named)

Whoever keeps the project going, a person or a scheduled session, starts from this list and does nothing that isn't on it.
"session" is work anyone trusted with the project can finish. "owner" needs the owner, for the reason it gives, and says so
when it's new: since yesterday, so a daily look at this tells them of it once. A pull request that waits for the owner's yes
has the label "needs owner".
"""
from __future__ import annotations

import base64
import json
import re
import subprocess
import sys
import tomllib
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime, timedelta
from urllib.parse import quote

from scripts import land, phones, release, rollout
from scripts.issues import followup
from scripts.issues.github import GitHub, Problem, when, who
from scripts.issues.policy import OWNER
from scripts.land import state, waits_for

HERE = "EnriqueNeyra/syntropy-health"
SETTLED = timedelta(hours=3)        # before this, whoever started something is probably still at it
UNRELEASED = timedelta(days=3)      # finished work goes out within a day (scripts/release.py), so after this something's in the way
NEW = timedelta(hours=24) + SETTLED
PATIENCE = timedelta(days=14)       # a pull request that waits for something in another repository is left alone this long
YOUNG = timedelta(days=5)           # a bad version of a package is usually caught within days (.github/dependabot.yml waits as long)
# What stops working on a day that's known. (what, the day, how many days before to say so, who renews it)
RUNS_OUT = [
    ("the Mac app's Developer ID certificate", date(2027, 2, 1), 45, "owner"),
    ("the iPhone app's development certificate", date(2027, 9, 29), 45, "owner"),
]


def plain(text: str, most: int = 70) -> str:
    """A title anyone may have written, as one short line that can't pass for part of the report."""
    return repr(re.sub(r"[^\w .,:/()'-]", "", text)[:most])


def only_versions(files: list[dict], old: str, new: str, now: datetime) -> str:
    """Why a dependency update needs a person, or "" when all it does is move versions that are old enough. Judged from what it
    changes: its description is the packages' own words. `old` and `new` are uv.lock before and after."""
    for file in files:
        if file["filename"] == "uv.lock":
            continue
        # The pins of actions and images: the same names, with other digests. (A big change comes without its lines.)
        if not re.fullmatch(r"\.github/workflows/[\w.-]+\.yml|Dockerfile", file["filename"]) or not file.get("patch"):
            return f"it changes {plain(file['filename'])}"
        lines: Counter = Counter()
        for line in file["patch"].splitlines():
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


def pulls(found: list[dict], now: datetime) -> list[tuple[str, str]]:
    """Each has GitHub's own fields, and `checks`, `needs_a_person` and `waits_for` from `look`."""
    out = []
    for pull in found:
        if now - when(pull["updated_at"]) < SETTLED:
            continue
        by, labels, how = who(pull), {n["name"] for n in pull["labels"]}, pull["checks"]
        name = f"{'(new) ' if now - when(pull['updated_at']) < NEW else ''}pull request {pull['number']} {plain(pull['title'])}"
        if "automatic fix" in labels:
            out.append(("owner", f"{name}: a fix for someone's issue, for the owner to merge or close"))
        elif by not in (OWNER, "dependabot[bot]", "github-actions[bot]") and not re.fullmatch(r"release-[\d.]+", pull["head"]["ref"]) or pull["head"]["repo"] != pull["base"]["repo"]:
            out.append(("owner", f"{name}: from {plain(by)}, outside the project. Its code hasn't been trusted by anyone"))
        elif "needs owner" in labels:
            out.append(("owner", f"{name}: waits for the owner's yes, and its description says to what"))
        elif pull["needs_a_person"]:
            out.append(("owner", f"{name}: {pull['needs_a_person']}"))
        elif pull["mergeable_state"] == "dirty":
            out.append(("session", f"{name}: conflicts with main"))
        elif how == "failed":
            out.append(("session", f"{name}: a check failed"))
        elif pull["draft"]:
            if (idle := now - when(pull["updated_at"])) > timedelta(days=2):
                out.append(("session", f"{name}: a draft nobody has touched for {idle.days} days"))
        elif how == "passed" and (waits := pull.get("waits_for")):      # its turn comes, and until then there's nothing to do
            if now - when(pull["updated_at"]) > PATIENCE or any("can't read" in w for w in waits):
                out.append(("session", f"{name}: it needs {'; '.join(waits)}"))
        elif how == "passed":
            out.append(("session", f"{name}: passed and isn't merged"))
        else:
            out.append(("session", f"{name}: its checks are {how}, for over {SETTLED.seconds // 3600} hours"))
    return out


def workflows(listed: list[dict], runs: list[dict]) -> list[tuple[str, str]]:
    """Each workflow's last finished run on main, and any that GitHub has stopped, as it does after 60 quiet days."""
    out = [("session", f"the workflow {plain(w['name'])} is switched off ({w['state']})") for w in listed if w["state"] == "disabled_inactivity"]
    last: dict[int, dict] = {}
    for run in runs:      # newest first
        if run["status"] == "completed" and run["conclusion"] not in ("cancelled", "skipped") and run["event"] in ("push", "schedule"):
            last.setdefault(run["workflow_id"], run)
    # A release that someone stopped or hurried by hand, when that didn't work and wasn't done again.
    by_hand: dict[str, dict] = {}
    for run in runs:
        if run["event"] == "workflow_dispatch" and run["status"] == "completed" and re.match(r"Rollout (hold|now) ", run.get("display_title") or ""):
            by_hand.setdefault(run["display_title"], run)
    out += [("session", f"{plain(title)} was started by hand and didn't finish: {r['html_url']}. Run it again") for title, r in by_hand.items()
            if r["conclusion"] != "success" and not (r["conclusion"] == "cancelled" and title.startswith("Rollout now "))]
    return out + [("session", f"{plain(r['name'])} fails on main: {r['html_url']}") for r in last.values() if r["conclusion"] != "success"]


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


def handed_over(hub: GitHub) -> list[tuple[str, str]]:
    """Faults that people reported to the server's repository and that are in the phone apps (scripts/issues/followup.py)."""
    def git(*args: str) -> str:
        done = subprocess.run(["git", "-C", str(land.ROOT), *args], capture_output=True, text=True)
        return "" if done.returncode else done.stdout
    if not git("ls-remote", "origin", f"refs/heads/{followup.HANDOVER}"):
        return []
    git("fetch", "-q", "origin", f"+refs/heads/{followup.HANDOVER}:refs/remotes/origin/{followup.HANDOVER}")
    listed = json.loads(git("show", f"origin/{followup.HANDOVER}:{followup.LISTED}") or "[]")
    taken = {int(n) for pull in hub.call("GET", "pulls?state=all&sort=updated&direction=desc&per_page=100") if pull["state"] == "open" or pull["merged_at"]
             for n in re.findall(rf"^Fixes: {re.escape(HERE)}#(\d+)", (pull["body"] or "").replace("\r", ""), re.M)}
    return [("session", f"issue {int(i['issue'])} of the server's repository is in the phone apps: {plain(i['found'], 300)}") for i in listed if i["issue"] not in taken]


def unsent(hub: GitHub, main: str, now: datetime) -> list[tuple[str, str]]:
    """Finished work on the iPhone app that nobody has sent to the App Store. That takes the owner's Mac, so it's the owner who hears."""
    sent = max((t["name"] for t in hub.call("GET", "tags?per_page=100") if re.fullmatch(r"iphone-\d+(\.\d+)+", t["name"])), key=lambda t: phones.number(t.removeprefix("iphone-")), default="")
    if not sent:
        return []
    since = when(hub.call("GET", f"commits/{sent}")["commit"]["committer"]["date"]) + timedelta(seconds=1)
    waiting = hub.call("GET", f"commits?sha={quote(main)}&path=ios&since={since:%Y-%m-%dT%H:%M:%SZ}&per_page=100")
    if not waiting or now - (oldest := min(when(c["commit"]["committer"]["date"]) for c in waiting)) < PATIENCE:
        return []
    new = "(new) " if now - oldest < PATIENCE + NEW else ""
    return [("owner", f"{new}{len(waiting)} finished changes to the iPhone app, the oldest from {oldest:%d %B}, aren't in the App Store: ask for a new version when it suits")]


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

    def text(path: str, ref: str) -> str:
        return base64.b64decode(hub.call("GET", f"contents/{path}?ref={quote(ref)}")["content"]).decode()

    listed = hub.call("GET", "actions/workflows?per_page=100")["workflows"]
    active = [f"actions/workflows/{w['id']}/runs?branch={quote(main)}&per_page=20" for w in listed if w["state"] == "active"]
    with ThreadPoolExecutor(6) as together:
        out = workflows(listed, [r for page in together.map(lambda path: hub.call("GET", path), active) for r in page["workflow_runs"]])
    found = []
    for number in [p["number"] for p in hub.call("GET", "pulls?state=open&per_page=50")]:
        pull = hub.call("GET", f"pulls/{number}")
        sha, needs = pull["head"]["sha"], ""
        pull["checks"], _ = state(hub, sha)
        if who(pull) == "dependabot[bot]":
            files = hub.call("GET", f"pulls/{number}/files?per_page=100")
            locks = (text("uv.lock", pull["base"]["sha"]), text("uv.lock", sha)) if any(f["filename"] == "uv.lock" for f in files) else ("", "")
            needs = only_versions(files, *locks, now)
        elif pull["head"]["ref"] == "directory-refresh" and not pull["auto_merge"]:
            needs = "its workflow left it for a person, because of what changed in where people sign in"
        found.append(pull | {"needs_a_person": needs, "waits_for": waits_for(pull["body"], hub)})
    out += pulls(found, now)
    out += [("owner", f"{'(new) ' if now - when(i['updated_at']) < NEW else ''}issue {i['number']} {plain(i['title'])}, from {plain(who(i))}, is waiting for the owner") for i in hub.issues(state="open", labels="needs owner")]
    if repository == f"{HERE}-mobile":
        out += handed_over(hub) + unsent(hub, main, now)
    if repository == f"{HERE}-site":
        out += site_behind(json.loads(text("follows.json", main)))
    if repository == HERE:
        out += releases(*rollout.look(hub), [t["name"] for t in hub.call("GET", "tags?per_page=30")], text("CHANGELOG.md", main), now)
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
