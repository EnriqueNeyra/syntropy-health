"""What goes with feedback, or is filled in on GitHub: what it says, that it matches GitHub's form, and where it says the log is."""

from __future__ import annotations

import logging
import os
import re
import sys
from logging.handlers import RotatingFileHandler

import pytest

from app import cli
from app.core import config
from app.services import problem_report, updates

FORM = (config.REPO_ROOT / ".github" / "ISSUE_TEMPLATE" / "bug_report.yml").read_text(encoding="utf-8")


def _kind(monkeypatch, kind: str) -> None:
    monkeypatch.setattr(updates, "method", lambda: {"kind": kind})


@pytest.fixture
def no_log_file(monkeypatch):
    monkeypatch.setattr(logging.getLogger(), "handlers", [])
    monkeypatch.delenv("JOURNAL_STREAM", raising=False)


def test_the_form_has_the_fields_that_are_filled_in():
    """GitHub fills in a text box from the address, but not a list to choose from."""
    fields = {field: kind for kind, field in re.findall(r"^  - type: (\w+)\n    id: (\w+)$", FORM, re.M)}
    assert {fields.get(f) for f in ("version", "install", "browser")} == {"input"}


@pytest.mark.parametrize("kind, platform, words", [
    ("app", "darwin", "Mac app"), ("app", "win32", "Windows app"), ("docker", "linux", "Docker"), ("linux", "linux", "Linux installer"),
    ("package", "linux", "uv or pipx"), ("source", "darwin", "From a clone (scripts/run.sh)")])
def test_how_it_is_installed_in_words(monkeypatch, kind, platform, words):
    _kind(monkeypatch, kind)
    monkeypatch.setattr(sys, "platform", platform)
    assert problem_report.install() == words


def test_the_system_is_its_name_and_version(monkeypatch):
    assert re.fullmatch(r"(macOS|Windows) [\w.]+|Linux|", problem_report.system())
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(problem_report.platform, "release", lambda: "6.1-alexs-laptop")
    assert problem_report.system() == "Linux"


def test_the_apps_say_where_their_log_file_is(tmp_path, monkeypatch, no_log_file):
    handler = RotatingFileHandler(tmp_path / "desktop.log", delay=True)
    logging.getLogger().handlers.append(handler)
    _kind(monkeypatch, "app")
    assert problem_report.log_location() == {"file": str(tmp_path / "desktop.log")}


def test_a_service_says_where_its_log_file_is(tmp_path, monkeypatch, no_log_file):
    log = cli._RotatingLog(tmp_path / "server.log")
    monkeypatch.setattr(sys, "stdout", log)
    _kind(monkeypatch, "package")
    found = problem_report.log_location()
    log.close()
    assert found == {"file": str(tmp_path / "server.log")}


def test_other_installs_say_how_to_print_it(monkeypatch, no_log_file):
    _kind(monkeypatch, "docker")
    assert problem_report.log_location() == {"command": "docker logs syntropy-health"}
    _kind(monkeypatch, "linux")
    assert problem_report.log_location() == {"command": "journalctl -u syntropy-health"}
    _kind(monkeypatch, "source")
    assert problem_report.log_location() == {}


def test_the_journal_is_named_only_when_the_log_goes_there(monkeypatch, no_log_file):
    """What a service starts inherits JOURNAL_STREAM: a terminal window, or GitHub's own test machines."""
    _kind(monkeypatch, "source")
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setenv("JOURNAL_STREAM", "1:1")
    assert problem_report.log_location() == {}
    out = os.fstat(1)
    monkeypatch.setenv("JOURNAL_STREAM", f"{out.st_dev}:{out.st_ino}")
    assert problem_report.log_location() == {"command": "journalctl --user -u syntropy-health"}
