"""What releases are built from: fixed versions, checked downloads, and a Compose file every Compose can read."""

from __future__ import annotations

import importlib.metadata
import json
import os
import re
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest
import yaml

from app import cli
from app.core import config, settings
from tests.test_install_scripts import machine  # noqa: F401 - fixture

ROOT = Path(__file__).resolve().parent.parent
WORKFLOWS = sorted((ROOT / ".github" / "workflows").glob("*.yml"))


def _read(name: str) -> str:
    return (ROOT / name).read_text(encoding="utf-8")


def _compose() -> dict:
    return yaml.safe_load(_read("docker-compose.yml"))["services"]["syntropy"]


# ---------------------------------------------------------------------------
# One set of versions
# ---------------------------------------------------------------------------

def test_the_lock_file_matches_pyproject_and_has_hashes():
    project = tomllib.loads(_read("pyproject.toml"))["project"]
    lock = tomllib.loads(_read("uv.lock"))
    packages = {p["name"]: p for p in lock["package"]}
    ours = packages["syntropy-health"]
    locked = {f"{d['name']}{('[' + ','.join(d['extras']) + ']') if d.get('extras') else ''}{d.get('specifier', '')}"
              for d in ours["metadata"]["requires-dist"] if "extra" not in d.get("marker", "")}
    # One computer's dependencies ("; sys_platform == 'darwin'") are locked under the same name and version.
    wanted = {re.sub(r"\s", "", d).split(";")[0].lower() for d in project["dependencies"]}
    assert wanted <= {d.lower() for d in locked}, "run uv lock"
    for package in lock["package"]:
        if package["name"] != "syntropy-health":
            files = [*package.get("wheels", []), *([package["sdist"]] if "sdist" in package else [])]
            assert files and all(f["hash"].startswith("sha256:") for f in files), package["name"]


@pytest.mark.parametrize("name, floor", [("pillow", (13, 0, 0)), ("pypdf", (6, 21, 2))])
def test_upload_parsers_are_past_their_published_problems(name, floor):
    """Both the floor anyone can resolve to, and what ships."""
    lock = {p["name"]: p.get("version") for p in tomllib.loads(_read("uv.lock"))["package"]}
    assert tuple(int(n) for n in lock[name].split(".")[:3]) >= floor
    dependencies = tomllib.loads(_read("pyproject.toml"))["project"]["dependencies"]
    spec = next(d for d in dependencies if d.lower().startswith(name))
    assert tuple(int(n) for n in spec.split(">=")[1].split(".")) >= floor


def test_every_place_that_uses_uv_uses_the_same_version():
    found = set(re.findall(r"astral-sh/uv:(\d+\.\d+\.\d+)@", _read("docker/Dockerfile")))
    found |= set(re.findall(r"^UV_VERSION=(\S+)", _read("scripts/install.sh"), re.M))
    found |= set(re.findall(r'^\$UvVersion = "(\S+)"', _read("scripts/install.ps1"), re.M))
    assert len(found) == 1, found
    for workflow in WORKFLOWS:
        for job in yaml.safe_load(workflow.read_text(encoding="utf-8"))["jobs"].values():
            for step in job.get("steps", []):
                if "setup-uv" in step.get("uses", ""):
                    assert step.get("with", {}).get("version") in found, f"{workflow.name}: setup-uv needs its version"


def test_the_windows_installer_stops_the_server_before_replacing_its_files():
    script = _read("scripts/install.ps1")
    assert script.index("Invoke-Quiet $Command service stop") < script.index("uv tool install --quiet")


def test_the_windows_installer_checks_every_file_before_it_stops_the_server():
    """What the tests of install.sh with the real uv show, as far as reading can. CI runs it."""
    script = _read("scripts/install.ps1")
    order = ['$env:UV_CACHE_DIR = Join-Path $work "cache"', '-Value "[tool.uv.workspace]"', "Push-Location $work",
             "uv pip install --quiet --python check\\Scripts\\python.exe @pinned $Source", "as the release lists it, so nothing was installed or changed",
             "uv pip install --quiet --python again\\Scripts\\python.exe --offline @pinned $Source", "uv didn't keep the files", "Pop-Location",
             '$pinned += "--offline"', "Invoke-Quiet $Command service stop", "uv tool install --quiet", "$env:UV_NO_CACHE = $noCache"]
    assert [script.count(step) for step in order] == [1] * len(order)
    assert sorted(order, key=script.index) == order


def test_nothing_in_the_windows_installer_redirects_stderr_outside_its_helper():
    """Windows PowerShell stops the script at a redirected line of stderr, and uv reports its progress there."""
    lines = [line for line in _read("scripts/install.ps1").splitlines() if "2>$null" in line]
    assert len(lines) == 1 and "& $program @args" in lines[0]


def test_ci_runs_the_windows_installer_in_windows_powershell():
    steps = yaml.safe_load(_read(".github/workflows/ci.yml"))["jobs"]["windows-install"]["steps"]
    runs = [s for s in steps if "install.ps1 -Server" in s.get("run", "")]
    assert runs and all(s["shell"] == "powershell" for s in runs)


@pytest.mark.skipif(sys.platform == "win32", reason="a step of a Linux job, in a POSIX shell")
def test_ci_starts_the_sandbox_check_with_one_argument_per_setting(tmp_path):
    """A setting can hold spaces (RestrictAddressFamilies=AF_UNIX AF_INET ...). Split up, its second word is taken for the
    program to run. systemd-run itself only runs in CI, so this looks at what it would be given."""
    steps = yaml.safe_load(_read(".github/workflows/ci.yml"))["jobs"]["linux-install"]["steps"]
    script = next(s["run"] for s in steps if s.get("name") == "Lab photos can be read inside the service's sandbox")
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("SYNTROPY_DATA_DIR", "/var/lib/syntropy-health")
        patch.setattr(cli, "_program", lambda: ["/opt/syntropy-health/venv/bin/python", "-m", "app"])
        patch.setattr(config.Path, "mkdir", lambda *_a, **_k: None)
        unit = cli._systemd_unit("0.0.0.0", 8000, "syntropy")
    (tmp_path / "unit").write_text(unit)
    script = script.replace("/etc/systemd/system/syntropy-health.service", str(tmp_path / "unit"))

    stubs = tmp_path / "stubs"
    stubs.mkdir()
    stand_ins = {"sudo": 'exec "$@"\n', "apt-get": "exit 0\n", "systemd-analyze": "exit 0\n",
                 "systemd-run": f'for a in "$@"; do printf \'%s\\n--\\n\' "$a"; done > "{tmp_path}/argv"\n'}
    for name, body in stand_ins.items():
        (stubs / name).write_text(f"#!/bin/sh\n{body}")
        (stubs / name).chmod(0o755)
    env = {**os.environ, "PATH": f"{stubs}{os.pathsep}{os.environ['PATH']}", "GITHUB_STEP_SUMMARY": str(tmp_path / "summary")}
    subprocess.run(["bash", "-e", "-c", script], check=True, env=env, cwd=tmp_path)

    argv = (tmp_path / "argv").read_text().split("\n--\n")
    assert argv[:2] == ["--wait", "--pipe"]
    program = next(i for i, a in enumerate(argv) if not a.startswith("-"))
    assert argv[program:program + 2] == ["/opt/syntropy-health/venv/bin/python", "-c"] and "tesseract" in argv[program + 2]
    passed = argv[2:program]
    assert [a.removeprefix("--property=") for a in passed] == [line for line in unit.splitlines() if line.startswith((
        "User=", "NoNewPrivileges=", "Protect", "Private", "Restrict", "Lock", "Capability", "SystemCall", "ReadWritePaths="))]
    assert "--property=RestrictAddressFamilies=AF_UNIX AF_INET AF_INET6 AF_NETLINK" in passed


@pytest.mark.skipif(sys.platform == "win32", reason="a POSIX shell script")
def test_an_install_from_source_can_take_the_lock(machine, tmp_path):
    machine.has_uv()
    lock = tmp_path / "requirements.txt"
    lock.write_text("pillow==13.0.0\n")
    done = machine.run("--source", "/some/own.whl", "--constraints", str(lock))
    assert done.returncode == 0, done.stderr
    install = next(line for line in machine.log.read_text().splitlines() if line.startswith("uv pip install"))
    assert f"-c {lock}" in install and install.endswith("/some/own.whl")
    done = machine.run("--constraints", str(lock))
    assert done.returncode != 0 and "goes with --source" in done.stderr


def test_ci_installs_what_it_builds_with_the_lock_as_a_release_does():
    """--source alone resolves the wheel's ranges afresh. Each installer job passes the dependency list a release ships.
    (The Mac's installer is checked in the job that runs the suite on a Mac, so that a run needs one Mac fewer.)"""
    exported = "uv export --frozen --no-dev --no-emit-project --no-header -o dist/"
    assert exported + "Syntropy-Health-requirements.txt" in _read(".github/workflows/desktop.yml")
    jobs = yaml.safe_load(_read(".github/workflows/ci.yml"))["jobs"]
    for name in ("linux-install", "app-mac", "windows-install"):
        runs = [s.get("run", "") for s in jobs[name]["steps"]]
        assert exported + "requirements.txt" in [line.strip() for run in runs for line in run.splitlines()], name
        installs = [line for run in runs for line in run.splitlines() if re.search(r"install\.(sh|ps1) .*-(-s|S)ource ", line)]
        assert installs and all(re.search(r" -(-c|C)onstraints dist/requirements\.txt\b", line) for line in installs), name
    assert '$pinned = @("--constraints", (Resolve-Path $Constraints).Path)' in _read("scripts/install.ps1")


def test_the_installers_fetch_a_fixed_uv():
    assert "astral.sh/uv/$UV_VERSION/install.sh" in _read("scripts/install.sh")
    assert "astral.sh/uv/$UvVersion/install.ps1" in _read("scripts/install.ps1")
    assert "astral.sh/uv/install." not in _read("scripts/install.sh") + _read("scripts/install.ps1")


def test_the_image_is_built_from_fixed_digests_and_the_lock():
    dockerfile = _read("docker/Dockerfile")
    bases = re.findall(r"^FROM (\S+)", dockerfile, re.M)
    assert bases and all(re.search(r"@sha256:[0-9a-f]{64}$", base) for base in bases), bases
    assert "uv export --frozen" in dockerfile and "pip install --require-hashes --no-deps" in dockerfile
    assert "tomllib" not in dockerfile


def _unlocked_pip_installs(text: str) -> list[str]:
    """Each `pip install` that could take versions or files nobody checked. One installs a list with hashes
    (--require-hashes), or this checkout alone (--no-deps .)."""
    found = []
    for line in text.splitlines():
        for command in re.split(r"&&|\|\||[;|]", line.split(" #")[0]):
            match = re.search(r"\bpip3? install\b(.*)", command)
            if not match:
                continue
            words = match.group(1).split()
            if "--require-hashes" in words or ("--no-deps" in words and [w for w in words if not w.startswith("-")] == ["."]):
                continue
            found.append(line.strip())
    return found


@pytest.mark.parametrize("line", [
    'pip install -q -e ".[checks]"',        # the directory refresh, which then pushed with the owner's token
    "pip install -e . --group dev",
    "python -m pip install -U pip && python -m pip install -r requirements.txt",
    "pip3 install --quiet playwright",
])
def test_an_install_without_the_lock_is_caught(line):
    assert _unlocked_pip_installs(f"        run: {line}")


def test_builds_install_from_the_lock():
    apps = _read(".github/workflows/apps.yml")
    assert "--require-hashes" in apps and 'pip install -e ".[desktop]"' not in apps
    assert "--version=" in apps.split("choco install innosetup")[1].splitlines()[0]
    assert not _unlocked_pip_installs('python -m pip install --require-hashes --no-deps -r "$RUNNER_TEMP/locked.txt"')
    assert not _unlocked_pip_installs("python -m pip install --no-deps -e .")
    for workflow in WORKFLOWS:
        assert not _unlocked_pip_installs(workflow.read_text(encoding="utf-8")), workflow.name


def test_the_directory_token_is_only_where_nothing_from_the_repository_runs():
    """The weekly refresh installs Playwright and runs the repository's scripts against the internet. The GitHub App's token
    can push to this repository, so only a job that installs nothing, runs none of that code, and turns git's hooks off has
    it, and it can do no more than that job needs."""
    jobs = yaml.safe_load(_read(".github/workflows/directory.yml"))["jobs"]
    assert re.findall(r"secrets\.(\w+)", _read(".github/workflows/directory.yml")) == ["ISSUE_APP_PRIVATE_KEY"]
    assert [name for name, job in jobs.items() if "secrets." in str(job) or "environment" in job] == ["pull-request"]
    assert jobs["pull-request"]["environment"] == "issue-writer"        # which only main can use
    app = next(step for step in jobs["pull-request"]["steps"] if step.get("id") == "app")
    assert {name for name in app["with"] if name.startswith("permission-")} == {"permission-contents", "permission-pull-requests"}
    assert any("uv sync --frozen" in step.get("run", "") for step in jobs["refresh"]["steps"])
    for step in jobs["pull-request"]["steps"]:
        if "uses" in step:
            assert step["uses"].split("@")[0] in ("actions/checkout", "actions/download-artifact", "actions/create-github-app-token"), step["uses"]
            assert step["with"].get("persist-credentials", False) is False
        run = step.get("run", "")
        assert not re.search(r"\b(pip3?|uvx?|python3?|node|npm|npx|sh|bash|make|source)\b|scripts/|\.(sh|py)\b", run), step.get("name")
        if re.search(r"(^|[\s;&|(])git\s", run):
            assert run.splitlines()[0] == 'git() { command git -c core.hooksPath=/dev/null "$@"; }', step.get("name")


def test_the_wheel_is_built_with_a_fixed_backend_checked_against_its_hashes():
    requires = tomllib.loads(_read("pyproject.toml"))["build-system"]["requires"]
    assert len(requires) == 1 and re.fullmatch(r"setuptools==[\d.]+", requires[0]), requires
    constraints = _read(".github/build-constraints.txt")
    assert re.search(rf"^{re.escape(requires[0])} \\\n(\s+--hash=sha256:[0-9a-f]{{64}}( \\)?\n)+", constraints, re.M), "move them together"
    builds = [line for workflow in WORKFLOWS for line in workflow.read_text(encoding="utf-8").splitlines() if "uv build" in line]
    assert len(builds) >= 4
    assert all("--build-constraints .github/build-constraints.txt --require-hashes" in line for line in builds), builds


def test_actions_are_pinned_to_commits():
    for workflow in WORKFLOWS:
        for use in re.findall(r"^\s*(?:- )?uses:\s*(\S+)", workflow.read_text(encoding="utf-8"), re.M):
            if not use.startswith("./"):
                assert re.search(r"@[0-9a-f]{40}$", use), f"{workflow.name}: {use}"


def test_every_test_that_needs_playwright_runs_in_the_browser_job():
    """Only that job installs Playwright. A test that needs it anywhere but tests/e2e skips itself in every job, as the 52
    tests of Ask in a browser once did, and the job fails rather than pass without it."""
    uses_playwright = re.compile(r"^\s*(?:from|import) playwright\b|importorskip\(\s*[\"']playwright", re.M)
    outside = [p.relative_to(ROOT).as_posix() for p in (ROOT / "tests").rglob("*.py")
               if (ROOT / "tests" / "e2e") not in p.parents and uses_playwright.search(p.read_text(encoding="utf-8"))]
    assert outside == []
    runs = [s.get("run", "") for s in yaml.safe_load(_read(".github/workflows/ci.yml"))["jobs"]["browser"]["steps"]]
    checked = next(i for i, run in enumerate(runs) if 'python -c "import playwright.sync_api"' in run)
    assert checked < next(i for i, run in enumerate(runs) if "scripts/ci_tests.py -q" in run)


def _parts(name: str, step: dict) -> list[list[str]]:
    """The files each part of a job runs, chosen as the job chooses them."""
    job = yaml.safe_load(_read(".github/workflows/ci.yml"))["jobs"][name]
    assert step["env"]["PART"] == "${{ matrix.part }}"
    chooses = re.search(r"mapfile -t files < <\((.+)\)$", step["run"], re.M)[1]
    path = os.pathsep.join([str(Path(sys.executable).parent), os.environ["PATH"]])      # its `python` is this one
    return [subprocess.run(["bash", "-c", chooses], cwd=ROOT, env={**os.environ, "PATH": path, "PART": str(part)}, capture_output=True, text=True,
                           check=True).stdout.split() for part in job["strategy"]["matrix"]["part"]]


def _suite(name: str) -> dict:
    return next(s for s in yaml.safe_load(_read(".github/workflows/ci.yml"))["jobs"][name]["steps"] if "scripts/ci_tests.py -q" in s.get("run", ""))


@pytest.mark.skipif(os.name == "nt", reason="the jobs on Linux and the Mac check it")
def test_the_windows_jobs_parts_leave_no_test_out():
    step = _suite("app-windows")
    assert step["shell"] == "bash" and step["run"].rstrip().endswith('ci_tests.py -q -n auto "${files[@]}"')
    parts = _parts("app-windows", step)
    assert 'test "${#files[@]}" -gt 0' in step["run"]      # given no files, pytest would run whatever it finds
    # All but the browser's (tests/e2e), which have a job of their own.
    everything = [p.relative_to(ROOT).as_posix() for p in (ROOT / "tests").rglob("test_*.py") if (ROOT / "tests" / "e2e") not in p.parents]
    assert all(parts) and sorted(sum(parts, [])) == sorted(everything)


def test_only_a_releases_own_commit_leaves_its_mac_app_to_the_release(tmp_path):
    ci, apps, release = (yaml.safe_load(_read(f".github/workflows/{name}.yml")) for name in ("ci", "apps", "desktop"))
    assert apps[True]["workflow_call"]["inputs"]["mac"]["default"] is True
    assert ci["jobs"]["apps"]["with"] == {"mac": "${{ needs.is-release.outputs.release != 'true' }}"}
    # The release builds it, and isn't published without it.
    assert "with" not in release["jobs"]["apps"] and "apps" in release["jobs"]["release"]["needs"]
    if os.name == "nt":
        return
    step = next(s for s in ci["jobs"]["is-release"]["steps"] if s.get("id") == "version")
    config = tmp_path / "app/core/config.py"
    config.parent.mkdir(parents=True)

    def git(*args: str) -> None:
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args], cwd=tmp_path, check=True, capture_output=True)

    def says(event: str) -> str:
        out = tmp_path / "out"
        out.unlink(missing_ok=True)
        subprocess.run(["bash", "-e", "-c", step["run"]], cwd=tmp_path, check=True, env={**os.environ, "GITHUB_EVENT_NAME": event, "GITHUB_OUTPUT": str(out)})
        return out.read_text().strip()
    git("init", "-q")
    for version, note in (("1.9.7", "a"), ("1.9.7", "b"), ("1.10.0", "c")):
        config.write_text(f'APP_VERSION = "{version}"\n# {note}\n')
        git("add", "app")
        git("commit", "-q", "-m", note)
        if note == "b":
            assert says("push") == "release=false"
    assert says("push") == "release=true" and says("pull_request") == says("workflow_dispatch") == "release=false"


def test_only_a_pull_request_is_checked_without_a_mac():
    """GitHub is often short of Macs, so a pull request doesn't wait for one. Main does, and a release waits for main."""
    ci, apps = (yaml.safe_load(_read(f".github/workflows/{name}.yml"))["jobs"] for name in ("ci", "apps"))
    without = "github.event_name != 'pull_request'"
    assert ci["app-mac"]["if"] == without and apps["mac"]["if"] == f"{without} and inputs.mac".replace(" and ", " && ") and "if" not in ci["apps"] and "if" not in apps["windows"]
    assert {"app-mac", "app-windows", "apps"} <= set(ci["ci-passed"]["needs"])
    check = ci["ci-passed"]["steps"][0]["run"]

    def passes(event: str, mac: str, others: str) -> bool:
        return subprocess.run(["bash", "-e", "-c", check], env={**os.environ, "EVENT": event, "MAC": mac, "RESULTS": f"{others} {mac} success"},
                              capture_output=True).returncode == 0
    if os.name == "nt":
        return
    assert passes("pull_request", "skipped", "success") and passes("push", "success", "success")
    assert not passes("push", "skipped", "success")
    assert not passes("pull_request", "skipped", "skipped") and not passes("pull_request", "skipped", "failure")
    assert not passes("pull_request", "failure", "success") and not passes("push", "cancelled", "success")


@pytest.mark.skipif(os.name == "nt", reason="the job runs on Linux")
def test_the_browser_jobs_parts_leave_no_test_out():
    step = _suite("browser")
    assert step["run"].rstrip().endswith('ci_tests.py -q "${files[@]}"')
    parts = _parts("browser", step)
    assert all(parts) and sorted(sum(parts, [])) == sorted(p.relative_to(ROOT).as_posix() for p in (ROOT / "tests" / "e2e").rglob("test_*.py"))


def test_contributing_lists_every_workflow_that_runs_by_itself():
    rows = {line.split("|")[1].strip() for line in _read(".github/CONTRIBUTING.md").splitlines() if line.startswith("| ")}
    for workflow in WORKFLOWS:
        loaded = yaml.safe_load(workflow.read_text(encoding="utf-8"))
        if set(loaded[True]) != {"workflow_call"}:      # (YAML reads `on:` as true)
            assert loaded["name"] in rows, workflow.name


def test_dependabot_moves_the_lock_and_the_base_image():
    updates = yaml.safe_load(_read(".github/dependabot.yml"))["updates"]
    ecosystems = {u["package-ecosystem"]: u for u in updates}
    assert ecosystems["uv"]["versioning-strategy"] == "lockfile-only" and "docker" in ecosystems and "pip" not in ecosystems


def test_a_stale_lock_or_a_known_problem_fails_ci():
    jobs = yaml.safe_load(_read(".github/workflows/ci.yml"))["jobs"]
    assert any("uv lock --check" in step.get("run", "") for step in jobs["lint"]["steps"])
    assert any("pip-audit" in step.get("run", "") for step in jobs["audit"]["steps"])
    assert "audit" in jobs["ci-passed"]["needs"]


def test_nothing_goes_unwatched_between_releases():
    for name in ("docker-refresh.yml", "supply-chain.yml"):
        workflow = yaml.safe_load(_read(f".github/workflows/{name}"))
        assert workflow[True]["schedule"], name      # (YAML reads `on:` as true)
    refresh = yaml.safe_load(_read(".github/workflows/docker-refresh.yml"))
    own = next(s for s in refresh["jobs"]["publish"]["steps"] if s.get("id") == "tags")["run"]
    assert "$IMAGE:${TAG#v}-refreshed-" in own      # a version number keeps meaning one thing
    assert "--ignore=tests/test_deployment_files.py" in _read(".github/workflows/docker-refresh.yml")


def test_the_weekly_checks_open_an_issue_whichever_of_them_fails():
    jobs = yaml.safe_load(_read(".github/workflows/supply-chain.yml"))["jobs"]
    assert set(jobs["report"]["needs"]) == set(jobs) - {"report"}
    assert all(f"needs.{name}.result" in jobs["report"]["steps"][0]["env"]["RESULTS"] for name in jobs["report"]["needs"])


def test_latest_only_moves_to_what_was_tested_and_is_still_offered():
    """The weekly refresh publishes half an hour after its check. It used to take main's packaging again then, untested, and
    could push the release it checked over a newer one that came out meanwhile."""
    refresh = yaml.safe_load(_read(".github/workflows/docker-refresh.yml"))["jobs"]
    assert refresh["check"]["outputs"]["main"] == "${{ steps.packaging.outputs.main }}"
    steps = refresh["publish"]["steps"]
    packaging = next(s for s in steps if "$PACKAGING" in s.get("run", ""))
    assert packaging["env"]["MAIN"] == "${{ needs.check.outputs.main }}" and "origin main" not in packaging["run"]
    published = next(s for s in steps if s.get("id") == "publish")
    assert published["with"]["tags"] == "${{ steps.tags.outputs.own }}"
    move = refresh["move"]["steps"][-1]["run"]
    assert refresh["move"]["needs"] == ["check", "publish"] and move.index("scripts.rollout image") < move.index("$IMAGE:latest")


def test_the_cla_check_rests_on_who_opened_the_pull_request():
    """A commit's author is whatever its email says. A pull request whose commits claim the maintainer still needs its
    opener's signature, and the maintainer's own, since the maintainer didn't open it."""
    script = yaml.safe_load(_read(".github/workflows/cla.yml"))["jobs"]["cla"]["steps"][0]["with"]["script"]
    assert "const opener = pr.user.login;" in script and "new Set([opener])" in script
    assert "if (openedByExempt && exempt(login)) return true;" in script
    assert script.count("MAINTAINERS.includes(login)") == 1


def test_what_runs_pull_requests_has_no_write_permissions():
    workflow = yaml.safe_load(_read(".github/workflows/docker.yml"))
    assert workflow["permissions"] == {"contents": "read"}
    jobs = workflow["jobs"]
    assert "image" in jobs, "main requires a check by this name"
    assert "permissions" not in jobs["image"] and "permissions" not in jobs["scan"]
    assert jobs["publish"]["if"].startswith("github.event_name != 'pull_request' && ") and jobs["publish"]["needs"] == "image"
    assert "secrets." not in str(jobs["image"])


def test_arm64_really_runs_before_it_is_published():
    steps = yaml.safe_load(_read(".github/workflows/docker.yml"))["jobs"]["publish"]["steps"]
    names = [s.get("name") for s in steps]
    assert names.index("Smoke test on arm64") < names.index("Build and publish (amd64 and arm64)")
    assert "linux/arm64" in next(s for s in steps if s.get("name") == "Smoke test on arm64")["run"]


def test_a_released_image_has_nothing_from_the_shared_cache():
    """Other workflows write to it, and what a release is made of is built in its own run, from nothing."""
    publish = yaml.safe_load(_read(".github/workflows/docker.yml"))["jobs"]["publish"]
    assert publish["env"] == {"CACHE_FROM": "${{ !startsWith(github.ref, 'refs/tags/v') && 'type=gha' || '' }}",
                              "CACHE_TO": "${{ !startsWith(github.ref, 'refs/tags/v') && 'type=gha,mode=max' || '' }}"}
    builds = {s["name"]: s["with"] for s in publish["steps"] if s.get("uses", "").startswith("docker/build-push-action@")}
    assert len(builds) == 3
    for name, given in builds.items():
        assert given.get("cache-from", "${{ env.CACHE_FROM }}") == "${{ env.CACHE_FROM }}" and given.get("cache-to", "${{ env.CACHE_TO }}") == "${{ env.CACHE_TO }}", name
    # The two that are tried are built anew. The one that's published reuses those, so it's what was tried.
    assert builds["Build for the checks"]["no-cache"] == "${{ startsWith(github.ref, 'refs/tags/v') }}" and builds["Build for arm64"]["no-cache"] is True
    assert "no-cache" not in builds["Build and publish (amd64 and arm64)"]
    assert "cache-from" not in _read(".github/workflows/docker-refresh.yml")


def test_what_runs_unseen_versions_leaves_nothing_in_the_cache():
    for name in ("supply-chain.yml", "ai-tools.yml"):
        workflow = yaml.safe_load(_read(f".github/workflows/{name}"))
        assert workflow["cache-mode"] == "read" and not any("cache-mode" in job for job in workflow["jobs"].values()), name


def test_only_a_tag_on_main_is_released():
    """A v* tag on any other commit stops in the version job, which everything that signs or publishes waits for."""
    jobs = yaml.safe_load(_read(".github/workflows/desktop.yml"))["jobs"]
    steps = jobs["version"]["steps"]
    assert steps[0]["uses"].startswith("actions/checkout@") and steps[0]["with"]["fetch-depth"] == 0
    check = next(s for s in steps if s.get("name") == "A release's commit is on main")
    assert check["if"] == "startsWith(github.ref, 'refs/tags/v')"
    assert 'git merge-base --is-ancestor "$GITHUB_SHA" origin/main' in check["run"]
    assert jobs["apps"]["needs"] == "version" and "version" in jobs["release"]["needs"]


def test_only_main_and_a_tag_on_main_publish_an_image():
    """desktop.yml starts this on the release's tag. A release someone makes by hand, a tag on another commit and a branch, whatever
    its name, publish nothing, and nothing of a tag's own runs before it's known to be on main."""
    workflow = yaml.safe_load(_read(".github/workflows/docker.yml"))
    publish = workflow["jobs"]["publish"]
    assert set(workflow[True]) == {"push", "pull_request", "workflow_dispatch"} and workflow[True]["push"] == {"branches": ["main"]}
    assert publish["if"].endswith(" && (github.ref == 'refs/heads/main' || startsWith(github.ref, 'refs/tags/v'))")
    checkout, check = publish["steps"][:2]
    assert checkout["with"]["fetch-depth"] == "${{ startsWith(github.ref, 'refs/tags/v') && '0' || '1' }}"
    released = next(s for s in yaml.safe_load(_read(".github/workflows/desktop.yml"))["jobs"]["version"]["steps"] if s.get("name") == check["name"])
    assert check["if"] == released["if"] and check["run"].splitlines()[0] == released["run"].splitlines()[0]
    assert 'start docker.yml --repo "$GITHUB_REPOSITORY" --ref "$GITHUB_REF_NAME"' in _read(".github/workflows/desktop.yml")


@pytest.mark.skipif(sys.platform == "win32", reason="a workflow's own shell script, which runs on Linux")
def test_a_tag_off_main_stops_before_the_image(tmp_path):
    script = yaml.safe_load(_read(".github/workflows/docker.yml"))["jobs"]["publish"]["steps"][1]["run"]

    def git(*args, at="here"):
        return subprocess.run(["git", "-c", "user.name=a", "-c", "user.email=a@b", "-c", "commit.gpgsign=false", "-C", tmp_path / at, *args], check=True, capture_output=True, text=True).stdout.strip()
    (tmp_path / "there").mkdir()
    git("init", "-q", "-b", "main", at="there")
    for n in range(2):
        git("commit", "-q", "--allow-empty", "-m", str(n), at="there")
    git("clone", "-q", str(tmp_path / "there"), str(tmp_path / "here"), at="there")
    on_main = git("rev-parse", "HEAD~1")
    git("checkout", "-q", "-b", "mine")
    git("commit", "-q", "--allow-empty", "-m", "mine")
    for sha, passes in ((on_main, True), (git("rev-parse", "HEAD"), False)):
        done = subprocess.run(["bash", "-e", "-c", script], cwd=tmp_path / "here", env={"PATH": os.environ["PATH"], "GITHUB_SHA": sha, "GITHUB_REF_NAME": "v9.9.9"}, capture_output=True, text=True)
        assert (done.returncode == 0) == passes and passes == ("::error::" not in done.stdout), done


def test_a_release_waits_for_ci_on_main_rather_than_running_it_again():
    """Running every CI job again beside main's own run of the same commit needed twice the Macs, which GitHub is often
    short of. The release waits for main's run instead, and refuses an old sign-in check, which CI only warns about."""
    jobs = yaml.safe_load(_read(".github/workflows/desktop.yml"))["jobs"]
    assert "uses" not in jobs["tests"] and jobs["tests"]["permissions"] == {"actions": "read"}
    wait = jobs["tests"]["steps"][0]["run"]
    assert "actions/workflows/ci.yml/runs?head_sha=$GITHUB_SHA&event=push&branch=main" in wait
    assert '[ "$status" = completed ] && [ "$conclusion" = success ]' in wait
    assert "tests" in jobs["release"]["needs"]
    fresh = next(s for s in jobs["version"]["steps"] if s.get("name") == "The sign-in check is recent")
    assert fresh["run"].endswith("--check-fresh 21") and fresh["if"] == "startsWith(github.ref, 'refs/tags/v')"
    ci = yaml.safe_load(_read(".github/workflows/ci.yml"))
    assert set(ci[True]) == {"push", "pull_request"}      # (YAML reads `on:` as true) nothing calls it now
    lint = " ".join(s.get("run", "") for s in ci["jobs"]["lint"]["steps"])
    assert "--check-fresh 21 --warn-only" in lint


def test_the_suites_run_a_failing_test_again_on_its_own():
    jobs = yaml.safe_load(_read(".github/workflows/ci.yml"))["jobs"]
    for name in ("app", "app-windows", "app-mac", "browser"):
        suites = [s["run"] for s in jobs[name]["steps"] if "pytest" in s.get("run", "") or "ci_tests.py" in s.get("run", "")]
        suites = [run for run in suites if "import playwright" not in run]
        assert suites and all("python scripts/ci_tests.py -q" in run for run in suites), name


def test_a_release_publishes_its_own_dependency_list_sboms_and_installers():
    release = _read(".github/workflows/desktop.yml")
    from app.services import updates
    for expected in (updates.REQUIREMENTS_ASSET, "cyclonedx1.5", "scripts/install.sh scripts/install.ps1 dist/"):
        assert expected in release
    assert "cp artifacts/wheel/* release/" in release


def test_the_windows_setup_program_has_one_name_and_never_its_old_one():
    """Windows apps up to 1.9.6 close to install a file with the old name, and on Windows 11 nothing opens again. A release without
    it leaves them running. The rest goes by how the name ends: the trial's download, its line in SHA256SUMS, and the counter."""
    from app.services import updates
    from scripts import downloads
    release, installer = _read(".github/workflows/desktop.yml"), _read("scripts/install.ps1")
    assert f"cp artifacts/windows/*-setup.exe release/{updates.WINDOWS_ASSET}\n" in release
    assert f'$SetupAsset = "{updates.WINDOWS_ASSET}"' in installer
    assert release.count("artifacts/windows/") == 1 and "Syntropy-Health-windows-x64-setup.exe" not in release + installer + updates.WINDOWS_ASSET
    assert "--pattern '*-setup.exe'" in _read(".github/workflows/rollout.yml") and updates.WINDOWS_ASSET.endswith(downloads.SYSTEMS["windows"])


# ---------------------------------------------------------------------------
# Docker
# ---------------------------------------------------------------------------

def test_the_image_only_copies_what_docker_is_sent():
    allowed = {line[1:].rstrip("/") for line in _read("docker/Dockerfile.dockerignore").splitlines() if line.startswith("!")}
    for sources in re.findall(r"^COPY (?!--from)(.+) \S+$", _read("docker/Dockerfile"), re.M):
        for source in sources.split():
            assert source.rstrip("/") in allowed, source


def test_every_build_of_the_image_uses_the_same_dockerfile():
    """Also a rebuild of a release from when it was at the top: the whole of docker/ comes from main then."""
    builds = [step["with"] for workflow in WORKFLOWS for job in yaml.safe_load(workflow.read_text(encoding="utf-8"))["jobs"].values()
              for step in job.get("steps", []) if "build-push-action" in step.get("uses", "")]
    builds.append({"context": _compose()["build"]["context"], "file": _compose()["build"]["dockerfile"]})
    assert len(builds) > 5 and {(b["context"], b.get("file")) for b in builds} == {(".", "docker/Dockerfile")}
    assert "docker" in yaml.safe_load(_read(".github/workflows/docker-refresh.yml"))["env"]["PACKAGING"].split()


def test_the_image_carries_the_licence_and_the_command():
    dockerfile = _read("docker/Dockerfile")
    assert re.search(r"^COPY LICENSE NOTICE ", dockerfile, re.M)
    assert "COPY docker/syntropy-health.sh /usr/local/bin/syntropy-health" in dockerfile
    if sys.platform != "win32":      # no executable bit there
        assert (ROOT / "docker" / "syntropy-health.sh").stat().st_mode & 0o111
        assert (ROOT / "docker" / "entrypoint.sh").stat().st_mode & 0o111


def test_the_apps_carry_the_licence():
    spec = _read("desktop/syntropy-health.spec")
    assert '(str(ROOT / "LICENSE"), ".")' in spec and '(str(ROOT / "NOTICE"), ".")' in spec
    for package in ("pydicom", "pylibjpeg", "pylibjpeg-openjpeg", "python-gdcm"):       # NOTICE says each one's license is in its .dist-info folder
        assert f'copy_metadata("{package}")' in spec
        assert any(f.name.startswith(("LICENSE", "LICENCE")) for f in importlib.metadata.files(package) or [])


def test_compose_has_no_syntax_older_composes_refuse():
    """env_file's path and required came with Compose 2.24, and some NAS systems ship older."""
    assert "env_file" not in _compose()


def test_settings_in_a_dot_env_file_still_reach_the_server():
    listed = {entry.split("=")[0] for entry in _compose()["environment"]}
    names = {"SYNTROPY_DB_PATH", "SYNTROPY_SECRET_KEY", "SYNTROPY_ALLOWED_HOSTS", "SYNTROPY_ALLOW_NO_PASSWORD", "SYNTROPY_UPDATE_CHECK",
             "SYNTROPY_SCHEDULER", "SYNTROPY_MDNS", "SYNTROPY_RELAY_KEY", "TZ", "FORWARDED_ALLOW_IPS"}
    for platform in settings.EHR_PLATFORMS.values():
        names |= {platform["env"], platform["sandbox_env"]} - {""}
    for wearable in settings.WEARABLES.values():
        names |= {wearable["id_env"], wearable["secret_env"]}
    assert names <= listed, names - listed


def test_compose_limits_the_container_and_its_logs():
    service = _compose()
    assert service["cap_drop"] == ["ALL"] and set(service["cap_add"]) == {"CHOWN", "DAC_READ_SEARCH", "SETUID", "SETGID"}
    assert "no-new-privileges:true" in service["security_opt"]
    assert service["logging"]["options"]["max-size"] and service["logging"]["options"]["max-file"]


def test_the_smoke_test_runs_with_the_same_limits_as_compose():
    smoke = _read("docker/smoke.sh")
    for capability in _compose()["cap_add"]:
        assert f"--cap-add {capability}" in smoke
    assert "--cap-drop ALL" in smoke and "--security-opt no-new-privileges" in smoke


# ---------------------------------------------------------------------------
# The relay key
# ---------------------------------------------------------------------------

def test_a_release_without_the_relay_key_says_who_can_fix_it(monkeypatch, capsys):
    import importlib.util
    spec = importlib.util.spec_from_file_location("release_key_script", ROOT / "scripts" / "release_key.py")
    script = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(script)
    monkeypatch.delenv("SYNTROPY_RELAY_KEY", raising=False)
    monkeypatch.setenv("GITHUB_REPOSITORY", script.UPSTREAM)
    assert script.main() == 1
    out = capsys.readouterr().out
    assert "SYNTROPY_RELAY_KEY" in out and "owner" in out and "Secrets and variables" in out and out.startswith("::error::")
    monkeypatch.setenv("GITHUB_REPOSITORY", "someone/their-fork")
    assert script.main() == 0      # a fork's build uses its own registrations


def test_every_workflow_that_builds_for_people_runs_the_key_step():
    for name in ("docker.yml", "docker-refresh.yml", "apps.yml", "desktop.yml"):
        assert "scripts/release_key.py" in _read(f".github/workflows/{name}"), name


@pytest.mark.skipif(sys.platform == "win32" or not shutil.which("jq"), reason="a workflow's own shell script, which runs on Linux")
def test_a_release_that_never_got_a_machine_is_run_again(tmp_path):
    """GitHub tells no workflow when a run that another one started has ended, so this one looks. A run that failed by itself stays."""
    workflow = yaml.safe_load((ROOT / ".github/workflows/runner-retry.yml").read_text(encoding="utf-8"))
    assert workflow[True]["schedule"] and workflow[True]["workflow_run"]["workflows"] == ["CI", "AI tools", "Supply chain"], "each kind of run is looked at in one way"
    assert "run_attempt < 13" in workflow["jobs"]["retry"]["if"], "Macs can be short for hours, and after the last try a pull request waits for a person"
    script = workflow["jobs"]["retry"]["steps"][0]["run"]
    if subprocess.run(["bash", "-c", "shopt -s inherit_errexit"], capture_output=True).returncode:      # a Mac's bash is from 2007
        script = script.replace("shopt -s inherit_errexit; ", "")
    ok = {"name": "wheel", "conclusion": "success", "runner_name": "a", "steps": [{}]}
    waited = {"name": "apps / mac", "conclusion": "cancelled", "runner_name": "", "steps": []}
    broke = {"name": "apps / mac", "conclusion": "failure", "runner_name": "a", "steps": [{}]}
    answers = {"workflows/desktop.yml": {"workflow_runs": [{"id": 1, "run_attempt": 2}, {"id": 2, "run_attempt": 1}, {"id": 3, "run_attempt": 8}]},
               "workflows/rollout.yml": {"workflow_runs": [{"id": 4, "run_attempt": 1}]},
               "runs/1/": {"jobs": [ok, waited]}, "runs/2/": {"jobs": [waited, broke]}, "runs/3/": {"jobs": [waited]}, "runs/4/": {"jobs": [waited]}, "runs/9/": {"jobs": [waited]}, "pulls?state=open": [{"head": {"sha": "newest"}}]}
    (tmp_path / "answers.json").write_text(json.dumps(answers))
    for name, text in {"gh": f'''#!{sys.executable}
import json, subprocess, sys
if sys.argv[1] == "run":
    print("AGAIN", sys.argv[3])
    sys.exit()
found = [a for k, a in json.load(open({str(tmp_path / "answers.json")!r})).items() if k in sys.argv[2]]
if not found:
    sys.exit("HTTP 502")
sys.exit(subprocess.run(["jq", "-r", sys.argv[sys.argv.index("--jq") + 1]], input=json.dumps(found[0]), text=True).returncode)
''', "date": "#!/bin/sh\necho 2026-12-20\n"}.items():
        (tmp_path / name).write_text(text)
        (tmp_path / name).chmod(0o755)

    def run(**env):
        env = {"PATH": f"{tmp_path}:{os.environ['PATH']}", "GITHUB_REPOSITORY": "x/y", "GITHUB_STEP_SUMMARY": str(tmp_path / "page"), "RUN": "", "ATTEMPT": "", "EVENT": "", "HEAD": "", **env}
        return subprocess.run(["bash", "-e", "-c", script], env=env, capture_output=True, text=True)
    assert re.findall(r"AGAIN (\d+)", (done := run()).stdout) == ["1", "4"] and done.returncode == 0, done
    assert re.findall(r"AGAIN (\d+)", run(RUN="9", ATTEMPT="1").stdout) == ["9"]
    assert re.findall(r"AGAIN (\d+)", run(RUN="9", ATTEMPT="1", EVENT="pull_request", HEAD="newest").stdout) == ["9"]
    stale = run(RUN="9", ATTEMPT="1", EVENT="pull_request", HEAD="older")
    assert "AGAIN" not in stale.stdout and stale.returncode == 0, "running an old commit again would cancel the newest one's run"
    assert run(RUN="7", ATTEMPT="1").returncode != 0, "not being able to ask isn't nothing to do"


def test_every_workflow_that_needs_a_mac_is_run_again_when_there_was_none():
    """The weekly check in Safari's engine wasn't, so in a week when GitHub was short of Macs it didn't happen."""
    flows = {p.name: yaml.safe_load(p.read_text(encoding="utf-8")) for p in (ROOT / ".github/workflows").glob("*.yml")}

    def on_a_mac(name: str) -> bool:
        return any(on_a_mac(Path(job["uses"]).name) if "uses" in job else "macos" in json.dumps([job["runs-on"], job.get("strategy")])
                   for job in flows[name]["jobs"].values())
    retry = flows["runner-retry.yml"]
    told = retry[True]["workflow_run"]["workflows"]
    looked_for = re.search(r"for workflow in ([\w. -]+);", retry["jobs"]["retry"]["steps"][0]["run"])[1].split()
    # One that only others start is part of their run.
    macs = {name for name, flow in flows.items() if on_a_mac(name) and set(flow[True]) != {"workflow_call"}}
    assert {"ci.yml", "desktop.yml", "supply-chain.yml"} <= macs
    assert not [name for name in macs if flows[name]["name"] not in told and name not in looked_for]


def test_nothing_public_calls_the_app_a_beta():
    """It isn't one, and people read it as unfinished. (A clinic can be called Beta, and Google's address for Gemini is v1beta.)"""
    shown = [ROOT / "README.md", ROOT / "CHANGELOG.md", ROOT / "pyproject.toml", ROOT / "SECURITY.md", *(ROOT / ".github").rglob("*.md"),
             *(ROOT / ".github").rglob("*.yml"), *(ROOT / "docker").rglob("*"), *(ROOT / "desktop").rglob("*"),
             *(p for p in (ROOT / "app" / "static").rglob("*") if "vendor" not in p.parts), *(ROOT / "scripts").glob("install.*")]
    text = {p: p.read_text(errors="ignore") for p in shown if p.is_file() and p.suffix not in (".png", ".woff2", ".ico", ".icns", ".jpg")}
    assert len(text) > 50
    said = [f"{p.relative_to(ROOT)}: {line.strip()[:100]}" for p, t in text.items() for line in t.splitlines()
            if re.search(r"\b(?:in|a|public|open|still|early) (?:beta|alpha)\b|\bbeta (?:version|release|software)\b|Status :: [1-4]|\bearly access\b", line, re.I)]
    assert not said
