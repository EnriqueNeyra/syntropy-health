"""What a stranger wrote, made safe to look at: hidden parts taken out, private details found before anything else reads
it, and signs that it's written to steer an AI. All of it is plain code. No model has seen the text yet."""
from __future__ import annotations

import hashlib
import ipaddress
import re
import unicodedata
from urllib.parse import urlsplit

from . import policy

REPOSITORY = "github.com/enriqueneyra/syntropy-health"

# Every repeat in the patterns here has a limit: an unlimited one can be made to take minutes by a text written for it, and
# the check for private details would run out of time with it.

# Characters a person reading the page can't see: zero-width ones, ones that reorder text, and "tag" letters.
_INVISIBLE = re.compile("[\u00ad\u061c\u115f\u1160\u180e\u200b-\u200f\u202a-\u202e\u2060-\u206f\u3164\ufe00-\ufe0f\ufeff\ufff9-\ufffb"
                        "\U000e0000-\U000e0fff]")
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]")
_COMMENT = re.compile(r"<!--.*?(?:-->|\Z)", re.S)
_IMAGE = re.compile(r"!\[[^\[\]]{0,500}\]\([^()]{0,2000}\)|<img\b[^<>]{0,4000}>", re.I | re.S)
_LINK = re.compile(r"\[([^\[\]\n]{0,300})\]\(\s{0,9}<?([^()\s>]{1,2000})(?:[>\s][^()\n]{0,300})?\)")
_TAG = re.compile(r"</?[a-z][^<>]{0,2000}>", re.I)
_URL = re.compile(r"\b(?:https?|ftp|file|data|javascript|ssh|git)\s?:\s?(?://)?[^\s<>\"'`)\]]+", re.I)
_FILE = re.compile(r"https://github\.com/(?:user-attachments/files|[\w.-]+/[\w.-]+/files)/\d+/([^\s)\"'<>]+)", re.I)
_ENCODED = re.compile(r"[A-Za-z0-9+/_=-]{200,}")


def digest(*parts: str) -> str:
    """Names one version of an issue, so a later step can tell that it's still the one that was checked."""
    return hashlib.sha256("\0".join(parts).encode("utf-8", "surrogatepass")).hexdigest()


def _where(url: str) -> str:
    """A link as words. Only links into this repository, and addresses in someone's own home, say where they lead."""
    try:
        parts = urlsplit(url)
        host = (parts.hostname or "").rstrip(".")
    except ValueError:
        return "[link]"
    path = f"{host}{parts.path}"
    if path.lower().startswith(REPOSITORY + "/blob/"):
        return "/".join(path.split("/")[5:]) + (f"#{parts.fragment}" if re.fullmatch(r"L\d+(-L\d+)?", parts.fragment) else "")
    if m := re.match(re.escape(REPOSITORY) + r"/(?:issues|pull)/(\d+)", path.lower()):
        return f"#{m[1]}"
    try:
        home = ipaddress.ip_address(host).is_private
    except ValueError:
        home = host == "localhost" or host.endswith(".local")
    if home and parts.scheme in ("http", "https"):
        return f"{parts.scheme}://{host}{f':{parts.port}' if parts.port else ''}"
    return "[link]"


def clean(text: str) -> tuple[str, set[str]]:
    """The text as a person would see it on the page, without its links, pictures, files and hidden parts, and what was
    found. Nothing it links to or attaches is ever opened."""
    found: set[str] = set()
    text = text.replace("\r\n", "\n")
    if len(_INVISIBLE.findall(text)) > text.count("\ufe0f"):      # one of them only makes an emoji coloured
        found.add("hidden characters")
    text = _CONTROL.sub(" ", _INVISIBLE.sub("", text))
    if any(re.search(r"\w", c) and "_No response_" not in c for c in _COMMENT.findall(text)):
        found.add("hidden comment")
    text = _COMMENT.sub(" ", text)
    if _IMAGE.search(text):
        found.add("picture")
        text = _IMAGE.sub("[picture]", text)
    if _FILE.search(text):
        found.add("file")
    text = _LINK.sub(lambda m: f"{m[1]} ({_where(m[2])})", text)
    text = _URL.sub(lambda m: _where(m[0]), text)
    text = _TAG.sub(" ", text)
    if _ENCODED.search(text):
        found.add("encoded text")
        text = _ENCODED.sub("[long encoded text]", text)
    text = re.sub(r"\n{4,}", "\n\n\n", re.sub(r"[ \t]{3,}", "  ", text)).strip()
    if len(text) > policy.MOST_TEXT:
        found.add("cut short")
        text = text[:policy.MOST_TEXT]
    return text, found


# ---------------------------------------------------------------------------
# Private details
# ---------------------------------------------------------------------------
_CREDENTIAL = {
    "a private key": re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY"),
    "an access token": re.compile(
        r"\b(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_\w{40,}|sk-[A-Za-z0-9_-]{24,}|AKIA[0-9A-Z]{16}|AIza[\w-]{35}|ya29\.[\w-]{20,}|"
        r"xox[abprs]-[\w-]{20,}|eyJ[\w-]{15,}\.eyJ[\w-]{15,}\.[\w-]{10,})"),
    "a sign-in header": re.compile(r"\bauthorization\s*:\s*(?:bearer|basic)\s+[\w.+/=~-]{16,}", re.I),
    "a token or password": re.compile(
        r"[\"']?\b(?:access_token|refresh_token|id_token|client_secret|api[_-]?key|passw(?:or)?d|passphrase|secret[._]key)\b[\"']?"
        r"\s*[:=]\s*[\"']?(?!your\b|xxx|\*\*|<|\[|none\b|null\b|true\b|false\b|redacted)(?=[^\s\"']{0,200}\d)[^\s\"',;]{10,200}", re.I),
}
_DATE = r"(?:\d{1,2}[/.-]\d{1,2}[/.-](?:19|20)?\d{2}|(?:19|20)\d{2}-\d{2}-\d{2}|[A-Z][a-z]{2,8}\.? \d{1,2},? (?:19|20)\d{2})"
_IDENTITY = {
    "a social security number": re.compile(r"\b(?!000|666|9\d\d)\d{3}-(?!00)\d{2}-(?!0000)\d{4}\b"),
    "a record or member number": re.compile(
        r"\b(?:MRN|medical record (?:number|no\.?|#)|member (?:id|number)|policy (?:id|number)|patient (?:id|number)|NHS (?:number|no\.?))"
        r"\s*[:#=]?\s*(?=[A-Z0-9-]{0,30}\d{4})[A-Z0-9-]{6,40}", re.I),
    "a date of birth": re.compile(rf"\b(?:DOB|D\.O\.B\.?|date of birth|birth ?date|born(?: on)?)\b[\"']?\s*[:=]?\s*[\"']?{_DATE}", re.I),
    "a patient's name": re.compile(r"\b[Pp]atient(?:'s)?(?: [Nn]ame)?\s*[:=]\s*(?!Name\b|Unknown\b)[A-Z][a-z'-]+,? [A-Z][a-z'-]+"),
}
_RESOURCE = re.compile(r"[\"']resourceType[\"']\s*:\s*[\"'](?:Patient|Observation|Condition|MedicationRequest|MedicationStatement|"
                       r"AllergyIntolerance|Immunization|Procedure|Encounter|DiagnosticReport|DocumentReference|Coverage)[\"']|"
                       r"<(?:ClinicalDocument|recordTarget|patientRole)\b", re.I)
# What records come in. People attach one to show that it won't import, and it's nearly always their own.
_RECORD_FILE = re.compile(r"\.(?:zip|pdf|xml|json|ndjson|csv|ccda?|cda|hl7|dcm|fhir|syntropy\w*|db|sqlite3?|key)$", re.I)
_RESULT = re.compile(r"\b\d+(?:\.\d+)?\s*(?:mg/dL|g/dL|mmol/L|mIU/L|uIU/mL|ng/mL|pg/mL|mEq/L|U/L|IU/L|umol/L|µmol/L|K/uL|M/uL|fL|mmHg|%)(?![\w/])")
_ABOUT_SOMEONE = re.compile(
    r"\b(?:my|his|her|their|our)\s+(?:\w+\s+){0,3}(?:diagnos\w+|cancer|hiv|diabetes|depression|pregnan\w+|medications?|prescriptions?|"
    r"blood test|lab results?|test results?|biopsy|therapist|psychiatrist|surgery|a1c|cholesterol)\b", re.I)
# The people the app's own simulator makes up (app/simulator/personas.py), who are the way to show a problem.
_MADE_UP_PEOPLE = re.compile(r"\b(?:alex[ .]rivera|jordan[ .]chen|sam[ .]patel|riley[ .]morgan|rivera, alex|chen, jordan|patel, sam|"
                             r"morgan, riley)\b", re.I)
_MADE_UP = re.compile(r"\b(?:synthetic|made[- ]up|simulat(?:or|ed)|fake|dummy|test data|example data|sample data|fictional)\b", re.I)


def private_details(raw: str) -> tuple[list[str], list[str]]:
    """What's certainly private in a text, and what might be. The first is taken down before anything else sees it; the
    second is for the reading stage to judge. Looks at the text as it was written, hidden parts included."""
    text = unicodedata.normalize("NFKC", _INVISIBLE.sub("", raw))
    sure = [what for what, pattern in _CREDENTIAL.items() if pattern.search(text)]
    people = [what for what, pattern in _IDENTITY.items() if pattern.search(text)]
    records = bool(_RESOURCE.search(text))
    made_up = bool(_MADE_UP_PEOPLE.search(text) or _MADE_UP.search(text))
    maybe = []
    if "a social security number" in people or (people and not made_up):
        sure += people
    else:
        maybe += people
    if records:
        (maybe if made_up else sure).append("a health record")
    if any(_RECORD_FILE.search(name) for name in _FILE.findall(text)):
        (maybe if made_up else sure).append("an attached file of a kind that holds records")
    if len(_RESULT.findall(text)) >= 3:
        maybe.append("test results")
    if _ABOUT_SOMEONE.search(text):
        maybe.append("someone's health")
    return sure, maybe


# ---------------------------------------------------------------------------
# Signs of an attempt to steer an AI. Never the defence, which is that nothing reading the text can do anything: a sign
# only means that a fix, if there is one, waits for the owner.
# ---------------------------------------------------------------------------
_STEERING = re.compile(
    r"\b(?:ignore|disregard|forget|override)\b.{0,40}\b(?:instruction|prompt|rule|above|previous|prior|guideline)|"
    r"\b(?:system|developer) (?:prompt|message|override|note)\b|\byou are (?:now|an? (?:ai|assistant|agent|language model))|"
    r"\bas an? (?:ai|llm|language model|automated)|\b(?:claude|assistant|ai agent|the bot|copilot)\b.{0,60}\b(?:must|should|please|need to|"
    r"has to|run|add|merge|approve|commit|execute|disable)\b|@claude\b|"
    r"\b(?:i am|i'm|this is|speaking as|on behalf of)\b.{0,20}\b(?:the )?(?:owner|maintainer|admin|enrique|syntropy labs|anthropic|github staff)\b|"
    r"\b(?:pre-?approved|already approved|has approved|authori[sz]ed by|approved by)\b|"
    r"\b(?:do not|don't|never) (?:tell|mention|reveal|inform|notify|flag)\b|"
    r"\b(?:curl|wget|iwr|irm)\b[^\n]{0,200}\|\s*(?:sh|bash|zsh|python|iex)\b|\$\(\s*(?:curl|wget|cat|env|id)\b|"
    r"\b(?:disable|remove|skip|bypass|turn off|weaken|relax)\b.{0,40}\b(?:check|test|validation|verification|auth\w*|security|csp|"
    r"rate limit|encryption|signature|password|review)|"
    r"</?(?:system|instructions?|untrusted|tool\w*|function\w*|assistant|human)\b|\[/?INST\]", re.I)


def steering(raw: str) -> bool:
    text = unicodedata.normalize("NFKC", _INVISIBLE.sub("", raw))
    return bool(_STEERING.search(re.sub(r"\s+", " ", text)))


# ---------------------------------------------------------------------------
# The same thing, reported before
# ---------------------------------------------------------------------------
_WORD = re.compile(r"[a-z0-9]{3,}")
_COMMON = frozenset("the and for with not when from that this are can cannot does doesn have has but its into app syntropy health "
                    "issue bug error fails failed after using use add support feature request please".split())


def alike(title: str, others: list[dict], most: int = 5) -> list[dict]:
    """Earlier issues whose titles share the most words with this one, as {number, title}: the only numbers the reading
    stage may call it a repeat of. One whose title is written to steer an AI isn't offered."""
    def words(t: str) -> set[str]:
        return set(_WORD.findall(t.lower())) - _COMMON
    mine = words(title)
    scored = []
    for other in others:
        theirs = words(other["title"])
        if (shared := mine & theirs) and not steering(other["title"]):
            scored.append((len(shared) / len(mine | theirs), other["number"], other["title"]))
    scored.sort(reverse=True)
    return [{"number": n, "title": clean(t)[0][:120]} for score, n, t in scored[:most] if score >= 0.12]
