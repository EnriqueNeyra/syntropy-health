"""Results typed in or read from a report: which test a name means, dates, and limits like "<0.5"."""

from datetime import date, timedelta

import pytest

from app.store import lab_catalog
from tests import pauses


def post_labs(client, collected=None, **result):
    body = {"collected": collected or date.today().isoformat(), "results": [{"test": "Ferritin", **result}]}
    return client.post("/api/labs", json=body)


# ---- F080: names mean the right test

@pytest.mark.parametrize("name, code", [
    ("Bilirubin, direct", "1968-7"), ("BILIRUBIN, DIRECT", "1968-7"), ("Direct bilirubin", "1968-7"), ("Bilirubin, total", "1975-2"),
    ("Bilirubin", "1975-2"), ("Microalbumin", "14957-5"), ("Urine microalbumin", "14957-5"), ("UACR", "9318-7"),
    ("Albumin/creatinine ratio", "9318-7"), ("Urea", "3091-6"), ("BUN", "3094-0"), ("Urea nitrogen", "3094-0"), ("GFR", "69405-9"),
    ("eGFR", "69405-9"), ("eGFR (CKD-EPI 2021)", "98979-8"), ("Insulin", "20448-7"), ("Insulin, fasting", "20448-7"),
    ("VITAMIN D,25-OH,TOTAL,IA", "62292-8"), ("LDL cholesterol, direct", "18262-6"), ("T4, free (direct)", "3024-7"), ("Testosterone, Total", "2986-8"),
    ("Glucose, serum", "2345-7"),
])
def test_report_names_mean_the_right_test(name, code):
    assert lab_catalog.loinc_codes(name)[0] == code


def test_a_name_it_doesnt_know_is_left_alone():
    assert lab_catalog.loinc_codes("Bilirubin, delta") == []
    assert lab_catalog.matched_test("Bilirubin, delta") is None
    assert lab_catalog.matched_test("Bilirubin, direct")["name"] == "Bilirubin, direct"


def test_a_name_made_of_brackets_is_answered_at_once():
    import time
    started = time.monotonic()
    assert lab_catalog.loinc_codes("(" * 50_000) == []
    assert pauses.elapsed(started) < 0.5


def test_every_code_in_the_catalog_is_only_listed_once():
    codes = [t["loinc"] for t in lab_catalog.common_labs()]
    assert len(codes) == len(set(codes))


def test_no_code_is_in_two_groups():
    codes = [c for group in lab_catalog.TEST_GROUPS for c in group]
    assert len(codes) == len(set(codes))


def test_a_direct_bilirubin_doesnt_join_the_total_trend(client):
    client.post("/api/labs", json={"collected": "2025-01-01", "results": [
        {"test": "Bilirubin, total", "loinc": "1975-2", "value": 1.0, "unit": "mg/dL"}, {"test": "Bilirubin, direct", "loinc": "1968-7", "value": 0.2, "unit": "mg/dL"}]})
    assert len(client.get("/api/observations", params={"category": "labs"}).json()["items"]) == 2


def test_the_reader_says_which_test_it_filed_a_row_under(client, monkeypatch):
    from app.services import lab_report
    with monkeypatch.context() as patch:
        patch.setattr(lab_report, "read", lambda *a: {"results": [{"test": "Bilirubin, Direct", "value": 0.2}, {"test": "Something else", "value": 1}], "read_as": "text"})
        out = client.post("/api/labs/extract", files={"file": ("r.pdf", b"x", "application/pdf")}, data={"method": "local"}).json()
    assert out["results"][0]["loinc"] == "1968-7" and out["results"][0]["matched_test"] == "Bilirubin, direct"
    assert "matched_test" not in out["results"][1]


# ---- Names as labs print them

@pytest.mark.parametrize("name, unit, test", [
    ("Neutrophils", "%", "Neutrophils %"), ("Neutrophils", "x10E3/uL", "Neutrophils (absolute)"), ("Lymphs", "%", "Lymphocytes %"),
    ("Lymphs (Absolute)", "x10E3/uL", "Lymphocytes (absolute)"), ("EoS", "%", "Eosinophils %"), ("Baso (Absolute)", None, "Basophils (absolute)"),
    ("Immature Grans (Abs)", "x10E3/uL", "Immature granulocytes (absolute)"), ("Immature Granulocytes", "%", "Immature granulocytes %"),
    ("Monocytes(Absolute)", "x10E3/uL", "Monocytes (absolute)"), ("Basophils", "K/uL", "Basophils (absolute)"),
])
def test_a_count_and_its_percent_are_told_apart_by_the_unit(name, unit, test):
    assert lab_catalog.test_for_result(name, unit, False)["name"] == test


def test_a_name_that_could_be_the_count_or_the_percent_waits_for_its_unit():
    assert lab_catalog.test_for_result("Neutrophils", None, False) is None
    assert lab_catalog.known("Neutrophils")


@pytest.mark.parametrize("name, test", [
    ("WBC", "White blood cells"), ("RBC", "Red blood cells"), ("Hgb", "Hemoglobin"), ("Haemoglobin", "Hemoglobin"), ("BUN", "Urea nitrogen (BUN)"),
    ("Carbon Dioxide, Total", "Carbon dioxide (bicarbonate)"), ("Protein, Total", "Protein, total"), ("Globulin, Total", "Globulin"),
    ("AST (SGOT)", "AST"), ("ALT (SGPT)", "ALT"), ("Cholesterol, Total", "Cholesterol, total"), ("LDL Chol Calc (NIH)", "LDL cholesterol (calculated)"),
    ("VLDL Cholesterol Cal", "VLDL cholesterol"), ("T. Chol/HDL Ratio", "Cholesterol/HDL ratio"), ("BUN/Creatinine Ratio", "BUN/creatinine ratio"),
    ("Red cell count", "Red blood cells"), ("RDW (red cell distribution width)", "RDW"), ("MCV (Mean corpuscular volume)", "MCV"),
    ("Folate (Vitamin B9)", "Folate"), ("Total Iron Binding Capacity (TIBC)", "Iron binding capacity (TIBC)"), ("BUN (Urea)", "Urea nitrogen (BUN)"),
    ("Estimated Glomerular Filtration Rate Creatinine (eGFRcr)", "eGFR"), ("Erythrocyte sedimentation rate (ESR)", "Sedimentation rate (ESR)"),
    ("Sex Hormone Binding Globulin (SHBG)", "SHBG"), ("Glucose Level", "Glucose"), ("Serum sodium", "Sodium"), ("Platelet Count", "Platelets"),
    ("Thyroid Stimulating Hormone (TSH)", "TSH"),
])
def test_names_as_labs_print_them_mean_the_common_test(name, test):
    assert lab_catalog.matched_test(name)["name"] == test


@pytest.mark.parametrize("name", ["Calcium (ionized)", "Glucose, CSF", "Protein S", "Bilirubin, delta", "Cortisol:DHEA-S ratio", "HOMA-B",
                                  "Liver fibrosis score", "Osmolality, urine", "Urine", "Blood", "Total", ""])
def test_a_test_that_only_shares_words_with_a_common_one_isnt_it(name):
    assert lab_catalog.loinc_codes(name) == []


# Values a report works out from others, as Mito Health prints them, have standard codes of their own: checked on loinc.org.
@pytest.mark.parametrize("name, code", [
    ("Corrected Calcium", "46099-8"), ("Calcium, corrected", "46099-8"), ("Fibrosis-4 Index (FIB-4)", "98488-0"), ("FIB-4", "98488-0"),
    ("HOMA-IR", "47214-2"), ("TG:HDL-C ratio", "44733-4"), ("Triglyceride/HDL ratio", "44733-4"),
    ("Osmolality, calculated", "18182-6"), ("Calc Osmolality", "18182-6"), ("Osmolality (Calculated)", "18182-6"),
    ("Osmolality", "2692-2"), ("Serum osmolality", "2692-2"), ("Osmolality, measured", "2692-2"),
])
def test_a_value_worked_out_from_others_has_its_own_code(name, code):
    assert lab_catalog.loinc_codes(name) == [code]


def test_a_calculated_osmolality_isnt_the_measured_one():
    """A lab may print both on one report: the gap between them is the point, so they're two histories."""
    assert lab_catalog.series_key("18182-6", lab_catalog.LOINC, None) != lab_catalog.series_key("2692-2", lab_catalog.LOINC, None)
    assert lab_catalog.matched_test("LDL Chol Calc (NIH)")["loinc"] == "13457-7"      # elsewhere "calculated" is still just how


def test_a_result_saved_with_no_code_joins_the_test_its_name_now_means():
    """Saved before these codes were known, under the name printed: its history is the coded test's."""
    for title, code in (("Corrected Calcium", "46099-8"), ("Fibrosis-4 Index (FIB-4)", "98488-0"), ("HOMA-IR", "47214-2"), ("TG:HDL-C ratio", "44733-4")):
        assert lab_catalog.series_key(None, None, title) == lab_catalog.series_key(code, lab_catalog.LOINC, None)
    assert lab_catalog.series_key("29265-6", lab_catalog.LOINC, None) == lab_catalog.series_key("46099-8", lab_catalog.LOINC, None)


@pytest.mark.parametrize("name, unit, worded", [("Glucose", None, True), ("Protein", None, True), ("Blood", None, True), ("WBC", "/HPF", False), ("RBC", "/hpf", False)])
def test_a_urinalysis_line_isnt_filed_under_the_blood_test_of_that_name(name, unit, worded):
    assert lab_catalog.test_for_result(name, unit, worded) is None


def test_a_urinalysis_test_named_as_one_is_found_whatever_its_result():
    assert lab_catalog.test_for_result("Urine glucose", None, True)["loinc"] == "25428-4"
    assert lab_catalog.test_for_result("Ketones", None, True)["name"] == "Urine ketones"


@pytest.mark.parametrize("one, other", [("4544-3", "20570-8"), ("718-7", "20509-6"), ("6690-2", "26464-8"), ("789-8", "26453-1"), ("777-3", "26515-7"),
                                        ("788-0", "30385-9"), ("4537-7", "30341-2")])
def test_one_test_counted_two_ways_is_one_history(one, other):
    assert lab_catalog.series_key(one, lab_catalog.LOINC, None) == lab_catalog.series_key(other, lab_catalog.LOINC, None)


def test_total_vitamin_d_is_filed_as_the_total():
    assert lab_catalog.matched_test("Vitamin D, 25-Hydroxy")["loinc"] == "62292-8"
    assert lab_catalog.matched_test("Vitamin D3, 25-Hydroxy")["loinc"] == "1989-3"
    assert lab_catalog.series_key("62292-8", lab_catalog.LOINC, None) != lab_catalog.series_key("1989-3", lab_catalog.LOINC, None)


def test_no_name_means_two_tests_unless_the_unit_tells_them_apart():
    """Two tests answering to one name would file a result under whichever came first."""
    seen: dict[str, str] = {}
    for t in lab_catalog.common_labs():
        for name in [t["name"], *t.get("aliases", [])]:
            key = lab_catalog._key(lab_catalog._words(name))
            assert seen.setdefault(key, t["name"]) == t["name"] or {seen[key], t["name"]} <= {"LDL cholesterol (calculated)", "LDL cholesterol (direct)"}, name


def test_the_list_to_choose_from_has_each_test_once_with_its_other_names(client):
    out = client.get("/api/labs/catalog").json()
    names = [t["name"] for t in out["tests"]]
    assert len(names) == len(set(names)) > 100
    lymphs = next(t for t in out["tests"] if t["name"] == "Lymphocytes %")
    assert lymphs["loinc"] == "736-9" and lymphs["unit"] == "%" and not lymphs["on_record"]
    assert out["short"]["lymphs"] == "lymphocytes"


def test_a_test_on_the_persons_record_is_marked_and_one_of_their_own_is_offered(client):
    client.post("/api/labs", json={"collected": "2025-01-01", "results": [
        {"test": "Ferritin", "loinc": "2276-4", "value": 40, "unit": "ng/mL"}, {"test": "Zonulin", "loinc": "99999-1", "value": 30, "unit": "ng/mL"}]})
    tests = {t["name"]: t for t in client.get("/api/labs/catalog").json()["tests"]}
    assert tests["Ferritin"]["on_record"] and not tests["Glucose"]["on_record"]
    assert tests["Zonulin"] == {"name": "Zonulin", "loinc": "99999-1", "unit": "ng/mL", "names": [], "on_record": True}


def test_typed_names_are_matched_with_their_units(client):
    written = {r["name"]: r["unit"] for r in client.post("/api/labs/match", json={"tests": [{"test": "TSH"}, {"test": "eGFR"}]}).json()["tests"]}
    assert list(written.values()) == ["mIU/L", "mL/min/1.73m²"]      # as people write them, and whole
    asked = [{"test": "Lymphs", "unit": "%"}, {"test": "Lymphs", "unit": "x10E3/uL"}, {"test": "Lymphs"}, {"test": "Something else", "unit": "mg/dL"},
             {"test": "Glucose", "value": "Negative"}, {"test": "Glucose", "value": "92", "unit": "mg/dL"}, {"test": "  "}]
    found = client.post("/api/labs/match", json={"tests": asked}).json()["tests"]
    assert [f and f["name"] for f in found] == ["Lymphocytes %", "Lymphocytes (absolute)", None, None, None, "Glucose", None]
    assert found[0]["loinc"] == "736-9" and found[5]["unit"] == "mg/dL"


def test_a_name_already_on_the_persons_record_continues_that_history(client):
    client.post("/api/labs", json={"collected": "2025-01-01", "results": [{"test": "Zonulin", "loinc": "99999-1", "value": 30, "unit": "ng/mL"}]})
    found = client.post("/api/labs/match", json={"tests": [{"test": "ZONULIN", "unit": "ng/mL"}]}).json()["tests"]
    assert found == [{"loinc": "99999-1", "name": "Zonulin", "unit": "ng/mL"}]


def test_a_code_a_model_made_up_is_dropped_and_one_it_got_right_is_kept(client, monkeypatch):
    from app.services import lab_report
    rows = [{"test": "Zinc protoporphyrin", "value": 40, "unit": "ug/dL", "loinc": "12345-6"},       # not a code this server knows
            {"test": "Neutrophils", "value": 45, "loinc": "770-8"},                                 # no unit to go by, and the code is a common test's
            {"test": "Glucose", "value": 92, "unit": "mg/dL", "loinc": "718-7"}]                    # the name says glucose: hemoglobin's code is wrong
    monkeypatch.setattr(lab_report, "read", lambda *a: {"results": rows, "read_as": "text"})
    out = client.post("/api/labs/extract", files={"file": ("r.pdf", b"x", "application/pdf")}, data={"method": "local"}).json()["results"]
    assert out[0]["loinc"] is None and "matched_test" not in out[0]
    assert (out[1]["loinc"], out[1]["matched_test"]) == ("770-8", "Neutrophils %")
    assert (out[2]["loinc"], out[2]["matched_test"]) == ("2345-7", "Glucose")


# ---- F002, F186: limits and ranges

def test_a_limit_typed_as_text_stays_a_limit(client):
    assert post_labs(client, value_text="<0.5", unit="ng/mL", ref_high=3).status_code == 200
    row = client.get("/api/records", params={"category": "labs"}).json()["items"][0]
    assert row["value_text"] == "<0.5 ng/mL" and row["details"]["comparator"] == "<" and row["value_num"] == 0.5 and row["interpretation"] == "normal"


def test_words_stay_words(client):
    assert post_labs(client, value_text="Negative").status_code == 200
    row = client.get("/api/records", params={"category": "labs"}).json()["items"][0]
    assert row["value_text"] == "Negative" and row["value_num"] is None


def test_a_high_result_against_a_one_sided_range_is_flagged(client):
    assert post_labs(client, value=250, unit="mg/dL", ref_high=200).status_code == 200
    row = client.get("/api/records", params={"category": "labs"}).json()["items"][0]
    assert row["interpretation"] == "high"


# ---- F187: dates

@pytest.mark.parametrize("days, ok", [(0, True), (1, True), (2, False), (365, False)])
def test_a_collection_date_cant_be_in_the_future(client, days, ok):
    r = post_labs(client, collected=(date.today() + timedelta(days=days)).isoformat(), value=1)
    assert (r.status_code == 200) is ok
    if not ok:
        assert "future" in r.json()["detail"]


def test_a_results_own_date_cant_be_in_the_future(client):
    r = post_labs(client, value=1, date="2099-01-01")
    assert r.status_code == 400 and "Ferritin" in r.json()["detail"]


def test_a_date_that_doesnt_exist_is_refused(client):
    assert post_labs(client, collected="2025-02-31", value=1).status_code == 400


def test_a_journal_entry_cant_be_in_the_future(client):
    body = {"event_type": "headache", "category": "symptoms", "name": "Headache"}
    future = (date.today() + timedelta(days=30)).isoformat() + "T10:00:00Z"
    assert client.post("/api/journal", json={**body, "start": future}).status_code == 400
    past = (date.today() - timedelta(days=30)).isoformat() + "T10:00:00Z"
    assert client.post("/api/journal", json={**body, "start": past}).status_code == 200


# ---- what the assistant reads

def test_the_assistant_gets_the_same_rules(client):
    from app import mcp_server
    client.post("/api/labs", json={"collected": "2025-01-01", "results": [{"test": "X", "value_text": "<2", "unit": "mg/L"}, {"test": "X", "value": 3, "unit": "mg/L", "date": "2025-02-01"}]})
    trend = mcp_server.t_lab_trend({"test": "X"})
    assert [(r["value"], r.get("comparator")) for r in trend["results"]] == [(3, None), (2, "<")]     # newest first
    summary = mcp_server.t_health_summary({})
    for key in ("unconfirmed_conditions", "conditions_status_not_stated", "visit_diagnoses", "medications_may_be_out_of_date", "medications_planned_not_started"):
        assert key in summary


def test_the_csv_keeps_its_columns_and_adds_what_the_lab_said(client):
    post_labs(client, value_text="<0.5", unit="ng/mL")
    lines = client.get("/api/export/csv", params={"kind": "records"}).text.splitlines()
    header = lines[0].split(",")
    assert header[:15] == ["category", "title", "code_system", "code", "effective_at", "status", "value", "unit", "value_normalized", "unit_normalized",
                           "reference_low", "reference_high", "interpretation", "source", "narrative"]
    assert header[15:] == ["value_as_reported", "comparator", "reference_as_reported", "patient_reported_correction"]
    assert "<0.5 ng/mL,<," in lines[1]


def test_no_test_to_choose_from_shows_the_code_for_its_unit(client):
    """Insulin was offered in u[IU]/mL, and cells in urine in /[HPF]."""
    codes = [(t["name"], t["unit"]) for t in client.get("/api/labs/catalog").json()["tests"] if t["unit"] and any(mark in t["unit"] for mark in "[]{}*")]
    assert codes == []
