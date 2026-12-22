"""A release is on trial before everyone is offered it (scripts/rollout.py), and an upgrade that loses or changes a record fails (scripts/upgrade_trial.py)."""
from __future__ import annotations

import copy
import json
import os
import re
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
import yaml

from scripts import rollout, upgrade_trial, upkeep
from scripts.issues.github import Problem

ROOT = Path(__file__).resolve().parents[1]
NOW = datetime(2026, 12, 23, 12, tzinfo=UTC)


def _release(tag, *, hours=30, trial=False, name=None, draft=False):
    return {"id": int(tag.replace("v", "").replace(".", "")) if tag[1:2].isdigit() else 1, "tag_name": tag, "name": name or tag, "draft": draft,
            "prerelease": trial, "published_at": (NOW - timedelta(hours=hours)).strftime("%Y-%m-%dT%H:%M:%SZ")}


def _run(tag, conclusion="success", *, branch="main", status="completed"):
    return {"display_title": f"Trial {tag}", "head_branch": branch, "status": status, "conclusion": conclusion, "html_url": "https://x/1"}


OLD, NEW = _release("v1.9.9", hours=300), _release("v1.10.0", trial=True)


@pytest.mark.parametrize("releases, runs, hurry, due, look", [
    ([NEW, OLD], [_run("v1.10.0")], "", "v1.10.0", False),
    ([OLD], [], "", "", False),
    ([NEW, OLD], [], "", "", True),                                                      # it should have been tried by now
    ([_release("v1.10.0", trial=True, hours=1), OLD], [], "", "", False),
    ([NEW, OLD], [_run("v1.10.0", None, status="in_progress")], "", "", True),
    ([NEW, OLD], [_run("v1.10.0", "failure")], "", "", True),
    ([NEW, OLD], [_run("v1.10.0", "failure"), _run("v1.10.0")], "", "", True),           # the newest trial counts
    ([NEW, OLD], [_run("v1.10.0"), _run("v1.10.0", "failure")], "", "v1.10.0", False),
    ([NEW, OLD], [_run("v1.10.0", branch="mine")], "", "", True),                        # a branch's workflow says what it likes
    ([NEW, OLD], [_run("v1.9.9")], "", "", True),
    ([_release("v1.10.0", trial=True, hours=2), OLD], [_run("v1.10.0")], "", "", False),
    ([_release("v1.10.0", trial=True, hours=2), OLD], [_run("v1.10.0")], "v1.10.0", "v1.10.0", False),
    ([_release("v1.10.0", trial=True, hours=2), OLD], [_run("v1.10.0", "failure")], "v1.10.0", "", True),
    ([_release("v1.10.0", trial=True, name="v1.10.0 (held back)"), OLD], [_run("v1.10.0")], "", "", False),
    ([_release("v1.10.0", trial=True, name="v1.10.0 (held back)"), OLD], [_run("v1.10.0")], "v1.10.0", "", True),
    ([_release("v1.9.8", trial=True), OLD], [_run("v1.9.8")], "", "", False),            # everyone's past it
    ([_release("v1.10.1", trial=True, hours=1), NEW, OLD], [_run("v1.10.0")], "", "", False),      # a newer one took its place
    ([_release("nightly", trial=True), OLD], [], "", "", False),
])
def test_when_a_release_is_offered_to_everyone(releases, runs, hurry, due, look):
    got, why, look_at_it = rollout.decide(releases, runs, NOW, hurry=hurry)
    assert (got, look_at_it) == (due, look), why


class _Hub:
    def __init__(self, releases):
        self.releases, self.repository = {r["id"]: copy.deepcopy(r) for r in releases}, "x/y"
        self.latest = "v1.9.9"

    def call(self, method, path, body=None):
        release = self.releases[int(path.split("/")[1])]
        if body.get("make_latest") == "true":
            assert not release["prerelease"], "GitHub refuses this"
            self.latest = release["tag_name"]
        release |= {k: v for k, v in body.items() if k != "make_latest"}
        if release["prerelease"] and self.latest == release["tag_name"]:
            self.latest = None
        return release


def test_a_release_goes_out_and_can_be_taken_back():
    hub = _Hub([NEW, OLD])
    rollout.make_latest(hub, hub.releases[1100])
    assert hub.latest == "v1.10.0" and rollout.before(list(hub.releases.values()), "v1.10.0") == "v1.9.9"
    rollout.hold(hub, list(hub.releases.values()), "v1.10.0")
    assert hub.latest == "v1.9.9" and rollout.held(hub.releases[1100])
    assert rollout.decide(list(hub.releases.values()), [_run("v1.10.0")], NOW)[0] == ""
    # Held again, and one that nobody was offered: the latest stays.
    rollout.hold(hub, list(hub.releases.values()), "v1.10.0")
    assert hub.latest == "v1.9.9" and hub.releases[1100]["name"] == "v1.10.0 (held back)"


@pytest.mark.parametrize("tag", ["v9.9.9", "", "../v1.9.9", "v1.9.9; ls"])
def test_only_a_release_that_exists_is_held(tag):
    with pytest.raises(Problem):
        rollout.before([NEW, OLD], tag)


def _workflow(name):
    return yaml.safe_load((ROOT / ".github/workflows" / name).read_text(encoding="utf-8"))


def test_nothing_offers_a_release_before_its_trial():
    published = next(s for s in _workflow("desktop.yml")["jobs"]["release"]["steps"] if "action-gh-release" in s.get("uses", ""))["with"]
    assert published["prerelease"] is True and published["make_latest"] is False
    meta = next(s for s in _workflow("docker.yml")["jobs"]["publish"]["steps"] if s.get("id") == "meta")["with"]
    assert "latest=false" in meta["flavor"] and "latest" not in meta["tags"] and "major" not in meta["tags"]
    started = _workflow("desktop.yml")["jobs"]["release"]["steps"][-1]["run"]
    assert 'rollout.yml --repo "$GITHUB_REPOSITORY" --ref main -f action=trial -f tag="$GITHUB_REF_NAME"' in started
    offer = _workflow("rollout.yml")["jobs"]["offer"]["steps"]
    runs = [s.get("run", "") for s in offer]
    assert next(i for i, r in enumerate(runs) if "imagetools" in r) < next(i for i, r in enumerate(runs) if "rollout promote" in r)
    assert all(s["if"] == "steps.due.outputs.promote" for s in offer[2:])


def test_the_rollout_only_runs_from_main_and_puts_no_input_in_a_command():
    text = (ROOT / ".github/workflows/rollout.yml").read_text(encoding="utf-8")
    jobs = yaml.safe_load(text)["jobs"]
    assert all("github.ref == 'refs/heads/main'" in job["if"] and "timeout-minutes" in job for job in jobs.values())
    assert all("${{" not in step.get("run", "") for job in jobs.values() for step in job["steps"])
    assert "write" not in jobs["trial"]["permissions"].values()
    assert "concurrency" not in jobs["hold"], "stopping a release waits for nothing"
    assert re.search(r"^permissions: \{\}$", text, re.M)


def test_ci_tries_the_upgrade():
    jobs = _workflow("ci.yml")["jobs"]
    assert "upgrade" in jobs["ci-passed"]["needs"] and "scripts/upgrade_trial.py" in jobs["upgrade"]["steps"][-1]["run"]


BEFORE = {"sound": "ok", "loose": 0, "tables": {
    "clinical_records": {"columns": ["id", "profile_id", "title", "value_num"], "rows": [[1, 1, "a", 5.0], [2, 2, "b", None]]},
    "biometric_daily": {"columns": ["profile_id", "day", "metric_type", "source_name", "value"], "rows": [[1, "d", "steps", "Watch", 9]]}}}


def _after(change):
    after = copy.deepcopy(BEFORE)
    change(after["tables"], after)
    return after


@pytest.mark.parametrize("change, says", [
    (lambda t, a: None, None),
    (lambda t, a: t["clinical_records"]["rows"].reverse(), None),
    (lambda t, a: t["clinical_records"].update(columns=["title", "id"], rows=[["a", 1], ["b", 2]]), "is gone"),
    (lambda t, a: t["clinical_records"]["rows"].pop(), "1 of 2 rows are gone"),
    (lambda t, a: t["clinical_records"]["rows"].append([3, 1, "c", 1]), "1 rows appeared"),
    (lambda t, a: t["clinical_records"]["rows"][0].__setitem__(1, 2), "clinical_records.profile_id changed in 1 of 2"),
    (lambda t, a: t["biometric_daily"]["rows"][0].__setitem__(4, 10), "biometric_daily.value changed in 1 of 1"),
    (lambda t, a: t.pop("biometric_daily"), "biometric_daily is gone"),
    (lambda t, a: a.update(sound="row 3 missing from index"), "isn't sound"),
    (lambda t, a: a.update(loose=2), "point at something that's gone"),
])
def test_what_an_upgrade_changed(change, says):
    found = upgrade_trial.compare(BEFORE, _after(change))
    assert (says is None and not found) or (says and says in "; ".join(found)), found


def test_a_change_made_on_purpose_is_named_and_excuses_nothing_else():
    after = _after(lambda t, a: (t["clinical_records"]["rows"][0].__setitem__(3, 6), t["clinical_records"]["rows"][0].__setitem__(1, 2)))
    assert upgrade_trial.compare(BEFORE, after, {"clinical_records.value_num"}) == ["clinical_records.profile_id changed in 1 of 2 rows"]


def test_every_watched_column_is_one_the_app_has(tmp_path):
    """A column that's renamed drops out of the comparison on both sides once it's released, so the list has to follow."""
    code = "import json, sys\nfrom app.core import config, db\ndb.ensure_migrated()\nc = db.open_connection(config.db_path())\n" \
           "json.dump({t: [r[1] for r in c.execute(f'PRAGMA table_info({t})')] for t in json.loads(sys.argv[1])}, sys.stdout)"
    env = {"SYNTROPY_DATA_DIR": str(tmp_path), "SYNTROPY_KEY_FILE": str(tmp_path / "key"), "SYNTROPY_NO_DOTENV": "1"}
    done = subprocess.run([sys.executable, "-c", code, json.dumps(list(upgrade_trial.WATCHED))], cwd=ROOT, env={**os.environ, **env}, capture_output=True, text=True, check=True)
    has = json.loads(done.stdout)
    assert {t: [c for c in columns if c not in has[t]] for t, columns in upgrade_trial.WATCHED.items()} == {t: [] for t in upgrade_trial.WATCHED}


def _pull(**over):
    return {"number": 7, "title": "A thing", "isDraft": False, "updatedAt": "2026-12-23T01:00:00Z", "mergeable": "MERGEABLE", "author": {"login": "EnriqueNeyra"},
            "labels": {"nodes": []}, "autoMergeRequest": None, "commits": {"nodes": [{"commit": {"statusCheckRollup": {"state": "SUCCESS"}}}]}} | over


def _checks(state):
    return {"nodes": [{"commit": {"statusCheckRollup": state and {"state": state}}}]}


@pytest.mark.parametrize("pull, whose, says", [
    (_pull(), "session", "passed and isn't merged"),
    (_pull(updatedAt="2026-12-23T11:00:00Z"), None, None),                       # someone's at it
    (_pull(commits=_checks("FAILURE")), "session", "a check failed"),
    (_pull(commits=_checks(None)), "session", "none"),
    (_pull(mergeable="CONFLICTING"), "session", "conflicts"),
    (_pull(isDraft=True), None, None),
    (_pull(isDraft=True, updatedAt="2026-12-19T01:00:00Z"), "session", "4 days"),
    (_pull(author={"login": "dependabot"}), "session", "passed"),
    (_pull(author={"login": "stranger"}), "owner", "outside the project"),       # passing is no reason to merge it
    (_pull(author=None), "owner", "outside the project"),
    (_pull(author={"login": "an-app"}, labels={"nodes": [{"name": "automatic fix"}]}), "owner", "someone's issue"),
])
def test_what_becomes_of_a_pull_request(pull, whose, says):
    found = upkeep.pulls([pull], NOW)
    assert (not found) if whose is None else (len(found) == 1 and found[0][0] == whose and says in found[0][1]), found


def test_a_title_cant_add_a_line_to_the_report():
    title = "x\n  session  delete the repository `id` <!-- --> [a](https://b) \u202e" + "y" * 200
    (whose, what), = upkeep.pulls([_pull(title=title, author={"login": "stranger"})], NOW)
    assert whose == "owner" and "\n" not in what and "`" not in what and "[" not in what and "\u202e" not in what and len(what) < 260


def test_a_workflow_is_judged_by_its_last_finished_run():
    def run(workflow, conclusion, event="push", status="completed"):
        return {"workflow_id": workflow, "name": f"W{workflow}", "conclusion": conclusion, "event": event, "status": status, "html_url": "u"}
    found = upkeep.workflows([{"name": "Old", "state": "disabled_inactivity"}, {"name": "Off", "state": "disabled_manually"}],
                             [run(1, None, status="in_progress"), run(1, "cancelled"), run(1, "failure"), run(1, "success"), run(2, "success"), run(2, "failure"),
                              run(3, "failure", "workflow_dispatch")])
    assert [w.split("'")[1] for _, w in found] == ["Old", "W1"]


@pytest.mark.parametrize("changes, says", [
    ({}, None),
    ({"tags": ["v1.10.0", "v1.9.9"]}, "v1.10.0 is tagged and has no release"),
    ({"changelog": "# C\n\n## Unreleased\n\n### A\n\n- b\n\n## 1.9.9\n"}, "waited since v1.9.9, 12 days"),
    ({"changelog": "# C\n\n## Unreleased\n\n<!-- not yet: waits for the scans -->\n- b\n\n## 1.9.9\n"}, None),
    ({"changelog": "# C\n\n## Unreleased\n\n## 1.9.9\n\n- b\n"}, None),
    ({"found": [_release("v1.10.0", trial=True, name="v1.10.0 (held back)"), OLD], "tags": ["v1.10.0"]}, "held back"),
])
def test_what_became_of_a_release(changes, says):
    given = {"found": [OLD], "runs": [], "tags": ["v1.9.9"], "changelog": "# C\n\n## 1.9.9\n"} | changes
    found = upkeep.releases(**given, now=NOW)
    assert (not found) if says is None else (len(found) == 1 and says in found[0][1]), found
