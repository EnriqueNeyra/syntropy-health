"""What's unusual in a weekly directory update is confirmed with the vendor's own list and the address itself, or it waits."""
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from scripts import confirm_directory as confirm
from scripts import refresh_directory as refresh
from scripts import upkeep
from tests.test_directory_refresh import repo

ROOT = Path(__file__).resolve().parents[1]
OLD, NEW = "https://ssproxy.lakeside.example/fhir/R4", "https://ihproxy.lakeside.example/fhir/R4"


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
        {"resourceType": "Endpoint", "id": code(r).upper(), "address": r["fhir_base_url"]},
        {"resourceType": "Organization", "id": code(r).upper(), "name": r["name"], "endpoint": [{"reference": f"Endpoint/{code(r).upper()}"}]})]}


def code(r):
    return r["fhir_base_url"].rsplit("/", 1)[-1]


LAKESIDE = row("epic-lakeside", "Lakeside", OLD, "AL, MS", "Lakeside Health System, Inc.")
MOVED = {**LAKESIDE, "fhir_base_url": NEW}
OTHER = row("epic-other", "Prairie Clinic", "https://fhir.prairie.example/R4", "NE")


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
    ({"says": ("Hillside Health", "ihproxy.lakeside.example")}, "calls itself something else"),
    ({"says": ("Lakeside Methodist", "ihproxy.lakeside.example")}, "calls itself something else"),               # half a name is another's
    ({"says": ("", "ihproxy.lakeside.example")}, "calls itself something else"),
    ({"says": ("Lakeside Health Systems", "elsewhere.example.net")}, "belongs to another server"),
])
def test_whatever_doesnt_agree_leaves_it_to_a_person(judged, case, why):
    text, waits, _, _ = judged([LAKESIDE, OTHER], [MOVED, OTHER], **case)
    assert waits == 1 and why in text and "Unusual, and confirmed" not in text


@pytest.mark.parametrize("change, why", [
    ({"name": "Lakeside Partners of Ohio"}, "its name changed"), ({"network": "Hillside Health, Inc."}, "organization it belongs to changed"), ({"location": "OR, WA"}, "other states"),
])
def test_a_move_of_what_isnt_the_same_health_system_waits(judged, change, why):
    text, waits, _, _ = judged([LAKESIDE, OTHER], [{**MOVED, **change}, OTHER], says=("Lakeside Partners of Ohio", "ihproxy.lakeside.example"))
    assert waits == 1 and why in text


def test_a_new_health_system_is_confirmed_by_its_list_and_its_address(judged):
    assert judged([OTHER], [OTHER, MOVED])[1] == 0


def test_one_that_leaves_an_address_it_shared_isnt_a_mix_up(judged):
    """Nor is it confirmed: whoever stays there may be the same one."""
    stays = {**LAKESIDE, "id": "epic-lakeside-kids", "name": "Lakeside Kids", "fhir_base_url": OLD}
    assert judged([LAKESIDE, stays], [MOVED, stays])[1:3] == (1, False)


def test_a_new_health_system_that_calls_itself_another_waits(judged):
    assert judged([OTHER], [OTHER, MOVED], says=("Somebody", "ihproxy.lakeside.example"))[1] == 1


def test_an_address_that_was_anothers_is_confirmed_only_when_its_own_is_gone_and_it_says_who_it_is(judged):
    """A health system whose several brands came together on the plain address of the server they all were on."""
    plain, home = "https://fhir.lakeside.example/R4", "https://fhir.lakeside.example/HOME/R4"
    before = [row("epic-a", "OneChart", home, None, "The Lakeside Medical Center"), row("epic-b", "Lakeside Medicine", plain)]
    text, waits, ours, _ = judged(before, [{**before[0], "fhir_base_url": plain}])
    assert waits == 0 and not ours and "mixed up" in text.split("Unusual, and confirmed")[1]
    assert judged(before, [{**before[0], "fhir_base_url": plain}], says=("Prairie", "fhir.lakeside.example"))[1] == 1


def test_a_mix_up_of_our_own_is_never_confirmed(judged):
    """1 December 2026: sixteen practices got the address of another with the same name, while their own was still in the list."""
    def at(id_, name, code):
        return row(id_, name, f"https://fhir4.healow.com/fhir/r4/{code}", platform="healow")
    before = [at("ecw-aaaaaa", "Allergy Specialists", "AAAAAA"), at("ecw-bbbbbb", "Allergy Specialists Inc", "BBBBBB")]
    mixed = [at("ecw-aaaaaa", "Allergy Specialists", "BBBBBB"), at("ecw-aaaaaa-2", "Allergy Specialists", "AAAAAA")]
    text, waits, ours, asked = judged(before, mixed, file="ecw.json", says=("Allergy Specialists", "fhir4.healow.com"))
    assert waits == 1 and ours and "our own matching" in text and mixed[0]["fhir_base_url"] not in asked
    # And when it has another name there since the same week, as those sixteen did.
    renamed = [mixed[0], {**mixed[1], "name": "Allergy Specialists of the South"}]
    assert judged(before, renamed, file="ecw.json")[1:3] == (1, True)
    # And with its own gone there's still nobody to ask whose it is.
    text, waits, ours, _ = judged(before, mixed[:1], file="ecw.json", says=("Allergy Specialists", "fhir4.healow.com"))
    assert waits == 1 and not ours and "doesn't say whose address it is" in text


def test_many_that_moved_at_once_are_each_asked(judged):
    def at(n, host):
        return row(f"epic-{n}", f"Town{n}", f"https://{host}.town{n}.example/R4")
    before = [at(n, "old") for n in range(40)]
    after = [at(n, "new") for n in range(40)]
    change = {"kind": "many moved", "file": "epic.json", "pairs": list(zip(before, after)), "old": {r["id"]: r for r in before}}

    def doubt(change, says):
        it = confirm.Confirmation([{"fhir_base_url": r["fhir_base_url"], "status": "ok"} for r in after], lambda url: None, says)
        it.lists[change["file"]] = {refresh.address_key(r["fhir_base_url"]): [r] for r in after}
        return it.doubt(change)

    def right(address):
        n = re.search(r"new\.town(\d+)", address)[1]
        return f"Town{n}", f"new.town{n}.example"
    assert doubt(change, right) == ""
    assert "something else" in doubt(change, lambda a: right(a) if ".town39." not in a else ("Hillside", "new.town39.example"))
    assert "doesn't say whose" in doubt({**change, "file": "practicefusion.json"}, right)


def test_a_listing_that_was_renamed_where_it_was_isnt_moved_to_its_namesake(judged):
    """Its address, which it shared, has it under a new name, and another by its old name is somewhere else."""
    there = {**OTHER, "fhir_base_url": OLD}
    renamed = {**LAKESIDE, "id": "epic-lakeside-south", "name": "Lakeside South"}
    text, waits, ours, _ = judged([LAKESIDE, there], [MOVED, renamed, there])
    assert waits == 1 and not ours and "listing with another name" in text


def test_an_epic_server_thats_listed_again_by_another_name_waits_and_isnt_our_mix_up(judged):
    again = row("epic-lakeside-hospital", "Lakeside Hospital", OLD)
    assert judged([LAKESIDE, OTHER], [MOVED, again, OTHER])[1:3] == (1, False)


def test_a_listing_folded_into_one_somewhere_else_waits(judged):
    """Whoever connected to it would connect to the other the next time."""
    second = row("epic-lakeside-2", "Lakeside", "https://fhir.second.example/R4", "AL", "Second, Inc.")
    text, waits, _, _ = judged([LAKESIDE, second, OTHER], [{**MOVED, "former_ids": [second["id"]]}, OTHER])
    assert waits == 1 and "became part of it" in text
    was = {**LAKESIDE, "former_ids": ["epic-long-gone"]}
    assert judged([was, OTHER], [{**MOVED, "former_ids": ["epic-long-gone"]}, OTHER])[1] == 0


def test_a_name_that_several_addresses_go_by_doesnt_say_which(judged):
    """Clinics that share a network's servers, each with an address of its own, or two health systems with one name."""
    twin = row("epic-twin", "Hillside Clinic", "https://ihproxy.lakeside.example/hillside/R4", None, "Lakeside Health System, Inc.")
    text, waits, _, _ = judged([LAKESIDE, twin], [MOVED, twin])
    assert waits == 1 and "more than one address" in text
    namesake = row("epic-namesake", "The Lakeside Hospital", "https://fhir.namesake.example/R4", "OH")
    assert judged([namesake], [namesake, MOVED])[1] == 1
    # The server it left, which is still listed by another name that was there before, isn't a second one.
    left = row("epic-lakeside-health", "Lakeside Health", OLD + "/plain")
    assert judged([LAKESIDE, left], [MOVED, left])[1] == 0


ELSEWHERE = "https://fhir.other-lakeside.example/R4"


@pytest.mark.parametrize("stays, network, location", [
    ({"fhir_base_url": OLD + "/MYCHART"}, "Lakeside Health System, Inc.", "AL"),                        # the first one's address changed too
    ({"fhir_base_url": OLD + "/MYCHART", "name": "Lakeside Health"}, "Lakeside Health System, Inc.", "AL"),
    ({"fhir_base_url": OLD + "/MYCHART", "name": "Riverbend"}, "Lakeside Health System, Inc.", "AL"),   # and its name with it
    ({"name": "Lakeside Health"}, "Lakeside Health System, Inc.", "AL"),                                # it had two names there, and lost one
    (None, None, None),                                                                                 # it isn't listed at all any more
])
def test_a_namesake_that_turns_up_as_one_leaves_isnt_taken_for_it(judged, stays, network, location):
    mine = row("epic-lakeside", "Lakeside", OLD, location, network)
    before = [mine] + ([{**mine, "id": "epic-lakeside-health", "name": "Lakeside Health"}] if stays == {"name": "Lakeside Health"} else [])
    after = [{**mine, "fhir_base_url": ELSEWHERE}] + ([{**mine, "id": "epic-lakeside-health", **stays}] if stays else [])
    text, waits, _, _ = judged([*before, OTHER], [*after, OTHER], says=("Lakeside", "fhir.other-lakeside.example"))
    assert waits == 1 and "Unusual, and confirmed" not in text


def test_a_move_under_one_domain_counts_only_when_its_all_one_health_systems(judged):
    """A company that runs servers for many has them all under its own domain."""
    hosted = {**OTHER, "fhir_base_url": "https://prairie.lakeside.example/R4"}
    text, waits, _, _ = judged([LAKESIDE, hosted], [MOVED, hosted])
    assert waits == 1 and "that several share" in text


@pytest.mark.parametrize("after", ["taken", "unused"])
def test_on_a_server_that_several_share_a_namesake_isnt_taken_for_one_that_closed(after):
    """Clinics on one network's server: one closes, and another there goes by its name from then on."""
    host = "https://fhir.network.example/"
    mine = row("epic-mine", "Lakeside Clinic", host + "closed/R4", "OH", "Network, Inc.")
    others = [row(f"epic-{n}", n, host + n + "/R4", "OH", "Network, Inc.") for n in ("Riverbend", "Hillside")]
    moved = {**mine, "fhir_base_url": host + after + "/R4"}
    it = confirm.Confirmation([{"fhir_base_url": moved["fhir_base_url"], "status": "ok"}], None, lambda address: ("Lakeside Clinic", "fhir.network.example"))
    it.lists["epic.json"] = {refresh.address_key(r["fhir_base_url"]): [r] for r in [moved, *others]}
    for kind in ("mixed", "many moved"):
        assert "a namesake would look the same" in it.doubt({"kind": kind, "file": "epic.json", "pairs": [(mine, moved)], "old": {r["id"]: r for r in [mine, *others]}})


def test_only_what_the_server_it_left_was_already_listed_as_isnt_a_second_one(judged):
    new_there = row("epic-lakeside-health", "Lakeside Health", OLD + "/plain", None, "Lakeside Health System, Inc.")
    text, waits, _, _ = judged([LAKESIDE], [MOVED, new_there])
    assert waits == 1 and "more than one address" in text
    # On one server, each address by that name counts.
    host = "https://fhir.lakeside.example"
    mine, plain, third = row("epic-a", "Lakeside", host + "/HOME/R4"), row("epic-b", "Lakeside Medicine", host + "/R4"), row("epic-c", "Lakeside Hospital", host + "/third/R4")
    after = {**mine, "fhir_base_url": plain["fhir_base_url"]}
    assert judged([mine, plain], [after], says=("Lakeside", "fhir.lakeside.example"))[1] == 0
    assert judged([mine, plain, third], [after, third], says=("Lakeside", "fhir.lakeside.example"))[1] == 1
    # Nor is a clinic there one that only has the network in common.
    clinic = {**new_there, "name": "Riverbend Clinic"}
    assert judged([LAKESIDE, clinic], [MOVED, clinic])[1] == 1


def test_the_words_of_a_name_in_another_order_are_another_name(judged):
    assert judged([OTHER], [OTHER, {**MOVED, "name": "Texas Children's Hospital", "network": "Texas Children's Hospital"}], says=("Children's Health System of Texas", "ihproxy.lakeside.example"))[1] == 1


def test_a_listings_own_name_counts_as_much_as_its_networks(judged):
    assert judged([OTHER], [OTHER, {**MOVED, "network": "Alpine Holdings, Inc."}])[1] == 0


def test_a_list_thats_empty_the_second_time_confirms_nothing(judged):
    text, waits, ours, _ = judged([LAKESIDE, OTHER], [MOVED, OTHER], published=[])
    assert waits == 1 and not ours and "couldn't be read a second time" in text


@pytest.mark.parametrize("answer, ours, said", [("", False, "review=0\nmixed_up=no\n"), ("no", False, "review=1\nmixed_up=no\n"), ("no", True, "review=1\nmixed_up=yes\n")])
def test_the_command_asks_and_says_what_came_of_it(tmp_path, monkeypatch, answer, ours, said):
    (repo(tmp_path, {"epic.json": [LAKESIDE]}) / "epic.json").write_text(json.dumps([MOVED]))
    (tmp_path / "report.json").write_text(json.dumps([{"fhir_base_url": NEW, "status": "ok"}]))
    monkeypatch.setattr(refresh, "REPO_ROOT", tmp_path)

    class Asked:
        def __init__(self, sign_ins):
            assert sign_ins[0]["fhir_base_url"] == NEW
            self.ours = ours

        def doubt(self, change):
            return answer
    monkeypatch.setattr(confirm, "Confirmation", Asked)
    assert refresh.main(["--summarize", "--confirm", "--sign-in-report", str(tmp_path / "report.json"), "--github-output", str(tmp_path / "out")]) == 0
    assert (tmp_path / "out").read_text() == said


@pytest.mark.skipif(sys.platform == "win32", reason="the workflow's own scripts, which run on Linux")
@pytest.mark.parametrize("mixed, code", [("yes", 1), ("no", 0)])
def test_the_job_fails_on_a_mix_up_of_our_own(tmp_path, mixed, code):
    last = yaml.safe_load((ROOT / ".github/workflows/directory.yml").read_text())["jobs"]["refresh"]["steps"][-1]
    assert last["env"]["MIXED_UP"] == "${{ steps.summary.outputs.mixed_up }}"
    ran = subprocess.run(["bash", "-eo", "pipefail", "-c", last["run"]], capture_output=True, text=True,
                         env={"PATH": "/usr/bin:/bin", "MIXED_UP": mixed, "REFRESH": "success", "SIGN_INS": "success", "RUNNER_TEMP": str(tmp_path)})
    assert ran.returncode == code and ("Our own matching" in ran.stdout) == bool(code)


@pytest.mark.parametrize("kind", ["many gone", "file gone", "something new"])
def test_a_list_that_looks_wrong_cant_confirm_itself(kind):
    it = confirm.Confirmation([], None, None)
    it.lists["epic.json"] = {refresh.address_key(OLD): [LAKESIDE]}      # it can be read, and still
    assert "could be broken" in it.doubt({"kind": kind, "file": "epic.json", "pairs": [], "old": {}})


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
    assert confirm.ask(NEW + "/") == ("Lakeside Health Systems", "ihproxy.lakeside.example") and seen == {"stays": True, "url": NEW + "/metadata"}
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


@pytest.mark.skipif(sys.platform == "win32", reason="the workflow's own scripts, which run on Linux")
@pytest.mark.parametrize("again, waits, last, go", [("false", "false", "success", "yes"), ("true", "false", "success", "no"), ("true", "true", "success", "yes"), ("true", "false", "failure", "yes")])
def test_which_days_it_runs(tmp_path, again, waits, last, go):
    gate = yaml.safe_load((ROOT / ".github/workflows/directory.yml").read_text())["jobs"]["needed"]["steps"][0]["run"]
    (tmp_path / "gh").write_text(f'#!/bin/bash\ncase "$2" in *pulls*) echo {waits};; *) echo {last};; esac\n')
    (tmp_path / "gh").chmod(0o755)
    subprocess.run(["bash", "-eo", "pipefail", "-c", gate], check=True, env={
        "PATH": f"{tmp_path}:/usr/bin:/bin", "AGAIN": again, "GITHUB_REPOSITORY": "a/b", "GITHUB_REPOSITORY_OWNER": "a", "GITHUB_OUTPUT": str(tmp_path / "out")})
    assert (tmp_path / "out").read_text() == f"go={go}\n"


def test_the_owner_hears_of_it_only_after_the_vendors_were_asked_again():
    for created, now, whose in (("2026-12-21T10:00:00Z", "2026-12-23T17:00:00Z", "nobody"), ("2026-12-21T10:00:00Z", "2026-12-24T17:00:00Z", "owner"),
                                ("2026-12-23T10:00:00Z", "2026-12-24T17:00:00Z", "owner"), ("2026-12-25T10:00:00Z", "2026-12-25T17:00:00Z", "owner")):
        pull = {"user": {"login": "an-app[bot]"}, "head": {"ref": "directory-refresh"}, "auto_merge": None, "created_at": created, "number": 7}
        assert upkeep.not_yet(None, pull, upkeep.when(now))[0] == whose
