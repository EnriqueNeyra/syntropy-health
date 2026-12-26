"""Takes the README's pictures of the app, and the website's, so they show it as it is now:

    uv sync --extra checks --group dev                                  # Playwright; it uses the Chrome on this computer
    python -m scripts.pictures                                          # the README's, into .github/images
    python -m scripts.pictures --website FOLDER                         # and the website's, into FOLDER

It starts a server of its own with an empty data folder and fills it with the app's sample data, so nothing of anyone's is in
a picture. The answer in Ask comes from a stand-in for a model: the lookups are real, and the text is put together here from
what they found. Look at each picture before committing it.
"""
from __future__ import annotations

import argparse
import asyncio
import io
import json
import os
import tempfile
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from unittest.mock import patch

from PIL import Image, ImageChops, ImageDraw
from playwright.sync_api import sync_playwright

from tests.e2e.conftest import CSRF, PASSWORD, ROOT, Server, Session
from tests.local_ai import LocalAI

README = ROOT / ".github" / "images"
QUESTION = "How has my A1c changed, and how did I sleep this week?"
# A time zone where it's between nine and ten in the morning now, so last night is over and today has begun.
ZONE = f"Etc/GMT{-((9 - datetime.now(timezone.utc).hour + 12) % 24 - 12):+d}"
# The app says over each page that the data is simulated. The README and the website say it beside the pictures. The version
# would be out of date a week later.
STYLE = (".chat-log { padding-top: 24px !important } #sim-note, .toast, .src-title .tag, #sidebar-footer .faint, .msg-by, .ask-bar { display: none !important } * { caret-color: transparent !important } "
         ":root { scrollbar-gutter: auto !important }")

DESKTOP, PHONE = (1200, 780), (390, 780)
CHART = "#tr-detail > .card"
# For the README: name, page, window, the part of the page (all of it when there's none) and how much of its height.
FOR_README = [
    ("overview", "#/overview", (1120, 748), None, None),
    ("trends", "#/trends/labs?code=4548-4", (1280, 900), CHART, 600),
    ("sleep", "#/trends/sleep?metric=sleep_duration", (1280, 900), CHART, 578),
    ("workouts", "#/workouts", (634, 1300), ".wk-top", None),
    ("ask", "{ask}", (1180, 777), "#ask-chat", None),
]
FOR_WEBSITE = [
    (name + suffix, page, size, None, None)
    for name, page in [("overview", "#/overview"), ("trends", "#/trends/labs?code=4548-4"), ("sleep", "#/trends/sleep?metric=sleep_duration"),
                       ("workouts", "#/workouts"), ("records", "#/records"), ("timeline", "#/timeline"), ("sources", "#/sources"), ("ask", "{ask}")]
    for suffix, size in (("", DESKTOP), ("-phone", PHONE))
]


def fill(server: Server) -> None:
    """The app's sample person, as the person who set this server up."""
    from app.connectors import oura, whoop
    from app.services import sample_data, sync
    from app.store import connections, profiles

    who, simulate, ran = sample_data.PERSONAS["alex"], oura.simulate, whoop.simulate
    with server.client() as c:
        c.post("/api/setup", json={"password": PASSWORD, "profile_name": who.full_name, "birth_date": who.birth_date, "timezone": ZONE,
                                   "accept_terms": True}).raise_for_status()
        c.post("/api/onboarding/done").raise_for_status()
        me = profiles.default_profile()
        profiles.update_profile(me["id"], birth_date=who.birth_date, sex=who.gender)
        with patch.object(profiles, "create_sample_profile", lambda *_: me), \
                patch.object(oura, "simulate", lambda **k: simulate(**{**k, "seed": "pictures"})):      # the same nights each time
            asyncio.run(sample_data.add())
        # And what many people have beside that: a second wearable, and an iPhone that sends what's in Apple Health.
        band = connections.create(me["id"], "wearable", "whoop", "WHOOP", mode="simulated")
        with patch.object(whoop, "simulate", lambda **k: without_heart_rate(ran(**{**k, "seed": "pictures"}))):
            asyncio.run(sync.sync_connection(band["id"], "initial"))
        phone = c.post("/api/devices/pair", json={"code": c.post("/api/devices/pairing-code", json={}).json()["code"],
                                                  "device_name": "Alex's iPhone"}).raise_for_status().json()
        now = datetime.now(timezone.utc)
        weights = [{"id": f"w{week}", "metric_type": "body_mass", "hk_identifier": "HKQuantityTypeIdentifierBodyMass", "unit": "kg",
                    "value": round(84 + week / 26 + (week * 7 % 5) / 10, 1), "source_name": "Scale",
                    "start_date": (at := (now - timedelta(weeks=week, hours=2)).isoformat()), "end_date": at} for week in range(104)]
        c.post("/api/ingest/wearables", headers={"X-Syntropy-Device-Token": phone["device_token"]},
               json={"device_id": "pictures", "device_name": "Alex's iPhone", "sync_trigger": "manual", "samples": weights}).raise_for_status()


def without_heart_rate(data: dict[str, Any]) -> dict[str, Any]:
    """Made-up workouts have only an average, which would put a whole week in one zone."""
    for workout in data["workout"]:
        for measure in ("average_heart_rate", "max_heart_rate"):
            workout["score"].pop(measure)
    return data


def answer(messages: list[dict[str, Any]], _tools: list) -> dict[str, Any]:
    """What a model would do with the question: look both up, then say what it found."""
    found = [json.loads(m["content"]) for m in messages if m["role"] == "tool"]
    if not found:
        return {"calls": [("get_lab_trend", {"test": "Hemoglobin A1c"}), ("get_sleep_nights", {"days": 7})]}
    lab, sleep = found[0], found[1]["stats"]
    results = [(date.fromisoformat(r["date"][:10]), r["value"], r["flag"]) for r in reversed(lab["results"])]
    (first, was, _), (last, now, _) = results[0], results[-1]
    high = next(day for day, _, flag in results if flag == "high")
    yearly = {day.year: f"| {day:%b %Y} | {value}% |" for day, value, _ in results}

    def night(n: dict[str, Any]) -> str:
        return f"{hours(n['asleep_h'])} on {date.fromisoformat(n['day']):%A}"

    return {"text": f"Your A1c went from **{was}%** in {first:%B %Y} to **{now}%** in {last:%B %Y}. It has been above the lab's range "
                    f"({lab['reference_range'].removesuffix(' %')}%) since {high:%B %Y}.\n\n| Date | A1c |\n|---|---|\n" + "\n".join(list(yearly.values())[-4:]) +
                    f"\n\nThis week you slept **{hours(sleep['asleep_h'])}** a night on average, from {night(sleep['lowest'])} to {night(sleep['highest'])}."}


def hours(h: float) -> str:
    return "{}h {}m".format(*divmod(round(h * 60), 60))


def ask(shot: Session) -> str:
    """Asks the question on the page, as a person would. Returns the conversation's address."""
    page = shot.open("#/ask?new=1")
    page.locator("#chat-text").fill(QUESTION)
    page.keyboard.press("Enter")
    page.wait_for_url(lambda url: "chat=" in url)
    page.locator("[data-action=alerts]").click()        # seen, so the bell has no number
    page.keyboard.press("Escape")
    shot.settle()
    return page.url.split("/", 3)[3]


def save(png: bytes, path: Path, dark: bool) -> None:
    """Rounded, with a thin line round it, so that it ends somewhere on a page of its own colour."""
    picture = Image.open(io.BytesIO(png)).convert("RGBA")
    box = (0, 0, picture.width - 1, picture.height - 1)
    ImageDraw.Draw(picture).rounded_rectangle(box, 24, outline="#3d444d" if dark else "#d1d9e0", width=2)
    inside = Image.new("L", picture.size)
    ImageDraw.Draw(inside).rounded_rectangle(box, 24, fill=255)
    picture.putalpha(ImageChops.multiply(picture.getchannel("A"), inside))
    path.parent.mkdir(parents=True, exist_ok=True)
    picture.save(path, quality=88, method=6)
    print(f"{path}  {picture.width}x{picture.height}  {path.stat().st_size // 1024} KB")


def relabel(route: Any) -> None:
    """Without "(simulated)" after each source: the README and the website say it once, beside the pictures."""
    got = route.fetch()
    route.fulfill(response=got, body=got.text().replace(" (simulated)", "") if "json" in got.headers.get("content-type", "") else None)


def take(shot: Session, server: Server, address: str, size: tuple[int, int], part: str | None, height: int | None) -> bytes:
    page = shot.page
    page.set_viewport_size({"width": size[0], "height": size[1]})
    page.goto(f"{server.url}/{address}")
    page.reload()                                       # an address that differs after the # doesn't load the page again
    page.wait_for_selector("#view:not([aria-busy])")
    shot.settle()
    page.evaluate("Promise.all([document.fonts.ready, ...[...document.images].filter((i) => i.loading !== 'lazy').map((i) => i.decode().catch(() => {}))])")
    page.wait_for_timeout(1200)                         # charts are drawn and pictures have faded in
    page.evaluate("document.querySelector('.chat-log')?.scrollTo(0, 0)")        # a conversation opens at its end
    if not part:
        return page.screenshot()
    box = page.locator(part).first.bounding_box()
    edge = 0 if part != ".wk-top" else 8                # two cards: the picture ends in the page round them
    return page.screenshot(full_page=True, clip={"x": box["x"] - edge, "y": box["y"] - edge, "width": box["width"] + 2 * edge,
                                                 "height": height or box["height"] + 2 * edge})


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--website", type=Path)
    args = parser.parse_args()
    wanted = [(README, *shot) for shot in FOR_README] + [(args.website, *shot) for shot in FOR_WEBSITE if args.website]

    with tempfile.TemporaryDirectory() as folder:
        # Before the app is loaded: its data goes here, and its key into a file instead of this computer's keychain.
        os.environ.update(SYNTROPY_NO_DOTENV="1", SYNTROPY_KEY_STORE="file", SYNTROPY_DATA_DIR=folder)
        server, ai = Server(Path(folder)), LocalAI(model="your-model", answer=answer)

        try:
            fill(server)                              # before Playwright, whose loop would be in the way of the app's
            chat = ""
            with sync_playwright() as p:
                chrome = p.chromium.launch(channel="chrome")
                for dark in (False, True):
                    shot = Session(chrome, server, dark=dark, device_scale_factor=2, timezone_id=ZONE)
                    shot.ctx.route("**/api/**", relabel)
                    shot.ctx.add_init_script("addEventListener('DOMContentLoaded', () => document.head.insertAdjacentHTML('beforeend', "
                                             f"{json.dumps(f'<style>{STYLE}</style>')}))")
                    if not dark:
                        shot.ctx.request.put(f"{server.url}/api/ai/config", headers=CSRF,
                                             data={"provider": "local", "base_url": f"{ai.url}/v1", "model": ai.model})
                        chat = ask(shot)
                    for to, name, page, size, part, height in wanted:
                        save(take(shot, server, page.format(ask=chat), size, part, height), to / f"{name}{'-dark' if dark else ''}.webp", dark)
                    assert not shot.errors, shot.errors
        finally:
            ai.close()
            server.stop()


if __name__ == "__main__":
    main()
