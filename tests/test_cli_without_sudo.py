"""The syntropy-health command, typed by somebody the server's records don't belong to (Linux, installed with install.sh)."""

from __future__ import annotations

import os
import sqlite3
import sys

import pytest

from app import cli

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="the records are always the person's own there")


@pytest.fixture
def anothers(tmp_path, monkeypatch):
    """A data folder this account may look at but not use, whoever runs the tests."""
    data = tmp_path / "syntropy-health"
    data.mkdir()
    monkeypatch.setattr(cli.config, "data_dir", lambda: data)
    monkeypatch.setattr(os, "geteuid", lambda: 1000)
    monkeypatch.setattr(os, "access", lambda *_a, **_k: False)
    return data


def said(monkeypatch, problem, argv):
    def refused(_argv):
        raise problem
    monkeypatch.setattr(cli, "_command", refused)
    with pytest.raises(SystemExit) as end:
        cli.main(argv)
    return str(end.value.code)


@pytest.mark.parametrize("problem", [PermissionError(13, "Permission denied", "/var/lib/syntropy-health/secret.key"),
                                     sqlite3.OperationalError("unable to open database file")])
def test_it_says_what_to_type(anothers, monkeypatch, problem):
    text = said(monkeypatch, problem, ["accounts", "reset-password", "Zoë Größe"])
    assert text.endswith("sudo syntropy-health accounts reset-password 'Zoë Größe'") and str(anothers) in text


def test_sudo_isnt_offered_to_root_or_for_ones_own_folder(anothers, monkeypatch):
    refused = PermissionError(13, "Permission denied", "/mnt/usb/copy.zip")
    monkeypatch.setattr(os, "access", lambda *_a, **_k: True)
    assert said(monkeypatch, refused, ["backup"]) == "Syntropy Health isn't allowed to use /mnt/usb/copy.zip: Permission denied"
    monkeypatch.setattr(os, "access", lambda *_a, **_k: False)
    monkeypatch.setattr(os, "geteuid", lambda: 0)
    assert "sudo" not in said(monkeypatch, refused, ["backup"])
