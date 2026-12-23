"""Keeps tests/fixtures/phone_apps.json honest: the phone apps people have, and what each needs from the server.

    python -m scripts.phones kept BEFORE.json     nothing an app in a store needs was taken off the list
    python -m scripts.phones stores               what's in the App Store is on the list

tests/test_phone_apps.py runs the server against that list. Without the first check, a change could pass by shortening it.
"""
from __future__ import annotations

import json
import re
import sys
import urllib.request
from datetime import UTC, datetime
from pathlib import Path

LIST = Path(__file__).resolve().parent.parent / "tests" / "fixtures" / "phone_apps.json"
APP_STORE = "https://itunes.apple.com/lookup?id=6817550646&country=us"


def number(version: str) -> tuple[int, ...]:
    """1.10 comes after 1.9.4, and is the same as 1.10.0."""
    return tuple(int(n) for n in (version.lstrip("vV").split(".") + ["0", "0"])[:3])


def _name(app: dict) -> tuple[str, str]:
    return app["app"], app["version"]


def _still(old: dict, new: dict | None) -> bool:
    """Whether a request says everything it did. More may be said about it: that only asks more of the server."""
    return new is not None and new["token"] == old["token"] and set(old.get("sends", [])) <= set(new.get("sends", [])) \
        and all(new.get(part, {}).get(name) == value for part in ("reads", "needs") for name, value in old.get(part, {}).items())


def kept(before: dict, after: dict, today=None) -> list[str]:
    """What's wrong with going from one list to the other; nothing when every app in a store keeps what it needs. `today`
    answers which version the App Store has, and is asked only when an iPhone version is retired."""
    wrong = []
    now = {_name(a): a for a in after["stores"]}
    retired = {_name(a) for a in after["retired"] if a.get("reason", "").strip()}
    for app in before["stores"]:
        name = " ".join(_name(app))
        if _name(app) not in now:
            if _name(app) not in retired:
                wrong.append(f"{name} is off the list. People still have it, unless it moves to 'retired' with the reason")
            elif app["app"] == "iphone" and number((today or in_the_app_store)()[0]) <= number(app["version"]):
                wrong.append(f"{name} is what the App Store gives people today, so it can't be retired")
            continue
        old = before["contracts"][app["contract"]]
        new = after["contracts"].get(now[_name(app)]["contract"], {})
        for what, terms in old.items():
            if not _still(terms, new.get(what)):
                wrong.append(f"{name} makes this request as it did, and the list now says otherwise: {what}")
    return wrong


def in_the_app_store() -> tuple[str, datetime]:
    """The version people get today, and since when."""
    with urllib.request.urlopen(APP_STORE, timeout=20) as answer:
        found = json.load(answer)["results"][0]
    if not re.fullmatch(r"\d+(\.\d+){1,2}", found["version"]):
        raise ValueError("the App Store's version isn't a version")
    return found["version"], datetime.fromisoformat(found["currentVersionReleaseDate"].replace("Z", "+00:00"))


def unlisted(apps: dict, version: str) -> str:
    """What to do when the App Store has a version the server isn't tested against."""
    if any(_name(a) == ("iphone", version) for a in apps["stores"]):
        return ""
    return f"the App Store has the iPhone app {version}, and tests/fixtures/phone_apps.json doesn't: add it, with what it needs from the server"


def main(args: list[str]) -> int:
    apps = json.loads(LIST.read_text())
    if args[:1] == ["kept"] and len(args) == 2:
        wrong = kept(json.loads(Path(args[1]).read_text()), apps)
        print("\n".join(f"::error file=tests/fixtures/phone_apps.json::{w}" for w in wrong) or "Every app in a store keeps what it needs.")
        return int(bool(wrong))
    if args == ["stores"]:
        version, since = in_the_app_store()
        said = unlisted(apps, version)
        print(said or f"The App Store's {version} (since {since.astimezone(UTC):%d %B %Y}) is on the list.")
        return int(bool(said))
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
