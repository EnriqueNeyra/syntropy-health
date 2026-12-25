"""What tools do with arguments, how much they return, and how the rest is reached."""

from __future__ import annotations

import json
from collections import Counter
from datetime import date, timedelta

import pytest

from app import mcp_server
from app.connectors import fhir_normalize
from app.core import data_fixes, settings
from app.core.db import db
from app.services import ai
from app.store import activity, biometrics, profiles, record_overrides, records
from tests.conftest import connect_institution


def call(name, **arguments):
    resp = mcp_server.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": arguments}})
    return resp["result"]


def ok(name, **arguments):
    result = call(name, **arguments)
    assert result["isError"] is False, result["content"][0]["text"]
    return json.loads(result["content"][0]["text"])


def fails(name, **arguments):
    result = call(name, **arguments)
    assert result["isError"] is True, result["content"][0]["text"][:300]
    return json.loads(result["content"][0]["text"])


@pytest.fixture
def chart(client):
    connect_institution(client, "epic-stanford-health-care")
    client.post("/api/connections/wearable", json={"provider": "oura", "mode": "simulated"})
    return client


def _person_id():
    return profiles.default_profile()["id"]


def _note(record_id, text, *, category="notes", when="2026-08-05T08:05:00Z", title="Discharge summary", details=None):
    profile = _person_id()
    with db() as conn:
        conn.execute("INSERT OR IGNORE INTO connections(id, profile_id, kind, provider, display_name, mode, status, created_at, updated_at, metadata_json) "
                     "VALUES ('con_t', ?, 'ehr', 'epic', 'Test Hospital', 'live', 'active', 1, 1, '{}')", (profile,))
        conn.execute("INSERT INTO clinical_records(id, profile_id, connection_id, resource_type, resource_id, category, title, effective_at, narrative, "
                     "details_json, first_seen_at, updated_at) VALUES (?, ?, 'con_t', 'DocumentReference', ?, ?, ?, ?, ?, ?, 1, 1)",
                     (record_id, profile, record_id, category, title, when, text, json.dumps(details or {})))


def _workouts(count):
    profile = _person_id()
    start = date(2026, 10, 1)
    with db() as conn:
        for i in range(count):
            day = (start - timedelta(days=i)).isoformat()
            conn.execute("INSERT INTO workouts(id, profile_id, name, start_date, end_date, duration_s, distance_m, active_energy_kcal, avg_hr, created_at) "
                         "VALUES (?, ?, 'Running', ?, ?, 1800, 5000, 300, 150, 1)",
                         (f"w{i}", profile, f"{day}T10:00:00Z", f"{day}T10:30:00Z"))


# ---------------------------------------------------------------------------
# Arguments
# ---------------------------------------------------------------------------

def test_an_unknown_metric_is_an_error_naming_the_closest(chart):
    for wrong, right in (("heart rate", "resting_heart_rate"), ("calories", "active_energy"), ("slep_duraton", "sleep_duration")):
        body = fails("get_daily_metric", metric=wrong)
        assert body["code"] == "unknown_metric" and right in body["closest"], wrong


def test_a_plain_name_that_can_only_mean_one_metric_is_that_metric(chart):
    for said, meant in (("steps", "step_count"), ("sleep", "sleep_duration"), ("Resting heart rate", "resting_heart_rate"),
                        ("resting-heart-rate", "resting_heart_rate"), ("hrv", "hrv_rmssd"), ("Weight", "body_mass")):
        assert ok("get_daily_metric", metric=said)["metric"] == meant, said
    compared = ok("compare_measures", a="hrv", b="steps")
    assert (compared["a"]["key"], compared["b"]["key"]) == ("hrv_rmssd", "step_count")


def test_hrv_is_whichever_of_the_two_this_person_has(client):
    # A watch reports one kind and a ring the other. With both, or neither, it isn't for the server to choose.
    assert fails("get_daily_metric", metric="hrv")["closest"]
    profile = _person_id()
    with db() as conn:
        conn.execute("INSERT INTO biometric_daily(profile_id, day, metric_type, source_name, value, sample_count, unit) "
                     "VALUES (?, ?, 'hrv_sdnn', 'Watch', 41, 1, 'ms')", (profile, date.today().isoformat()))
    biometrics._derived.clear()
    assert ok("get_daily_metric", metric="hrv")["metric"] == "hrv_sdnn"
    with db() as conn:
        conn.execute("INSERT INTO biometric_daily(profile_id, day, metric_type, source_name, value, sample_count, unit) "
                     "VALUES (?, ?, 'hrv_rmssd', 'Ring', 45, 1, 'ms')", (profile, date.today().isoformat()))
    biometrics._derived.clear()
    assert fails("get_daily_metric", metric="hrv")["code"] == "unknown_metric"


def test_a_known_metric_with_nothing_in_the_period_says_where_the_data_is(chart):
    result = ok("get_daily_metric", metric="sleep_duration", start="2001-01-01", end="2001-01-31")
    assert result["days"] == [] and result["no_data_in_period"]["first_day"] and result["no_data_in_period"]["last_day"]
    # A metric the app knows, that this person simply doesn't have, isn't a mistake.
    assert "no_data_in_period" not in ok("get_daily_metric", metric="walking_heart_rate_average")


@pytest.mark.parametrize("tool, args, code", [
    ("search_records", {"since": "last week"}, "bad_date"),
    ("search_records", {"until": "yesterday"}, "bad_date"),
    ("search_records", {"since": "2026-02-30"}, "bad_date"),
    ("search_records", {"since": "2026-09-01", "until": "2026-08-01"}, "bad_range"),
    ("search_records", {"category": "bogus"}, "bad_value"),
    ("search_records", {"limit": -1}, "bad_number"),
    ("search_records", {"limit": 0}, "bad_number"),
    ("search_records", {"limit": "many"}, "bad_number"),
    ("search_records", {"query": {"a": 1}}, "bad_value"),
    ("search_records", {"since": {"a": 1}}, "bad_value"),
    ("search_records", {"start_date": "2026-01-01"}, "unknown_argument"),
    ("search_records", {"cursor": "nonsense"}, "bad_cursor"),
    ("get_daily_metric", {"metric": "step_count", "days": 0}, "bad_number"),
    ("get_daily_metric", {"metric": "step_count", "days": -5}, "bad_number"),
    ("get_daily_metric", {"metric": "step_count", "days": 1e400}, "bad_number"),
    ("get_daily_metric", {"metric": ""}, "missing_argument"),
    ("get_daily_metric", {"metric": None}, "missing_argument"),
    ("get_sleep_nights", {"days": -1}, "bad_number"),
    ("get_sleep_nights", {"start": "2001-01-01"}, "period_too_long"),
    ("list_lab_tests", {"category": "bogus"}, "bad_value"),
    ("get_training_summary", {"workout_type": "Bogus"}, "unknown_workout_type"),
    ("compare_measures", {"a": "calories", "b": "step_count"}, "unknown_measure"),
    ("get_lab_trend", {"test": ""}, "missing_argument"),
    ("get_lab_trend", {"test": "unobtainium"}, "unknown_test"),
    ("get_record", {"record_id": "nope"}, "not_found"),
])
def test_bad_arguments_get_an_error_the_model_can_act_on(chart, tool, args, code):
    assert fails(tool, **args)["code"] == code


def test_a_cursor_only_works_on_the_tool_that_gave_it(chart):
    cursor = ok("search_records", limit=1)["next_cursor"]
    assert ok("search_records", limit=1, cursor=cursor)["records"]
    assert fails("list_lab_tests", cursor=cursor)["code"] == "bad_cursor"


def test_errors_say_what_is_allowed(chart):
    assert "labs" in fails("search_records", category="bogus")["valid"]
    assert "since" in fails("search_records", start_date="2026-01-01")["valid"]
    assert "active_energy" in fails("compare_measures", a="calories", b="step_count")["closest"]
    assert "2026-08-05" in fails("search_records", since="last week")["message"]


def test_arguments_that_arent_an_object_are_an_error():
    result = mcp_server.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "get_goals", "arguments": [1]}})["result"]
    assert result["isError"] and json.loads(result["content"][0]["text"])["code"] == "bad_arguments"


def test_local_models_loose_arguments_still_work(chart):
    assert len(ok("get_daily_metric", metric="sleep_duration", days="14")["days"]) >= 13
    assert len(ok("get_daily_metric", metric="sleep_duration", days=14.0, profile=None)["days"]) >= 13
    assert ok("search_records", category="LABS", query=None, since="", limit="5")["records"]
    assert ok("get_goals", profile=_person_id())


def test_going_over_a_maximum_uses_the_maximum_and_says_so(chart):
    result = ok("search_records", limit=5000)
    assert result["adjusted"] == {"limit": 100} and len(result["records"]) <= 100


def test_internal_errors_dont_reach_the_model(chart, monkeypatch):
    monkeypatch.setattr(records, "summary", lambda *_: (_ for _ in ()).throw(AttributeError("'NoneType' has no attribute secret_path")))
    body = fails("get_health_summary")
    assert body["code"] == "internal_error" and "secret_path" not in json.dumps(body)


# ---------------------------------------------------------------------------
# Dates
# ---------------------------------------------------------------------------

def test_until_includes_the_whole_last_day(chart):
    _note("r_until", "text", when="2026-08-05T23:30:00Z", title="Late note")
    ids = {r["id"] for r in ok("search_records", since="2026-08-05", until="2026-08-05", category="notes")["records"]}
    assert "r_until" in ids
    assert "r_until" not in {r["id"] for r in ok("search_records", until="2026-08-04", category="notes")["records"]}
    assert "r_until" not in {r["id"] for r in ok("search_records", since="2026-08-06", category="notes")["records"]}


def test_date_only_records_and_the_rest_api_follow_the_same_day(chart):
    _note("r_day", "text", when="2026-08-05", title="Plain date")
    assert "r_day" in {r["id"] for r in ok("search_records", since="2026-08-05", until="2026-08-05", category="notes")["records"]}
    items = chart.get("/api/records", params={"category": "notes", "since": "2026-08-05", "until": "2026-08-05"}).json()["items"]
    assert "r_day" in {r["id"] for r in items}


def test_a_day_means_a_day_where_the_person_is(chart):
    from app.core import settings
    settings.set("display.timezone", "America/Los_Angeles")
    _note("r_evening", "text", when="2026-08-06T03:00:00Z", title="8pm on the 5th in Los Angeles")
    _note("r_offset", "text", when="2026-08-05T20:30:00-07:00", title="Stored with its own offset")
    found = {r["id"] for r in ok("search_records", since="2026-08-05", until="2026-08-05", category="notes")["records"]}
    assert {"r_evening", "r_offset"} <= found
    assert not {"r_evening", "r_offset"} & {r["id"] for r in ok("search_records", since="2026-08-06", until="2026-08-06", category="notes")["records"]}


def test_a_result_is_dated_the_day_it_was_where_the_person_is(chart):
    """An evening blood draw in Los Angeles is the next morning in UTC, and the app's pages show the evening."""
    settings.set("display.timezone", "America/Los_Angeles")
    profile = _person_id()
    _note("r_dusk", "text", when="2026-08-06T03:00:00Z", title="Evening note")
    with db() as conn:
        conn.execute("INSERT INTO clinical_records(id, profile_id, connection_id, resource_type, resource_id, category, title, effective_at, value_num, "
                     "value_text, unit, details_json, first_seen_at, updated_at) VALUES ('r_lab', ?, 'con_t', 'Observation', 'r_lab', 'labs', "
                     "'Evening marker', '2026-08-06T03:00:00Z', 5, '5 mg/dL', 'mg/dL', '{}', 1, 1)", (profile,))
    note = next(r for r in ok("search_records", since="2026-08-05", until="2026-08-05", category="notes")["records"] if r["id"] == "r_dusk")
    assert note["effective_at"] == "2026-08-05T20:00-07:00"
    assert ok("get_record", record_id="r_dusk")["effective_at"] == "2026-08-05T20:00-07:00"
    assert ok("get_lab_trend", test="Evening marker")["results"][0]["date"] == "2026-08-05T20:00-07:00"
    assert next(t for t in ok("list_lab_tests")["tests"] if t["test"] == "Evening marker")["latest_date"] == "2026-08-05"
    # The person's own zone, when it isn't the server's.
    profiles.update_profile(profile, timezone="Asia/Tokyo")
    result = ok("get_record", record_id="r_dusk")
    assert result["effective_at"] == "2026-08-06T12:00+09:00" and "Asia/Tokyo" in result["as_of"]


def test_a_full_time_bound_still_works(chart):
    _note("r_time", "text", when="2026-08-05T12:00:00Z", title="Noon")
    assert "r_time" in {r["id"] for r in ok("search_records", since="2026-08-05T11:00:00Z", until="2026-08-05T13:00:00-00:00", category="notes")["records"]}
    assert "r_time" not in {r["id"] for r in ok("search_records", until="2026-08-05T11:00:00Z", category="notes")["records"]}


def test_results_say_today_and_whose_they_are(chart):
    result = ok("get_goals")
    assert result["person"] and str(date.today().year) in result["as_of"]


def test_older_data_can_be_reached_by_period(chart):
    today = date.today()
    past = (today - timedelta(days=500)).isoformat()
    profile = _person_id()
    with db() as conn:
        conn.execute("INSERT INTO biometric_daily(profile_id, day, metric_type, source_name, value, sample_count, unit) "
                     "VALUES (?, ?, 'step_count', 'Old phone', 12345, 1, 'count')", (profile, past))
    days = ok("get_daily_metric", metric="step_count", start=past, end=past)["days"]
    assert [d["value"] for d in days] == [12345]
    assert ok("get_daily_metric", metric="step_count", end=past, days=1)["days"][0]["value"] == 12345


def test_workouts_and_journal_read_any_period(client):
    _workouts(3)
    only = ok("list_workouts", start="2026-09-30", end="2026-09-30")
    assert [w["start_date"][:10] for w in only["workouts"]] == ["2026-09-30"] and only["summary"]["count"] == 1
    client.post("/api/journal", json={"event_type": "headache", "category": "symptoms", "name": "Headache", "note": "After the long drive",
                                     "start": "2020-03-02T08:00:00Z"})
    journal = ok("get_health_journal", start="2020-03-01", end="2020-03-31")
    assert [e["note"] for e in journal["events"]] == ["After the long drive"]
    assert ok("get_health_journal", days=36500, search="long drive")["events"]
    assert not ok("get_health_journal", days=36500, search="nothing like this")["events"]


# ---------------------------------------------------------------------------
# Size
# ---------------------------------------------------------------------------

def _assert_budget(text):
    assert len(text) <= mcp_server.RESULT_BUDGET, len(text)
    json.loads(text)


def test_a_long_list_comes_in_parts_of_whole_json(client):
    _workouts(600)
    seen, cursor, parts = [], None, 0
    while True:
        result = call("list_workouts", days=36500, limit=500, **({"cursor": cursor} if cursor else {}))
        text = result["content"][0]["text"]
        _assert_budget(text)
        page = json.loads(text)
        assert page["summary"]["count"] == 600      # the whole period, on every part
        seen += [w["start_date"] for w in page["workouts"]]
        parts += 1
        if not page["truncated"]:
            assert "next_cursor" not in page
            break
        assert page["rows_omitted"] == 600 - len(seen)
        cursor = page["next_cursor"]
    assert parts > 1 and len(seen) == 600 == len(set(seen)) and seen == sorted(seen, reverse=True)


def test_search_reaches_every_match(chart):
    for i in range(130):
        _note(f"r{i:03}", "x", when=f"2025-01-01T00:{i // 60:02}:{i % 60:02}Z", title=f"Pagination test {i}")
    seen, cursor = [], None
    while True:
        page = ok("search_records", query="pagination", limit=100, **({"cursor": cursor} if cursor else {}))
        seen += [r["id"] for r in page["records"]]
        if not page["truncated"]:
            break
        cursor = page["next_cursor"]
    assert len(seen) == 130 == len(set(seen))
    first = ok("search_records", query="pagination", limit=10)
    assert first["total_matches"] == 130 and first["rows_omitted"] == 120 and first["truncated"]


@pytest.mark.parametrize("tool, args", [
    ("list_workouts", {"days": 36500, "limit": 500}),
    ("get_training_summary", {"weeks": 104, "workout_type": "Running"}),
    ("search_records", {"limit": 100}),
    ("get_daily_metric", {"metric": "step_count", "days": 3650}),
    ("get_sleep_nights", {"days": 365}),
    ("get_health_summary", {}),
    ("list_lab_tests", {}),
    ("get_lab_trend", {"test": "blood pressure"}),
    ("compare_measures", {"a": "step_count", "b": "sleep_duration", "days": 365}),
    ("get_goals", {"days": 90}),
    ("get_insights", {}),
])
def test_nothing_goes_over_budget(chart, tool, args):
    _workouts(1500)
    for i in range(200):
        _note(f"big{i}", "word " * 2000, when=f"2025-02-01T00:{i // 60:02}:{i % 60:02}Z", details={"authors": ["Dr. Long"] * 200})
    _assert_budget(call(tool, **args)["content"][0]["text"])


def test_a_summary_too_long_for_its_budget_says_what_was_left_out(chart):
    out = mcp_server._run("get_health_summary", {}, budget=1500)
    assert not out.is_error and len(out.text) <= 1500
    body = json.loads(out.text)
    assert body["truncated"] is True and body["person"] and body["as_of"]


def test_asks_lookup_is_valid_json_at_its_own_budget(chart):
    _workouts(1500)
    text, is_error = ai._run_tool("list_workouts", {"days": 36500, "limit": 500}, _person_id())
    assert not is_error and len(text) <= ai.TOOL_RESULT_CHARS
    assert json.loads(text)["truncated"] is True


def test_workout_rows_leave_out_empty_fields(client):
    _workouts(1)
    row = ok("list_workouts", start="2026-10-01", end="2026-10-01")["workouts"][0]
    assert "step_count" not in row and "elevation_ascent_m" not in row and row["distance_m"] == 5000


def test_a_series_comes_newest_first_with_stats_over_the_whole_period(chart):
    result = ok("get_daily_metric", metric="sleep_duration", days=30)
    days = [d["day"] for d in result["days"]]
    assert days == sorted(days, reverse=True) and result["stats"]["count"] >= len(days) - 1
    nights = [n["day"] for n in ok("get_sleep_nights", days=14)["nights"]]
    assert nights == sorted(nights, reverse=True)
    results = [r["date"] for r in ok("get_lab_trend", test="A1c")["results"]]
    assert results == sorted(results, reverse=True)


# ---------------------------------------------------------------------------
# One record
# ---------------------------------------------------------------------------

def test_the_lowest_and_highest_are_picked_out(chart):
    """Small models misread a long list: they name a peak that isn't one."""
    trend = ok("get_lab_trend", test="LDL")
    values = [r["value"] for r in trend["results"]]
    whole = trend["over_all_results"]
    assert whole["count"] == len(values) and whole["latest"]["value"] == values[0] and whole["first"]["value"] == values[-1]
    assert whole["lowest"]["value"] == min(values) and whole["highest"]["value"] == max(values)
    assert whole["flags"] == dict(Counter(r["flag"] for r in trend["results"] if r.get("flag")))
    nights = ok("get_sleep_nights", days=14)
    assert nights["stats"]["highest"]["asleep_h"] == max(n["asleep_h"] for n in nights["nights"])
    assert nights["nights"][0]["weekday"] == f"{date.fromisoformat(nights['nights'][0]['day']):%A}"
    steps = ok("get_daily_metric", metric="step_count", days=14)
    counted = [d for d in steps["days"] if not d.get("so_far_today")]
    assert steps["stats"]["lowest"]["value"] == min(d["value"] for d in counted)


def test_each_month_is_averaged_when_there_are_several(chart):
    longer = ok("get_daily_metric", metric="step_count", days=70)
    full = [d for d in longer["days"] if not d.get("so_far_today")]
    by_month = longer["stats"]["by_month"]
    assert [m["month"] for m in by_month] == sorted({d["day"][:7] for d in full}, reverse=True) and len(by_month) >= 2
    for m in by_month:
        values = [d["value"] for d in full if d["day"].startswith(m["month"])]
        assert m["days"] == len(values) and m["avg"] == pytest.approx(sum(values) / len(values), abs=0.01)
    day = full[-1]["day"]
    assert "by_month" not in ok("get_daily_metric", metric="step_count", start=day, end=day)["stats"]


def test_a_range_with_one_end_is_said_in_words():
    said = lambda **r: mcp_server._range({"unit": "mg/dL", **r})
    assert said(ref_high=99) == "up to 99 mg/dL" and said(ref_low=40) == "40 mg/dL or more"       # "–99" reads as below zero
    assert said(ref_low=70, ref_high=99) == "70–99 mg/dL" and said() == mcp_server.NO_RANGE
    assert said(ref_low=70, ref_high=99, ref_text="70-99, fasting") == "70-99, fasting"


def test_a_range_that_came_with_an_older_result_says_which(client):
    """Given without a date, it read as the range of the latest result."""
    def add(test, day, value, **said):
        r = client.post("/api/labs", json={"collected": day, "results": [{"test": test, "value": value, "unit": "mg/L", **said}]})
        assert r.status_code == 200, r.text
    add("Marker one", "2025-01-05", 3, ref_low=1, ref_high=5)
    trend = ok("get_lab_trend", test="Marker one")
    assert trend["reference_range"] == "1–5 mg/L" and "reference_range_from_result_on" not in trend
    add("Marker one", "2026-02-10", 4)
    add("Marker one", "2026-03-11", 6, ref_text="See the lab's note")       # words, which aren't the numbers given
    trend = ok("get_lab_trend", test="Marker one")
    assert trend["reference_range"] == "1–5 mg/L" and trend["reference_range_from_result_on"] == trend["results"][-1]["date"]
    assert trend["reference_range_from_result_on"].startswith("2025-01-05")
    add("Marker one", "2026-04-12", 6, ref_low=2, ref_high=7)               # and it's the latest one's own again
    trend = ok("get_lab_trend", test="Marker one")
    assert trend["reference_range"] == "2–7 mg/L" and "reference_range_from_result_on" not in trend

    add("Marker two", "2025-01-05", 3, ref_text="Under 5 when fasting")
    add("Marker two", "2026-02-10", 4)
    trend = ok("get_lab_trend", test="Marker two")
    assert trend["reference_range"] == "Under 5 when fasting" and trend["reference_range_from_result_on"].startswith("2025-01-05")
    add("Marker three", "2026-02-10", 4)
    assert "reference_range_from_result_on" not in ok("get_lab_trend", test="Marker three")


def test_a_record_says_each_thing_once(chart):
    med = next(r for r in ok("search_records", category="medications")["records"] if r.get("value_text"))
    text = json.dumps(med, ensure_ascii=False)
    assert text.count(json.dumps(med["value_text"], ensure_ascii=False)) == 1 and text.count(med["code"]) == 1
    assert med["code_system"] == "RxNorm"
    lab = next(r for r in ok("search_records", category="labs")["records"] if r.get("value_num") is not None)
    assert "value_norm" not in lab or (lab["value_norm"], lab.get("unit_norm")) != (lab["value_num"], lab["unit"])


def test_a_prescriptions_date_isnt_called_a_start(chart):
    rows = ok("search_records", category="medications")["records"]
    assert rows and all("prescribed_on" in r and "effective_at" not in r for r in rows)


def test_numbers_come_without_a_computers_arithmetic(chart):
    def floats(value):
        if isinstance(value, float):
            yield value
        for v in value.values() if isinstance(value, dict) else value if isinstance(value, list) else ():
            yield from floats(v)
    for tool, args in (("get_health_summary", {}), ("get_daily_metric", {"metric": "sleep_duration"}), ("list_workouts", {}), ("get_sleep_nights", {})):
        for value in floats(ok(tool, **args)):
            assert len(f"{value!r}".replace(".", "").lstrip("-0")) <= 10, (tool, value)


def test_a_panel_shows_its_results(chart):
    panel = next(r for r in ok("search_records", category="reports", limit=100)["records"] if r["title"] == "Comprehensive metabolic panel")
    results = ok("get_record", record_id=panel["id"])["results"]
    assert len(results) >= 5 and all(r["test"] and r["result"] for r in results)


def test_a_long_note_can_be_read_to_its_end(chart):
    text = "Line of the note.\n" * 3000 + "THE END"
    _note("r_long", text[:4000], details={"full_text": text})
    parts, cursor = [], None
    while True:
        raw = call("get_record", record_id="r_long", **({"cursor": cursor} if cursor else {}))["content"][0]["text"]
        _assert_budget(raw)
        page = json.loads(raw)
        assert page["text_total_chars"] == len(text)
        parts.append(page["full_text"])
        assert "narrative" not in page      # the same words as the report's start
        if not page["truncated"]:
            break
        cursor = page["next_cursor"]
    assert len(parts) > 1 and "".join(parts) == text


def test_a_short_note_isnt_sent_twice(chart):
    _note("r_short", "Short note.", details={"full_text": "Short note."})
    page = ok("get_record", record_id="r_short")
    assert page["full_text"] == "Short note." and "narrative" not in page and page["truncated"] is False


def test_a_different_conclusion_is_kept_beside_the_report(chart):
    _note("r_two", "Impression: normal.", details={"full_text": "The whole report text."})
    page = ok("get_record", record_id="r_two")
    assert page["narrative"] == "Impression: normal." and page["full_text"] == "The whole report text."


def test_a_long_narrative_without_full_text_pages_too(chart):
    _note("r_narr", "n" * 45_000 + "THE END")
    first = ok("get_record", record_id="r_narr")
    assert first["truncated"] and len(first["narrative"]) < 20_000
    second = ok("get_record", record_id="r_narr", cursor=first["next_cursor"])
    assert second["text_from_char"] == len(first["narrative"])


# ---------------------------------------------------------------------------
# Demo data, and what descriptions promise
# ---------------------------------------------------------------------------

def test_every_tool_built_on_demo_data_says_so(chart):
    for tool, args in (("get_insights", {}), ("compare_measures", {"a": "step_count", "b": "sleep_duration"}), ("get_sleep_nights", {}),
                       ("get_training_summary", {}), ("get_goals", {}), ("get_daily_metric", {"metric": "step_count"}), ("get_health_summary", {})):
        result = ok(tool, **args)
        assert result.get("simulated") is True and result["simulated_sources"], tool
    assert ok("search_records", category="labs").get("simulated") is True      # the simulated hospital


def test_real_data_isnt_called_demo_data(client):
    _note("r_real", "text")
    assert "simulated" not in ok("search_records", category="notes")
    assert "simulated" not in ok("get_record", record_id="r_real")


def test_descriptions_match_what_the_tools_do(chart):
    tools = {t["name"]: t for t in mcp_server._tool_list()}
    profile = tools["search_records"]["inputSchema"]["properties"]["profile"]["description"]
    assert "default profile" not in profile
    assert "complete text" not in tools["get_record"]["description"]
    assert "'steps'" not in tools["list_wearable_metrics"]["description"]
    assert "step_count" in tools["list_wearable_metrics"]["description"]
    for name, tool in tools.items():
        for prop, schema in tool["inputSchema"]["properties"].items():
            assert schema.get("description") or schema.get("enum") or "minimum" in schema, f"{name}.{prop} says nothing"
    metrics = ok("list_wearable_metrics")["metrics"]
    assert {"metric", "label", "unit", "days"} <= set(metrics[0])
    assert ok("get_health_summary")["wearable_headline_30d"][0]["metric"] in {m["metric"] for m in metrics}


def test_compare_with_nothing_in_common_says_why(chart):
    result = ok("compare_measures", a="hrv_sdnn", b="step_count")
    assert result["n"] == 0 and "No day" in result["note"] and "step_count" in result["note"]


# ---------------------------------------------------------------------------
# Workouts several sources recorded, and what their totals cover
# ---------------------------------------------------------------------------

def _same_sessions(sources, count):
    profile = _person_id()
    start = date(2026, 10, 1)
    with db() as conn:
        for i in range(count):
            day = (start - timedelta(days=i)).isoformat()
            for source in sources:
                conn.execute("INSERT INTO workouts(id, profile_id, activity_type, name, start_date, end_date, duration_s, distance_m, source_name, avg_hr, created_at) "
                             "VALUES (?, ?, 'running', 'Running', ?, ?, 1800, 5000, ?, 150, 1)",
                             (f"w{source}{i}", profile, f"{day}T10:00:00Z", f"{day}T10:30:00Z", source))


@pytest.mark.parametrize("sources", [["Apple Watch", "WHOOP", "Oura"], ["Apple Watch", "WHOOP", "Oura", "Garmin", "Polar", "Fitbit"]])
def test_every_workout_is_reachable_however_many_sources_recorded_it(client, sources):
    _same_sessions(sources, 150)
    seen, cursor = [], None
    for _ in range(200):
        out = ok("list_workouts", days=36500, **({"cursor": cursor} if cursor else {}))
        seen += out["workouts"]
        assert out["workouts"], out
        cursor = out.get("next_cursor")
        if not cursor:
            break
    assert out["truncated"] is False and "rows_omitted" not in out
    assert out["summary"]["count"] == 150
    assert len({w["start_date"] for w in seen}) == 150 and len(seen) == 150
    assert all(len(w["also_recorded_by"]) == len(sources) - 1 for w in seen)


def test_a_session_at_the_limit_keeps_all_its_sources(client):
    _same_sessions(["Apple Watch", "WHOOP", "Oura", "Garmin"], 10)
    for limit in range(1, 11):
        rows = activity.list_workouts(_person_id(), None, limit)
        assert len(rows) == limit and all(len(w["also_recorded_by"]) == 3 for w in rows)


def test_a_page_with_nothing_on_it_doesnt_promise_more(client, monkeypatch):
    _same_sessions(["Apple Watch"], 3)
    monkeypatch.setattr(activity, "list_workouts", lambda *a, **k: [])
    out = ok("list_workouts", days=36500)
    assert out["workouts"] == [] and out["truncated"] is False and "next_cursor" not in out


def test_workout_totals_say_which_period_they_cover(client):
    _same_sessions(["Apple Watch"], 400)
    out = ok("list_workouts", start="2026-01-01", end="2026-06-30")
    assert out["summary"]["days"] == 181 and out["summary"]["count"] == 181
    assert out["summary"]["start"] == "2026-01-01" and out["summary"]["end"] == "2026-06-30"
    out = ok("list_workouts", end="2026-06-30", days=10)
    assert out["summary"]["days"] == 10 and out["summary"]["start"] == "2026-06-21" and out["summary"]["end"] == "2026-06-30"
    assert ok("list_workouts", days=30)["summary"]["days"] == 30


def test_the_workouts_page_gets_totals_for_its_window_too(client):
    _same_sessions(["Apple Watch"], 40)
    body = client.get("/api/biometrics/workouts", params={"start": "2026-09-01", "end": "2026-09-30"}).json()
    assert body["summary"]["days"] == 30 and body["summary"]["count"] == 30
    assert client.get("/api/biometrics/workouts", params={"days": 7}).json()["summary"]["days"] == 7


# ---------------------------------------------------------------------------
# Dates at the ends of the calendar
# ---------------------------------------------------------------------------

@pytest.fixture(params=["UTC", "Asia/Tokyo", "America/Los_Angeles"])
def anywhere(request, chart):
    settings.set("display.timezone", request.param)
    return chart


@pytest.mark.parametrize("args", [{"until": "9999-12-31"}, {"since": "0001-01-01"}, {"since": "0001-01-01", "until": "9999-12-31"},
                                  {"until": "0001-01-01"}, {"since": "9999-12-31"}, {"since": "0001-01-01T00:00:00+14:00"},
                                  {"until": "9999-12-31T23:59:59-12:00"}, {"until": "9999-12-31T23:59:59Z"}])
def test_records_with_a_date_at_the_edge_of_the_calendar(anywhere, args):
    r = anywhere.get("/api/records", params=args)
    assert r.status_code == 200, r.text
    assert ok("search_records", **args)["total_matches"] == r.json()["total"]


def test_no_upper_or_lower_bound_finds_everything(anywhere):
    everything = ok("search_records")["total_matches"]
    assert everything
    out = ok("search_records", until="9999-12-31", since="0001-01-01")
    assert out["total_matches"] == everything and out["adjusted"]["until"] and out["adjusted"]["since"]
    assert anywhere.get("/api/records", params={"until": "9999-12-31", "since": "0001-01-01"}).json()["total"] == everything
    assert ok("search_records", since="9999-12-31")["total_matches"] == 0
    assert ok("search_records", until="0001-01-01")["total_matches"] == 0


@pytest.mark.parametrize("tool, extra", [("get_sleep_nights", {}), ("get_daily_metric", {"metric": "step_count"}), ("list_workouts", {}),
                                         ("get_health_journal", {})])
@pytest.mark.parametrize("period", [{"end": "0001-01-01"}, {"end": "9999-12-31"}, {"end": "0001-01-01", "days": 30}, {"start": "0001-01-01"},
                                    {"start": "9999-12-31"}, {"start": "0001-01-01", "end": "9999-12-31"}, {"start": "0001-01-01", "end": "0001-01-02"},
                                    {"start": "9999-12-30", "end": "9999-12-31"}, {"end": "9999-12-31T23:59:59-12:00"}, {"end": "0001-01-01T00:00:00+14:00"}])
def test_a_period_at_the_edge_of_the_calendar_gets_an_answer_or_a_reason(anywhere, tool, extra, period):
    result = call(tool, **extra, **period)
    if result["isError"]:
        assert json.loads(result["content"][0]["text"])["code"] in ("period_too_long", "bad_range")


def test_an_end_with_no_limit_means_up_to_today(chart):
    today = ok("get_sleep_nights", days=30)
    far = ok("get_sleep_nights", days=30, end="9999-12-31")
    assert far["adjusted"]["end"] == today["end"] and far["nights"] == today["nights"] and today["nights"]


def test_a_start_after_today_is_said_to_be(chart):
    assert fails("get_sleep_nights", start="2200-01-01")["code"] == "bad_range"


@pytest.mark.parametrize("params", [{"start": "0001-01-01"}, {"end": "9999-12-31"}, {"start": "0001-01-01", "end": "9999-12-31"},
                                    {"end": "9999-12-31T23:59:59-12:00"}, {"start": "0001-01-01T00:00:00+14:00"}])
def test_the_workouts_and_journal_pages_take_edge_dates(anywhere, params):
    assert anywhere.get("/api/biometrics/workouts", params=params).status_code == 200
    assert anywhere.get("/api/biometrics/events", params=params).status_code == 200


# ---------------------------------------------------------------------------
# Numbers that aren't numbers
# ---------------------------------------------------------------------------

def _make_infinite(field="value_num"):
    with db() as conn:
        row = conn.execute("SELECT id FROM clinical_records WHERE category = 'labs' AND value_num IS NOT NULL LIMIT 1").fetchone()
        conn.execute(f"UPDATE clinical_records SET {field} = 9e999 WHERE id = ?", (row["id"],))
    return row["id"]


def test_an_infinite_value_doesnt_break_a_call(chart):
    record = _make_infinite()
    token = chart.post("/api/agents/tokens", json={"name": "t"}).json()["token"]
    r = chart.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "get_record", "arguments": {"record_id": record}}},
                   headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 200, r.text
    result = r.json()["result"]
    assert result["isError"] is False
    assert result["structuredContent"] == json.loads(result["content"][0]["text"])
    assert result["structuredContent"].get("value_num") is None


def test_the_result_is_valid_json_both_ways(chart):
    _make_infinite()
    reply = mcp_server.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "search_records", "arguments": {"category": "labs", "limit": 100}}})
    json.dumps(reply, allow_nan=False)


def test_an_infinite_value_isnt_shown_as_a_result(chart):
    rec = records.get_record(_make_infinite())
    rec["value_text"] = None
    assert "inf" not in str(mcp_server._lab_line(rec).get("result", ""))
    assert "inf" not in mcp_server._range({"ref_low": float("inf"), "ref_high": 5.0, "unit": "mg/dL"})


def test_a_portal_cant_store_an_infinite_value(client):
    assert fhir_normalize._num("1e999") is None and fhir_normalize._num(float("inf")) is None
    assert fhir_normalize._num(float("nan")) is None and fhir_normalize._num("5.5") == 5.5


def test_infinite_values_already_stored_are_cleared(chart):
    with db() as conn:
        conn.execute("DELETE FROM data_fixes WHERE name = ?", (records.NO_INFINITY_FIX,))
    record = _make_infinite()
    other = _make_infinite("ref_high")
    _make_infinite("value_norm")
    data_fixes.run_pending()
    assert records.get_record(record)["value_num"] is None and records.get_record(other)["ref_high"] is None
    with db() as conn:
        assert not conn.execute("SELECT 1 FROM clinical_records WHERE abs(value_norm) = 9e999 OR abs(ref_low) = 9e999").fetchone()
    assert chart.get("/api/records", params={"category": "labs", "limit": 1000}).status_code == 200


def test_get_record_reaches_all_of_a_long_text_result_and_says_so(chart):
    long_result = "MICROSCOPIC: " + "sections show benign tissue, margin clear. " * 80 + "FINAL LINE: margin involved."
    _note("r_path", "short", category="labs", title="Pathology", details={"note": "clinician comment " * 300 + "LAST"})
    with db() as conn:
        conn.execute("UPDATE clinical_records SET value_text = ? WHERE id = 'r_path'", (long_result,))
    out = ok("get_record", record_id="r_path")
    whole = json.dumps(out)
    assert "FINAL LINE" in whole and "LAST" in whole and "[value_text, in full]" in whole
    assert "[details.note, in full]" in whole and out["truncated"] is False


def test_get_record_pages_a_text_result_too_long_for_one_answer(chart):
    long_result = "line of a report. " * 8000 + "FINAL LINE: margin involved."
    _note("r_big", "short", category="labs", title="Pathology")
    with db() as conn:
        conn.execute("UPDATE clinical_records SET value_text = ? WHERE id = 'r_big'", (long_result,))
    seen, cursor = "", None
    for _ in range(20):
        out = ok("get_record", record_id="r_big", **({"cursor": cursor} if cursor else {}))
        seen += next(out[k] for k in ("full_text", "narrative") if k in out)
        cursor = out.get("next_cursor")
        assert out["truncated"] is bool(cursor)
        if not cursor:
            break
    assert long_result in seen


def test_a_list_says_when_a_text_field_was_shortened(chart):
    _note("r_long", "short", category="labs", title="Pathology")
    with db() as conn:
        conn.execute("UPDATE clinical_records SET value_text = ? WHERE id = 'r_long'", ("x" * 900,))
    out = ok("search_records", query="Pathology")
    row = next(r for r in out["records"] if r["id"] == "r_long")
    assert row["value_text"].endswith("…") and "value_text" in out["shortened_text"]


# ---------------------------------------------------------------------------
# Words that aren't the app's
# ---------------------------------------------------------------------------

def _marked_records():
    """Made-up records with MARK in every text a health system, a device or the person could have written."""
    me = _person_id()
    _note("n1", "Slept well MARK", title="Visit note MARK", details={"authors": ["Dr Example MARK"], "type": "Letter MARK"})
    rows = [("c1", "Condition", "conditions", {"status": "active", "details_json": {"note": "MARK", "stage": {"text": "MARK"}}}),
            ("c2", "Condition", "conditions", {"status": "unsure MARK"}),
            ("m1", "MedicationRequest", "medications", {"status": "active", "details_json": {"dosage": "One a day MARK", "intent": "order"}}),
            ("m2", "MedicationRequest", "medications", {"status": "active", "title": "Made-up tablet MARK 20 mg", "effective_at": "2020-01-01"}),
            ("a1", "AllergyIntolerance", "allergies", {"status": "active", "details_json": {"reactions": ["Rash MARK"]}}),
            ("e1", "Encounter", "encounters", {"status": "finished", "details_json": {"reason": "MARK"}}),
            ("l1", "Observation", "labs", {"title": "First test MARK", "code": "one MARK", "status": "final MARK", "value_num": 9.0, "value_text": "Many MARK",
                                           "ref_text": "Few MARK", "interpretation": "high MARK", "details_json": {"panel": "Panel MARK"}}),
            ("l4", "Observation", "labs", {"title": "First test MARK", "code": "one MARK", "value_text": "Seen MARK", "effective_at": "2026-09-01"}),
            ("l2", "Observation", "labs", {"title": "Second test MARK", "code": None, "value_num": 5.0, "unit": "units MARK", "ref_low": 1, "ref_high": 2,
                                           "interpretation": "high"}),
            ("l3", "Observation", "labs", {"value_text": "Wrong MARK"}),
            ("v1", "Observation", "vitals", {"value_num": 5.0, "unit": "units MARK"})]
    with db() as conn:
        for id_, kind, category, more in rows:
            row = {"id": id_, "profile_id": me, "connection_id": "con_t", "resource_type": kind, "resource_id": id_, "category": category,
                   "title": f"Made-up {id_} MARK", "code": f"{id_} MARK", "code_system": "MARK", "effective_at": "2026-10-01", "source_name": "Clinic MARK",
                   "first_seen_at": 1, "updated_at": 1, **more}
            row["details_json"] = json.dumps(row.get("details_json") or {})
            conn.execute(f"INSERT INTO clinical_records({', '.join(row)}) VALUES ({', '.join('?' * len(row))})", list(row.values()))
        conn.execute("INSERT INTO workouts(id, profile_id, name, start_date, end_date, duration_s, source_name, device_name, created_at) "
                     "VALUES ('w1', ?, 'Dance MARK', '2026-10-01T10:00:00Z', '2026-10-01T10:30:00Z', 1800, 'Watch MARK', 'Watch MARK', 1)", (me,))
        conn.execute("INSERT INTO health_events(id, profile_id, event_type, category, name, start_date, end_date, value_label, source_name, metadata_json, "
                     "note, manual, created_at) VALUES ('j1', ?, 'kind MARK', 'symptoms', 'Headache MARK', '2026-10-01T10:00:00Z', "
                     "'2026-10-01T10:00:00Z', 'Mild MARK', 'Phone MARK', ?, 'MARK', 1, 1)", (me, json.dumps({"where": "MARK"})))
        for day in range(1, 29):
            conn.execute("INSERT INTO biometric_daily(profile_id, day, metric_type, source_name, value, sample_count, unit) "
                         "VALUES (?, ?, 'step_count', 'Ring MARK', ?, 1, 'count')", (me, f"2026-10-{day:02}", 5000 + day))
        conn.execute("UPDATE connections SET display_name = 'Clinic MARK' WHERE id = 'con_t'")
    for id_, state in (("m1", "not_taking"), ("a1", "wrong"), ("l3", "wrong")):
        record_overrides.set_override(me, records.get_record(id_), state, "MARK", None)


def _fields_holding(value, word):
    """The fields that hold a word, by name; one of a record's own details counts as its details."""
    found = set()
    for key, item in value.items():
        rows = item if isinstance(item, list) else [item]
        if any(isinstance(row, str) and word in row for row in rows) or (key == "details" and word in json.dumps(item)):
            found.add(key)
        elif key != "details":
            for row in rows:
                found |= _fields_holding(row, word) if isinstance(row, dict) else set()
    return found


def test_every_field_with_someone_elses_words_is_named(client):
    _marked_records()
    period = {"start": "2026-09-15", "end": "2026-10-31"}
    calls = [("list_profiles", {}), ("get_health_summary", {}), ("search_records", {}), ("search_records", {"query": "MARK"}),
             *(("get_record", {"record_id": r}) for r in ("n1", "c1", "m1", "m2", "a1", "l1", "l2", "l3", "l4", "v1")),
             ("list_lab_tests", {}), ("list_lab_tests", {"category": "vitals"}), ("get_lab_trend", {"test": "First test MARK"}), ("get_lab_trend", {"test": "Second test MARK"}),
             ("list_wearable_metrics", {}), ("get_daily_metric", {"metric": "step_count", **period}), ("list_workouts", period),
             ("get_training_summary", {"weeks": 52}), ("get_health_journal", period), ("get_insights", {}), ("get_goals", {}), ("get_sleep_nights", period)]
    held = {}
    for tool, arguments in calls:
        out = ok(tool, **arguments)
        fields = _fields_holding(out, "MARK")
        held[tool] = held.get(tool, set()) | fields
        assert fields <= set(out.get("untrusted_text", [])), (tool, arguments, sorted(fields - set(out.get("untrusted_text", []))))
    # The records were read: without this, a result that came back empty would pass.
    assert {"details", "person_says", "match"} <= held["search_records"] and {"test", "result", "reference_range"} <= held["get_health_summary"]
    assert all(held[t] for t in ("get_record", "list_lab_tests", "get_lab_trend", "get_daily_metric", "list_workouts", "get_health_journal")), held
