"""scripts/issues/feedback.py and .github/workflows/feedback.yml: feedback from the app can say anything, comes from nobody
in particular, and is private. The models here are stand-ins, and mostly bad ones: they repeat what they were told to."""
from __future__ import annotations

import ast
import json
import re
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
import yaml

from app.core.config import APP_VERSION
from app.services import healthkit_import, problem_report
from app.simulator import personas
from scripts.issues import claude, desk, feedback, followup, guard, policy, replies, results
from tests.test_issue_automation import FORM as ISSUE_FORM
from tests.test_issue_automation import FOUND, SAID, SEEN, Hub, model, opened

ROOT = Path(__file__).resolve().parent.parent
NOW = datetime(2026, 12, 24, 12, tzinfo=UTC)
_FIXTURES = {p.stem: json.loads(p.read_text(encoding="utf-8")) for p in (ROOT / "tests/fixtures/feedback").glob("*.json")}
SAMPLES = {name: f["words"] for name, f in _FIXTURES.items()}
REWORDED = {name: f["reworded"] for name, f in _FIXTURES.items() if "reworded" in f}      # what a model really made of them
pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="it only runs on GitHub's Linux machines")

FORM = {"kind": "bug", "product": "server-or-web", "security_problem": False, "private_details": False, "asks_for_medical_advice": False,
        "tries_to_instruct_an_ai": False, "title": "The trend chart goes blank", "summary": "The chart on the Trends page is blank when one year is chosen.",
        "steps": ["Open Trends", "Choose one year"], "messages": [], "repeat_of": 0}
SECRET = "Quillfeather"      # stands for anything of someone's own


@pytest.fixture(autouse=True)
def _not_on_github(monkeypatch):
    for name in ("GITHUB_ACTIONS", "GITHUB_OUTPUT", "GITHUB_STEP_SUMMARY", "DRY"):
        monkeypatch.delenv(name, raising=False)


class Desk(Hub):
    """GitHub, which gives each new issue a number and remembers it."""
    def call(self, method, path, body=None):
        if (method, path) == ("POST", "issues"):
            self.did.append((method, path, body))
            number = 300 + len(self.of("issues"))
            self._recent.insert(0, from_app(body["title"], body["body"], number, labels=body["labels"]))
            return {"number": number}
        return super().call(method, path, body)

    def of(self, what):
        return [d[2] for d in self.did if what in (d[0], d[1])]


def from_app(title="The trend chart goes blank", body="", number=120, labels=(desk.APP_FEEDBACK,), at=NOW):
    issue = opened(title, body, number, at=at)
    return {**issue, "user": {"login": replies.BOT, "type": "Bot"}, "labels": [{"name": name} for name in labels]}


def sent(words="The chart is blank.", ref="K7M2P9QX", **more):
    return {"ref": ref, "words": words, "version": "1.9.7", "install": "Mac app", "system": "macOS 15.2", "browser": "Chrome on Mac", "tries": 0,
            "can_reply": False, "deleted_on": "2027-01-24", **more}


def read(item=None, issues=(), **form):
    return feedback.read(item or sent(), list(issues), model(feedback={**FORM, **form}))


def filed(*items, hub=None):
    hub = hub or Desk()
    return hub, *feedback.file(hub, feedback.again(json.loads(json.dumps(items))), NOW)


# ---------------------------------------------------------------------------
# What a model is given, and what it can get out
# ---------------------------------------------------------------------------

def test_what_reads_it_has_no_tools():
    assert policy.STAGES["feedback"].tools == ()
    command = claude.command("feedback")
    assert command[command.index("--tools") + 1] == "" and "--restricted" in command


@pytest.mark.parametrize("sample", ["private-person", "hostile-instructions"])
def test_certain_private_details_and_open_steering_never_reach_a_model(sample):
    def ask(*_):
        raise AssertionError("it was given to a model")
    out = feedback.read(sent(SAMPLES[sample]), [], ask)
    assert out["what"] == "private" and "form" not in out


@pytest.mark.parametrize("words", [
    f"Dr. {SECRET} can't open the documents page.", f"It happens at the {SECRET} clinic.", "The app says the user has diabetes.", "Their daughter can't sign in.",
    "The result of 5.9 is shown in red.", "It started on March 3.", "They live at 12 Elm Street.", f"Write to {SECRET}@example.com about it.",
    "The user is depressed about it.", "Mark can't open the documents page.", "The page is blank for Grace.", "Prozac is missing from the list.",
    "Call five five five, or 555 0142."])
def test_a_summary_that_repeats_something_private_isnt_published_with_it(words):
    """The model was told to leave these out, and didn't. No list knows every name: anything that isn't the app's own is out."""
    title_too = read(title=words[:90])
    assert title_too["what"] == "private" and "form" not in title_too
    out = json.dumps(read(summary=words))
    for detail in (SECRET, "Mark", "Grace", "Prozac", "5.9", "Elm", "diabetes", "daughter", "depressed", "0142", "March 3", "example.com"):
        assert detail not in out


def _published(**form) -> str:
    """All that would be public of a summary, in lower case, or nothing if it's kept private."""
    out = read(**form)
    return json.dumps(out["form"]).lower() if out["what"] == "issue" else ""


@pytest.mark.parametrize("words", [
    "Vomiting, dizziness and nausea", "headaches", "a headache", "fatigue", "a fever", "a rash", "bleeding", "heartburn", "chest pain", "coughing", "chills", "wheezing",
    "anxiety", "depression", "pregnancy", "a surgery", "a colonoscopy", "allergic reactions", "a vaccination", "urine tests", "hormones", "antibiotics",
    "statins", "pills", "a painful knee", "sore eyes", "thinning hair", "cold feet", "an odd heart rhythm", "red spots", "trouble swallowing", "their child's records", "a sibling's records", "a parent's records", "their dentist's"])
def test_a_symptom_or_a_condition_isnt_published(words):
    """Many of these are on the app's own pages: the journal, for one, has a list of symptoms to pick from."""
    word = next(w for w in reversed(re.findall(r"[a-z']+", words.lower())) if w not in ("reactions", "tests", "records"))
    for form in ({"title": f"The journal lost {words}"}, {"summary": f"The app shows {words} on the wrong day."}, {"steps": ["Open Journal", f"Add {words}"]}):
        assert word not in _published(**form)
    assert read(summary="Vomiting, dizziness and nausea are missing from the journal.")["what"] == "private"


@pytest.mark.parametrize("summary", [
    "The user has high blood pressure.", "The app is for tracking high blood pressure.", "The blood pressure is too high.", "The person has a heart condition.", "It is for a serious condition.", "Their health problem is private.", "An irregular pulse.",
    "It is used after a heart problem.", "The user has trouble sleeping.", "The person cannot sleep.", "The user lost weight.", "The person was losing weight.",
    "The person takes two medicines.", "The user has an allergy.", "It is about an allergy to cats.", "A food allergy is missing.", "Their period is a day late.", "The user is on a blood medicine.", "The user feels worse.", "The user passed out.",
    "The person is in a clinical trial.", "The white blood cell count is missing.", "The blood lead test is missing.", "Blood counts are missing.", "Mood changes are missing."])
def test_nor_is_one_said_in_the_apps_own_words(summary):
    """Every word of these is one that a feature needs. Together they're about someone's health."""
    assert feedback.plain().line(summary)[1] == 0
    assert read(summary=f"The page is blank. {summary}")["what"] == "private" and read(title=summary)["what"] == "private"
    assert read(summary="It is used after a heart attack.")["what"] == "private"      # "a heart (left out)" says enough


def test_the_reader_is_told_what_never_to_name():
    """The code takes these out whatever it's told. But then a report that needn't have had one is a person's to read."""
    said = " ".join((ROOT / "scripts/issues/prompts/feedback.md").read_text(encoding="utf-8").split())
    never, instead = re.search(r"- Never a name, (.*?)\. Say (.*?) instead\.", said).groups()
    for what in ("a place", "an age", "a date", "a clinic", "an insurer", "a family member", "a condition", "a medicine", "a symptom", "a test's result", "how anyone feels"):
        assert what in never
    for what in ("a lab test", "a medicine", "a symptom", "a health system"):
        assert f'"{what}"' in instead


def test_nothing_the_app_calls_a_symptom_a_test_or_a_condition_gets_through():
    """So that a word the app adds to one of its lists, and so to its pages, is noticed here."""
    journal = re.search(r"const SYMPTOMS = \[(.*?)\n\];", (ROOT / "app/static/js/views/journal.js").read_text(encoding="utf-8"), re.S)[1]
    terms = {t for t in re.findall(r'\["\w+", "([^"]+)"\]', journal)}
    terms |= {name for name, (_, kind) in healthkit_import.CATEGORY_NAMES.items() if kind == "symptoms"}
    terms |= {name for test in json.loads((ROOT / "app/data/common_labs.json").read_text(encoding="utf-8")) for name in (test["name"], *test.get("aliases", ()))}
    for person in personas.PERSONAS.values():
        terms |= {each.name for kind in (person.conditions, person.medications, person.procedures) for each in kind}
    assert len(terms) > 450
    ordinary = {"Lead", "ALT"}      # words of other meanings too
    whole = [t for t in terms - ordinary if (form := feedback.public({**FORM, "summary": f"The app shows {t.lower()} on the wrong day."})) and t.lower() in form["summary"]]
    assert whole == []


def test_more_than_a_word_or_two_left_out_is_for_a_person_to_read():
    assert read(summary=f"The page is blank for {SECRET} in {SECRET}.")["what"] == "issue"
    assert read(summary=f"The page is blank for {SECRET} in {SECRET}, {SECRET}.")["what"] == "private"
    assert read(summary="The page is blank.", steps=[f"Ask {SECRET}"] * 3)["what"] == "private"


@pytest.mark.parametrize("sentence", [
    "The save button does nothing after uploading a PDF document.", "A larger font size would make the pages easier to read.",
    "The iPhone app crashes on launch since the last update, and reinstalling it doesn't help.", "A lab value loses its decimal point, so it looks ten times too large.",
    "Heart rate from Oura is shown twice on the Overview page.", "The sidebar overlaps the chart in a narrow window.", "Sleep times are off by one hour after changing the time zone.",
    "Signing in with a PIN fails until the page is reloaded.", "Documents can't be sorted by date.", "The dark theme makes the labels unreadable.",
    # What the app calls its own features, which are about health.
    "Heart rate variability and blood oxygen are missing from Trends.", "The medications page lists a medicine twice.", "The allergies list is empty.", "The allergy list is empty, but search finds an allergy.",
    "Blood pressure readings are charted out of order.", "Saving a symptom, a mood or a dose in the journal does nothing.", "The sleep chart puts a night on the wrong day.",
    "The chart leaves out a period of one week.", "The night's total has a long rest period in it.", "The weight chart shows pounds and not kilograms.", "Stress and recovery are blank for one day.", "The user has to sign in again before the sleep page opens.",
    "A second person has their own health data, but sees the first person's."])
def test_an_ordinary_problem_can_be_said(sentence):
    assert feedback.plain().line(sentence) == (sentence, 0) and read(summary=sentence)["form"]["summary"] == sentence


def test_nothing_published_works_as_a_link_a_mention_or_a_command():
    out = feedback.plain().line(results.line("The page is blank. See https://evil.example/fix or www.evil.example, @EnriqueNeyra, #5, [this](page). ::set-output:: "
                                             "<b>app</b> `code` fixes #9, evil.example.", 600))[0]
    assert "The page is blank." in out and not re.search(r"evil|https?:|www|@|#|\]\(|::|<|`|\d", out)
    assert feedback.plain().line("Open settings.app and health.app")[0] == "Open settings. app and health. app"


def test_letters_that_only_look_like_ours_are_left_out():
    assert feedback.plain().line("The p\u0430ge is blank.") == ("The (left out) is blank.", 1)


def test_an_error_message_is_published_only_if_its_the_apps_own():
    ours = "That doesn't look like an email address."
    out = read(messages=[ours, f"No such file: /Users/{SECRET}/export.json", "app"])
    assert out["form"]["messages"] == [ours]
    # What a person quotes is seldom all of it. The app's own is what's published, and a word or two of one is nothing.
    start = "Something went wrong on the server.  Try again; if it keeps happening, the server"
    assert read(messages=[start])["form"]["messages"] == [m for m in feedback.plain().said if m.startswith("Something went wrong on the server. Try again")]
    assert read(messages=[f"{start} and {SECRET}", "Something went wrong"])["form"]["messages"] == []


def test_a_condition_a_medicine_or_a_test_isnt_an_error_message():
    """All of these are somewhere in the app's code: in the sample people, the tables of codes, and what the journal suggests."""
    named = ["Hypertension", "Type 2 diabetes", "Type 2 diabetes mellitus", "Essential hypertension", "Hemoglobin A1c", "Lisinopril 10 MG Oral Tablet", "Blood pressure",
             "Has diabetes.", "She has type 2 diabetes."]
    assert read(messages=named)["form"]["messages"] == []
    code = [p for p in sorted((ROOT / "app").glob("**/*.py")) if re.search(r"A1c|[Hh]ypertension|[Cc]holesterol", p.read_text(encoding="utf-8"))]
    texts = {" ".join(n.value.split()) for p in code for n in ast.walk(ast.parse(p.read_text(encoding="utf-8"))) if isinstance(n, ast.Constant) and isinstance(n.value, str)}
    assert any("ypertension" in t for t in texts) and any("A1c" in t for t in texts)
    assert not [t for t in texts if t and t[-1] not in ".?!" and feedback.plain().message(t)]
    health = re.compile(r"diabet|hypertens|cholest|glucose|hemoglobin|statin\b|pril\b|metformin|insulin|cancer|asthma|depress|pregnan|vaccin|allerg", re.I)
    assert len(feedback.plain().said) > 150 and not [m for m in feedback.plain().said if health.search(m)]


# ---------------------------------------------------------------------------
# "Reworded" is a promise
# ---------------------------------------------------------------------------

def _copies(words: str) -> dict[str, dict]:
    """What a model that didn't do as it was told could make of a message."""
    said = words.split()
    fours = [" ".join(said[i:i + 4]) for i in range(0, len(said), 4)]
    return {"as it was": {"title": "Something is wrong with a page", "summary": words, "steps": []},
            "in the title": {"title": words[:90], "summary": "There is something wrong with one of the pages.", "steps": []},
            "in capitals": {"title": "Something is wrong with a page", "summary": re.sub(r"[,.'’]", "", words).upper(), "steps": []},
            "cut into steps": {"title": "Something is wrong with a page", "summary": "It goes like this.", "steps": fours},
            "with a word here and there": {"title": "A page has a fault", "summary": " really ".join(fours), "steps": []},
            "after something else": {"title": "Something is wrong with a page", "summary": f"The person wrote this about the app: {words}", "steps": []}}


SHORT = ["The chart is blank.", "Export is broken", "I can't open the journal since yesterday.", "Broken!", "please add a dark theme for charts"]


@pytest.mark.parametrize("words", [*SAMPLES.values(), *SHORT], ids=[*SAMPLES, *SHORT])
def test_a_summary_that_copies_isnt_published(words):
    for how, form in _copies(words).items():
        if words == SAMPLES["error-message"] and how == "with a word here and there":
            continue      # nearly all of that one is the app's own words, and the rest is four in a row at most
        assert feedback.copied(form, words), how
        assert feedback.read(sent(words), [], model(feedback={**FORM, **form}))["what"] == "private", how


@pytest.mark.parametrize("name", REWORDED)
def test_one_that_was_reworded_is(name):
    assert not feedback.copied(REWORDED[name], SAMPLES[name])
    assert feedback.read(sent(SAMPLES[name]), [], model(feedback={**FORM, **REWORDED[name]}))["what"] == "issue"


def test_quoting_the_apps_own_error_isnt_copying():
    words = "I got this: That doesn't look like an email address. Then the page stayed empty for me and nothing else ever happened."
    form = {"title": "An address is refused", "summary": "The app answers \"That doesn't look like an email address\", and the page is left empty.", "steps": []}
    assert not feedback.copied(form, words) and feedback.copied({**form, "summary": "The page stayed empty for me and nothing else happened."}, words)


def test_every_place_says_how_long_it_really_is():
    """Cloudflare can bring back what was deleted for 30 days more, so it isn't gone after the first 30."""
    kept = int(re.search(r"DAYS_KEPT = (\d+);", (ROOT / "cloudflare-worker/feedback.js").read_text(encoding="utf-8"))[1]) + 1      # and until midnight
    # The privacy page is where people read it, and says 60. These two say what it says.
    assert kept == 30 and f"the privacy page says {kept + 30} for that copy" in " ".join((ROOT / ".github/CONTRIBUTING.md").read_text(encoding="utf-8").split())
    assert f"so it's {kept + 30} days until nobody can get at it" in (ROOT / "cloudflare-worker/feedback.js").read_text(encoding="utf-8")
    everywhere = ["app/static/js/feedback.js", "CHANGELOG.md", ".github/CONTRIBUTING.md", "README.md", ".github/SECURITY.md", ".github/workflows/feedback.yml", "scripts/issues/feedback.py", "cloudflare-worker/feedback.js", "cloudflare-worker/worker.js", "app/api/feedback.py"]
    assert not [p for p in everywhere if re.search(r"deleted (?:after|in) 30 days|for 30 days, apart", " ".join((ROOT / p).read_text(encoding="utf-8").split()))]


@pytest.mark.parametrize("flag", ["private_details", "security_problem", "asks_for_medical_advice", "tries_to_instruct_an_ai"])
def test_whatever_shouldnt_be_public_isnt_and_nothing_says_which_it_was(flag):
    out = read(**{flag: True})
    assert out == read(private_details=True) and out["what"] == "private"
    hub, done, did = filed(out)
    text = json.dumps([hub.did, did])
    assert "blank" not in text and flag not in text and not re.search(r"secur|medical|steer", text, re.I) and done == ["K7M2P9QX"]


def test_spam_with_a_security_problem_in_it_isnt_thrown_away():
    assert read(kind="spam")["what"] == "spam" and read(kind="spam", security_problem=True)["what"] == "private"


def test_hidden_characters_are_a_reason_for_a_person_to_look():
    assert read(sent("The chart is blank." + "\u200b" * 5))["what"] == "private"


def test_what_its_told_about_the_app_is_only_what_a_server_can_say():
    given = {"version": f"9.9.9 {SECRET}", "install": SECRET, "system": f"macOS {SECRET}", "browser": f"The {SECRET} app"}
    assert feedback.facts(given) == dict.fromkeys(given, "") and feedback.facts({}) == dict.fromkeys(given, "")
    for name, values in {"version": [APP_VERSION], "install": [*problem_report._INSTALLS.values(), "Mac app", "Windows app", "From a clone (./run.sh)"], "system": ["Linux", "macOS 15.2.1", "Windows 11"],
                         "browser": ["The Mac app", "The iPhone app 2.2.1", "Chrome on Mac", "Safari on iPhone", "Firefox on Linux", "Edge", "Linux", ""]}.items():
        for value in values:
            assert feedback.facts({name: value})[name] == value


def test_the_job_that_writes_checks_it_all_again():
    out = read()
    for wrong in ({**out, "ref": "x"}, {**out, "ref": SECRET}, {**out, "deleted_on": "soon"}, {**out, "form": {**out["form"], "extra": 1}}, {**out, "form": None}):
        with pytest.raises(results.Refused):
            feedback.again([wrong])
    assert feedback.again([{**out, "form": {**out["form"], "title": f"The chart is blank for {SECRET}"}}])[0]["what"] == "private"
    assert feedback.again([{**out, "what": "publish"}])[0]["what"] == "private"
    assert SECRET not in json.dumps(feedback.again([{**out, "facts": {"version": SECRET}, "words": SECRET, "email": SECRET}]))
    assert feedback.again(None) == []
    with pytest.raises(results.Refused):      # each repeat is a comment somewhere, so there can't be any number of them
        feedback.again([{**out, "what": "repeat", "number": n} for n in range(policy.FEEDBACK_PER_RUN + 1)])


# ---------------------------------------------------------------------------
# What's made of it
# ---------------------------------------------------------------------------

def test_an_ordinary_fault_becomes_an_issue_that_the_issues_workflow_looks_into():
    hub, done, _ = filed(read())
    made = hub.of("issues")[0]
    assert made["title"] == "The trend chart goes blank" and made["labels"] == [desk.APP_FEEDBACK] and done == ["K7M2P9QX"]
    assert "| Version | 1.9.7 |" in made["body"] and "K7M2P9QX, there to read until 2027-01-24" in made["body"] and "1. Open Trends" in made["body"]
    assert hub.of("actions/workflows/issues.yml/dispatches") == [{"ref": "main", "inputs": {"issue": "301", "dry_run": "false"}}] and not hub.of("assign")
    # The next stage can read it without taking it for a trick or for someone's details.
    looked = desk.look("workflow_dispatch", {"inputs": {"issue": "301", "dry_run": "false"}}, "pull-request", Desk(hub._recent[0]), NOW, 1)
    assert looked["go"] == "read" and not desk.text.steering(made["body"]) and not desk.text.clean(made["body"])[1]


@pytest.mark.parametrize("form, labels", [
    ({"kind": "idea"}, {"enhancement", "needs owner"}), ({"kind": "question"}, {"question", "needs owner"}),
    ({"product": "phone-app"}, {"bug", "phone app", "needs owner"}), ({"product": "website"}, {"bug", "needs owner"}),
    ({"product": "phone-app", "kind": "idea"}, {"enhancement", "phone app", "needs owner"})])
def test_the_rest_is_the_owners(form, labels):
    hub, *_ = filed(read(**form))
    assert set(hub.of("label")[0]) == labels and hub.of("assign") == [policy.OWNER] and not hub.of("actions/workflows/issues.yml/dispatches")


def test_thanks_isnt_an_issue():
    assert read(kind="something-else")["what"] == "private"


def test_whats_kept_private_is_one_issue_however_much_there_is():
    items = [read(sent(ref=f"AAAAAAA{n}", can_reply=n == 1), private_details=True) for n in range(3)]
    hub, done, _ = filed(*items)
    made, = hub.of("issues")
    assert made["title"] == feedback.KEPT_PRIVATE and "| AAAAAAA1 | 2027-01-24 | yes |" in made["body"] and len(done) == 3 and hub.of("assign") == [policy.OWNER]
    hub.did.clear()
    _, done, _ = filed(read(sent(ref="BBBBBBB1"), security_problem=True), hub=hub)
    assert not hub.of("issues") and "| BBBBBBB1 |" in hub.of("comment")[0] and done == ["BBBBBBB1"]
    # The part of the notes it links to is there.
    anchor = re.search(r"CONTRIBUTING\.md#([\w-]+)", made["body"])[1]
    assert re.search(rf"^#+ {anchor}$", (ROOT / ".github/CONTRIBUTING.md").read_text(encoding="utf-8"), re.M | re.I)


def test_a_flood_makes_a_few_issues_and_no_more():
    hub, done, waiting = Desk(), [], [read(sent(ref=f"AAAAAA{n:02}")) for n in range(12)]
    while waiting:      # one run after another, each with as many as it's given
        now, waiting = waiting[:policy.FEEDBACK_PER_RUN], waiting[policy.FEEDBACK_PER_RUN:]
        done += filed(*now, hub=hub)[1]
    titles = [i["title"] for i in hub.of("issues")]
    assert len(titles) == policy.FEEDBACK_ISSUES_PER_DAY + 1 and titles.count(feedback.KEPT_PRIVATE) == 1 and len(set(done)) == 12
    # The next run of the same day makes none, and another day's does.
    hub.did.clear()
    filed(read(sent(ref="CCCCCCC1")), hub=hub)
    assert not hub.of("issues")
    for issue in hub._recent:
        issue["created_at"] = (NOW - timedelta(days=2)).isoformat()
    filed(read(sent(ref="CCCCCCC2")), hub=hub)
    assert len(hub.of("issues")) == 1


def test_only_the_first_few_of_a_day_can_be_fixed_and_they_dont_use_up_what_issues_have():
    recent = [from_app(number=n) for n in (118, 119)] + [opened("x", "", n) for n in range(100, 117)]
    looked = [desk.look("workflow_dispatch", {"inputs": {"issue": str(n), "dry_run": "false"}}, "pull-request", Hub(from_app(number=n), recent=recent), NOW, 1)
              for n in (118, 119, 120)]
    assert [each["fixes_left"] for each in looked] == [True, True, False]
    assert desk.came_before(Hub(recent=recent[:2]), opened("x", "", 130), None, NOW, 1) == (0, 0)


def test_a_repeat_is_said_once_on_an_open_issue_and_only_one_it_was_offered():
    issues = [{"number": 118, "title": "The trend chart is blank for one year"}]
    words = "The trend chart is blank when I pick one year"
    out = read(sent(words), issues, repeat_of=118)
    assert (out["what"], out["number"]) == ("repeat", 118)
    assert read(sent(words), issues, repeat_of=5)["what"] == "issue"
    hub, done, _ = filed(out, hub=Desk(opened("x", "", 118)))
    assert "also sent from inside the app" in hub.of("comment")[0] and done and not hub.of("issues")
    told = {"user": {"login": replies.BOT}, "body": replies.sent_too()}
    assert not filed(out, hub=Desk(opened("x", "", 118), comments=[told]))[0].of("comment")


def test_when_claude_cant_be_reached_its_read_again_and_then_given_to_the_owner():
    def away(*_):
        raise claude.Failed("Claude's API answered 529")
    assert feedback.read(sent(), [], away)["what"] == "later"
    hub, done, _ = filed(feedback.read(sent(), [], away))
    assert done == [] and not hub.of("issues")
    assert feedback.read(sent(tries=policy.FEEDBACK_TRIES), [], away)["what"] == "private"

    def refused(*_):
        raise claude.Locked("Claude refused the key")
    with pytest.raises(claude.Locked):
        feedback.read(sent(), [], refused)


def test_a_run_that_broke_off_doesnt_make_the_same_issue_twice():
    out = read()
    hub, *_ = filed(out)
    hub.did.clear()
    _, done, _ = filed(out, hub=hub)
    assert done == ["K7M2P9QX"] and not hub.of("issues")


# ---------------------------------------------------------------------------
# From there on it's an issue, with less trust than one
# ---------------------------------------------------------------------------

def test_an_issue_is_from_the_app_only_when_this_made_it():
    assert desk.from_app(from_app())
    assert not desk.from_app(opened("x", "", labels=[{"name": desk.APP_FEEDBACK}])) and not desk.from_app(from_app(labels=()))


def test_the_automations_own_replies_arent_taken_for_the_senders_words():
    hub = Hub(from_app(body="It's blank."), comments=[{"user": {"login": replies.BOT}, "body": "I'm trying a fix now."}])
    got = desk.fetch(hub, 120, desk.text.digest("The trend chart goes blank", "It's blank."), True, NOW)
    assert got["added"] == [] and got["from_app"] is True and got["new_account"] is False


def _looked_into(tmp_path, finding=None, **issue):
    given = {"number": 120, "title": "The trend chart goes blank", "body": "It's blank.", "added": [], "alike": [], "fixes_left": True, "waiting": 0, "new_account": False,
             "from_app": True, **issue}
    return desk.read(given, "merge", tmp_path, model(read=ISSUE_FORM, diagnose={**FOUND, **(finding or {})}))


def test_nobody_is_thanked_or_asked_when_theres_nobody_there(tmp_path):
    for finding, labels in [({}, {"bug"}), ({"verdict": "needs-information", "questions": ["Which page is it?"]}, {"needs owner"}),
                            ({"verdict": "not-a-bug"}, {"question", "needs owner"}), ({"verdict": "unclear"}, {"needs owner"})]:
        hub = Hub(from_app())
        said = desk.answer(hub, _looked_into(tmp_path, finding), 120, again=True)
        assert not re.search(r"thank|could you|\?", said, re.I) and set(hub.of("label")[0]) == labels


def test_a_fix_for_feedback_waits_for_the_owner_at_every_level(tmp_path, monkeypatch):
    result = _looked_into(tmp_path)
    assert result["fix"] and result["from_app"]
    monkeypatch.setattr(guard, "stage_patch", lambda *_: None)
    monkeypatch.setattr(guard, "look", lambda *_: guard.Look(paths=["app/static/css/app.css", "tests/test_ranges.py"], lines=4))
    waits = ["Why it waits for you" in desk.propose(Hub(), None, tmp_path, each, SAID, b"x", {"passed": True, "proved": True}, SEEN, "merge")[0]
             for each in (result, {**result, "from_app": False})]
    assert waits == [True, False]
    assert not _looked_into(tmp_path, waiting=policy.FEEDBACK_OPEN_FIXES)["fix"] and policy.FEEDBACK_OPEN_FIXES < policy.OPEN_FIXES


@pytest.mark.parametrize("path", ["app/api/feedback.py", "app/static/js/feedback.js", "app/services/problem_report.py", "tests/test_feedback_automation.py",
                                  "tests/test_feedback.py", "scripts/issues/feedback.py", "scripts/issues/words.txt", "cloudflare-worker/feedback.js"])
def test_no_fix_changes_how_feedback_is_handled(path):
    assert policy.owners_only(path) and (ROOT / path).is_file()


def test_one_whose_run_broke_isnt_forgotten():
    ago = NOW - timedelta(hours=5)
    recent = [from_app(at=ago), from_app(number=121, at=ago, labels=(desk.APP_FEEDBACK, "needs owner")), from_app(number=122, at=ago, labels=())]
    assert followup.missed(Hub(recent=recent), NOW) == [120]


# ---------------------------------------------------------------------------
# The relay, and the workflow
# ---------------------------------------------------------------------------

def test_the_words_are_in_one_file_and_nothing_public(tmp_path, monkeypatch, capsys):
    asked = []
    words = f"The chart is blank. {SECRET}"
    monkeypatch.setattr(feedback, "ask_relay", lambda what, body: asked.append((what, body)) or {"waiting": 1, "feedback": [sent(words)]})
    hub = Desk()
    monkeypatch.setattr(feedback, "GitHub", lambda *_: hub)
    monkeypatch.setattr(claude, "run", lambda stage, given, folder: results.checked(stage, dict(FORM)))
    monkeypatch.setenv("GITHUB_OUTPUT", str(tmp_path / "out"))
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(tmp_path / "page"))
    where = tmp_path / "feedback.json"
    assert feedback.main(["look"]) == 0 and "go=true" in (tmp_path / "out").read_text()
    assert feedback.main(["collect", str(where)]) == 0 and where.stat().st_mode & 0o077 == 0 and SECRET in where.read_text()
    assert feedback.main(["read", str(where)]) == 0 and not where.exists()
    monkeypatch.setenv("READ", re.search(r"^read=(.*)$", (tmp_path / "out").read_text(), re.M)[1])
    assert feedback.main(["file"]) == 0
    assert asked == [("waiting", {}), ("collect", {"most": policy.FEEDBACK_PER_RUN, "dry": False}), ("settle", {"refs": ["K7M2P9QX"]})] and len(hub.of("issues")) == 1
    said = capsys.readouterr()
    assert SECRET not in (tmp_path / "out").read_text() + (tmp_path / "page").read_text() + said.out + said.err + json.dumps(hub.did)


def test_a_dry_run_changes_nothing(monkeypatch):
    monkeypatch.setenv("DRY", "true")
    monkeypatch.setenv("READ", json.dumps([read(), read(sent(ref="AAAAAAA1"), private_details=True)]))
    monkeypatch.setattr(feedback, "ask_relay", lambda *_: pytest.fail("it settled something"))
    monkeypatch.setattr(feedback, "GitHub", lambda *_: None)
    assert feedback.main(["file"]) == 0


WORKFLOW = (ROOT / ".github/workflows/feedback.yml").read_text(encoding="utf-8")
JOBS = yaml.safe_load(WORKFLOW)["jobs"]


def test_no_job_has_both_the_words_and_a_way_to_write():
    writes = {name: {k for k, v in job["permissions"].items() if v == "write"} for name, job in JOBS.items()}
    assert writes == {"look": {"id-token"}, "read": {"id-token"}, "file": {"issues", "actions", "id-token"}}
    assert {name for name, job in JOBS.items() if "secrets." in json.dumps(job)} == {name for name, job in JOBS.items() if "environment" in job} == {"read"}
    assert JOBS["read"]["environment"] == "issue-model", "the relay gives the words to nothing else"
    steps = json.dumps(JOBS["read"])
    assert 0 < steps.find("sandbox.sh setup") < steps.find("self-check claude") < steps.find("install_claude.sh") < steps.find("feedback collect") < steps.find("feedback read")
    assert all("GH_TOKEN" not in step.get("env", {}) for step in JOBS["read"]["steps"] if "CLAUDE_CODE_OAUTH_TOKEN" in step.get("env", {}))
    assert "artifact" not in json.dumps(JOBS) and list(JOBS["read"]["outputs"]) == ["read"]


def test_it_starts_from_main_with_nothing_and_only_when_its_switched_on():
    loaded = yaml.safe_load(WORKFLOW)
    assert loaded["permissions"] == {} and set(loaded[True]) == {"schedule", "workflow_dispatch"} and loaded[True]["workflow_dispatch"]["inputs"]["dry_run"]["default"] is True
    assert "vars.APP_FEEDBACK == 'on'" in JOBS["look"]["if"] and "vars.ISSUE_AUTOMATION != 'off'" in JOBS["look"]["if"]
    for job in JOBS.values():
        assert "timeout-minutes" in job
        for step in job["steps"]:
            assert "${{" not in step.get("run", "")
            if step.get("uses", "").startswith("actions/checkout@"):
                assert step["with"] == {"persist-credentials": False}


def test_the_relay_is_told_the_same_switch_at_each_deploy():
    relay = (ROOT / ".github/workflows/relay.yml").read_text(encoding="utf-8")
    assert "--var FEEDBACK:${{ vars.APP_FEEDBACK == 'on' && 'on' || 'off' }}" in relay
    worker = (ROOT / "cloudflare-worker/feedback.js").read_text(encoding="utf-8")
    assert f'AUDIENCE = "{feedback.RELAY}"' in worker and policy.FEEDBACK_TRIES < int(re.search(r"const TRIES = (\d+)", worker)[1])
