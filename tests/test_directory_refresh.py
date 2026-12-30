"""scripts/refresh_directory.py with made-up vendor lists (no network), and the weekly workflow that runs it."""

import json
import re
import ssl
import subprocess
import sys
import tomllib
from http.client import IncompleteRead
from pathlib import Path
from urllib.error import HTTPError, URLError

import pytest
import yaml

from scripts import refresh_directory as refresh
from scripts.refresh_directory import clean_url, collapse_duplicates, is_listing, merge, readable_name, tidy, tidy_location

ROOT = Path(__file__).resolve().parent.parent
WORKFLOW = (ROOT / ".github" / "workflows" / "directory.yml").read_text()
NEXTGEN = "https://fhir.nextgen.com/nge/prod/fhir-api-r4/fhir/r4"


@pytest.mark.parametrize("name, url", [
    ("TESTemr5new", "https://fhir4.healow.com/fhir/r4/CDABDD"),
    ("TestPracticeELE01", NEXTGEN),
    ("Testtest", NEXTGEN),
    ("Test8080Erika Chavez", "https://fhir4.healow.com/fhir/r4/HBHHCD"),
    ("TestFacilityPiyush Dudhe", "https://fhir4.healow.com/fhir/r4/EGHJDD"),
    ("TestAPLA Health Wellness Center - Baldwin Hills", "https://fhir4.healow.com/fhir/r4/FDECCD"),
    ("Testkelvinlocal", "https://fhir4.healow.com/fhir/r4/FDJHCD"),
    ("Advocare LLCTEST1", "https://fhir4.healow.com/fhir/r4/FEDEBD"),
    ("Faiz NiazTEST Facility, MD", "https://fhir4.healow.com/fhir/r4/AFIFAA"),
    ("Vocational Instruction Project Community ServicesTest", "https://fhir4.healow.com/fhir/r4/ADHBCD"),
    ("Wellmed EMR - TEST2", "https://fhir4.healow.com/fhir/r4/DCHFAD"),
    ("TrainUnity Health Care Inc", "https://fhir4.healow.com/fhir/r4/DFDBCD"),
    ("QA Beth Israel", "https://fhir4.healow.com/fhir/r4/FGJBBA"),
    ("QA - Community Health Centers,Inc", "https://fhir4.healow.com/fhir/r4/CEEFBD"),
    ("Medhost General Hospital - Demo01", "https://fhir.yourcareuniverse.net/tenant/47b7af45"),
    ("ASP41 POD3", "https://fhir4.healow.com/fhir/r4/CBAFDD"),
    ("ASP43AZPOD18AMI", "https://fhir4.healow.com/fhir/r4/JDDBED"),
    ("ECWINDQAPOD1 RTREDE", "https://fhir4.healow.com/fhir/r4/JJJDCD"),
    ("RM POD ASP41AZPOD11 A-MI", "https://fhir4.healow.com/fhir/r4/IAGCED"),
    ("admin", "https://ophthpod05.mmi.prod.fhir.ema-api.com/fhir/r4/"),
    ("POD01 Admin", "https://pod01admin.mmi.prod.fhir.ema-api.com/fhir/r4/"),
    ("Efpod01 Admin", "https://efpod01admin.ef.prod.fhir.ema-api.com/fhir/r4/"),
    ("Pod02", "https://pod02prod.mmi.prod.fhir.ema-api.com/fhir/r4/"),
    ("ophthpod1", "https://ophthpod01.mmi.prod.fhir.ema-api.com/fhir/r4/"),
    ("efpod03test04", "https://efpod03test04.ef.prod.fhir.ema-api.com/fhir/r4/"),
    ("Bellingham ENT", "https://bellinghamentsandbox.mmi.prod.fhir.ema-api.com/fhir/r4/"),       # a real name on a sandbox
    ("Louisiana Gastroenterology Associates, LLC", "https://lagastro-test.mmi.prod.fhir.ema-api.com/fhir/r4/"),
    ("Schweiger Dermatology Group", "https://testapi-sdg.mmi.prod.fhir.ema-api.com/fhir/r4/"),
    ("Default Practice", NEXTGEN),
    ("Default Practice 0002", NEXTGEN),
    ("Model Practice", NEXTGEN),
    ("ZDefault Practice Setup", NEXTGEN),
    ("ASC Payer Default Practice", NEXTGEN),
    ("PPTesting_1", NEXTGEN),
    ("RD59UD1_TestPractice", NEXTGEN),
    ("Prodtest", NEXTGEN),
    ("PFInternalTestUseOnly - Danny Wise", "https://api.patientfusion.com/fhir/r4/v1/1"),
    ("Veradigm_Test_Practice", "https://api.patientfusion.com/fhir/r4/v1/2"),
    ("MyEyeDr Encompass Staging", "https://myeyedrencstg.ef.prod.fhir.ema-api.com/fhir/r4/"),
    ("My Eye Dr QA2", "https://myeyedr-qa2.ef.prod.fhir.ema-api.com/fhir/r4/"),
    ("AdvancedMD SFTP", "https://adpdemo-sftp.mmi.prod.fhir.ema-api.com/fhir/r4/"),
    ("Z Retired Open MRI INC", NEXTGEN),
    ("zzzJordan and Associates Office", "https://zzzjordan.mmi.prod.fhir.ema-api.com/fhir/r4/"),
    ("PRITHIVIRAJ DHARMARAJA, MD INACTIVE", "https://a1.mmi.prod.fhir.ema-api.com/fhir/r4/"),
    ("Internal SAM Environment", "https://fhir4.healow.com/fhir/r4/AAAAAC"),
    ("Internal - Labcorp", "https://fhir4.healow.com/fhir/r4/AAAAAD"),
    ("MSSQL-CPCI Environment SP3", "https://fhir4.healow.com/fhir/r4/AAAAAE"),
    ("MySQL - eCQMs 10e", "https://fhir4.healow.com/fhir/r4/AAAAAF"),
    ("Sales-ecwintl", "https://fhir4.healow.com/fhir/r4/AAAAAG"),
    ("Prod testing EMR - MSSQL", "https://fhir4.healow.com/fhir/r4/AAAAAH"),
    ("APU testing", "https://fhir4.healow.com/fhir/r4/AAAAAI"),
    ("Ambient Listening Testing", "https://a2.mmi.prod.fhir.ema-api.com/fhir/r4/"),
    ("DEV-Family HealthCare Network", "https://fhir4.healow.com/fhir/r4/AAAAAJ"),
    ("Dry Run 2", NEXTGEN),
    ("WAVE 5 Dry Run", NEXTGEN),
    ("Enterprise Chart Family Practice", NEXTGEN),
    ("G2 - TIN A", NEXTGEN),
    ("Alpha Environment Practice 2", NEXTGEN),
    ("Alpha Enterprise Practice 1_1", NEXTGEN),
    ("NextGen Cardiology Practice", NEXTGEN),
    ("NextGen CHC Practice", NEXTGEN),
    ("NextGen UGM Presenters DB", NEXTGEN),
    ("FHIR Medical Practice", "https://a3.mmi.prod.fhir.ema-api.com/fhir/r4/"),
    ("Practice 4", NEXTGEN),
    ("Master Practice", NEXTGEN),
    ("CHC Practice", NEXTGEN),
    ("Optical Practice 1", NEXTGEN),
    ("Train-TALKIATRY MANAGEMENT SERVICES, LLC", "https://fhir4.healow.com/fhir/r4/AAAAAQ"),
    ("TrainUnity Health Care Inc", "https://fhir4.healow.com/fhir/r4/AAAAAR"),
    ("Train - Family Care", "https://fhir4.healow.com/fhir/r4/AAAAAS"),
    ("Z RetiredOsceola Radiology Associates PA", NEXTGEN),
    ("Z RetireGrand Itasca Clinic And Hospital", NEXTGEN),
    ("Z RetirNew Haven Radiology Associates PC", NEXTGEN),
    ("Z RetiWillowbend Diagnostic Imaging PLLC", NEXTGEN),
    ("Z RetEast Bay Medical Imaging Center LLC", NEXTGEN),
    ("Z ReSouthern Connecticut Imaging Centers", NEXTGEN),
    ("Advocare LLCTEST1", "https://fhir4.healow.com/fhir/r4/AAAAAT"),
    ("Faiz NiazTEST Facility, MD", "https://fhir4.healow.com/fhir/r4/AAAAAU"),
    ("HIEMRDEMOTEST Facility", "https://fhir4.healow.com/fhir/r4/AAAAAV"),
    ("TESTQA-Humana, Inc - Enterprise", NEXTGEN),
    ("TESTemr5new", NEXTGEN),
    ("TESTFAMILY HEALTHCARE", "https://fhir4.healow.com/fhir/r4/AAAAAW"),
    ("TESTPRACTICE 1", "https://fhir4.healow.com/fhir/r4/AAAAAX"),
    ("TEST1 CLINIC", "https://fhir4.healow.com/fhir/r4/AAAAAY"),
    ("TEST FAMILY MEDICINE", "https://fhir4.healow.com/fhir/r4/AAAAAZ"),
    ("TestFamily Healthcare", "https://fhir4.healow.com/fhir/r4/AAAABA"),
])
def test_test_systems_and_placeholders_are_not_listed(name, url):
    assert not is_listing(name, url)


@pytest.mark.parametrize("name, url", [
    ("Mark Testa, DO", "https://fhir4.healow.com/fhir/r4/AEFIBD"),
    ("DeBenedictis Testa DPM PA", "https://unioncitypodiatry.mmi.prod.fhir.ema-api.com/fhir/r4/"),
    ("Thomas O Connor Md, Pa Dba Testosteronology", "https://fhir4.healow.com/fhir/r4/AGCCDD"),
    ("NEUROTESTING GROUP, S.C", "https://fhir4.healow.com/fhir/r4/DEHDDD"),
    ("Whitestone Pediatrics", "https://fhir4.healow.com/fhir/r4/GECEBA"),
    ("Qazi Medical Group Inc - NAMM", "https://fhir4.healow.com/fhir/r4/CGJHBA"),
    ("Scituate Podiatry Group, Inc.", "https://fhir-myrecord.cerner.com/r4/sbZmqu"),
    ("Pontchartrain Orthopedics & Sports Medicine", "https://pbjc.mmi.prod.fhir.ema-api.com/fhir/r4/"),
    ("American Medical Administrators, Inc", "https://fhir4.healow.com/fhir/r4/AFCFBD"),
    ("STOF Health Administration", NEXTGEN),
    ("Train Family Clinic", "https://fhir4.healow.com/fhir/r4/AAAAAA"),
    ("Greatest Care Clinic", "https://greatest.mmi.prod.fhir.ema-api.com/fhir/r4/"),
    ("Mass General Brigham", "https://ws-interconnect-fhir.partners.org/Interconnect-FHIR-MU-PRD/api/FHIR/R4"),
    ("EF Podiatry", "https://efpodiatry.mmi.prod.fhir.ema-api.com/fhir/r4/"),
    ("Ad Podiatry Associates", "https://adpodiatry.mmi.prod.fhir.ema-api.com/fhir/r4/"),
    ("Pod Family Medicine", "https://fhir4.healow.com/fhir/r4/AAAAAB"),
    ("Academic Dermatology", "https://academodermatology.mmi.prod.fhir.ema-api.com/fhir/r4/"),
    ("John K. Wildemore, MD, LLC", "https://drwildemore.mmi.prod.fhir.ema-api.com/fhir/r4/"),
    ("Internal Medicine Associates", "https://fhir4.healow.com/fhir/r4/AAAAAK"),
    ("Dev Medical Association", "https://fhir4.healow.com/fhir/r4/AAAAAL"),
    ("Alpha Medical Center - TX", "https://fhir4.healow.com/fhir/r4/AAAAAM"),
    ("Allergy Testing Center", "https://fhir4.healow.com/fhir/r4/AAAAAN"),
    ("Sales Family Medicine", "https://fhir4.healow.com/fhir/r4/AAAAAO"),
    ("MedStar Health Hosted Environment", "https://fhir-myrecord.cerner.com/r4/abc"),
    ("Enterprise Family Practice", NEXTGEN),
    ("ZZ Podiatry LTD", "https://fhir4.healow.com/fhir/r4/AAAAAP"),
    ("Family Practice 2", NEXTGEN),
    ("TESTA FAMILY MEDICINE", "https://fhir4.healow.com/fhir/r4/AAAABB"),
    ("TESTER PEDIATRICS PC", "https://fhir4.healow.com/fhir/r4/AAAABC"),
    ("TESTOSTERONE CLINIC OF OHIO", "https://fhir4.healow.com/fhir/r4/AAAABD"),
    ("TESTING CENTER OF AMERICA", "https://fhir4.healow.com/fhir/r4/AAAABE"),
    ("FASTEST CARE CLINIC", "https://fhir4.healow.com/fhir/r4/AAAABF"),
    ("LATEST HEALTH", "https://fhir4.healow.com/fhir/r4/AAAABG"),
    ("GREATEST CARE", "https://fhir4.healow.com/fhir/r4/AAAABH"),
    ("CONTEST MEDICAL", "https://fhir4.healow.com/fhir/r4/AAAABI"),
    ("ATTEST HEALTH", "https://fhir4.healow.com/fhir/r4/AAAABJ"),
    ("Testa Family", "https://fhir4.healow.com/fhir/r4/AAAABK"),
    ("Z Reynolds Family Practice", NEXTGEN),
    ("Z Riverfield Family Health", NEXTGEN),
])
def test_real_practices_stay_listed(name, url):
    assert is_listing(name, url)


def test_every_data_file_ships_with_a_pip_install():
    project = tomllib.loads((ROOT / "pyproject.toml").read_text())["tool"]["setuptools"]["package-data"]["app"]
    for path in (ROOT / "app" / "data").rglob("*"):
        if path.is_file():
            relative = path.relative_to(ROOT / "app")
            assert any(relative.match(pattern) for pattern in project), relative


def test_addresses_must_be_https_with_a_real_host():
    assert clean_url(" https://fhir.example.org/r4/ ") == "https://fhir.example.org/r4/"
    assert clean_url("https:// pod47.mmi.prod.fhir.ema-api.com/fhir/r4/") == "https://pod47.mmi.prod.fhir.ema-api.com/fhir/r4/"
    for bad in ("http://fhir.example.org/r4", "https://my vision care, pllc.ef.prod.fhir.ema-api.com/fhir/r4/", "fhir.example.org",
                "https://localhost/r4", "https://exa_mple.org/r4", "ftp://fhir.example.org", "https://", "https://user:pw@fhir.example.org/r4"):
        assert clean_url(bad) is None, bad


@pytest.mark.parametrize("given, want", [
    ("Lady Lake, Flori", "Lady Lake, FL"), ("Sun City, Arizo", "Sun City, AZ"), ("Saranac Lake, New Y", "Saranac Lake, NY"),
    ("Sugar Land, Texas", "Sugar Land, TX"), ("Anchorage, 99515", "Anchorage"), ("Manhattan Beach, NA", "Manhattan Beach"),
    ("CHICAGO, IL", "Chicago, IL"), ("san jose, CA", "San Jose, CA"), ("MCALLEN, TX", "McAllen, TX"), ("O'FALLON, MO", "O'Fallon, MO"),
    ("ST. LOUIS, MO", "St. Louis, MO"), ("WINSTON-SALEM, NC", "Winston-Salem, NC"), ("Nassau, Bahamas", "Nassau, Bahamas"),
    ("Hamilton, Bermuda", "Hamilton, Bermuda"), ("WA, OR, MT and more", "WA, OR, MT and more"), ("OH, FL", "OH, FL"), ("TX", "TX"),
    ("Texas", "TX"), ("McKinney, TX", "McKinney, TX"), (None, None), ("", None), ("San Juan, Puerto Rico", "San Juan, PR"),
    ("West Orange, NJ-Ne", "West Orange, NJ"), ("Baytown, TXTX", "Baytown, TX"), ("Key West, FLv", "Key West, FL"), ("Largo, v", "Largo"),
    ("Hartsville, Sc-So", "Hartsville, SC"), ("Aspen, C", "Aspen"), ("., NY", "NY"), ("St. Thomas, US Vi", "St. Thomas, VI"),
    ("Test, NY", None), ("Test_City, AK", None), ("Unspecified City, FL", None),
])
def test_locations_read_the_same_way_everywhere(given, want):
    assert tidy_location(given) == want
    assert tidy_location(want) == want      # once is enough


@pytest.mark.parametrize("given, want", [
    ("Physicians&#39; Group  of   Ohio", "Physicians' Group of Ohio"), ("  Mercy Clinic ,", "Mercy Clinic"), ('"Coastal Dermatology"', "Coastal Dermatology"),
    ("- Family Care -", "Family Care"), ("*Washington County Hospital", "Washington County Hospital"), ("Hope Clinic, Inc.", "Hope Clinic, Inc."),
    ("Acme Medical (Downtown)", "Acme Medical (Downtown)"), ("Smith &amp; Jones Medical Clinic", "Smith & Jones Medical Clinic"),
    ("mercy family clinic", "Mercy Family Clinic"), ("HCA HEALTHCARE", "HCA Healthcare"),
    ("ROUSE FAMILY MEDICAL CLINIC, P.A.", "Rouse Family Medical Clinic, P.A."), ("eClinicalWorks Practice", "eClinicalWorks Practice"),
])
def test_names_are_tidied(given, want):
    vocab = frozenset({"MERCY", "FAMILY", "CLINIC", "MEDICAL", "HEALTHCARE", "ROUSE"})
    assert refresh.clean_name(given, vocab) == want


def test_one_routine_writes_names_in_ordinary_case():
    vocab = refresh.vocabulary(["Saint Luke's Hospital", "Mercy Medical Center", "Mercy Clinic", "Medical Center",
                                "Family Practice", "Family Care", "Practice Partners", "Hospital of the Lakes"])
    cases = {"ST. LUKE'S HOSPITAL": "St. Luke's Hospital", "MERCY FAMILY PRACTICE, PLLC": "Mercy Family Practice, PLLC",
             "2ND FAMILY CARE OF NY, MD PA": "2nd Family Care of NY, MD PA", "CTMC ER": "CTMC ER", "AACI": "AACI",
             "GI MEDICAL CENTER": "GI Medical Center", "Mercy Clinic": "Mercy Clinic"}
    assert {name: readable_name(name, vocab) for name in cases} == cases
    assert not hasattr(refresh, "display_name")


def row(name, url, **fields):
    return {"name": name, "platform": "epic", "fhir_base_url": url, **fields}


def test_same_name_and_address_is_one_listing_and_saved_ids_still_resolve():
    url = "https://epic.ccf.org/FHIR/api/FHIR/R4"
    existing = [{"id": "epic-cleveland-clinic", **row("Cleveland Clinic", url)},
                {"id": "epic-cleveland-clinic-2", **row("Cleveland Clinic", url, location="OH, FL, PA, NV and more", featured=True)}]
    new = [row("Cleveland Clinic", url), row("CLEVELAND CLINIC", url + "/", location="OH, FL, PA, NV and more")]
    out = merge(existing, collapse_duplicates(new), "epic-")
    assert len(out) == 1
    [only] = out
    assert only["location"] == "OH, FL, PA, NV and more"
    assert {only["id"], *only["former_ids"]} == {"epic-cleveland-clinic", "epic-cleveland-clinic-2"} and only["featured"]


def test_a_practice_at_different_places_on_one_address_stays_separate():
    rows = [row("St Lukes", NEXTGEN, location="Tampa, FL"), row("St Lukes", NEXTGEN, location="Boise, ID"), row("St Lukes", NEXTGEN)]
    assert sorted(r.get("location", "") for r in collapse_duplicates(rows)) == ["Boise, ID", "Tampa, FL"]


def test_a_practice_with_two_sites_on_one_address_keeps_each_id_with_its_site():
    existing = [{"id": "nextgen-a", **row("St Lukes", NEXTGEN, location="Tampa, FL")}, {"id": "nextgen-b", **row("St Lukes", NEXTGEN, location="Boise, ID")}]
    for new in ([row("St Lukes", NEXTGEN, location="Boise, ID"), row("St Lukes", NEXTGEN, location="Tampa, FL")],
                [row("St Lukes", NEXTGEN, location="Tampa, FL"), row("St Lukes", NEXTGEN, location="Boise, ID")]):
        assert {e["id"]: e["location"] for e in merge(existing, new, "nextgen-")} == {"nextgen-a": "Tampa, FL", "nextgen-b": "Boise, ID"}


def test_two_systems_with_one_name_on_different_addresses_stay_separate():
    rows = [row("Memorial Health", "https://oh/R4"), row("Memorial Health", "https://ga/R4")]
    assert len(collapse_duplicates(rows)) == 2


def test_practices_sharing_an_address_are_not_mistaken_for_each_other(capsys):
    """NextGen lists 4,000 practices on one address, so an address says nothing about which practice it is."""
    existing = [{"id": f"nextgen-{n.lower()}", **row(n, NEXTGEN)} for n in ("Alpha", "Beta", "Gamma")]
    out = merge(existing, [row("Alpha", NEXTGEN), row("Delta", NEXTGEN)], "nextgen-")
    assert {e["name"]: e["id"] for e in out} == {"Alpha": "nextgen-alpha", "Delta": "nextgen-delta"}
    assert not out[0].get("former_ids") and not out[1].get("former_ids")
    err = capsys.readouterr().err
    assert "dropped (no longer published): Beta" in err and "dropped (no longer published): Gamma" in err


def test_a_renamed_practice_keeps_its_id_when_the_address_is_its_own():
    out = merge([{"id": "epic-old", **row("KP SoCal prod", "https://kp/R4")}], [row("Kaiser Permanente - Southern California", "https://kp/R4")], "epic-")
    assert [e["id"] for e in out] == ["epic-old"]


@pytest.mark.parametrize("closed", [{"location": "GA"}, {}])       # also when nobody knows where it was
def test_a_closed_system_does_not_hand_its_id_to_another_with_the_same_name(closed, capsys):
    existing = [{"id": "epic-oh", **row("Memorial Health", "https://oh/R4", location="OH")},
                {"id": "epic-ga", **row("Memorial Health", "https://ga/R4", **closed)}]
    out = merge(existing, [row("Memorial Health", "https://oh/R4", location="OH")], "epic-")
    assert [e["id"] for e in out] == ["epic-oh"] and not out[0].get("former_ids")
    assert "dropped (no longer published): Memorial Health" in capsys.readouterr().err


def test_a_practice_that_was_renamed_does_not_get_a_namesakes_address():
    """One day two had the same name, and the next one of them had a longer one: its id went to the other, in another state."""
    fl, ma = {"id": "ecw-fl", **row("Allergy Specialists", "https://v/FL", location="Miami, FL")}, {"id": "ecw-ma", **row("Allergy Specialists of Boston", "https://v/MA", location="Boston, MA")}
    out = {e["fhir_base_url"]: e["id"] for e in merge([fl, ma], [row("Allergy Specialists of Miami", "https://v/FL", location="Miami, FL"), row("Allergy Specialists", "https://v/MA", location="Boston, MA")], "ecw-")}
    assert out == {"https://v/FL": "ecw-fl", "https://v/MA": "ecw-ma"}
    # One that really moved, to an address nobody had, still keeps its id.
    out = merge([fl], [row("Allergy Specialists", "https://v/NEW", location="Miami, FL")], "ecw-")
    assert [e["id"] for e in out] == ["ecw-fl"]


def test_no_eclinicalworks_id_is_another_practices_code():
    """Its own code gives a practice its id. One that moves keeps it, so they can differ, but never by naming someone else."""
    rows = json.loads((ROOT / "app/data/institutions/ecw.json").read_text(encoding="utf-8"))
    by_code = {i["fhir_base_url"].rsplit("/", 1)[1].lower(): i for i in rows}
    assert not [i["id"] for i in rows if by_code.get(i["id"].removeprefix("ecw-"), i) is not i]


def test_tidy_applies_every_rule_and_says_what_it_dropped(capsys):
    entries = [row("TestFamily Healthcare", "https://a.example.org/r4"), row("MERCY CLINIC", "https://b.example.org/r4", location="CHICAGO, IL"),
               row("Good Clinic", "http://c.example.org/r4"), row("Good Clinic", "https://my vision care, pllc.example.org/r4")]
    assert tidy(entries, frozenset({"MERCY", "CLINIC"})) == [row("Mercy Clinic", "https://b.example.org/r4", location="Chicago, IL")]
    err = capsys.readouterr().err
    assert "TestFamily Healthcare" in err and "http://c.example.org/r4" in err


def test_tidying_twice_changes_nothing():
    entries = [row("  MERCY  CLINIC ,", "https://b.example.org/r4 ", location="Lady Lake, Flori"), row("Hope&#39;s Place", "https://c.example.org/r4")]
    vocab = frozenset({"MERCY", "CLINIC"})
    once = tidy([dict(e) for e in entries], vocab)
    assert tidy([dict(e) for e in once], vocab) == once


# ---------------------------------------------------------------------------
# Epic's facilities
# ---------------------------------------------------------------------------

def epic_bundle():
    return {"entry": [
        {"resource": {"resourceType": "Endpoint", "id": "e1", "address": "https://mgb/R4"}},
        {"resource": {"resourceType": "Organization", "id": "b1", "name": "Mass General Brigham", "endpoint": [{"reference": "urn:uuid:e1"}]}},
        {"resource": {"resourceType": "Organization", "id": "f1", "name": "MASSACHUSETTS GENERAL HOSPITAL", "partOf": {"reference": "urn:uuid:b1"},
                      "address": [{"city": "BOSTON", "state": "Massachusetts"}]}},
        {"resource": {"resourceType": "Organization", "id": "f2", "name": "Brigham and Women's Hospital", "partOf": {"reference": "urn:uuid:b1"},
                      "address": [{"city": "Boston", "state": "MA"}]}},
        {"resource": {"resourceType": "Organization", "id": "f3", "name": "Mass General Brigham", "partOf": {"reference": "urn:uuid:b1"},
                      "address": [{"city": "Salem", "state": "MA"}]}},
        {"resource": {"resourceType": "Organization", "id": "f4", "name": "Brigham and Women's Hospital", "partOf": {"reference": "urn:uuid:b1"},
                      "address": [{"city": "Boston", "state": "MA"}]}},
    ]}


def test_epic_facility_names_are_kept_for_search():
    [brand] = refresh.epic_entries({"brands": epic_bundle(), "r4": {"entry": []}})
    # Each facility once, and the one named like its brand only for its town.
    assert brand["facilities"] == ["Brigham and Women's Hospital|Boston|MA", "MASSACHUSETTS GENERAL HOSPITAL|Boston|MA", "|Salem|MA"]
    assert brand["location"] == "Boston, MA" or brand["location"] == "MA"


def test_facilities_are_written_apart_from_the_listings(tmp_path):
    entries = refresh.epic_entries({"brands": epic_bundle(), "r4": {"entry": []}})
    [listing] = merge([], entries, "epic-")
    assert "facilities" not in listing      # API responses stay small
    path = tmp_path / "facilities.tsv"
    refresh.write_facilities(path, entries)
    lines = path.read_text().splitlines()
    assert lines[0] == "epic-mass-general-brigham\t\tSalem\tMA"
    assert lines[1] == "epic-mass-general-brigham\tBrigham and Women's Hospital\tBoston\tMA"


def test_a_refresh_of_one_vendor_keeps_the_others_facilities(tmp_path):
    path = tmp_path / "facilities.tsv"
    path.write_text("epic-old\tStale Site\t\t\noracle-x\tOracle Site\t\t\n")
    entries = refresh.epic_entries({"brands": epic_bundle(), "r4": {"entry": []}})
    merge([], entries, "epic-")
    refresh.write_facilities(path, entries, replace_prefix="epic-")
    text = path.read_text()
    assert "Stale Site" not in text and "Oracle Site" in text and "Brigham and Women" in text


# ---------------------------------------------------------------------------
# A whole run
# ---------------------------------------------------------------------------

@pytest.fixture
def scratch_directory(tmp_path, monkeypatch):
    folder = tmp_path / "institutions"
    folder.mkdir()
    monkeypatch.setattr(refresh, "DIRECTORY", folder)
    monkeypatch.setattr(refresh, "FACILITIES", tmp_path / "facilities.tsv")
    monkeypatch.setattr(refresh, "STATUS_FILE", tmp_path / "sign_in_status.json")
    monkeypatch.setattr(refresh, "REPO_ROOT", tmp_path)
    return folder


def medhost_rows(n):
    return [{"facilityName": f"County Hospital {i}", "serviceBaseUrl": f"https://fhir.example.org/tenant/{i}"} for i in range(n)]


def _on(monkeypatch, day):
    class Day(refresh.date):
        @classmethod
        def today(cls):
            return cls.fromisoformat(day)
    monkeypatch.setattr(refresh, "date", Day)


def test_a_vendor_whose_server_is_down_fails_the_run_only_once_it_has_lasted(scratch_directory, monkeypatch, tmp_path, capsys):
    """MEDHOST's server answered nobody for days, and each run failed and kept every other vendor's update waiting."""
    status, up = tmp_path / "sign_in_status.json", [False]
    status.write_text(json.dumps({"checked": "2027-01-04", "servers": {"https://a": {"status": "portal_error"}}, "watching": {}}))

    def fetch(url):
        if url == refresh.MEDHOST_URL and not up[0]:
            raise refresh.Unreachable("TimeoutError: timed out")
        return medhost_rows(3) if url == refresh.MEDHOST_URL else {"resourceType": "Bundle", "entry": []}
    monkeypatch.setattr(refresh, "fetch", fetch)
    failures = tmp_path / "failed.txt"
    for day, code, said in (("2027-01-04", 0, "::warning::medhost"), ("2027-01-11", 0, "::warning::medhost"), ("2027-01-18", 1, "::error::medhost")):
        _on(monkeypatch, day)
        assert refresh.main(["medhost", "--failures", str(failures)]) == code, day
        assert said in capsys.readouterr().out and "medhost" in failures.read_text()
        assert json.loads(status.read_text())["missing_lists"] == {"medhost": "2027-01-04"}
    assert refresh.main(["greenway"]) == 0 and "missing_lists" in json.loads(status.read_text())      # not asked about this time
    up[0] = True
    assert refresh.main(["medhost"]) == 0
    assert json.loads(status.read_text()) == {"checked": "2027-01-04", "servers": {"https://a": {"status": "portal_error"}}, "watching": {}}


def test_the_sign_in_check_leaves_what_the_refresh_noted_beside_it():
    from scripts.check_sign_in import sign_in_status
    assert sign_in_status([], [], {"servers": {}, "missing_lists": {"medhost": "2027-01-04"}}, "2027-01-11") == {
        "checked": "2027-01-11", "servers": {}, "watching": {}, "missing_lists": {"medhost": "2027-01-04"}}


def test_a_list_that_cant_be_understood_fails_the_run_at_once(scratch_directory, monkeypatch, tmp_path):
    monkeypatch.setattr(refresh, "fetch", lambda url: {"unexpected": True})
    assert refresh.main(["medhost"]) == 1
    out = tmp_path / "output"
    for broken in (http_error(403), http_error(404), OSError("No space left on device"), json.JSONDecodeError("an error page", "<html>", 0)):
        monkeypatch.setattr(refresh, "fetch", lambda url, broken=broken: (_ for _ in ()).throw(broken))
        out.write_text("")
        assert refresh.main(["medhost", "--github-output", str(out)]) == 1 and out.read_text() == "read=no\n", broken


def test_what_counts_as_a_server_that_is_down(scratch_directory, monkeypatch, tmp_path):
    out = tmp_path / "output"
    for said, down in ((http_error(500), True), (http_error(503), True), (URLError(TimeoutError("timed out")), True), (http_error(404), False), (b"<html>We moved", False)):
        answers(monkeypatch, *[said] * (len(refresh.RETRY_WAITS) + 1))
        with pytest.raises(Exception) as raised:      # noqa: PT011 - which kind is the question
            refresh.fetch_page("https://example.org/list.json")
        assert isinstance(raised.value, refresh.Unreachable) == down, said
    monkeypatch.setattr(refresh, "fetch", lambda url: (_ for _ in ()).throw(refresh.Unreachable("no network")))
    assert refresh.main(["medhost", "nextgen", "--github-output", str(out)]) == 1 and out.read_text() == "read=no\n", "all at once is this computer"


def test_an_outage_is_counted_from_the_pull_request_that_still_waits(scratch_directory, monkeypatch, tmp_path):
    """Each run starts from main, which doesn't have what last week's pull request noted until that's merged."""
    monkeypatch.setattr(refresh, "fetch", lambda url: (_ for _ in ()).throw(refresh.Unreachable("timed out")))
    _on(monkeypatch, "2027-01-18")
    status, waiting, out = tmp_path / "sign_in_status.json", tmp_path / "waiting.json", tmp_path / "output"
    main = json.dumps({"checked": "2026-12-28", "servers": {}, "watching": {}})
    for theirs, code in ((None, 0), ({"checked": "2027-01-11", "missing_lists": {"medhost": "2027-01-04"}}, 1), ({"checked": "2026-12-21", "missing_lists": {"medhost": "2026-11-02"}}, 0),
                         ({"checked": "2027-01-11"}, 0), ({"checked": "2027-01-11", "missing_lists": {"medhost": "soon"}}, 0), ([], 0), ({"checked": "2027-01-11", "missing_lists": ["medhost"]}, 0)):
        status.write_text(main)
        waiting.write_text(json.dumps(theirs)) if theirs is not None else waiting.unlink(missing_ok=True)
        out.write_text("")
        assert refresh.main(["medhost", "--waiting", str(waiting), "--github-output", str(out)]) == code, theirs
        assert out.read_text() == "read=yes\n", "the others' lists still merge"
        assert json.loads(status.read_text())["missing_lists"] == {"medhost": "2027-01-04" if code else "2027-01-18"}


def test_a_broken_vendor_does_not_stop_the_others(scratch_directory, monkeypatch, tmp_path):
    def fetch(url):
        if url == refresh.GREENWAY_URL:
            raise refresh.Unreachable("ConnectionResetError: connection reset")
        return medhost_rows(3)
    monkeypatch.setattr(refresh, "fetch", fetch)
    failures = tmp_path / "failed.txt"
    assert refresh.main(["greenway", "medhost", "--failures", str(failures)]) == 0
    assert len(json.loads((scratch_directory / "medhost.json").read_text())) == 3
    assert not (scratch_directory / "greenway.json").exists()
    assert "greenway" in failures.read_text() and "connection reset" in failures.read_text()


def test_a_list_that_shrinks_by_half_is_refused_and_the_old_file_stays(scratch_directory, monkeypatch):
    path = scratch_directory / "medhost.json"
    old = [{"id": f"medhost-{i}", "name": f"County Hospital {i}", "platform": "medhost", "fhir_base_url": f"https://fhir.example.org/tenant/{i}"}
           for i in range(100)]
    path.write_text(json.dumps(old))
    monkeypatch.setattr(refresh, "fetch", lambda url: medhost_rows(10))
    assert refresh.main(["medhost"]) == 1
    assert json.loads(path.read_text()) == old


def test_downloads_accept_a_list_served_as_a_file(monkeypatch):
    """MEDHOST sends its list as application/octet-stream, and refuses a request for JSON and nothing else."""
    seen = {}

    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def read(self, *a):
            return b"[]"

    def urlopen(req, timeout, context=None):
        seen.update(req.header_items())
        assert context is refresh.TLS
        return Response()

    monkeypatch.setattr(refresh, "urlopen", urlopen)
    assert refresh.fetch("https://example.org/list.json") == []
    assert "*/*" in seen["Accept"]
    assert refresh.ECW_URL.endswith("/ecwopendev/global/practiceList")     # eClinicalWorks moved it from /external/


class Answer:
    """What urlopen returns: a body to read, or half of one."""

    def __init__(self, body):
        self.body = body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def read(self, *a):
        return self.body


def answers(monkeypatch, *outcomes):
    """Each download gets the next of ``outcomes`` (raised when it's an error); the waits between tries are returned, not slept."""
    left, waits = list(outcomes), []

    def urlopen(req, timeout, context=None):
        outcome = left.pop(0)
        if isinstance(outcome, BaseException):
            raise outcome
        return Answer(outcome)

    monkeypatch.setattr(refresh, "urlopen", urlopen)
    # The script's own name for it. time.sleep itself belongs to every thread in the process: with it replaced, the
    # thread that watches for a frozen machine (tests/pauses.py) stops sleeping, and fills this list until memory runs out.
    monkeypatch.setattr(refresh, "sleep", waits.append)
    return left, waits


def http_error(code):
    return HTTPError("https://example.org/list.json", code, "the server's words", None, None)


@pytest.mark.parametrize("problem", [
    http_error(500),                                    # TruBridge's gateway, 30 November 2026: the week's only failure
    http_error(404),                                    # the same gateway, between two good answers
    http_error(503),
    http_error(429),
    URLError(TimeoutError("timed out")),
    ConnectionResetError("connection reset by peer"),
    IncompleteRead(b"[{"),
    b"<html>Bad gateway</html>",                        # an error page sent as a 200
    b'[{"facilityName": "County Hosp',                  # a connection closed halfway
])
def test_a_download_that_fails_for_a_passing_reason_is_tried_again(monkeypatch, problem):
    left, waits = answers(monkeypatch, problem, problem, b'[{"facilityName": "County Hospital"}]')
    assert refresh.fetch("https://example.org/list.json") == [{"facilityName": "County Hospital"}]
    assert left == [] and waits == list(refresh.RETRY_WAITS[:2])


def test_a_download_that_keeps_failing_gives_up_with_what_the_server_said(monkeypatch):
    tries = len(refresh.RETRY_WAITS) + 1
    left, waits = answers(monkeypatch, *[http_error(500)] * tries, b"[]")
    with pytest.raises(refresh.Unreachable, match="500"):
        refresh.fetch("https://example.org/list.json")
    assert left == [b"[]"] and waits == list(refresh.RETRY_WAITS)      # every wait once, and no try after the last
    assert sum(refresh.RETRY_WAITS) <= 300                             # nine vendors share a twenty-minute job


@pytest.mark.parametrize("problem", [
    http_error(403),                                    # the address is wrong or closed to us: asking again won't open it
    http_error(410),
    URLError(ssl.SSLCertVerificationError(1, "unable to get local issuer certificate")),    # open.epic.com, November 2026
    ssl.SSLCertVerificationError(1, "certificate has expired"),
])
def test_a_download_refused_for_good_is_not_tried_again(monkeypatch, problem):
    left, waits = answers(monkeypatch, problem, b"[]")
    with pytest.raises(type(problem)):
        refresh.fetch("https://example.org/list.json")
    assert left == [b"[]"] and waits == []


def test_a_paged_list_asks_again_for_the_page_that_failed_not_the_whole_list(monkeypatch):
    def page(n, more):
        return json.dumps({"resourceType": "Bundle", "entry": [{"fullUrl": f"urn:{n}"}],
                           "link": [{"relation": "next", "url": f"https://example.org/list?page={n + 1}"}] if more else []}).encode()
    left, waits = answers(monkeypatch, page(1, True), http_error(502), page(2, False))
    bundle = refresh.fetch("https://example.org/list")
    assert [e["fullUrl"] for e in bundle["entry"]] == ["urn:1", "urn:2"]
    assert left == [] and waits == [refresh.RETRY_WAITS[0]]


def test_a_vendor_whose_server_recovers_is_refreshed_and_the_run_passes(scratch_directory, monkeypatch, tmp_path):
    answers(monkeypatch, http_error(500), json.dumps(medhost_rows(3)).encode())
    failures = tmp_path / "failed.txt"
    assert refresh.main(["medhost", "--failures", str(failures)]) == 0
    assert len(json.loads((scratch_directory / "medhost.json").read_text())) == 3
    assert failures.read_text() == ""


def test_written_files_can_be_read_by_the_app(tmp_path):
    path = tmp_path / "x.json"
    refresh.write_json(path, [1], indent=0)
    assert path.read_text() and (sys.platform == "win32" or path.stat().st_mode & 0o777 == 0o644)


def test_a_file_is_replaced_whole_or_not_at_all(tmp_path, monkeypatch):
    path = tmp_path / "x.json"
    path.write_text("[1]")
    monkeypatch.setattr(refresh.os, "replace", lambda *a: (_ for _ in ()).throw(OSError("disk full")))
    with pytest.raises(OSError):
        refresh.write_json(path, [2], indent=0)
    assert path.read_text() == "[1]" and [p.name for p in tmp_path.iterdir()] == ["x.json"]


def repo(tmp_path, files):
    run = lambda *a: subprocess.run(["git", *a], cwd=tmp_path, check=True, capture_output=True)     # noqa: E731
    run("init", "-q")
    run("config", "user.email", "t@example.org")
    run("config", "user.name", "t")
    folder = tmp_path / "app" / "data" / "institutions"
    folder.mkdir(parents=True)
    for name, rows in files.items():
        (folder / name).write_text(json.dumps(rows))
    run("add", ".")
    run("commit", "-qm", "x")
    return folder


def test_a_changed_host_or_many_moves_wait_for_a_person(tmp_path):
    a = {"id": "a", "name": "A", "platform": "epic", "fhir_base_url": "https://a.example.org/r4"}
    b = {"id": "b", "name": "B", "platform": "epic", "fhir_base_url": "https://b.example.org/r4"}
    folder = repo(tmp_path, {"epic.json": [a, b]})

    same = refresh.summarize(tmp_path)
    assert same["review"] == [] and same["rows"] == [("epic.json", 2, 0, 0, 0)]

    (folder / "epic.json").write_text(json.dumps([{**a, "fhir_base_url": "https://attacker.example.net/r4"}, b]))
    moved = refresh.summarize(tmp_path)
    assert moved["rows"] == [("epic.json", 2, 0, 0, 1)]
    assert any("A" in why and re.search(r"\battacker\.example\.net\b", why) for why in moved["review"])

    (folder / "epic.json").write_text(json.dumps([{**a, "fhir_base_url": "https://a.example.org/r4/new"}, b]))
    assert refresh.summarize(tmp_path)["review"] == []      # the same server, a new path

    rows = [{"id": str(i), "name": str(i), "platform": "epic", "fhir_base_url": f"https://h.example.org/{i}"} for i in range(40)]
    (folder / "many.json").write_text(json.dumps(rows))
    subprocess.run(["git", "add", "."], cwd=tmp_path, check=True)
    subprocess.run(["git", "commit", "-qm", "y"], cwd=tmp_path, check=True)
    (folder / "many.json").write_text(json.dumps([{**r, "fhir_base_url": r["fhir_base_url"] + "/v2"} for r in rows]))
    assert any("40" in why for why in refresh.summarize(tmp_path)["review"])

    (folder / "many.json").write_text(json.dumps(rows[10:]))
    assert refresh.summarize(tmp_path)["review"] == []      # practices close, and there's nothing for a person to do about it


def _reviews(tmp_path, files):
    folder = repo(tmp_path, files)

    def review(name, change):
        (folder / name).write_text(json.dumps(change([dict(r) for r in files[name]])))
        found = refresh.summarize(tmp_path)["review"]
        (folder / name).write_text(json.dumps(files[name]))
        return found
    return review


def _listings(host, n):
    return [{"id": str(i), "name": f"Place{i}", "platform": "x", "fhir_base_url": f"https://{host}/{i}"} for i in range(n)]


def _moved(n, host, **more):
    return lambda rows: [{**r, **{k: v + r["id"] for k, v in more.items()}, "fhir_base_url": f"https://{host}/{r['id']}"} if i < n else r for i, r in enumerate(rows)]


def test_practices_move_among_their_vendors_servers_and_close_without_anyone(tmp_path):
    """Every weekly update that autumn waited for the owner, over what happens every week. The most were 65 moved and 20 gone, of 3,600."""
    review = _reviews(tmp_path, {"practicefusion.json": _listings("api.patientfusion.com", 3600)})
    assert review("practicefusion.json", _moved(65, "api.practicefusion.com")) == []
    assert review("practicefusion.json", _moved(65, "api.practicefusion.com", id="new-")) == []
    assert review("practicefusion.json", lambda rows: rows[20:]) == []
    assert len(review("practicefusion.json", _moved(200, "api.practicefusion.com"))) == 1, "far more than in a week"
    assert len(review("practicefusion.json", lambda rows: rows[100:])) == 1, "far more than in a week"
    for host in ("api.practicefusion.com.example.net", "xapi.practicefusion.com", "example.net", "api.practicefusion.com:8443"):
        assert len(review("practicefusion.json", _moved(1, host))) == 1, host
        assert len(review("practicefusion.json", _moved(1, host, id="new-"))) == 1, "gone, and back somewhere else"


def test_a_health_system_moves_only_to_epics_hosting_without_anyone(tmp_path):
    review = _reviews(tmp_path, {"epic.json": _listings("fhir.stelsewhere.org", 40)})
    for host in ("epicproxy.et1355.epichosted.com", "FHIR.stelsewhere.org"):
        assert review("epic.json", _moved(1, host)) == [], host
    for host in ("fhir2.stelsewhere.org", "fhir.stelsewhere.org.example.net", "x.epichosted.com", "epicproxy.et1355.epichosted.com.example.net", "fhir.stelsewhere.org:8443"):
        assert len(review("epic.json", _moved(1, host))) == 1, host
    # A new one on a server the list never had, whether or not another left: someone looks, unless Epic runs it.
    joined = {"id": "n", "name": "Riverside", "platform": "x", "fhir_base_url": "https://fhir.riverside.example.com/r4"}
    for left in (0, 1):
        assert len(review("epic.json", lambda rows, left=left: rows[left:] + [joined])) == 1
        for host in ("fhir.stelsewhere.org", "epicproxy.et1355.epichosted.com"):
            assert review("epic.json", lambda rows, host=host, left=left: rows[left:] + [{**joined, "fhir_base_url": f"https://{host}/r4"}]) == [], host
    assert review("epic.json", lambda rows: rows[10:]) == [] and len(review("epic.json", lambda rows: rows[11:])) == 1


def test_mixed_up_listings_and_a_list_thats_gone_wait_for_a_person(tmp_path):
    def at(id_, code):
        return {"id": id_, "name": f"Practice {id_}", "platform": "healow", "fhir_base_url": f"https://fhir4.healow.com/fhir/r4/{code}"}
    rows = [at("a", "AA"), at("b", "BB")]
    folder = repo(tmp_path, {"ecw.json": rows, "medhost.json": []})
    (folder / "ecw.json").write_text(json.dumps([at("a", "CC"), at("b", "BB")]))
    assert refresh.summarize(tmp_path)["review"] == []      # one that moved, to an address nobody had
    for mixed in ([at("a", "BB"), at("b", "AA")], [at("a", "BB"), at("a-2", "AA")]):
        (folder / "ecw.json").write_text(json.dumps(mixed))
        assert any("mixed up" in why for why in refresh.summarize(tmp_path)["review"])
    (folder / "ecw.json").write_text(json.dumps(rows))
    (folder / "medhost.json").unlink()
    assert any("medhost.json is gone" in why for why in refresh.summarize(tmp_path)["review"])


def test_the_weekly_pull_request_merges_by_itself_only_when_everything_was_looked_at():
    """And never on last week's word: that's taken back before anything new is pushed."""
    job = yaml.safe_load(WORKFLOW)["jobs"]
    step = next(s for s in job["pull-request"]["steps"] if "push -f" in s.get("run", ""))
    condition = re.search(r"if (.*); then\n\s*gh pr merge \"\$branch\" --auto", step["run"])[1]
    assert {'"$REVIEW" = 0', '"$READ" = yes', '"$SIGN_INS" = success'} <= set(re.findall(r"\[ (.*?) \]", condition)) and "||" not in condition
    assert job["refresh"]["outputs"]["sign_ins"] == "${{ steps.sign_ins.outcome }}" and step["env"]["SIGN_INS"] == "${{ needs.refresh.outputs.sign_ins }}"
    assert 0 < step["run"].index("--disable-auto\n") < step["run"].index("push -f") < step["run"].index("--auto --rebase")


def test_the_servers_that_are_vendors_own_are_the_ones_in_use():
    for name, servers in refresh.OWN_SERVERS.items():
        hosts = {refresh.urlsplit(i["fhir_base_url"]).hostname for i in json.loads((ROOT / "app/data/institutions" / name).read_text())}
        others = [h for h in hosts if not re.fullmatch(servers, h)]
        assert hosts - set(others) and (name == "epic.json" or not others), (name, others[:5])


def test_a_new_listing_on_a_server_its_list_never_had_waits_for_a_person(tmp_path):
    a = {"id": "a", "name": "Alpha", "platform": "epic", "fhir_base_url": "https://fhir.alpha.example.org/r4"}
    folder = repo(tmp_path, {"epic.json": [a]})
    for url, waits in (("https://fhir.riverside.example.com/r4", True), ("https://epicproxy.et1355.epichosted.com.example.net/r4", True), ("https://fhir.alpha.example.org:8443/r4", True),
                       ("https://fhir.alpha.example.org/r4/two", False), ("https://epicproxy.et1355.epichosted.com/r4", False)):
        (folder / "epic.json").write_text(json.dumps([a, {**a, "id": "n", "name": "Riverside", "fhir_base_url": url}]))
        assert any("Riverside is new, on" in why for why in refresh.summarize(tmp_path)["review"]) == waits, url


def test_mixed_up_listings_and_a_list_thats_gone_wait_for_a_person(tmp_path):
    def at(id_, code):
        return {"id": id_, "name": f"Practice {id_}", "platform": "healow", "fhir_base_url": f"https://fhir4.healow.com/fhir/r4/{code}"}
    rows = [at("a", "AA"), at("b", "BB")]
    folder = repo(tmp_path, {"ecw.json": rows, "medhost.json": []})
    (folder / "ecw.json").write_text(json.dumps([at("a", "CC"), at("b", "BB")]))
    assert refresh.summarize(tmp_path)["review"] == []      # one that moved, to an address nobody had
    for mixed in ([at("a", "BB"), at("b", "AA")], [at("a", "BB"), at("a-2", "AA")], [at("a", "BB"), at("b", "CC")]):
        (folder / "ecw.json").write_text(json.dumps(mixed))
        assert any("mixed up" in why for why in refresh.summarize(tmp_path)["review"])
    (folder / "ecw.json").write_text(json.dumps(rows))
    (folder / "medhost.json").unlink()
    assert any("medhost.json is gone" in why for why in refresh.summarize(tmp_path)["review"])


def test_the_weekly_pull_request_merges_by_itself_only_when_everything_was_looked_at():
    """And never on last week's word: that's taken back before anything new is pushed."""
    job = yaml.safe_load(WORKFLOW)["jobs"]
    step = next(s for s in job["pull-request"]["steps"] if "push -f" in s.get("run", ""))
    condition = re.search(r"if (.*); then\n\s*gh pr merge \"\$branch\" --auto", step["run"])[1]
    assert {'"$REVIEW" = 0', '"$READ" = yes', '"$SIGN_INS" = success'} <= set(re.findall(r"\[ (.*?) \]", condition)) and "||" not in condition
    assert job["refresh"]["outputs"]["sign_ins"] == "${{ steps.sign_ins.outcome }}" and step["env"]["SIGN_INS"] == "${{ needs.refresh.outputs.sign_ins }}"
    assert not re.search(r"\bif .*\$\(gh ", step["run"].split("gh pr view")[0]), "a question that fails inside an if doesn't stop the step"
    assert 0 < step["run"].index("--disable-auto\n") < step["run"].index("push -f") < step["run"].index("--auto --rebase")


def test_the_servers_that_are_vendors_own_are_the_ones_in_use():
    for name, servers in refresh.OWN_SERVERS.items():
        hosts = {refresh.urlsplit(i["fhir_base_url"]).hostname for i in json.loads((ROOT / "app/data/institutions" / name).read_text())}
        others = [h for h in hosts if not re.fullmatch(servers, h)]
        assert hosts - set(others) and (name == "epic.json" or not others), (name, others[:5])


def test_the_pull_request_text_stays_under_githubs_limit_however_many_sign_ins_fail(tmp_path):
    # The first check of every eClinicalWorks practice found 1,074 error pages, and GitHub refused the text that listed them.
    repo(tmp_path, {"epic.json": [{"id": "a", "name": "A", "platform": "epic", "fhir_base_url": "https://a.example.org/r4"}]})
    report = tmp_path / "sign-in.json"
    failed = [{"status": "error_page", "names": [f"Practice {i:04}"], "platform": "ecw", "detail": "x" * 200} for i in range(1100)]
    failed += [{"status": "client_unknown", "names": [f"System {i}"], "platform": "epic", "detail": "OAuth2 Error"} for i in range(3)]
    report.write_text(json.dumps([*failed, {"status": "ok", "names": ["Fine"], "platform": "epic", "detail": ""}]))
    body, _ = refresh.summary_markdown(tmp_path, report)
    assert len(body) < 65536
    assert "1 of 1104 servers" in body
    assert body.count("`client_unknown`") == 3 and body.count("`error_page` Practice") == refresh.SIGN_INS_LISTED
    assert f"and {1100 - refresh.SIGN_INS_LISTED} more `error_page`" in body


def test_sign_in_check_age_is_reported(tmp_path, capsys):
    status = tmp_path / "s.json"
    status.write_text(json.dumps({"checked": "2026-10-03", "servers": {}}))
    assert refresh.check_fresh(status, 21, today="2026-10-20") == 0
    assert refresh.check_fresh(status, 21, today="2026-10-30") == 1
    out = capsys.readouterr().out
    assert "27 days" in out and "Directory refresh workflow" in out
    assert refresh.check_fresh(status, 21, today="2026-10-30", warn_only=True) == 0
    status.write_text("{}")
    assert refresh.check_fresh(status, 21, today="2026-10-30") == 1


def test_the_workflow_cannot_hide_a_failure():
    assert re.search(r"defaults:\s+run:\s+shell: bash", WORKFLOW)     # bash -eo pipefail, so `| tee` keeps a crash's status
    assert "|| true\n" not in WORKFLOW.split("Open or update")[0]
    assert "--failures" in WORKFLOW


def test_the_workflow_refreshes_without_the_app_and_says_what_is_missing():
    # The refresh job never has the app's token; the pull-request job, which does, says when there's no app.
    assert WORKFLOW.index("name: Refresh") < WORKFLOW.index("ISSUE_APP_CLIENT_ID isn't set")
    assert "actions/upload-artifact" in WORKFLOW and "Open or update the pull request" in WORKFLOW
    assert re.search(r"name: Open or update the pull request\n\s+if: .*HAS_APP == 'true'", WORKFLOW)
    assert "Settings" in WORKFLOW.split("ISSUE_APP_CLIENT_ID isn't set")[1].split("\n")[0]


def test_auto_merge_waits_when_a_person_should_look():
    assert '"$REVIEW" = 0' in WORKFLOW
    assert '"$DROPPED"' not in WORKFLOW
    assert "app/data/facilities.tsv" in WORKFLOW


def test_a_vendor_that_leaves_out_its_intermediate_certificate_is_still_checked_to_a_root():
    """open.epic.com sends only its own certificate. The refresh supplies DigiCert's intermediate, and doesn't let it stand
    in for a root (Python 3.13 would, with its partial-chain default)."""
    import ssl
    context = refresh.tls_context()
    assert not context.verify_flags & getattr(ssl, "VERIFY_X509_PARTIAL_CHAIN", 0)
    assert context.verify_mode == ssl.CERT_REQUIRED and context.check_hostname
    subjects = [dict(x[0] for x in cert["subject"]).get("commonName") for cert in context.get_ca_certs()]
    assert "DigiCert Global G2 TLS RSA SHA256 2020 CA1" in subjects

