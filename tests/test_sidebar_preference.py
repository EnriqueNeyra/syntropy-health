"""How someone arranged the sections in the sidebar: kept with their account, whatever the sections are called by then."""
from __future__ import annotations

import pytest

from tests.test_accounts import _join, _person, _phone, _signed_in_owner

THEIRS = {"groups": {"top": ["overview", "records"], "health": ["trends"]}, "hidden": ["timeline"]}


def test_an_arrangement_is_kept_and_reset(client):
    assert client.get("/api/preferences").json()["sidebar"] is None
    assert client.put("/api/preferences", json={"sidebar": THEIRS}).json()["sidebar"] == THEIRS
    assert client.get("/api/status").json()["preferences"]["sidebar"] == THEIRS
    # Choosing something else leaves it alone.
    assert client.put("/api/preferences", json={"accent": "teal"}).json()["sidebar"] == THEIRS
    # Hiding something without another order, as the web app sends it.
    assert client.put("/api/preferences", json={"sidebar": {"hidden": ["ask"]}}).json()["sidebar"] == {"groups": {}, "hidden": ["ask"]}
    assert client.put("/api/preferences", json={"sidebar": {"groups": {}, "hidden": []}}).json()["sidebar"] is None


def test_a_section_from_another_version_is_kept_as_it_is(client):
    """The web app decides what the sections are. A server put back a version mustn't lose where a newer one's went."""
    newer = {"groups": {"health": ["scans", "trends"]}, "hidden": ["scans"]}
    assert client.put("/api/preferences", json={"sidebar": newer}).json()["sidebar"] == newer


@pytest.mark.parametrize("bad", [
    {"groups": {"top": ["<b>"]}}, {"groups": {"Not a group": ["ask"]}}, {"hidden": ["x" * 200]}, {"hidden": ["ask"] * 100},
    {"groups": {f"g{i}": ["ask"] for i in range(50)}}, {"hidden": "ask"}, {"hidden": [1]},
])
def test_only_an_arrangement_is_accepted(client, bad):
    assert client.put("/api/preferences", json={"sidebar": bad}).status_code == 422
    assert client.get("/api/preferences").json()["sidebar"] is None


def test_each_person_has_their_own(raw_client):
    client = _signed_in_owner(raw_client)
    maria, _ = _join(client, _person(client, "Maria"))
    client.put("/api/preferences", json={"sidebar": THEIRS})
    assert maria.get("/api/status").json()["preferences"]["sidebar"] is None
    maria.put("/api/preferences", json={"sidebar": {"hidden": ["ask"]}})
    assert client.get("/api/preferences").json()["sidebar"] == THEIRS


def test_a_childs_phone_doesnt_rearrange_the_parents_sidebar(raw_client):
    client = _signed_in_owner(raw_client)
    _, anon, token, screens = _phone(client, _person(client, "Kid", "child"))
    assert anon.put("/api/preferences", json={"sidebar": THEIRS}, headers=token).status_code == 403
    assert screens.put("/api/preferences", json={"sidebar": THEIRS}).status_code == 403
    assert client.get("/api/preferences").json()["sidebar"] is None


def test_it_isnt_told_to_whoever_isnt_signed_in(client, raw_client):
    client.put("/api/preferences", json={"sidebar": THEIRS})
    client.cookies.clear()
    assert "preferences" not in client.get("/api/status").json()
