"""What goes wrong without anybody being told is at least in the log, and isn't tried again with every request."""
from __future__ import annotations

from zoneinfo import ZoneInfo

import pytest

from app.core import settings
from app.core.db import db
from app.services import ai
from app.store import biometrics, profiles, sample_counts


@pytest.fixture(autouse=True)
def nothing_said_yet(monkeypatch):
    monkeypatch.setattr(settings, "_unknown_zones", [])


def test_a_zone_this_computer_does_not_know_gives_way_to_the_servers(client, monkeypatch, caplog):
    monkeypatch.setattr(settings, "timezone_name", lambda: "America/Denver")
    somebody = profiles.default_profile()["id"]
    with db() as conn:
        conn.execute("UPDATE profiles SET timezone = 'Mars/Olympus_Mons' WHERE id = ?", (somebody,))
    assert biometrics._tz(somebody) == biometrics._tz(somebody) == ZoneInfo("America/Denver")
    assert [r.message for r in caplog.records].count("This computer doesn't know the time zone 'Mars/Olympus_Mons': days are told by another one") == 1


@pytest.mark.parametrize("odd", ["", "../../etc/passwd", "/etc/passwd", "Mars", "a\0b", "x" * 5000])
def test_no_name_of_a_zone_stops_a_page(monkeypatch, odd):
    monkeypatch.setattr(settings, "timezone_name", lambda: odd)
    assert settings.zone(odd) == ZoneInfo("UTC")


def test_a_recount_that_fails_is_said_and_waits_its_turn(client, monkeypatch, caplog):
    sample_counts._ensure()
    monkeypatch.setattr(sample_counts, "_counted_at", 0.0)
    tried = []

    def broken():
        tried.append(1)
        raise OSError("disk")
    monkeypatch.setattr(sample_counts, "_count", broken)
    monkeypatch.setattr(sample_counts, "_recounting", True)
    sample_counts._recount_in_background()
    assert not sample_counts._recounting and any("Couldn't recount samples: disk" in r.message for r in caplog.records)
    sample_counts._ensure()
    assert tried == [1]


def test_a_section_the_ai_is_not_told_about_is_said_without_its_text(caplog):
    def broken():
        raise ValueError("glucose 250")
    assert ai._safe(broken) is None
    assert "ValueError" in caplog.text and "glucose" not in caplog.text
