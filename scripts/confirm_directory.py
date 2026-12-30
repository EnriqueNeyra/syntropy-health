"""Confirms with the provider what the weekly directory refresh found unusual, so that only what can't be confirmed waits for a person.

scripts/refresh_directory.py --summarize --confirm asks this about each unusual change to where people sign in. Code decides, from the
provider and never from what a pull request says or a listing calls itself:

- the vendor's own published list, downloaded again, still has that listing at that address;
- it's the same health system as before: the name, the network it belongs to and its states haven't changed;
- the address itself, asked who it is, names that health system and itself, and its sign-in page came up in this week's check.

Only Epic's health systems run servers of their own, and only an Epic server says whose it is, so that's what can be confirmed. On any other
vendor's shared server the answer is the vendor's name, and those wait. Many practices that moved at once are fine when each kept its own
code and only the vendor's server in front of it changed.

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
# Words that don't tell two health systems apart. "Valley Medical Center" and "Valley Health, Inc." are one name here, so its states are compared too.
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


def telling(name: str) -> frozenset[str]:
    """The words that say which health system it is, or all of them when none does ("University Hospital" has one)."""
    words = refresh.name_key(re.sub(r"['’]", "", name))
    return words - _COMMON or words


def states(listing: Listing) -> set[str]:
    return set(re.findall(r"\b[A-Z]{2}\b", listing.get("location") or "")) & refresh.CODES


def code(listing: Listing) -> str:
    """What a vendor's shared server knows a practice by: the end of its address."""
    return refresh.address_key(listing["fhir_base_url"]).rsplit("/", 1)[-1]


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
        if kind == "many moved":
            return next((why for before, after in pairs if (why := self._only_the_server(file, now, before, after))), "")
        return self._one(file, now, *pairs[0], change.get("alone", False))

    @staticmethod
    def _listed(now: dict[str, list[Listing]], after: Listing) -> bool:
        return any(refresh.name_key(e["name"]) == refresh.name_key(after["name"]) and _networks(e) == _networks(after) for e in now.get(refresh.address_key(after["fhir_base_url"]), ()))

    def _only_the_server(self, file: str, now: dict[str, list[Listing]], before: Listing, after: Listing) -> str:
        servers = refresh.OWN_SERVERS.get(file, r"(?!)")
        if not self._listed(now, after):
            return f"the vendor's list no longer has {after['name']} at that address"
        if len(code(after)) < 5 or code(before) != code(after) or sum(code(e) == code(after) for es in now.values() for e in es) != 1:
            return f"{after['name']} got another code, and not only another server"
        return "" if re.fullmatch(servers, refresh._host(after)) else f"{after['name']} isn't on its vendor's own server"

    def _one(self, file: str, now: dict[str, list[Listing]], before: Optional[Listing], after: Listing, alone: bool) -> str:
        # Others on an address it shared stay there when it leaves.
        still = now.get(refresh.address_key(before["fhir_base_url"]), []) if before else []
        if before and still and (alone or any(refresh.name_key(e["name"]) == refresh.name_key(before["name"]) for e in still)):
            self.ours = True
            return OURS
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
        return ""


def read_report(path: Optional[Path]) -> Optional[list[dict[str, Any]]]:
    try:
        return json.loads(path.read_text(encoding="utf-8")) if path else None
    except (OSError, ValueError):
        return None
