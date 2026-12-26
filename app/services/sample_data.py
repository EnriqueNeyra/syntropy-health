"""Sample data, to look around with before bringing in your own: a made-up person, filled by the built-in simulator.

It's kept apart by being someone else. The sample person has a row of their own (relationship ``profiles.SAMPLE``), nobody
can have more than "view" access to them (accounts._access_in), and everything that adds or changes data asks for "manage".
So nothing real can be typed in, imported, connected or sent from a phone into sample data, and sample data can't be added
to anyone real. Removing it deletes that person, with everything they had."""

from __future__ import annotations

import asyncio
import logging
from typing import Any, Optional

from app import directory
from app.connectors import smart
from app.core import db
from app.services import connect, sync
from app.simulator import server as simulator
from app.simulator.personas import PERSONAS
from app.store import connections, profiles

log = logging.getLogger("syntropy.sample_data")

NAME = "Sample person"
_PERSONA = "alex"
# Two made-up places, so the record is put together from more than one source, as a real one is: a family doctor and a specialist.
_PLACES = ("sample-clinic", "sample-cardiology")
_PLATFORM = "cerner"                            # its sign-ins renew by themselves, so it goes on having recent days
_ORIGIN = "http://simulator.invalid"            # answered inside this process (smart.http_client): there's no such address
_WEARABLE = "oura"
_lock = asyncio.Lock()


class SampleDataProblem(Exception):
    """Couldn't be made. Nothing is left behind."""


def person() -> Optional[dict[str, Any]]:
    return next((p for p in profiles.list_profiles() if p["relationship"] == profiles.SAMPLE), None)


def _create() -> tuple[str, list[str]]:
    persona = PERSONAS[_PERSONA]
    made = profiles.create_sample_profile(NAME, persona.birth_date, persona.gender)
    sources = []
    for place in _PLACES:
        base = f"{_ORIGIN}{simulator.fhir_base_path(_PLATFORM, place)}"
        tokens = simulator.signed_in(_PERSONA, _PLATFORM, place, scope=directory.USCDI_SCOPES, client_id=connect.SIMULATED_CLIENT_ID, origin=_ORIGIN)
        credentials = {**smart._token_credentials(tokens), "token_endpoint": f"{_ORIGIN}/sim/oauth/token", "client_id": connect.SIMULATED_CLIENT_ID}
        sources.append(connections.create(made["id"], "ehr", _PLATFORM, simulator.tenant_name(place), mode="simulated", institution_id=place,
                                          fhir_base_url=base, patient_ref=tokens["patient"], scopes=tokens["scope"], credentials=credentials)["id"])
    sources.append(connections.create(made["id"], "wearable", _WEARABLE, f"{connect.WEARABLE_NAMES[_WEARABLE]} (simulated)", mode="simulated")["id"])
    return made["id"], sources


async def add() -> dict[str, Any]:
    """The sample person, made and filled if there isn't one yet: a server has one at most."""
    async with _lock:
        if there := await asyncio.to_thread(person):
            return there
        profile_id, sources = await asyncio.to_thread(_create)
        failed = None
        for source in sources:
            result = await sync.sync_connection(source, "initial")
            if result["status"] not in ("success", "partial"):
                failed = result.get("error") or result.get("reason") or result["status"]
                break
        if failed:
            log.error("Couldn't fill the sample person: %s", failed)
            await asyncio.to_thread(profiles.delete_profile, profile_id)
            raise SampleDataProblem("The sample data couldn't be made. Nothing was added.")
        return await asyncio.to_thread(profiles.get_profile, profile_id)  # type: ignore[return-value]


def remove() -> None:
    with db.not_during_a_restore():
        while there := person():
            profiles.delete_profile(there["id"])
