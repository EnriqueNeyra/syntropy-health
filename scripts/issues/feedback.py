"""Feedback sent from inside the app, for .github/workflows/feedback.yml. It waits on the relay (cloudflare-worker/feedback.js),
where it's deleted within 30 days, and the words in it are never published:

    look      proves what it is to the relay     is there anything to read?
    collect   the same, and gets the words       into a file the next step reads
    read      Claude only                        the words become a checked form, and code decides what of it can be public
    file      may write to issues                an issue in those new words, or a line for the owner to read the rest

Most ordinary reports become an issue like any other, which .github/workflows/issues.yml then reads, answers and may try to
fix. Whatever holds private details, may be about security, tries to steer an AI, asks for medical advice or can't be said in
the words that `Plain` knows isn't published, and nothing says which of those it was. The owner reads it in Cloudflare's
dashboard (.github/CONTRIBUTING.md, "Feedback").

    python3 -m scripts.issues.feedback try tests/fixtures/feedback/*.json

reads made-up messages with your own Claude sign-in and shows what it would do. Nothing is sent anywhere else.
"""
from __future__ import annotations

import ast
import json
import os
import re
import secrets
import sys
import unicodedata
import urllib.error
import urllib.request
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from functools import cache
from pathlib import Path

from . import claude, policy, replies, results, text
from .desk import APP_FEEDBACK, ROOT, add_labels, env, from_app, make_labels, note, output, ours
from .github import GitHub, Problem

RELAY = "https://syntropy-auth-relay.syntropylabs.workers.dev/feedback"
KEPT_PRIVATE = "Feedback from the app, kept private"


# ---------------------------------------------------------------------------
# The relay
# ---------------------------------------------------------------------------
def ask_relay(what: str, body: dict) -> dict:
    """The relay has no key of ours. GitHub gives a job a token that says which workflow it is, and the relay checks that."""
    ask = urllib.request.Request(f"{env('ACTIONS_ID_TOKEN_REQUEST_URL')}&audience={RELAY}", headers={"Authorization": f"Bearer {env('ACTIONS_ID_TOKEN_REQUEST_TOKEN')}"})
    try:
        with urllib.request.urlopen(ask, timeout=30) as said:
            token = json.load(said)["value"]
        # A name of its own: Cloudflare turns Python's usual one away.
        post = urllib.request.Request(f"{RELAY}/{what}", data=json.dumps(body).encode(), method="POST", headers={
            "Authorization": f"Bearer {token}", "Content-Type": "application/json", "User-Agent": "syntropy-feedback"})
        with urllib.request.urlopen(post, timeout=30) as said:
            return json.load(said)
    except (urllib.error.URLError, TimeoutError, ValueError, KeyError) as problem:
        raise Problem(f"The relay: {what}: {getattr(problem, 'code', None) or type(problem).__name__}") from None      # never what it said


# ---------------------------------------------------------------------------
# What can be public
# ---------------------------------------------------------------------------
_KNOWN = {
    "version": r"\d{1,2}\.\d{1,3}\.\d{1,3}",
    "install": r"Mac app|Windows app|Docker|Linux installer|uv or pipx|From a clone \((?:\.|scripts)/run\.sh\)",      # ./run.sh is what versions from before it moved say
    "system": r"Linux|(?:macOS|Windows) \d{1,2}(?:\.\d{1,2}){0,2}",
    "browser": r"The (?:Mac|Windows) app|The (?:iPhone|Android) app \d{1,2}(?:\.\d{1,3}){0,2}|"
               r"(?:(?:Edge|Firefox|Opera|Chrome|Safari)(?: on |$))?(?:iPad|iPhone|Android|Mac|Windows|ChromeOS|Linux)?",
}


def facts(item: dict) -> dict:
    """What the server said about itself, where it's one of the things a server can say. Someone who posts to the relay by
    hand can put anything there."""
    return {name: str(item.get(name, "")) if re.fullmatch(pattern, str(item.get(name, ""))) else "" for name, pattern in _KNOWN.items()}


def _forms(words: str) -> frozenset[str]:
    """Those words with their other endings, so that "vomit" is also "vomiting". Some of what comes out isn't a word."""
    out = set()
    for word in words.split():
        stem = word[:-1] if word[-1] in "ey" else word
        out |= {word, *(word + end for end in ("s", "es", "'s", "d", "ed", "ing", "y")), *(stem + end for end in ("ing", "y", "ies", "ied")),
                *(word + word[-1] + end for end in ("ed", "ing"))}
    return frozenset(out)


# Words that are about a person and not the app, even where the project's own pages have them, as its journal does symptoms.
# Whatever those pages don't have is left out anyway. What the app names a feature by isn't here ("sleep", "heart rate",
# "allergy", "mood"), and `_THEIR_HEALTH` is for what can be said about someone with those. By group, so a gap shows.
_NEVER = _forms("""
ache achy acne bleed bloat blister breathless bruise chill clot congestion constipation constipated cough cramp dehydration diarrhea dizziness dizzy
drowsy exhausted exhaustion fainted fainting fatigue fever feverish headache heartbeat heartburn hives hurt incontinence indigestion inflamed inflammation
insomnia itch lightheaded lump migraine nausea nauseous nauseated numb numbness pain painful pale palpitation queasy rash seizure shiver sick sickness sleepless
sneeze snore sore soreness spasm spot stiffness swallow sweat swell swelling swollen symptomatic tenderness tingle tinnitus tired tiredness tremor twitch unwell
vertigo vomit weakness wheeze wound

abdomen abdominal ankle arm artery belly bladder bone bowel brain breast breath breathe chest ear elbow eyes eyesight feet foot forearm groin hair hearing hip intestine
jaw kidney knee leg liver lung mouth neck nerve nose organ ovary pancreas pelvic pelvis penis prostate rhythm shoulder sight skeleton skin skull spine stomach teeth testicle thigh throat
tissue toe tongue tonsil tooth uterus vagina vein vessel womb wrist

addiction adhd aids alcohol alcoholic allergic alzheimer anemia anorexia apnea arrhythmia arthritis asthma autism autoimmune blind blindness bulimia
cancer celiac concussion covid deaf deafness dementia diabetes diabetic disability disease disorder drug eczema epilepsy epileptic fibromyalgia flu fracture
genetic glaucoma gout hepatitis herpes hiv hypertension hypotension illness infected infection influenza injured injury leukemia lupus lymphoma measles
melanoma neuropathy obese obesity osteoporosis overdose overweight parkinson pneumonia psoriasis recessive relapse remission sclerosis sepsis shingles smoke
smoker smoking sti std stroke syphilis thyroid tuberculosis tumor tumour ulcer underweight

abortion birth born breastfeeding conceive contraception contraceptive contraction embryo fertile fertility gestation infertile infertility ivf lactation
menopause menstrual menstruation miscarriage newborn ovulation postpartum pregnancy pregnant sex sexual trimester

anger angry anxiety anxious bipolar counseling counselling counsellor counselor depressed depression grief lonely loneliness mania manic mental ocd panic
paranoia psychiatric psychiatrist psychologist psychosis ptsd rehab sad sadness scared schizophrenia sober stressed stressful suicidal suicide therapist
therapy trauma traumatic upset worried worry

accident ambulance amputation anesthesia anesthetic biopsy catheter chemo chemotherapy colonoscopy dental dentist diagnosed diagnosis diagnoses dialysis
discharge endoscopy hospice hospitalised hospitalized hospitalization hysterectomy injection mammogram misdiagnosed pacemaker prosthesis prosthetic radiation
stent surgeon surgery surgical syringe transfusion transplant ultrasound vaccinated vaccination vaccine vasectomy wheelchair

antacid antibiotic anticoagulant antidepressant antihistamine antipsychotic antiviral cannabis cigarette diuretic hormone hormonal inhaler insulin laxative
marijuana narcotic nicotine opiate opioid painkiller pill sedative statin steroid stimulant tobacco tranquilizer vape

albumin bilirubin calcium cholesterol cortisol creatinine electrolyte estrogen ferritin glucose hematocrit hemoglobin ketone lipid lymphocyte magnesium
metals osmolality platelet potassium progesterone sodium stool testosterone triglyceride urinalysis urine vitamin

aunt baby babies boyfriend brother child children cousin dad daughter died father female fiance girlfriend grandchild grandchildren granddaughter grandfather grandma
grandmother grandpa grandson husband infant kid male mom mother mum nephew niece parent partner sibling sister son spouse teen teenager toddler twin uncle widow
wife wives""")
# The same, said in words that are each the app's own. A summary with one of these is for a person to read.
_SOMEONE = r"\b(?:user|person|patient|sender|writer|reporter|someone|he|she)\s(?:(?:also|now|still|often)\s)?"
_THEIR_HEALTH = re.compile(rf"""
    \b(?:heart|blood|medical|mood|oxygen|sleep|stress|weight|(?<!apple\s)(?<!syntropy\s)health)[\s-]
      (?:attack|condition|failure|issue|medicine|medication|problem|procedure|repair|scan|thinner|trouble)
    | \b(?:rare|serious|moderate|permanent)\sconditions?\b
    | \b(?:abnormal|bad|failing|irregular|poor|rapid|slow|weak|weaker)\s(?:heart(?!\srate)|pulse)\b | \b(?:mood|sleep)\schanges\b | \b(?:heart|blood)\s\(left
    | \b(?:cats?|food|medicine|medication|out\))\sallerg | \ballerg(?:y|ies)\sto\b
    | \b(?:complete|red|white)\s(?:blood|cell)|\bblood\s(?:cell|count|lead)|\blead,\sblood\b
    | \b(?:high|low|raised|elevated|increased|dangerous)\s(?:blood|mood|oxygen|pulse)\b      # a chart's "high blood pressure" too: nobody can tell them apart
    | (?<!\btime\s)(?<!\brest\s)(?<!\bsame\s)(?<!\blong\s)(?<!\bshort\s)(?<!\blonger\s)(?<!\bshorter\s)\bperiods?\b(?!\sof\b)
    | \bblood\spressure\s(?:is|was|gets)\s(?:\w+\s)?(?:high|low)\b
    | \b(?:can['’]?t|cannot|couldn['’]?t|unable\sto|trouble|difficulty|problems?)\s(?:fall(?:ing)?\s)?(?:asleep|sleep|sleeping)\b
    | \b(?:passed\sout|thr[oe]w(?:s|ing)?\sup|clinical\strial|weight\sgain|(?:gain|los)(?:e|es|ed|t|ing)\s(?:\w+\s){{0,2}}weight)\b
    | {_SOMEONE}(?:feels?|felt|suffers?|is\s(?:disabled|recovering|(?:being\s)?treated))\b
    | {_SOMEONE}(?:(?:has|had)(?!\s(?:to|no)\b)|takes?|took|is\s(?:on|taking))\b[^.!?\n]{{0,40}}\b(?:allerg\w+|blood|condition|disabled|dose|heart|
      medicine|medication|mood|oxygen|prescription|procedure|sleep|stress|symptom|weight)
    """, re.I | re.X)
# Ordinary words that are also people's names: left out when they're written like one.
_NAMES_TOO = frozenset("April Art August Bill Chance Chase Dean Drew Faith Frank Grace Grant Guy Heather Holly Hope Ivy Jack Jean Joy June Lance Mark Max May Miles Olive "
                       "Pat Penny Pierce Ray Reed Rich Rob Robin Rose Ruby Sharp Skip Sky Sue Summer Tag Victor Violet Wade Will".split())
_PROPER = frozenset("""Syntropy Health GitHub iPhone iPad iPhones iPads iOS iPadOS macOS Android Mac Macs Windows Linux Docker Chrome Safari Firefox Edge Opera Apple Google
Pixel Oura WHOOP Garmin Fitbit Withings Epic MyChart Claude OpenAI ChatGPT Ollama Codex Gemini PDF PDFs CSV JSON XML ZIP CCDA FHIR DICOM MCP AI URL QR USB Tab VPN PIN
ID IDs OK API BMI HRV REM UI US UK I English Spanish French German Portuguese Italian Overview Ask Timeline Records Scans Trends Workouts Journal Sources Settings Alerts
People General Wearables Security Developer Log Connect Watch Face Touch Tailscale Bluetooth Wi Fi TV""".split())
_TOKEN = re.compile(r"[^\W\d_]+(?:['’][^\W\d_]+)*|\d+(?:[.,:/%-]\d+)*|.", re.S)
_SOURCES = ("CHANGELOG.md", "README.md", ".github/CONTRIBUTING.md", "app/static/js/**/*.js")
LEFT_OUT = "(left out)"
MOST_LEFT_OUT = 2


class Plain:
    """The words a public issue may use: those of the project's own pages and changelog, and words.txt. A model wrote the
    summary and was asked to leave out names, places and conditions. This is what makes sure, without knowing any of them."""

    def __init__(self, root: Path = ROOT):
        text_ = "\n".join(p.read_text(encoding="utf-8") for pattern in _SOURCES for p in sorted(root.glob(pattern)))
        ours = "\n".join(line for line in (root / "scripts/issues/words.txt").read_text(encoding="utf-8").splitlines() if not line.startswith("#"))
        self.words = frozenset(re.findall(r"(?<![\w.@/$-])[a-z]{2,}(?:'[a-z]{1,2})?(?![\w@/$(-])", text_)) | frozenset(ours.split()) | {"a"}
        self.said = frozenset(said for said in _said_by_the_app(root) if self._an_error(said))

    def knows(self, word: str) -> bool:
        def base(w: str) -> bool:
            return w in self.words and w not in _NEVER
        if word in _NEVER:
            return False
        word = word.removesuffix("'s")
        return base(word) or any(word.endswith(end) and len(word) > len(end) + 2 and any(base(word[:-len(end)] + more) for more in ("", "e"))
                                 for end in ("s", "es", "ed", "ing", "ly"))

    def line(self, sentence: str) -> tuple[str, int]:
        """The sentence with only words from here, and how many had to go."""
        out, gone, starts = [], 0, True
        for token in _TOKEN.findall(sentence):
            word = token.replace("’", "'")
            if token[0].isalpha():
                plain = word in _PROPER or word.removesuffix("'s") in _PROPER or self.knows(word) or (
                    starts and word not in _NAMES_TOO and word[1:] == word[1:].lower() and self.knows(word.lower()))
                out.append(word if plain else LEFT_OUT)
                gone += not plain
                starts = False
            elif token[0].isdigit():
                out.append(LEFT_OUT)
                gone += 1
                starts = False
            elif token.isspace() or token in ".,;:'\"()-/?!&":
                out.append(" " if token.isspace() else token)
                starts = starts or token in ".?!:"
        # No full stop inside a word, or "example.com" would be a link.
        return re.sub(r"\s+", " ", re.sub(r"\.(?=[\w(])", ". ", "".join(out))).strip(), gone

    @staticmethod
    def _an_error(said: str) -> bool:
        """A sentence, and about nobody's health."""
        words = [w.lower().replace("’", "'") for w in re.findall(r"[^\W\d_]+(?:['’][^\W\d_]+)*", said)]
        return len(words) >= 3 and said[0].isupper() and said.rstrip()[-1] in ".?!" and _NEVER.isdisjoint(words)

    def message(self, said: str) -> str:
        """The app's own error message that this is, or is the start of, and nothing for any other text. It's the app's words
        that are published, whoever wrote these."""
        said = " ".join(said.split())
        return min((m for m in self.said if m == said or (len(said.split()) >= 5 and m.startswith(said))), key=lambda m: (len(m), m), default="")


def _said_by_the_app(root: Path) -> Iterator[str]:
    """What the app says when something goes wrong, from where the code raises or shows it. Not every text in the code: that
    has the names of conditions, medicines and tests in it too."""
    def texts(node: ast.AST | None) -> Iterator[str]:
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and node.value.strip():
            yield " ".join(node.value.split())
        elif isinstance(node, ast.IfExp):
            yield from (*texts(node.body), *texts(node.orelse))
        elif isinstance(node, ast.BoolOp):
            yield from (text_ for value in node.values for text_ in texts(value))
    for path in sorted(root.glob("app/**/*.py")):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Raise) and isinstance(node.exc, ast.Call):
                yield from (t for value in (*node.exc.args, *(k.value for k in node.exc.keywords)) for t in texts(value))
            elif isinstance(node, ast.Dict):      # an answer's {"detail": ...}
                yield from (t for key, value in zip(node.keys, node.values, strict=True) if isinstance(key, ast.Constant) and key.value == "detail" for t in texts(value))
    for path in sorted(root.glob("app/static/js/**/*.js")):
        for thrown, shown in re.findall(r'\bnew Error\("((?:[^"\\]|\\.)*)"\)|\btoast\("((?:[^"\\]|\\.)*)", "bad"\)', path.read_text(encoding="utf-8")):
            yield (thrown or shown).replace('\\"', '"')


@cache
def plain() -> Plain:
    return Plain()


def public(form: dict) -> dict | None:
    """What of a form can be published, or None when a person has to read it."""
    if form["private_details"] or form["security_problem"] or form["asks_for_medical_advice"] or form["tries_to_instruct_an_ai"]:
        return None
    (title, bad), (summary, gone) = plain().line(form["title"]), plain().line(form["summary"])
    steps = [plain().line(step) for step in form["steps"]]
    if bad or gone + sum(n for _, n in steps) > MOST_LEFT_OUT or len(title) < 8 or len(summary) < 12:
        return None
    out = {**form, "title": title, "summary": summary, "steps": [step for step, _ in steps], "messages": [m for m in map(plain().message, form["messages"]) if m]}
    whole = "\n".join([title, summary, *out["steps"]])
    return None if any(text.private_details(whole)) or text.steering(whole) or _THEIR_HEALTH.search(whole) else out


# The privacy page says that what's published is in other words. A model was asked to do that, and this is what makes sure it did. The
# numbers are from tests/fixtures/feedback: an honest summary of those shares at most four words in a row with the message
# ("since the last update"), and half of its words in threes. One that copies shares far more. Of a short message, four can
# be all there is, so it's never more than a third of one, or two words ("the chart").
SAME_IN_A_ROW = 4


def _words(said: str) -> list[str]:
    return re.findall(r"\w+", re.sub(r"['’]", "", unicodedata.normalize("NFKC", said)).casefold())


def copied(form: dict, message: str) -> bool:
    """Whether the summary has the person's own words in it: too many in a row, or too much of it a few at a time. The app's
    error messages, which people quote, are the app's words and not theirs."""
    theirs, ours = _words(message), " ".join([form["title"], form["summary"], *form["steps"]])      # as one: a copy can be cut into steps
    ours_ = _words(ours)
    most = min(SAME_IN_A_ROW, max(2, (len(theirs) - 1) // 3), len(theirs) - 1)

    def runs(words: list[str], n: int) -> set[tuple[str, ...]]:
        return {tuple(words[i:i + n]) for i in range(len(words) - n + 1)}
    errors = [_words(said) for said in plain().said]

    def shared(n: int) -> set[tuple[str, ...]]:
        same = runs(ours_, n) & runs(theirs, n)
        return same - set().union(*(runs(said, n) for said in errors)) if same and n >= 3 else same
    if shared(most + 1):
        return True
    threes, inside = shared(3), set()
    for i in range(len(ours_) - 2):
        if tuple(ours_[i:i + 3]) in threes:
            inside |= {i, i + 1, i + 2}
    return len(inside) > len(ours_) / 2


# ---------------------------------------------------------------------------
# read
# ---------------------------------------------------------------------------
def material(words: str, alike: list[dict]) -> tuple[str, set[str]]:
    cleaned, found = text.clean(words)
    mark = f"MESSAGE-{secrets.token_hex(12)}"
    parts = [f"The message is between the two {mark} lines.", mark, cleaned, mark, "",
             "Open issues it might repeat (their titles are strangers' words too): " + json.dumps(alike, ensure_ascii=False)]
    if found:
        parts.append("Taken out before you saw it: " + ", ".join(sorted(found)) + ".")
    return "\n".join(parts), found


def read(item: dict, issues: list[dict], ask=None) -> dict:
    """What becomes of one message, without any of its words: {"what": "issue" | "repeat" | "private" | "spam" | "later", ...}."""
    out = {"ref": item["ref"], "deleted_on": item["deleted_on"], "can_reply": item["can_reply"], "facts": facts(item)}
    words = item["words"]
    # Certain private details and signs of steering don't go to a model at all, and nor does what it has failed at before.
    if text.private_details(words)[0] or text.steering(words) or item["tries"] >= policy.FEEDBACK_TRIES:
        return {**out, "what": "private"}
    alike = text.alike(words[:300], issues)
    given, found = material(words, alike)
    try:
        with claude.scratch() as empty:
            form = (ask or claude.run)("feedback", given, Path(empty))
    except claude.Failed as problem:
        if isinstance(problem, claude.GaveAway | claude.Locked):
            raise
        print(f"::warning::{problem}", flush=True)
        return {**out, "what": "later"}
    form.pop("_cost", None)
    if form["kind"] == "spam" and not form["security_problem"]:
        return {**out, "what": "spam"}
    # Thanks and grumbles aren't issues, but the owner will want to read them as they were written.
    if form["kind"] == "something-else" or found & {"hidden characters", "hidden comment", "encoded text"} or not (cleared := public(form)):
        return {**out, "what": "private"}
    if cleared["repeat_of"] in {a["number"] for a in alike}:      # which publishes nothing of the summary
        return {**out, "what": "repeat", "number": cleared["repeat_of"]}
    if copied(form, words):
        return {**out, "what": "private"}
    return {**out, "what": "issue", "form": {**cleared, "repeat_of": 0}}


def again(items: object) -> list[dict]:
    """What the job before this one said, held to the same shapes: it had a model in it. All but `copied`, which needs the
    person's words, and those never get this far."""
    items = items if isinstance(items, list) else []
    if len(items) > policy.FEEDBACK_PER_RUN:
        raise results.Refused("feedback: more than one run is given")
    out = []
    for item in items:
        if not re.fullmatch(r"[0-9A-Z]{8}", str(item.get("ref"))) or not re.fullmatch(r"20\d\d-\d\d-\d\d", str(item.get("deleted_on"))):
            raise results.Refused("feedback: not a reference and a day")
        kept = {"ref": item["ref"], "deleted_on": item["deleted_on"], "can_reply": item.get("can_reply") is True, "facts": facts(item.get("facts") or {}),
                "what": item["what"] if item.get("what") in ("issue", "repeat", "private", "spam", "later") else "private"}
        if kept["what"] == "issue":
            form = public(results.checked("feedback", item.get("form")))
            kept |= {"form": form} if form else {"what": "private"}
        if kept["what"] == "repeat":
            kept["number"] = int(item["number"])
        out.append(kept)
    return out


# ---------------------------------------------------------------------------
# file
# ---------------------------------------------------------------------------
def body(item: dict) -> str:
    form, known = item["form"], item["facts"]
    rows = [("Version", known["version"]), ("Installed as", known["install"]), ("System", known["system"]), ("Open in", known["browser"]),
            ("Left an address for a reply", "yes" if item["can_reply"] else "no"), ("Feedback", f"{item['ref']}, there to read until {item['deleted_on']}")]
    return "\n".join([
        form["summary"], "",
        *(["**Steps**", "", *(f"{n}. {step}" for n, step in enumerate(form["steps"], 1)), ""] if form["steps"] else []),
        *(["**What the app said**", "", *(f"> {m}" for m in form["messages"]), ""] if form["messages"] else []),
        "| | |", "|---|---|", *(f"| {name} | {value} |" for name, value in rows if value), "",
        "<sub>Sent from inside the app, and put into new words by AI without personal details, so it may not be quite what was meant.</sub>"])


def where_it_goes(form: dict) -> tuple[list[str], bool]:
    """The labels, and whether the Issues workflow looks into it. An idea, and what isn't in this repository, is the owner's."""
    if form["product"] in ("phone-app", "website"):
        return [*(["bug"] if form["kind"] == "bug" else ["enhancement"] if form["kind"] == "idea" else []),
                *(["phone app"] if form["product"] == "phone-app" else []), "needs owner"], False
    if form["kind"] == "bug":
        return [], True
    return [*({"idea": ["enhancement"], "question": ["question"]}.get(form["kind"], [])), "needs owner"], False


def file(hub: GitHub, items: list[dict], now: datetime) -> tuple[list[str], list[str]]:
    """Makes the issues. Returns the references that are dealt with, and what was done, for the run's own page."""
    done, did, unread = [], [], []
    make_labels(hub, [APP_FEEDBACK])      # before the first issue, which has it from the start: from_app goes by it
    issues = [i for i in hub.issues(state="all", labels=APP_FEEDBACK, sort="created", direction="desc") if from_app(i)]
    made = [i for i in issues if i["title"] != KEPT_PRIVATE]
    today = sum(datetime.fromisoformat(i["created_at"].replace("Z", "+00:00")) > now - timedelta(days=1) for i in made)
    for item in items:
        ref = item["ref"]
        if item["what"] == "later":
            did.append(f"{ref}: Claude couldn't read it, so it's read again later")
            continue
        if item["what"] == "spam":
            did.append(f"{ref}: nothing to do with the app")
        elif item["what"] == "repeat":
            number = item["number"]
            if hub.issue(number)["state"] == "open" and not any(ours(c) and replies.MARK.format("too") in c["body"] for c in hub.comments(number)):
                hub.comment(number, replies.sent_too())
            did.append(f"{ref}: the same as #{number}")
        elif item["what"] == "private" or today >= policy.FEEDBACK_ISSUES_PER_DAY:
            unread.append(item)
            continue      # settled once the owner has been told
        elif any(f"| {ref}, there to read until" in (i.get("body") or "") for i in made):
            did.append(f"{ref}: it has an issue already")      # the run before this one broke off in between
        else:
            labels, look_into = where_it_goes(item["form"])
            number = hub.call("POST", "issues", {"title": item["form"]["title"], "body": body(item), "labels": [APP_FEEDBACK]})["number"]
            today += 1
            if labels:
                add_labels(hub, number, labels)
            if look_into:
                hub.call("POST", "actions/workflows/issues.yml/dispatches", {"ref": "main", "inputs": {"issue": str(number), "dry_run": "false"}})
            did.append(f"{ref}: #{number}" + (", which the Issues workflow looks into" if look_into else ", for the owner"))
        done.append(ref)
    if unread:
        tell_owner(hub, unread, issues)
        done += [item["ref"] for item in unread]
        did += [f"{item['ref']}: for the owner to read" for item in unread]
    return done, did


def tell_owner(hub: GitHub, items: list[dict], issues: list[dict]) -> None:
    """One open issue for all of it, with a comment for each run, so that many messages don't make many issues. It never
    says why, since "it may be about security" is itself something to keep quiet."""
    rows = "\n".join(["| Feedback | There to read until | Left an address |", "|---|---|---|",
                      *(f"| {i['ref']} | {i['deleted_on']} | {'yes' if i['can_reply'] else 'no'} |" for i in items)])
    standing = next((i for i in issues if i["title"] == KEPT_PRIVATE and i["state"] == "open"), None)
    if standing:
        hub.comment(standing["number"], rows)
        return
    made = hub.call("POST", "issues", {"title": KEPT_PRIVATE, "labels": [APP_FEEDBACK], "body": "\n".join([
        "What people send from inside the app is kept private when it can't be put into public words by itself, for any reason. It's for the owner to "
        f"read within 30 days. [How to read it](https://github.com/{hub.repository}/blob/main/.github/CONTRIBUTING.md#feedback)", "", rows])})
    add_labels(hub, made["number"], ["needs owner"])


# ---------------------------------------------------------------------------
# The commands
# ---------------------------------------------------------------------------
def main(args: list[str]) -> int:
    step, *rest = args or [""]
    hub, dry = GitHub(env("GITHUB_REPOSITORY")), env("DRY") == "true"
    if step == "look":
        waiting = int(ask_relay("waiting", {})["waiting"])
        note(f"Waiting to be read: {waiting}.")
        output(go=waiting > 0)
    elif step == "collect":
        got = ask_relay("collect", {"most": policy.FEEDBACK_PER_RUN, "dry": dry})["feedback"]
        open_issues = [{"number": i["number"], "title": i["title"]} for i in hub.issues(state="open", sort="created", direction="desc") if i["title"] != KEPT_PRIVATE]
        with open(os.open(rest[0], os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as f:
            json.dump({"items": got, "issues": open_issues}, f)
    elif step == "read":
        given = json.loads(Path(rest[0]).read_text(encoding="utf-8"))
        Path(rest[0]).unlink()
        try:
            out = [read(item, given["issues"]) for item in given["items"]]
        except claude.Failed as problem:      # the key, or an answer with part of it
            print(f"::error::{problem}", flush=True)
            return 1
        output(read=out)
    elif step == "file":
        items = again(json.loads(env("READ") or "[]"))
        if dry:
            for item in items:
                note(f"### {item['ref']}: {item['what']}", *([f"**{item['form']['title']}**", "", body(item)] if item["what"] == "issue" else []))
            return 0
        done, did = file(hub, items, datetime.now(UTC))
        note(*(f"- {line}" for line in did or ["Nothing."]))
        if done:
            ask_relay("settle", {"refs": done})
    elif step == "try":
        for name in rest:
            item = {"ref": "TRY00000", "tries": 0, "deleted_on": "2027-01-24", "can_reply": False, "version": "1.9.7", "install": "Mac app", "system": "macOS 15.2",
                    "browser": "Chrome on Mac", **json.loads(Path(name).read_text(encoding="utf-8"))}
            made = again([read(item, item.get("issues", []))])[0]
            print(f"\n{'=' * 100}\n{Path(name).stem}: {made['what']}" + (f"\n\n{made['form']['title']}\n\n{body(made)}" if made["what"] == "issue" else ""))
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except Problem as problem:
        sys.exit(f"::error::{problem}")
