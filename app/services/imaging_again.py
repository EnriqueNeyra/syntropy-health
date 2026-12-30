"""
Scans brought in before, read again: once per database, in the background, from the originals kept with each (see
app/core/data_fixes.py). What a series is and how bright it opens is worked out as it's brought in, so when that gets better the
scans already here would stay as they were, and bringing the same disc in again adds nothing.

A series is drawn again only where that changes what's seen (more than one angle in it, another brightness); the others get
new words beside what's there. One that couldn't be drawn is tried once more. Each is replaced in one step, under the same id, so a page that has it open carries on, and
its bookmarks stay on their slices. A series that can't be read stays as it was.
"""

from __future__ import annotations

import logging
import time
from typing import Any, Callable

from app.core import data_fixes
from app.services import imaging as scans
from app.services import imaging_dicom as dicom
from app.store import imaging, records

log = logging.getLogger("syntropy.imaging")

BREATH = 0.1                        # between two series, so whoever is using the server gets their turn


def read_again(stopping: Callable[[], bool]) -> None:
    for study_id in imaging.studies_read_before(dicom.READING):
        if stopping():
            return
        try:
            _study_again(study_id, stopping)
        except InterruptedError:
            return
        except Exception as exc:  # noqa: BLE001 - one scan that can't be read again stays as it was; the others still are
            log.warning("A scan couldn't be read again: %s", type(exc).__name__)


def _study_again(study_id: str, stopping: Callable[[], bool]) -> None:
    study = imaging.get_study(study_id)
    if not study:
        return
    if study["study_uid"].startswith(scans.FROM_FILES):
        for series in imaging.series_of(study_id):
            details = series.get("details") or {}
            whole = (series["kind"] == dicom.SLAB and details.get("shape") and (series["images"] or 0) >= dicom.VOLUME_MIN_SLICES
                     and (details.get("slice_mm") or 99) <= dicom.VOLUME_MAX_SPACING_MM)
            imaging.update_series(series["id"], {"read": dicom.READING, **({"kind": dicom.VOLUME} if whole else {})})
        return

    def tick(_: int) -> None:
        if stopping():
            raise scans._Passing(InterruptedError())
    everything: list[dicom.Instance] = []
    before = len(imaging.series_of(study_id))
    for series in imaging.series_of(study_id):
        if stopping():
            raise InterruptedError
        if scans.PART in series["series_uid"]:
            continue
        done = (series.get("details") or {}).get("read", 0) >= dicom.READING
        source: dict[str, scans.Entry] = {}
        try:
            instances = scans.kept_instances(study_id, series["id"], source, most=1 if done else None)
            everything += instances
            if instances and not done:
                _series_again(study_id, series["id"], instances, source, tick)
                time.sleep(BREATH)
        except scans._Passing as exc:
            raise exc.cause from None
        except Exception as exc:  # noqa: BLE001 - likewise, one series
            log.warning("A series couldn't be read again: %s", type(exc).__name__)
    study = imaging.get_study(study_id)
    if not study:                                       # deleted meanwhile
        return
    if everything and not study["confirmed_at"]:        # what the files suggested, until someone says
        area, side = dicom.suggest_area(everything), dicom.suggest_side(everything)
        settled = scans.nothing_to_ask({**study, "body_area": area, "side": side}, everything)
        if (area, side) != (study["body_area"], study["side"]) or settled:
            imaging.update_study(study_id, body_area=area, side=side, **({"confirmed_at": time.time()} if settled else {}))
    if len(imaging.series_of(study_id)) != before and study["record_id"]:
        record = records.get_record(study["record_id"]) or {}
        scans.file_record(study_id, record.get("source_name") or scans.ADDED)       # it counts the images


def _series_again(study_id: str, series_id: str, instances: list[dicom.Instance], source: dict[str, Any], tick: Callable[[int], None]) -> None:
    frames = dicom.frames_of(instances)
    stacks = dicom.stacks_of(frames)
    stack = stacks[0] if stacks else None
    kind = dicom.classify(frames, stack)
    facts = dicom.series_facts(frames, kind, stack)
    with imaging.import_turn, imaging.files_held():
        here = imaging.get_series(study_id, series_id)
        if not here or len(imaging.objects_of(study_id, series_id=series_id, role=imaging.ORIGINAL)) != len(instances):
            return                                      # deleted, or added to, meanwhile: an import reads it the new way itself
        details = here.get("details") or {}
        if scans.not_drawn(here):                       # what draws it may be here now
            scans._add_series(imaging.get_study(study_id) or {}, instances, source, tick, replacing=series_id)
            return
        shown = here["kind"] in dicom.STACKS and details.get("shape")
        if kind in dicom.STACKS and stack and shown:
            window = dicom.window_of(stack)
            window = [round(float(v), 2) for v in window] if window else None
            if len(stacks) > 1 or window != details.get("window") or details["shape"][0] != len(stack.slices):
                scans._add_series(imaging.get_study(study_id) or {}, instances, source, tick, replacing=series_id, drawn=True)
                return
        elif kind in dicom.STACKS or here["kind"] in dicom.STACKS:
            facts = {k: facts[k] for k in ("read",)}     # what couldn't be drawn stays as it's said now
        imaging.update_series(series_id, facts)


data_fixes.register_work("scans-angles-brightness-names", read_again)
