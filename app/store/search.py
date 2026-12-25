"""
Finding words in clinical records: titles, note and report text, clinicians, places, anything else a record's details hold.

A search matches records holding every word, in any order, a word inside a longer one included: "diabetes" has to find
Prediabetes, and "statin" Atorvastatin, or a model reports that they aren't on record. Nothing leaves this file: it's all
in the one SQLite database.

With SQLite's FTS5 (nearly every build has it) the words are looked up in an index, kept right by triggers on
clinical_records, so every way of writing or deleting a record is covered, foreign key cascades included. The index is
created and filled by a background data fix. Until that has finished, or on a build without FTS5, the same search runs by
reading the person's records one by one: slower, with the same meaning. Triggers can't be created by a migration
(app/core/db.py splits those on semicolons), and a migration can't depend on a compile option anyway.
"""

from __future__ import annotations

import contextlib
import logging
import re
from functools import lru_cache
from typing import Any, Optional

from app.core import data_fixes
from app.core.db import db, read
from app.store import lab_catalog
from app.core.sqlite import sqlite3

log = logging.getLogger("syntropy.search")

FIX = "record-search-index"
_TABLE = "record_search_fts"
_TERMS = "record_search_terms"
_TOKENIZER = "unicode61 remove_diacritics 2"
_TRIGGERS = ("record_search_inserted", "record_search_updated", "record_search_deleted")
MAX_WORDS = 12
# More terms holding a word than are worth asking the index about: a word this short is quicker read record by record.
MAX_TERMS = 2000
# Words that only make a search miss. Both languages the app is most used in.
_NOISE = {"a", "an", "and", "the", "of", "for", "in", "on", "with", "my", "to", "y", "de", "del", "la", "el", "los", "las"}
def _bare(word: str) -> str:
    """Without the punctuation (anything but a letter or digit) at either end. A loop, because the regex this was, run on
    a long run of punctuation from an AI app's search, went back over it once for each character."""
    start, end = 0, len(word)
    while start < end and not word[start].isalnum():
        start += 1
    while end > start and not word[end - 1].isalnum():
        end -= 1
    return word[start:end]


@lru_cache(maxsize=1)
def fts5_available() -> bool:
    try:
        sqlite3.connect(":memory:").execute("CREATE VIRTUAL TABLE t USING fts5(x)")
        return True
    except sqlite3.Error:
        log.warning("This build of SQLite has no FTS5, so searching records reads them one by one")
        return False


def words(query: Optional[str]) -> list[str]:
    """The words to look for: lower case, without the punctuation around them or a plural's s, without words that only
    make a search miss. A query of nothing but those keeps them."""
    bare = (_bare(w).lower() for w in (query or "").replace("\x00", " ").split())
    found = [w for w in bare if w]
    kept = [w for w in found if w not in _NOISE] or found
    singular = [w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith(("ss", "us", "is")) else w for w in kept]
    return list(dict.fromkeys(singular))[:MAX_WORDS]


def _text_of(row: str) -> str:
    """SQL for all of a record's words. Only values from its details: the keys would match every record, and the rest
    (links, references between records) isn't anything a person would search for."""
    return (f"coalesce({row}.code_display, '') || ' ' || coalesce({row}.code, '') || ' ' || coalesce({row}.value_text, '') || ' ' || "
            f"coalesce({row}.narrative, '') || ' ' || coalesce({row}.source_name, '') || ' ' || coalesce("
            f"(SELECT group_concat(atom, ' ') FROM json_tree(CASE WHEN json_valid({row}.details_json) THEN {row}.details_json ELSE '{{}}' END) "
            "WHERE type = 'text' AND replace(fullkey, '\"', '') NOT LIKE '$.attachments%' "       # some keys are quoted there
            "AND replace(fullkey, '\"', '') NOT LIKE '$.result_refs%' AND replace(fullkey, '\"', '') NOT LIKE '$.encounter%'), '')")


def _write_document(row: str) -> str:
    return (f"DELETE FROM {_TABLE} WHERE rowid = (SELECT n FROM record_search_ids WHERE record_id = {row}.id); "
            f"INSERT OR IGNORE INTO record_search_ids(record_id) VALUES ({row}.id); "
            f"INSERT INTO {_TABLE}(rowid, title, body) SELECT n, {row}.title, {_text_of(row)} FROM record_search_ids "
            f"WHERE record_id = {row}.id;")


def _create_index(conn: sqlite3.Connection) -> None:
    if conn.execute("SELECT 1 FROM sqlite_master WHERE name = ?", (_TABLE,)).fetchone():
        # From before the triggers were taken away (see at_start_up): anything could have changed since.
        conn.execute(f"DELETE FROM {_TABLE}")
        conn.execute("DELETE FROM record_search_ids")
    else:
        conn.execute(f"CREATE VIRTUAL TABLE {_TABLE} USING fts5(title, body, tokenize = '{_TOKENIZER}')")
    conn.execute(f"CREATE VIRTUAL TABLE IF NOT EXISTS {_TERMS} USING fts5vocab({_TABLE}, row)")
    inserted, updated, deleted = _TRIGGERS
    conn.execute(f"CREATE TRIGGER IF NOT EXISTS {inserted} AFTER INSERT ON clinical_records BEGIN {_write_document('new')} END")
    conn.execute(f"CREATE TRIGGER IF NOT EXISTS {updated} AFTER UPDATE OF title, code_display, code, value_text, narrative, "
                 f"source_name, details_json ON clinical_records BEGIN {_write_document('new')} END")
    conn.execute(f"CREATE TRIGGER IF NOT EXISTS {deleted} AFTER DELETE ON clinical_records BEGIN "
                 f"DELETE FROM {_TABLE} WHERE rowid = (SELECT n FROM record_search_ids WHERE record_id = old.id); "
                 "DELETE FROM record_search_ids WHERE record_id = old.id; END")


def _build(conn: sqlite3.Connection, cursor: Any, size: int) -> Any:
    """A data fix step. Records written while this runs are indexed by the triggers, and skipped here."""
    if not fts5_available():
        return None
    if cursor is None:
        _create_index(conn)
    rows = conn.execute("SELECT id FROM clinical_records WHERE id > ? ORDER BY id LIMIT ?", (cursor or "", size)).fetchall()
    if not rows:
        return None
    last = rows[-1]["id"]
    before = conn.execute("SELECT coalesce(max(n), 0) FROM record_search_ids").fetchone()[0]
    conn.execute("INSERT INTO record_search_ids(record_id) SELECT r.id FROM clinical_records r WHERE r.id > ? AND r.id <= ? "
                 "AND NOT EXISTS (SELECT 1 FROM record_search_ids i WHERE i.record_id = r.id) ORDER BY r.id", (cursor or "", last))
    conn.execute(f"INSERT INTO {_TABLE}(rowid, title, body) SELECT i.n, r.title, {_text_of('r')} FROM record_search_ids i "
                 "JOIN clinical_records r ON r.id = i.record_id WHERE i.n > ?", (before,))
    return last


data_fixes.register(FIX, _build)


def ready() -> bool:
    if not fts5_available():
        return False
    with read() as conn:
        state = conn.execute("SELECT state FROM data_fixes WHERE name = ?", (FIX,)).fetchone()
        return bool(state and state["state"] == "done"
                    and conn.execute("SELECT 1 FROM sqlite_master WHERE name = ?", (_TERMS,)).fetchone())


def at_start_up() -> None:
    """A database moved to a build without FTS5: a trigger naming the index would make every write to a record fail, so
    they go. Back on a build that has it, the index is built again."""
    with read() as conn:
        triggers = conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'trigger' AND name = ?", (_TRIGGERS[0],)).fetchone()
        state = conn.execute("SELECT state FROM data_fixes WHERE name = ?", (FIX,)).fetchone()
    if bool(triggers) == fts5_available() or (fts5_available() and not state):
        return
    with db() as conn:
        for trigger in _TRIGGERS:
            conn.execute(f"DROP TRIGGER IF EXISTS {trigger}")
        conn.execute("DELETE FROM data_fixes WHERE name = ?", (FIX,))


def _like(word: str) -> str:
    return "%" + word.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


def _tokens(found: list[str]) -> list[list[str]]:
    """Each word as the index holds it, by the index's own tokenizer: "Núñez-Ortiz" is the two terms nunez and ortiz."""
    held: list[list[str]] = [[] for _ in found]
    with contextlib.closing(sqlite3.connect(":memory:")) as conn:
        conn.execute(f"CREATE VIRTUAL TABLE t USING fts5(x, tokenize = '{_TOKENIZER}')")
        conn.execute("CREATE VIRTUAL TABLE terms USING fts5vocab(t, instance)")
        conn.executemany("INSERT INTO t(rowid, x) VALUES (?, ?)", list(enumerate(found)))
        for doc, term in conn.execute("SELECT doc, term FROM terms ORDER BY doc, offset"):
            held[doc].append(term)
    return held


def _fts_query(found: list[str]) -> Optional[str]:
    """What to ask the index for these words, "" if no record can hold them all, None if only reading the records can say.

    The index finds a term from its start, not from its middle, so the terms holding each word are looked up first and
    asked for by name. A word with punctuation inside is several terms in a row: its first may end a longer term ("a1c-like"
    in HbA1c-like), and its last may start one."""
    tokens = _tokens(found)
    if not all(tokens):
        return None
    holds = " OR ".join("instr(term, ?) > 0" for _ in tokens)
    with read() as conn:
        terms = [r[0] for r in conn.execute(f"SELECT term FROM {_TERMS} WHERE {holds}", [t[0] for t in tokens])]
    if len(terms) > MAX_TERMS:
        return None
    asked = []
    for first, *rest in tokens:
        tail = " " + " ".join(rest) + '"*' if rest else '"'
        phrases = ['"' + term + tail for term in terms if (term.endswith(first) if rest else first in term)]
        if not phrases:
            return ""
        asked.append("(" + " OR ".join(phrases) + ")")
    return " AND ".join(asked)


# A result's number as the pages show it. Its text is stored rounded to four digits ("1181 ng/mL"), and so is what the index holds,
# while the pages show the 1180.75 that was reported (fhir_normalize.in_full). So that number is read from the row, when a search has
# one: the index stays as it is, with nothing to build again. One with more than three decimals is shown rounded, as it's stored.
_NUMBER = re.compile(r"\d+(?:\.\d+)?")
_GROUPED = re.compile(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?")
_SHOWN_NUMBER = ("(abs(value_num) >= 1 AND abs(value_num - round(value_num, 3)) < 1e-9 * abs(value_num) "
                 "AND instr(rtrim(rtrim(printf('%.3f', value_num), '0'), '.'), ?) > 0)")


def _holding(found: list[str], profile_id: str) -> tuple[str, list[Any]]:
    """The records whose text holds every one of these words."""
    if not found:
        return "1", []
    asked = _fts_query(found) if ready() else None
    if asked == "":
        return "0", []
    if asked:
        return (f"id IN (SELECT i.record_id FROM record_search_ids i WHERE i.n IN "
                f"(SELECT rowid FROM {_TABLE} WHERE {_TABLE} MATCH ?))", [asked])
    matches = " AND ".join("t LIKE ? ESCAPE '\\'" for _ in found)
    return (f"id IN (SELECT id FROM (SELECT r.id, lower(r.title || ' ' || {_text_of('r')}) AS t FROM clinical_records r "
            f"WHERE r.profile_id = ?) WHERE {matches})", [profile_id, *[_like(w) for w in found]])


def where(query: str, profile_id: str) -> tuple[str, list[Any]]:
    """A WHERE condition on clinical_records for "holds every word of this query". The caller still filters by person;
    the index covers everyone, and only says which records match."""
    found = words(query)
    if not found:
        return "0", []
    either = [_holding(found, profile_id)]
    # A record has one result, so one of the words can be its number, and its text has to hold the others.
    for word in found:
        number = word.replace(",", "") if _GROUPED.fullmatch(word) else word
        if _NUMBER.fullmatch(number):
            rest, params = _holding([w for w in found if w != word], profile_id)
            either.append((f"({_SHOWN_NUMBER} AND {rest})", [number, *params]))
    # Test names and abbreviations ("HbA1c") the source lab may have titled differently.
    if codes := lab_catalog.loinc_codes(query):
        either.append((f"code IN ({','.join('?' * len(codes))})", codes))
    return f"({' OR '.join(clause for clause, _ in either)})", [p for _, params in either for p in params]


def snippets(query: str, record_ids: list[str]) -> dict[str, str]:
    """Where each record matched, as a line of its text, when the index can say."""
    found = words(query)
    if not found or not record_ids or not ready():
        return {}
    asked = _fts_query(found)
    if not asked:
        return {}
    marks = ",".join("?" * len(record_ids))
    with read() as conn:
        rows = conn.execute(
            f"SELECT i.record_id, snippet({_TABLE}, -1, '', '', '…', 24) AS text FROM {_TABLE} JOIN record_search_ids i ON i.n = {_TABLE}.rowid "
            f"WHERE {_TABLE} MATCH ? AND i.record_id IN ({marks})", (asked, *record_ids)).fetchall()
    return {r["record_id"]: r["text"] for r in rows if r["text"]}
