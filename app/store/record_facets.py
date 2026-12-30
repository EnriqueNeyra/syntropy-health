"""
Narrowing the record lists (Records and the Timeline), and what they can be narrowed by.

Every choice offered comes from what's actually on record, with how many things it would show, so it works the same for a portal that
names every clinician and one that sends nothing but dates. Several choices of one kind widen ("Labs or Visits"), and different
kinds narrow ("Labs, from 2024"). A count is of facts, as the lists show them: one result sent by two portals counts once.

``narrow`` picks the records, and records.list_records and records.timeline show them, so a count and its list can't disagree.
"""

from __future__ import annotations

import json
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass
from typing import Any, Callable, Iterable, Optional

from app.core.db import read
from app.store import records, search

TYPED = ("kind", "status")      # what these offer depends on the type of record, so they're for one type at a time
FACETS = ("type", "source", "clinician", "place", "kind", "status", "result", "has")
RECORDS_ONLY = ("clinician", "place", "kind", "status", "result", "has")       # nothing logged or measured day to day has these
KIND_OF = {"notes": "type", "reports": "kind", "encounters": "title"}

# One parse of each record's details for everything read from them: a report's can hold pages of text.
_DETAILS = ("type", "kind", "authors", "clinicians", "performers", "performer", "prescriber", "locations", "icd10", "snomed", "verification",
            "categories", "category_codes", "abated", "last_updated", "recorded", "intent", "document", "result_refs")
_COLUMNS = ("id, connection_id, resource_type, resource_id, source_name, category, title, status, interpretation, effective_at, effective_end, dedup_key, "
            "CASE WHEN category = 'reports' THEN substr(narrative, 1, 600) END AS narrative, "
            f"json_extract(details_json, {', '.join(repr('$.' + k) for k in _DETAILS)}) AS picked")


@dataclass(frozen=True)
class Narrowing:
    """What a person chose. Nothing chosen of a kind means all of it."""
    type: tuple[str, ...] = ()
    source: tuple[str, ...] = ()
    clinician: tuple[str, ...] = ()
    place: tuple[str, ...] = ()
    kind: tuple[str, ...] = ()
    status: tuple[str, ...] = ()
    result: tuple[str, ...] = ()
    has: tuple[str, ...] = ()
    since: Optional[str] = None
    until: Optional[str] = None
    q: Optional[str] = None

    @property
    def records_only(self) -> bool:
        return any(getattr(self, f) for f in RECORDS_ONLY)

    @property
    def by_facet(self) -> bool:
        """Whether more was chosen than the lists narrow by themselves: types, dates and words."""
        return self.records_only or bool(self.source)


_CREDENTIALS = {"md", "do", "np", "pa", "pac", "rn", "phd", "dds", "dmd", "od", "dpm", "dc", "pharmd", "rph", "lcsw", "lmft", "pt", "dpt", "ot", "otr",
                "crna", "cnm", "fnp", "fnpc", "aprn", "arnp", "msn", "bsn", "dnp", "mph", "mba", "facp", "facs", "facc", "lvn", "lpn", "ma", "ms", "rd",
                "psyd", "slp", "cma", "mbbs", "scd", "bs", "jr", "sr", "ii", "iii"}


def person_key(name: str) -> str:
    """One clinician, however a source writes them: "SMITH, JO A, MD", "Jo Smith MD" and "Dr. Jo A. Smith" are the same person."""
    plain = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower() or name.lower()
    words = re.findall(r"[^\W_]+", re.sub(r"[.'’]", "", plain))
    if words and words[0] in ("dr", "doctor"):
        words = words[1:]
    # Only while a whole name is left without them: Do and Ma are also surnames.
    while len(words) > 2 and words[-1] in _CREDENTIALS:
        words.pop()
    full = [w for w in words if len(w) > 1]
    return " ".join(sorted(full if len(full) >= 2 else words)) or name.strip().lower()


def plain_key(name: str) -> str:
    return " ".join(name.split()).lower()


def _names(*values: Any) -> list[str]:
    out: list[str] = []
    for value in values:
        for name in value if isinstance(value, list) else [value]:
            if isinstance(name, str) and name.strip():
                out.append(" ".join(name.split()))
    return out


def _clinicians(r: dict[str, Any]) -> list[str]:
    d = r["details"]
    performers = d["performers"] if d["performers"] is not None else d["performer"] if r["category"] != "reports" else None
    return _names(d["authors"], d["clinicians"], d["prescriber"], performers)


def _results(r: dict[str, Any]) -> list[str]:
    if r["category"] not in ("labs", "vitals", "observations") or not r["interpretation"]:
        return []
    return ["out" if r["interpretation"] in records.ABNORMAL else "in"]


# What each record counts under, for each facet, as (value, label).
_VALUES: dict[str, Callable[[dict[str, Any]], list[tuple[str, str]]]] = {
    "type": lambda r: [(r["category"], records.CATEGORY_LABELS.get(r["category"], "Other records"))],
    "source": lambda r: [(n, n) for n in _names(r["source_name"])],
    "clinician": lambda r: [(person_key(n), n) for n in _clinicians(r)],
    "place": lambda r: [(plain_key(n), n) for n in _names(r["details"]["locations"])],
    "kind": lambda r: [(plain_key(n), n) for n in _names(r["title"] if KIND_OF.get(r["category"]) == "title" else r["details"].get(KIND_OF.get(r["category"], "")))],
    "result": lambda r: [(v, v) for v in _results(r)],
    "has": lambda r: [(k, k) for k in records.HAS_CLAUSES if r[f"has_{k}"]],
}


def _rows(profile_id: str, n: Narrowing, timeline: bool) -> list[dict[str, Any]]:
    """The person's records that match the search, with just enough of each to narrow and group by, newest first."""
    has = ", ".join(f"({clause}) AS has_{k}" for k, clause in records.HAS_CLAUSES.items())
    bounds = [records._since_clause(n.since), records._until_clause(n.until)]
    dated = " AND ".join(f"coalesce({clause}, 0)" for clause, _ in bounds if clause) or "1"
    params: list[Any] = [v for clause, values in bounds if clause for v in values]
    where = ["profile_id = ?"]
    params.append(profile_id)
    if timeline:
        clause, values = records.on_the_timeline()
        where.append(f"({clause} OR {records.DATED_IN_WORDS})")
        params.extend(values)
    if n.q and n.q.strip():
        clause, values = search.where(n.q, profile_id)
        where.append(clause)
        params.extend(values)
    with read() as conn:
        rows = [dict(r) for r in conn.execute(f"SELECT {_COLUMNS}, {has}, ({dated}) AS dated FROM clinical_records WHERE {' AND '.join(where)} "
                                              "ORDER BY coalesce(effective_at, '') DESC, updated_at DESC", params).fetchall()]
    for r in rows:
        r["details"] = dict(zip(_DETAILS, json.loads(r.pop("picked") or "null") or [None] * len(_DETAILS)))
    return rows


def _passes(r: dict[str, Any], n: Narrowing, skip: str = "") -> bool:
    """Everything but status, which is a fact's rather than one row's: sources can disagree, and the list shows what's settled on."""
    if skip != "date" and not r["dated"]:
        return False
    return all(facet in (skip, "status") or not chosen or any(v in chosen for v, _ in _VALUES[facet](r))
               for facet in FACETS if facet != "status" for chosen in [getattr(n, facet)])


def _facts(rows: Iterable[dict[str, Any]], n: Narrowing, skip: str = "") -> list[tuple[dict[str, Any], list[dict[str, Any]]]]:
    """The facts left, each with the row that speaks for it and the rows behind it."""
    found = []
    copies = records.live_copies()
    for key, group in records._group_rows(records.without_report_text([r for r in rows if _passes(r, n, skip)])).items():
        lead = records.leading(key, group, copies)[0]
        if skip == "status" or not n.status or _status(lead) in n.status:
            found.append((lead, group))
    return found


def _status(r: dict[str, Any]) -> str:
    return (r["status"] or "").lower()


def matching_ids(profile_id: str, n: Narrowing, timeline: bool = False) -> Optional[list[str]]:
    """The records chosen, or None where the lists can do it themselves."""
    if not n.by_facet:
        return None
    return [r["id"] for _, group in _facts(_rows(profile_id, n, timeline), n) for r in group]


def _spelled(labels: Counter) -> str:
    """The commonest way a name is written, with a shouted one only where there's no other."""
    return max(labels, key=lambda s: (not s.isupper(), labels[s], s))


def facets(profile_id: str, n: Narrowing, timeline: bool = False, default_types: Optional[set[str]] = None,
           extra: Optional[dict[str, list[dict[str, Any]]]] = None) -> dict[str, Any]:
    """What can be chosen next, with how many facts each would show given the other choices. ``extra``: what isn't a record, counted
    by the caller in the same terms, for the Timeline."""
    rows = _rows(profile_id, n, timeline)
    # Each kind of choice is counted without itself, so picking one leaves the others there to add.
    kept: dict[str, list[tuple[dict[str, Any], list[dict[str, Any]]]]] = {}

    def facts(facet: str) -> list[tuple[dict[str, Any], list[dict[str, Any]]]]:
        active = bool(n.since or n.until) if facet == "date" else bool(getattr(n, facet))
        key = facet if active else ""
        if key not in kept:
            kept[key] = _facts(rows, n, key)
        found = kept[key]
        if facet != "type" and not n.type and default_types is not None:
            found = [f for f in found if f[0]["category"] in default_types]
        return found

    out: dict[str, Any] = {}
    one_type = n.type[0] if len(n.type) == 1 else None
    for facet in FACETS:
        if facet in TYPED and not one_type:
            out[facet] = []
            continue
        counts: Counter = Counter()
        labels: dict[str, Counter] = {}
        for lead, group in facts(facet):
            values = {_status(lead): _status(lead)} if facet == "status" else {}
            if facet != "status":
                for r in group:
                    for value, label in _VALUES[facet](r):
                        values[value] = label
                        labels.setdefault(value, Counter())[label] += 1
            counts.update(v for v in values if v)
        for item in (extra or {}).get(facet, []):
            counts[item["value"]] += item["count"]
            labels.setdefault(item["value"], Counter())[item["label"]] += item["count"]
        for value in getattr(n, facet):
            counts.setdefault(value, 0)         # what's chosen stays there to take away
        options = [{"value": v, "label": _spelled(labels[v]) if labels.get(v) else records.CATEGORY_LABELS.get(v, v) if facet == "type" else v, "count": c} for v, c in counts.items()]
        if facet == "type":
            order = {c: i for i, c in enumerate(records.CATEGORIES)}
            options.sort(key=lambda o: order.get(o["value"], len(order)))
        else:
            options.sort(key=lambda o: (-o["count"], o["label"].lower()))
        out[facet] = options
    # Every year a fact is in, and not only its newest: a prescription renewed each year is listed in each of them.
    years = Counter(year for _, group in facts("date") for year in {records.local_year(str(r["effective_at"])) for r in group if r["effective_at"]})
    years.update({i["value"]: i["count"] for i in (extra or {}).get("year", [])})
    if "" not in kept:
        kept[""] = _facts(rows, n)
    out["total"] = sum(1 for lead, _ in kept[""] if n.type or default_types is None or lead["category"] in default_types)
    out["year"] = [{"value": y, "label": y, "count": c} for y, c in sorted(years.items(), reverse=True) if y.isdigit()]
    return out

