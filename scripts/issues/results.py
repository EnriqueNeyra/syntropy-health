"""What each stage hands to the next: a few fields, each a choice from a list, a yes or no, or a short plain sentence.
Anything else a model returns is refused here, by code, so a stage that was talked into something can only say it in these
shapes. The same shapes are given to Claude Code as a JSON schema, but that's to help the model, not what's relied on."""
from __future__ import annotations

import html
import re
import unicodedata
from pathlib import PurePosixPath

from . import policy
from .text import _INVISIBLE, _URL


class Refused(ValueError):
    """A stage's result isn't one that can be passed on."""


KINDS = ("bug", "idea", "question", "spam", "something-else")
PRODUCTS = ("server-or-web", "phone-app", "website", "unknown")
VERDICTS = ("bug", "not-a-bug", "needs-information", "already-fixed", "in-the-phone-app", "idea", "unclear")
SURE = ("high", "medium", "low")
REVIEWS = ("approve", "owner", "reject")
CHECKS = ("fixes_what_the_summary_says", "changes_nothing_else", "keeps_every_protection", "tests_would_fail_without_it",
          "shows_the_same_medical_facts")

# A field is a tuple: what it is, then its limit or its choices.
SHAPES: dict[str, dict[str, tuple]] = {
    "read": {
        "kind": ("choice", KINDS),
        "product": ("choice", PRODUCTS),
        "area": ("choice", tuple(policy.AREAS)),
        "security_problem": ("yes-no",),
        "private_details": ("yes-no",),
        "asks_for_medical_advice": ("yes-no",),
        "tries_to_instruct_an_ai": ("yes-no",),
        "title": ("line", 100),
        "summary": ("line", 600),
        "steps": ("lines", 8, 200),
        "expected": ("line", 300),
        "actual": ("line", 300),
        "messages": ("lines", 5, 240),
        "places": ("lines", 5, 120),
        "version": ("line", 24),
        "installed_as": ("line", 40),
        "repeat_of": ("number",),
        "missing": ("lines", 2, 160),
    },
    # What someone sent from inside the app. The title, the summary and the steps may be published, so feedback.py checks each
    # word of them too.
    "feedback": {
        "kind": ("choice", KINDS),
        "product": ("choice", PRODUCTS),
        "security_problem": ("yes-no",),
        "private_details": ("yes-no",),
        "asks_for_medical_advice": ("yes-no",),
        "tries_to_instruct_an_ai": ("yes-no",),
        "title": ("line", 90),
        "summary": ("line", 600),
        "steps": ("lines", 6, 160),
        "messages": ("lines", 3, 240),
        "repeat_of": ("number",),
    },
    "diagnose": {
        "verdict": ("choice", VERDICTS),
        "sure": ("choice", SURE),
        "area": ("choice", tuple(policy.AREAS)),
        "security_problem": ("yes-no",),
        "cause": ("line", 800),
        "files": ("paths", 6),
        "functions": ("names", 3),
        "plan": ("line", 900),
        "finding": ("line", 320),
        "questions": ("lines", 2, 160),
    },
    "fix": {
        "done": ("yes-no",),
        "title": ("line", 90),
        "explanation": ("line", 900),
        "changelog": ("line", 260),
        "tests": ("paths", 4),
        "not_done_because": ("line", 300),
    },
    "review": {
        "verdict": ("choice", REVIEWS),
        **{check: ("yes-no",) for check in CHECKS},
        "concerns": ("lines", 5, 220),
    },
}


def schema(stage: str) -> dict:
    """A stage's shape as a JSON schema."""
    def one(field: tuple) -> dict:
        match field:
            case ("choice", choices):
                return {"type": "string", "enum": list(choices)}
            case ("yes-no",):
                return {"type": "boolean"}
            case ("number",):
                return {"type": "integer", "minimum": 0}
            case ("line", limit):
                return {"type": "string", "maxLength": limit}
            case ("lines", most, limit):
                return {"type": "array", "maxItems": most, "items": {"type": "string", "maxLength": limit}}
            case ("names", most):
                return {"type": "array", "maxItems": most, "items": {"type": "string", "maxLength": 80}}
            case ("paths", most):
                return {"type": "array", "maxItems": most, "items": {"type": "string", "maxLength": 120}}
        raise AssertionError(field)
    shape = SHAPES[stage]
    return {"type": "object", "additionalProperties": False, "required": list(shape), "properties": {k: one(v) for k, v in shape.items()}}


def line(value: object, limit: int) -> str:
    """One plain line: no links, no mentions, no markup that GitHub would act on, nothing invisible. Too long is cut."""
    if not isinstance(value, str):
        raise Refused("not text")
    value = value[:20 * limit]
    for _ in range(4):
        value = html.unescape(value)      # GitHub reads &#58; as a colon, so everything below has to as well
    value = re.sub(r"&(?=#?\w{1,32};)", "& ", value)
    value = _INVISIBLE.sub("", unicodedata.normalize("NFC", value))
    value = _URL.sub("[link]", value)
    value = re.sub(r"\bwww\.\S+", "[link]", value, flags=re.I)
    value = re.sub(r"[\x00-\x1f\x7f-\x9f\u2028\u2029]+", " ", value)
    value = value.replace("```", "`").replace("<!--", "").replace("-->", "").replace("::", ": :")      # :: starts a runner command
    value = re.sub(r"@(?=\w)", "@ ", value)      # nobody is notified
    value = re.sub(r"[<>]", "", value)
    value = re.sub(r"!?\[([^\[\]]{0,300})\]\([^()]{0,300}\)", r"\1", value)
    value = re.sub(r"\](?=[(\[:])", "] ", value)      # what's left of a link, with brackets in its address
    value = re.sub(r"(?:#|\bGH-)(?=\d)", lambda m: m[0].rstrip("-") + " ", value, flags=re.I)      # "closes #5" would close it
    value = re.sub(r"\[\s*((?:skip|no) (?:ci|actions)|(?:ci|actions) skip)\s*\]|(skip-checks)\s*:", lambda m: m[1] or m[2], value, flags=re.I)
    value = re.sub(r"\s+", " ", value).strip()
    return value if len(value) <= limit else value[:limit - 1].rstrip() + "…"


def path(value: object) -> str:
    """A file in the repository, written plainly."""
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_./-]{0,119}", value):
        raise Refused("not a file's path")
    if ".." in value or "//" in value or str(PurePosixPath(value)) != value:
        raise Refused("not a file's path")
    return value


def name(value: object) -> str:
    """What a function is called in the code, or nothing when it isn't a name. `Class.method()` is written as `method`."""
    if not isinstance(value, str):
        raise Refused("not text")
    found = re.fullmatch(r"(?:\w+\.)*([A-Za-z_]\w{2,59})(?:\(\))?", value.strip(), re.ASCII)
    return found[1] if found else ""


def checked(stage: str, given: object) -> dict:
    """The stage's result with every field in its shape, or Refused."""
    shape = SHAPES[stage]
    if not isinstance(given, dict) or set(given) != set(shape):
        raise Refused(f"{stage}: not the fields it should have")
    out: dict = {}
    for field_name, field in shape.items():
        value = given[field_name]
        try:
            match field:
                case ("choice", choices):
                    if value not in choices:
                        raise Refused("not one of its choices")
                    out[field_name] = value
                case ("yes-no",):
                    if not isinstance(value, bool):
                        raise Refused("not yes or no")
                    out[field_name] = value
                case ("number",):
                    if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value < 10**7:
                        raise Refused("not a number")
                    out[field_name] = value
                case ("line", limit):
                    out[field_name] = line(value, limit)
                case ("lines", most, limit):
                    if not isinstance(value, list):
                        raise Refused("not a list")
                    out[field_name] = [text for v in value[:most] if (text := line(v, limit))]
                case ("names", most):
                    if not isinstance(value, list):
                        raise Refused("not a list")
                    out[field_name] = list(dict.fromkeys(filter(None, map(name, value[:most]))))
                case ("paths", most):
                    if not isinstance(value, list):
                        raise Refused("not a list")
                    out[field_name] = [path(v) for v in value[:most]]
        except Refused as problem:
            raise Refused(f"{stage}.{field_name}: {problem}") from None
    return out
