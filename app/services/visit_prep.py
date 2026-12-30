"""
What changed in a person's record since a date: for getting ready for a visit, without AI.

It lists what's on record, the same way every time. It doesn't choose what matters, and it doesn't suggest anything.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from app.services import insights
from app.core.db import read, rows_to_dicts
from app.store import activity, profiles, record_overrides, records

MOST = 200      # a list longer than this says how many it left out
OTHER_KINDS = ("care_plans", "goals", "devices", "observations", "care_team", "coverage", "other")


def _light(r: dict[str, Any]) -> dict[str, Any]:
    keep = ("id", "title", "category", "effective_at", "status", "value_text", "value_num", "unit", "interpretation", "ref_text", "source_name", "override")
    return {k: r.get(k) for k in keep}


def _said_wrong(r: dict[str, Any]) -> bool:
    return (r.get("override") or {}).get("state") == record_overrides.WRONG


def _documents(profile_id: str, day: str) -> list[dict[str, Any]]:
    """Documents kept with records dated since then, each with the record it belongs to."""
    with read() as conn:
        rows = rows_to_dicts(conn.execute(
            "SELECT DISTINCT r.id, r.dedup_key, r.title, r.category, r.effective_at, r.source_name, f.name AS document FROM record_files f "
            "JOIN clinical_records r ON r.connection_id = f.connection_id AND r.resource_type = f.resource_type AND r.resource_id = f.resource_id "
            "WHERE f.profile_id = ? AND typeof(f.data) != 'null' AND substr(coalesce(r.effective_at, ''), 1, 10) >= ? ORDER BY r.effective_at DESC", (profile_id, day)).fetchall())
    record_overrides.attach(profile_id, rows)
    return [r for r in rows if not _said_wrong(r)]


def _visit(e: dict[str, Any]) -> dict[str, Any]:
    return {**_light(e), "clinician": ((e.get("details") or {}).get("clinicians") or [None])[0]}


def _on_record(profile_id: str, category: str, since: str) -> list[dict[str, Any]]:
    return [r for r in records.list_records(profile_id, category, since=since, limit=1000)["items"] if r.get("effective_at")]


def _results(profile_id: str, since: str, category: str = "labs") -> list[dict[str, Any]]:
    """Each test with a result since the date: the latest, the last one before the date to set it against, and how many there were."""
    rows = records.list_records(profile_id, category, limit=records.SUMMARY_LABS)["items"]
    tests: dict[str, dict[str, Any]] = {}
    day = since[:10]
    for r in rows:
        when = str(r.get("effective_at") or "")[:10]
        if not when or _said_wrong(r):
            continue
        key = records._row_key(r)
        test = tests.get(key)
        if when >= day:
            if test is None:
                tests[key] = {**_light(r), "count": 1, "before": None}
            else:
                test["count"] += 1
        elif test is not None and test["before"] is None:
            test["before"] = {"title": r.get("title"), "value_text": r.get("value_text"), "value_num": r.get("value_num"), "unit": r.get("unit"), "effective_at": r.get("effective_at"), "interpretation": r.get("interpretation")}
    return list(tests.values())


def changes_since(profile_id: str, since: str) -> dict[str, Any]:
    day = since[:10]
    timeline = insights.medication_timeline(profile_id)
    meds = records.list_records(profile_id, "medications", limit=500)["items"]
    stopped = [m for m in meds if not _said_wrong(m) and (m.get("status") or "").lower() in records.ENDED_MED_STATUSES
               and str(m.get("effective_end") or m.get("effective_at") or "")[:10] >= day]
    # As the summary has it: a planned visit counts from today, and anything dated after the next couple of days hasn't happened.
    now = profiles.today(profile_id)
    today, soon = now.isoformat(), (now + timedelta(days=2)).isoformat()
    kept: dict[str, list[dict[str, Any]]] = {}      # each kind is read once, for what's on record and what they say is wrong

    def on_record(kind: str) -> list[dict[str, Any]]:
        if kind not in kept:
            kept[kind] = _on_record(profile_id, kind, since)
        return kept[kind]

    def right(kind: str) -> list[dict[str, Any]]:
        return [r for r in on_record(kind) if not _said_wrong(r)]

    encounters = right("encounters")
    planned = lambda e: (e.get("status") or "").lower() == "planned"  # noqa: E731
    upcoming = [e for e in encounters if str(e["effective_at"]) > soon or (planned(e) and str(e["effective_at"])[:10] >= today)]
    visits = [e for e in encounters if str(e["effective_at"]) <= soon and not planned(e)]
    reports = right("reports")
    imaging = [r for r in reports if (r.get("details") or {}).get("kind") == "imaging"]
    procedures, unfinished = records.procedures_by_finished(right("procedures"))
    other = [{**_light(r), "category_label": records.CATEGORY_LABELS[kind]} for kind in OTHER_KINDS for r in right(kind)]
    # On record, and the person says it's wrong: listed as that, apart from the rest, and never as something that happened to them.
    said_wrong = [{**_light(r), "category_label": records.CATEGORY_LABELS[kind]} for kind in records.CATEGORIES if kind not in ("care_team", "coverage")
                  for r in on_record(kind) if _said_wrong(r)]
    lists = {
        "results": _results(profile_id, since),
        "medications_started": [{"id": m["record_id"], "title": m["name"], "effective_at": m["first"], "status": m["status"],
                                 "override": next((x.get("override") for x in meds if x["id"] == m["record_id"]), None)}
                                for m in timeline if m["first"] >= day],
        "medications_stopped": [_light(m) for m in stopped],
        "visits": [_visit(e) for e in visits],
        "upcoming": [_visit(e) for e in sorted(upcoming, key=lambda e: e["effective_at"])],
        "allergies": [_light(a) for a in right("allergies")],
        "vitals": _results(profile_id, since, "vitals"),
        "diagnoses": [_light(c) for c in right("conditions")],
        "notes": [_light(n) for n in right("notes")],
        "procedures": [_light(p) for p in procedures],
        "procedures_unfinished": [_light(p) for p in unfinished],
        "imaging": [_light(r) for r in imaging],
        "reports": [_light(r) for r in reports if (r.get("details") or {}).get("kind") != "imaging"],
        "immunizations": [_light(i) for i in right("immunizations")],
        "other": other,
        "documents": _documents(profile_id, day),
        "said_wrong": said_wrong,
        "journal": activity.logged_summary(profile_id, start=day),
    }
    return {"since": day, "counts": {k: len(v) for k, v in lists.items()}, "undated": records.undated_counts(profile_id), **{k: v[:MOST] for k, v in lists.items()}}
