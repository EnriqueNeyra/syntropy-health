"""Confirms with the provider what the weekly directory refresh found unusual, so that only what can't be confirmed waits for a person.

scripts/refresh_directory.py --summarize --confirm asks this about each unusual change to where people sign in. Code decides, from the
provider and never from what a pull request says or a listing calls itself:

- the vendor's own published list, downloaded again, still has that listing at that address;
- it's the same health system as before: the name, the network it belongs to and its states haven't changed, and when it moved, that's on
  the same server or under the same domain, and everything listed there goes by its name;
- the address itself, asked who it is, names that health system and itself, and its sign-in page came up in this week's check.

Only Epic's health systems run servers of their own, and only an Epic server says whose it is, so that's what can be confirmed. On any other
vendor's shared server the answer is the vendor's name, and those wait. So does one whose server's name isn't its alone in the list: that
name doesn't say which of them it is.

A listing that has another's address while its own is still in the vendor's list is a mix-up in our own matching. That's never confirmed, and
fails the weekly job: `merge` in scripts/refresh_directory.py is what's wrong then.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any, Callable, Optional
from urllib.request import HTTPRedirectHandler, HTTPSHandler, Request, build_opener

from scripts import refresh_directory as refresh

MOST_READ = 5_000_000       # bytes of what a server says about itself
OURS = "our own matching mixed them up: the address it had is still in the vendor's list"
# Words that don't tell two health systems apart. "Valley Medical Center" and "Valley Health, Inc." are one name here.
_COMMON = frozenset("a an and at of the health healthcare healthcares care medical medicine center centers centre hospital hospitals clinic clinics system systems group groups "
                    "network networks associates association affiliates foundation partners services service inc incorporated llc llp lp pc pa pllc corp corporation company co "
                    "o h c".split())

Listing = dict[str, Any]


class _StayThere(HTTPRedirectHandler):
    """An address answers for itself or not at all."""

    def redirect_request(self, *args: Any, **kwargs: Any) -> None:
        return None


def ask(address: str) -> tuple[str, str]:
    """What the server at ``address`` calls itself, and the host it says it's on."""
    req = Request(address.rstrip("/") + "/metadata", headers={"Accept": "application/fhir+json, application/json;q=0.9", "User-Agent": "SyntropyHealth directory refresh"})
    with build_opener(_StayThere, HTTPSHandler(context=refresh.TLS)).open(req, timeout=30) as resp:
        says = json.loads(resp.read(MOST_READ)).get("implementation") or {}
    name = re.sub(r"\s*\bFHIR Server$", "", str(says.get("description") or "").strip())
    return name, refresh._host({"fhir_base_url": str(says.get("url") or "")})


def telling(name: str) -> tuple[str, ...]:
    """The words that say which health system it is, in their order, or all of them when none does."""
    words = re.findall(r"[a-z0-9]+", re.sub(r"['’]", "", name.lower()))
    return tuple(w for w in words if w not in _COMMON) or tuple(words)


def states(listing: Listing) -> set[str]:
    return set(re.findall(r"\b[A-Z]{2}\b", listing.get("location") or "")) & refresh.CODES


def _domain(listing: Listing) -> str:
    return ".".join(refresh._host(listing).split(".")[-2:])


def _networks(listing: Listing) -> frozenset[str]:
    return refresh.name_key(listing.get("network") or listing["name"])


class Confirmation:
    """One week's. ``fetch`` and ``ask`` are the two questions it puts to the outside."""

    def __init__(self, sign_ins: Optional[list[dict[str, Any]]], fetch: Callable[[str], Any] = refresh.fetch, ask: Callable[[str], tuple[str, str]] = ask) -> None:
        self.sign_ins = {refresh.address_key(r["fhir_base_url"]): r["status"] for r in sign_ins or []}
        self.fetch, self.ask = fetch, ask
        self.lists: dict[str, Optional[dict[str, list[Listing]]]] = {}
        self.ours = False       # whether it found a mix-up of our own

    def published(self, file: str) -> Optional[dict[str, list[Listing]]]:
        """The vendor's list, downloaded again: what's at each address. None when it can't be read."""
        if file not in self.lists:
            self.lists[file] = None
            try:
                _, _, urls, build = next(v for v in refresh.VENDORS.values() if v[0] == file)
                at: dict[str, list[Listing]] = {}
                for entry in refresh.tidy(build({key: self.fetch(url) for key, url in urls.items()}), refresh.vocabulary(refresh.directory_names())):
                    at.setdefault(refresh.address_key(entry["fhir_base_url"]), []).append(entry)
                self.lists[file] = at
            except Exception as exc:  # noqa: BLE001 - whatever went wrong, it wasn't confirmed
                print(f"  {file} couldn't be read again: {type(exc).__name__}: {exc}"[:300], file=sys.stderr)
        return self.lists[file]

    def doubt(self, change: dict[str, Any]) -> str:
        """Why this change isn't confirmed, or nothing when it is."""
        kind, file, pairs = change["kind"], change["file"], change["pairs"]
        if kind not in ("moved", "new", "mixed", "many moved"):
            return "a list that lost this much could be broken, so it can't confirm itself"
        now = self.published(file)
        if not now:
            return "the vendor's list couldn't be read a second time"
        return next((why for before, after in pairs if (why := self._one(file, now, before, after, change["old"]))), "")

    @staticmethod
    def _listed(now: dict[str, list[Listing]], after: Listing) -> bool:
        return any(refresh.name_key(e["name"]) == refresh.name_key(after["name"]) and _networks(e) == _networks(after) for e in now.get(refresh.address_key(after["fhir_base_url"]), ()))

    def _one(self, file: str, now: dict[str, list[Listing]], before: Optional[Listing], after: Listing, old: dict[str, Listing]) -> str:
        here = refresh.address_key(after["fhir_base_url"])
        there = ""
        if before:
            there = refresh.address_key(before["fhir_base_url"])
            still = {refresh.name_key(e["name"]) for e in now.get(there, ())}
            had = {refresh.name_key(e["name"]) for e in old.values() if refresh.address_key(e["fhir_base_url"]) == there}
            own = refresh.name_key(before["name"])
            # An address of its own on a shared server is the practice, whatever it's called now. Epic lists some servers a second time, by another name.
            if own in still or still and had == {own} and file != "epic.json":
                self.ours = True
                return OURS
            # Others it shared the address with may stay. One that wasn't there may be this very listing under a new name.
            if still - had:
                return "the address it had now belongs to a listing with another name, which may be the same one"
        folded = set(after.get("former_ids") or ()) - set((before or {}).get("former_ids") or ())
        if any(refresh.address_key(old[k]["fhir_base_url"]) != here for k in folded if k in old):
            return "another listing with another address became part of it"
        if not self._listed(now, after):
            return "the vendor's list, read again, no longer has it at that address"
        if before and refresh.name_key(before["name"]) != refresh.name_key(after["name"]):
            return "its name changed too"
        if before and _networks(before) != _networks(after):
            return "the organization it belongs to changed too"
        if before and states(before) != states(after) and not states(before) & states(after):
            return "it's listed in other states now"
        if file != "epic.json":
            return "this vendor's server doesn't say whose address it is"
        if (status := self.sign_ins.get(refresh.address_key(after["fhir_base_url"]))) != "ok":
            return f"its sign-in page didn't come up ({status})" if status else "its sign-in wasn't checked"
        try:
            name, host = self.ask(after["fhir_base_url"])
        except Exception as exc:  # noqa: BLE001 - whatever went wrong, it wasn't confirmed
            print(f"  {after['name']} didn't say who it is: {type(exc).__name__}: {exc}"[:300], file=sys.stderr)
            return "the address didn't answer when asked who it is"
        if host != refresh._host(after):
            return "the address says that it belongs to another server"
        if not name or telling(name) not in (telling(after["name"]), telling(after.get("network") or after["name"])):
            return "the address calls itself something else"
        # In any order from here on, so that two whose names are nearly the same count as two.
        says, rows = set(telling(name)), [*old.values(), *(e for es in now.values() for e in es)]

        def by_that_name(e: Listing) -> bool:
            return says in (set(telling(e["name"])), set(telling(e.get("network") or e["name"])))
        # A namesake that turns up in the week the first one leaves has a domain of its own, or shares a server with others.
        part = refresh._host if before and refresh._host(before) == host else _domain
        if before and (part(before) != part(after) or not all(by_that_name(e) for e in rows if part(e) == part(after))):
            return "it moved to another domain, or within a server or domain that several share, where a namesake would look the same"
        # What the server it left was already listed as, by the same name, isn't a second one.
        known = {refresh.address_key(e["fhir_base_url"]) for e in old.values() if before and refresh._host(e) == refresh._host(before) != host
                 and set(telling(e["name"])) == set(telling(before["name"]))} - {there}
        named = {refresh.address_key(e["fhir_base_url"]) for es in now.values() for e in es if by_that_name(e)} - known
        if named != {here}:
            return "more than one address in the vendor's list goes by the name it gives"
        return ""


def read_report(path: Optional[Path]) -> Optional[list[dict[str, Any]]]:
    try:
        return json.loads(path.read_text(encoding="utf-8")) if path else None
    except (OSError, ValueError):
        return None
