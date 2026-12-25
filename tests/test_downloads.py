"""The number of downloads on the README and the website is GitHub's own count, without ours (scripts/downloads.py)."""
from __future__ import annotations

import base64
import json

import pytest

from scripts import downloads
from scripts.issues.github import Problem


def _release(tag, *, draft=False, **files):
    return {"tag_name": tag, "draft": draft, "assets": [{"name": name.replace("__", "-").replace("_dot_", "."), "download_count": n} for name, n in files.items()]}


FILES = {"Syntropy__Health__mac__arm64_dot_dmg": 10, "Syntropy__Health__windows__x64__setup_dot_exe": 22, "install_dot_sh": 5,
         "install_dot_ps1": 9, "SHA256SUMS": 114, "syntropy_health__1.9.4__py3__none__any_dot_whl": 101}


def test_only_the_apps_and_the_linux_command_count_and_our_trials_do_not():
    trial = {"display_title": "Trial v1.9.4", "run_attempt": 2}
    counted = downloads.count([_release("v1.9.4", **FILES), _release("v1.9.3", **FILES), _release("v1.9.5", draft=True, **FILES)],
                              [trial, {"display_title": "Rollout hold v1.9.4", "run_attempt": 1}])
    assert counted == {"total": 70, "mac": 18, "windows": 42, "linux": 10}


def test_a_trial_whose_download_is_not_counted_yet_takes_nothing_from_the_others():
    counted = downloads.count([_release("v2.0.0", Syntropy__Health__mac__arm64_dot_dmg=0), _release("v1.9.4", **FILES)],
                              [{"display_title": "Trial v2.0.0", "run_attempt": 1}])
    assert counted["mac"] == 10


@pytest.mark.parametrize("n, said", [(0, "0"), (318, "318"), (999, "999"), (1000, "1k"), (1290, "1.2k"), (12_990, "12k"), (999_999, "999k"), (1_290_000, "1.2M")])
def test_the_badge_never_says_more_than_there_are(n, said):
    assert downloads.short(n) == said
    assert json.loads(downloads.files({"total": n})["badge.json"])["message"] == said


class Hub:
    """GitHub's branch, as far as publishing uses it."""

    def __init__(self):
        self.branch, self.trees, self.commits, self.made = None, {}, {}, []

    def call(self, method, path, body=None):
        if method == "GET" and path == "git/ref/heads/stats":
            if not self.branch:
                raise Problem("GET repos/x/git/ref/heads/stats: gh: Not Found (HTTP 404)")
            return {"object": {"sha": self.branch}}
        if method == "GET":
            name = path.removeprefix("contents/").removesuffix("?ref=stats")
            if name not in self.trees[self.commits[self.branch]["tree"]]:
                raise Problem(f"GET repos/x/{path}: gh: Not Found (HTTP 404)")
            return {"content": base64.b64encode(self.trees[self.commits[self.branch]["tree"]][name].encode()).decode()}
        self.made.append((method, path))
        sha = f"s{len(self.made)}"
        if path == "git/trees":
            self.trees[sha] = {f["path"]: f["content"] for f in body["tree"]}
        elif path == "git/commits":
            self.commits[sha] = body
        else:
            assert "main" not in path + json.dumps(body) and not body.get("force")
            self.branch = body["sha"]
        return {"sha": sha}


def test_it_makes_the_branch_once_and_then_only_adds_to_it_when_the_number_changed():
    hub, first = Hub(), downloads.files({"total": 1})
    assert downloads.publish(hub, first) and hub.commits[hub.branch]["parents"] == []
    was, made = hub.branch, len(hub.made)
    assert not downloads.publish(hub, first) and len(hub.made) == made
    assert downloads.publish(hub, downloads.files({"total": 2})) and hub.commits[hub.branch]["parents"] == [was]


def test_a_branch_that_lost_a_file_gets_it_back():
    hub = Hub()
    downloads.publish(hub, {"downloads.json": "{}"})
    was = hub.branch
    assert downloads.publish(hub, downloads.files({"total": 1})) and hub.commits[hub.branch]["parents"] == [was]


def test_when_github_is_out_of_reach_nothing_is_started_afresh():
    class Down(Hub):
        def call(self, method, path, body=None):
            raise Problem("GET repos/x: HTTP 502")
    with pytest.raises(Problem):
        downloads.publish(Down(), {})


def test_every_page_of_releases_is_read():
    class Many:
        def call(self, method, path):
            page = int(path.rpartition("=")[2])
            return [{}] * (100 if page < 3 else 7)
    assert len(downloads.pages(Many(), "releases")) == 207
