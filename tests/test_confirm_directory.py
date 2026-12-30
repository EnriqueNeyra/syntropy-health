"""What's unusual in a weekly directory update is confirmed with the vendor's own list and the address itself, or it waits."""
import json
import re
import subprocess
from pathlib import Path

import pytest
import yaml

from scripts import confirm_directory as confirm
from scripts import refresh_directory as refresh
from scripts import upkeep
from tests.test_directory_refresh import repo

ROOT = Path(__file__).resolve().parents[1]
OLD, NEW = "https://ssproxy.lakeside.example.org/fhir/R4", "https://ihproxy.lakeside.example.org/fhir/R4"


def row(id_, name, url, location=None, network=None, platform="epic"):
    return {"id": id_, "name": name, "platform": platform, "fhir_base_url": url, **({"location": location} if location else {}), **({"network": network} if network else {})}


def brands(*rows):
    """Epic's list, as it publishes it."""
    entries = []
    for i, r in enumerate(rows):
        states = [{"state": s, "country": "US"} for s in re.findall(r"\b[A-Z]{2}\b", r.get("location") or "")]
        entries += [{"fullUrl": f"urn:uuid:e{i}", "resource": {"resourceType": "Endpoint", "id": f"e{i}", "status": "active", "name": r["name"], "address": r["fhir_base_url"],
                                                              "managingOrganization": {"display": r.get("network") or r["name"]}}},
                    {"fullUrl": f"urn:uuid:o{i}", "resource": {"resourceType": "Organization", "id": f"o{i}", "active": True, "name": r["name"], "address": states, "endpoint": [{"reference": f"urn:uuid:e{i}"}]}}]
    return {"resourceType": "Bundle", "entry": entries}


def practices(*rows):
    """eClinicalWorks's list."""
    return {"resourceType": "Bundle", "entry": [{"resource": x} for r in rows for x in (
        {"resourceType": "Endpoint", "id": confirm.code(r).upper(), "address": r["fhir_base_url"]},
        {"resourceType": "Organization", "id": confirm.code(r).upper(), "name": r["name"], "endpoint": [{"reference": f"Endpoint/{confirm.code(r).upper()}"}]})]}


LAKESIDE = row("epic-lakeside", "Lakeside", OLD, "AL, MS", "Lakeside Health System, Inc.")
MOVED = {**LAKESIDE, "fhir_base_url": NEW}
OTHER = row("epic-other", "Prairie Clinic", "https://fhir.prairie.example.org/R4", "NE")


@pytest.fixture()
def judged(tmp_path, monkeypatch):
    """The pull request's text and how much waits, for rows before and after, and what the outside answers."""
    monkeypatch.setattr(refresh, "directory_names", lambda: [])

    def judge(before, after, *, file="epic.json", published=None, says=None, sign_in="ok", down=()):
        root = tmp_path / str(len(list(tmp_path.iterdir())))
        root.mkdir()
        folder = repo(root, {file: before})
        (folder / file).write_text(json.dumps(after))
        rows = after if published is None else published
        asked = []

        def fetch(url):
            asked.append(url)
            if "list" in down:
                raise refresh.Unreachable("down")
            return {refresh.EPIC_R4_URL: {"entry": []}, refresh.EPIC_BRANDS_URL: brands(*rows)}.get(url) or practices(*rows)

        def ask(address):
            asked.append(address)
            if "address" in down:
                raise OSError("down")
            return says if says else ("Lakeside Health Systems", refresh._host({"fhir_base_url": address}))
        it = confirm.Confirmation([{"fhir_base_url": r["fhir_base_url"].rstrip("/"), "status": sign_in} for r in after] if sign_in else None, fetch, ask)
        text, waits = refresh.summary_markdown(root, doubt=it.doubt)
        return text, waits, it.ours, asked
    return judge


def test_a_health_system_on_a_new_server_of_its_own_is_confirmed(judged):
    text, waits, ours, asked = judged([LAKESIDE, OTHER], [MOVED, OTHER])
    assert waits == 0 and not ours and NEW in asked and refresh.EPIC_BRANDS_URL in asked
    assert "Unusual, and confirmed" in text and "waits for review" not in text and "Lakeside moved from ssproxy" in text


@pytest.mark.parametrize("case, why", [
    ({"published": [LAKESIDE, OTHER]}, "our own matching"),                                                        # it's where it was
    ({"published": [OTHER]}, "no longer has it at that address"),
    ({"published": [{**MOVED, "name": "Hillside"}, OTHER]}, "no longer has it at that address"),
    ({"published": [{**MOVED, "network": "Hillside Health, Inc."}, OTHER]}, "no longer has it at that address"),
    ({"down": ("list",)}, "couldn't be read a second time"),
    ({"down": ("address",)}, "didn't answer"),
    ({"sign_in": "portal_error"}, "its sign-in page didn't come up (portal_error)"),
    ({"sign_in": None}, "its sign-in wasn't checked"),
    ({"says": ("Hillside Health", "ihproxy.lakeside.example.org")}, "calls itself something else"),
    ({"says": ("Lakeside Methodist", "ihproxy.lakeside.example.org")}, "calls itself something else"),               # half a name is another's
    ({"says": ("", "ihproxy.lakeside.example.org")}, "calls itself something else"),
    ({"says": ("Lakeside Health Systems", "elsewhere.example.net")}, "belongs to another server"),
])
def test_whatever_doesnt_agree_leaves_it_to_a_person(judged, case, why):
    text, waits, _, _ = judged([LAKESIDE, OTHER], [MOVED, OTHER], **case)
    assert waits == 1 and why in text and "Unusual, and confirmed" not in text


@pytest.mark.parametrize("change, why", [
    ({"name": "Lakeside Partners of Ohio"}, "its name changed"), ({"network": "Hillside Health, Inc."}, "organization it belongs to changed"), ({"location": "OR, WA"}, "other states"),
])
def test_a_move_of_what_isnt_the_same_health_system_waits(judged, change, why):
    text, waits, _, _ = judged([LAKESIDE, OTHER], [{**MOVED, **change}, OTHER], says=("Lakeside Partners of Ohio", "ihproxy.lakeside.example.org"))
    assert waits == 1 and why in text


def test_a_new_health_system_is_confirmed_by_its_list_and_its_address(judged):
    assert judged([OTHER], [OTHER, MOVED])[1] == 0


def test_one_that_leaves_an_address_it_shared_isnt_a_mix_up(judged):
    assert judged([LAKESIDE, {**OTHER, "fhir_base_url": OLD}], [MOVED, {**OTHER, "fhir_base_url": OLD}])[1:3] == (0, False)


def test_a_new_health_system_that_calls_itself_another_waits(judged):
    assert judged([OTHER], [OTHER, MOVED], says=("Somebody", "ihproxy.lakeside.example.org"))[1] == 1


def test_an_address_that_was_anothers_is_confirmed_only_when_its_own_is_gone_and_it_says_who_it_is(judged):
    """A health system whose several brands came together on the plain address of the server they all were on."""
    plain, home = "https://fhir.lakeside.example.org/R4", "https://fhir.lakeside.example.org/HOME/R4"
    before = [row("epic-a", "OneChart", home, None, "The Lakeside Medical Center"), row("epic-b", "Lakeside Medicine", plain)]
    text, waits, ours, _ = judged(before, [{**before[0], "fhir_base_url": plain}])
    assert waits == 0 and not ours and "mixed up" in text.split("Unusual, and confirmed")[1]
    assert judged(before, [{**before[0], "fhir_base_url": plain}], says=("Prairie", "fhir.lakeside.example.org"))[1] == 1


def test_a_mix_up_of_our_own_is_never_confirmed(judged):
    """1 December 2026: sixteen practices got the address of another with the same name, while their own was still in the list."""
    def at(id_, name, code):
        return row(id_, name, f"https://fhir4.healow.com/fhir/r4/{code}", platform="healow")
    before = [at("ecw-aaaaaa", "Allergy Specialists", "AAAAAA"), at("ecw-bbbbbb", "Allergy Specialists Inc", "BBBBBB")]
    mixed = [at("ecw-aaaaaa", "Allergy Specialists", "BBBBBB"), at("ecw-aaaaaa-2", "Allergy Specialists", "AAAAAA")]
    text, waits, ours, asked = judged(before, mixed, file="ecw.json", says=("Allergy Specialists", "fhir4.healow.com"))
    assert waits == 1 and ours and "our own matching" in text and mixed[0]["fhir_base_url"] not in asked
    # And with its own gone there's still nobody to ask whose it is.
    text, waits, ours, _ = judged(before, mixed[:1], file="ecw.json", says=("Allergy Specialists", "fhir4.healow.com"))
    assert waits == 1 and not ours and "doesn't say whose address it is" in text


def test_many_that_only_changed_their_vendors_server_are_confirmed_and_no_others(judged):
    def at(n, host="api.patientfusion.com", code=None):
        return row(f"practicefusion-{n}", f"Practice{n}", f"https://{host}/fhir/v1/{code or f'code-{n:04}'}", platform="practicefusion")
    before = [at(n) for n in range(400)]
    after = [at(n, "api.practicefusion.com") for n in range(100)] + before[100:]
    entry = refresh.VENDORS["practicefusion"]
    fetched = dict(zip(("before", "after"), (before, after)))
    pairs = list(zip(before, after))[:100]

    def doubt(pairs, published):
        it = confirm.Confirmation(None, lambda url: None)
        it.lists[entry[0]] = {refresh.address_key(r["fhir_base_url"]): [r] for r in published}
        return it.doubt({"kind": "many moved", "file": entry[0], "pairs": pairs})
    assert doubt(pairs, fetched["after"]) == ""
    assert "no longer has Practice0" in doubt(pairs, fetched["before"])
    swapped = [at(0, "api.practicefusion.com", "code-0001"), *after[2:]]
    assert "another code" in doubt([(before[0], swapped[0])], swapped)
    away = [at(0, "api.example.net"), *after[1:]]
    assert "own server" in doubt([(before[0], away[0])], away)


@pytest.mark.parametrize("kind", ["many gone", "file gone", "something new"])
def test_a_list_that_looks_wrong_cant_confirm_itself(kind):
    def never(url):
        raise AssertionError("nothing to ask")
    assert confirm.Confirmation([], never, never).doubt({"kind": kind, "file": "epic.json", "pairs": []})


def test_an_address_answers_for_itself(monkeypatch):
    """Its name without what every Epic server adds, the host it says it's on, and nothing from where it might send us."""
    class Answer:
        def __init__(self, body): self.body = body
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def read(self, most): return self.body[:most]
    body = json.dumps({"implementation": {"description": "Lakeside Health Systems FHIR Server", "url": NEW}}).encode()
    seen = {}

    def opener(*handlers):
        seen["stays"] = any(isinstance(h, type) and issubclass(h, confirm._StayThere) for h in handlers)
        return type("O", (), {"open": lambda self, req, timeout: seen.update(url=req.full_url) or Answer(body)})()
    monkeypatch.setattr(confirm, "build_opener", opener)
    assert confirm.ask(NEW + "/") == ("Lakeside Health Systems", "ihproxy.lakeside.example.org") and seen == {"stays": True, "url": NEW + "/metadata"}
    assert confirm._StayThere().redirect_request(None, None, 302, "", {}, "https://elsewhere.example.net") is None


@pytest.mark.parametrize("a, b, same", [
    ("Infirmary Health Systems", "Infirmary Health System, Inc.", True), ("Nebraska Medicine", "The Nebraska Medical Center", True), ("ENT & Allergy Associates", "ENT and Allergy Associates", True),
    ("Cincinnati Children's Hospital and Medical Center", "Cincinnati Children's", True), ("Valley Medical Center", "Hudson Valley", False), ("Health System", "Medical Center", False),
    ("University Hospital", "University Medical Center", True), ("Nebraska Methodist", "Nebraska Medicine", False),
])
def test_when_two_names_are_one_health_systems(a, b, same):
    assert (confirm.telling(a) == confirm.telling(b)) == same


def test_the_weekly_job_confirms_and_asks_again_only_while_something_waits_or_failed():
    flow = yaml.safe_load((ROOT / ".github/workflows/directory.yml").read_text())
    gate, refresh_job = flow["jobs"]["needed"]["steps"][0], flow["jobs"]["refresh"]
    assert refresh_job["needs"] == "needed" and refresh_job["if"] == "needs.needed.outputs.go == 'yes'"
    again = [c["cron"] for c in flow[True]["schedule"]][1]
    assert again in gate["env"]["AGAIN"]
    assert "--summarize --confirm" in next(s["run"] for s in refresh_job["steps"] if s.get("id") == "summary")
    assert "MIXED_UP" in refresh_job["steps"][-1]["env"]


@pytest.mark.parametrize("again, waits, last, go", [("false", "false", "success", "yes"), ("true", "false", "success", "no"), ("true", "true", "success", "yes"), ("true", "false", "failure", "yes")])
def test_which_days_it_runs(tmp_path, again, waits, last, go):
    gate = yaml.safe_load((ROOT / ".github/workflows/directory.yml").read_text())["jobs"]["needed"]["steps"][0]["run"]
    (tmp_path / "gh").write_text(f'#!/bin/bash\ncase "$2" in *pulls*) echo {waits};; *) echo {last};; esac\n')
    (tmp_path / "gh").chmod(0o755)
    subprocess.run(["bash", "-eo", "pipefail", "-c", gate], check=True, env={
        "PATH": f"{tmp_path}:/usr/bin:/bin", "AGAIN": again, "GITHUB_REPOSITORY": "a/b", "GITHUB_REPOSITORY_OWNER": "a", "GITHUB_OUTPUT": str(tmp_path / "out")})
    assert (tmp_path / "out").read_text() == f"go={go}\n"


def test_the_owner_hears_of_it_only_after_the_vendors_were_asked_again():
    now = upkeep.when("2026-12-24T17:00:00Z")
    for created, whose in (("2026-12-21T10:00:00Z", "owner"), ("2026-12-22T10:00:00Z", "nobody")):
        pull = {"user": {"login": "an-app[bot]"}, "head": {"ref": "directory-refresh"}, "auto_merge": None, "created_at": created, "number": 7}
        assert upkeep.not_yet(None, pull, now)[0] == whose
