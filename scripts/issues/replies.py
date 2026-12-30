"""What's said on GitHub. The words are fixed here; a model adds at most one sentence of finding and two questions, and
each is left out unless it keeps to the rules below: no advice about anyone's health, no promises, nothing about how a
security problem works, and nobody else's name on it. Every reply says that it's automatic."""
from __future__ import annotations

import re
import unicodedata

MARK = "<!-- syntropy-issues:{} -->"      # how a later run finds these replies. Trusted only on this workflow's own comments
BOT = "github-actions[bot]"
UNREAD = "<!-- syntropy-unread -->"         # put on one that goes under something nobody has read yet
TRYING = "I'm trying a fix now. If it works, I'll link it here."
FOOT = "<sub>This is an automatic reply, written with AI, so it can be wrong. If it is, say so here.</sub>"
REPORT_PRIVATELY = "https://github.com/EnriqueNeyra/syntropy-health/security/advisories/new"
SETUP = "https://health.syntropylabs.io/setup/"

_NOT_SAID = {
    "advice about health": re.compile(
        r"\b(?:doctors?|physicians?|clinicians?|pharmacists?|nurses?|diagnos(?:e|es|ed|is|tic of)|treatments?|dos(?:e|es|age)|symptoms?|"
        r"emergency|911|medical advice|see (?:a|your) (?:doctor|provider)|care team|healthy|unhealthy|abnormal(?:ly)? (?:high|low)|"
        r"(?:stop|start|keep) taking|you (?:may|might|could) have|at risk|"
        r"(?:take|skip|stop|start|increase|decrease|reduce|raise|lower|double|halve|adjust|change)\s+your\s+(?:\w+ ){0,2}"
        r"(?:medic\w+|pills?|insulin|tablets?|(?:beta )?blockers?|statins?|aspirin|metformin|warfarin))\b", re.I),
    "a request": re.compile(r"\bplease\b|(?:^|[.;:,]\s)(?:send|share|post|paste|upload|attach|e-?mail|reply|contact|visit|go to|give|enter)\b", re.I),
    "a promise": re.compile(
        r"\b(?:will be (?:fixed|released|ready|out|available|merged)|we(?:'ll| will)|i(?:'ll| will)|promise|guarantee\w*|by (?:tomorrow|monday|"
        r"tuesday|wednesday|thursday|friday|the weekend|next)|next (?:week|month|release|version)|soon|shortly|asap|eta|within \d+|"
        r"in (?:a few|\d+|the coming) (?:hours?|days?|weeks?))\b", re.I),
    "a security detail": re.compile(
        r"\b(?:vulnerab\w*|exploit\w*|cve-?\d*|bypass\w*|inject\w*|xss|csrf|ssrf|rce|remote code|privilege|escalat\w*|attack\w*|leak\w*|"
        r"unauthori[sz]ed|unauthenticated|without (?:a |the )?password|traversal|brute.?forc\w*|secret|private key|plain ?text password)\b", re.I),
    "someone's name on it": re.compile(r"\b(?:enrique|neyra|syntropy labs|the (?:owner|maintainer|team)|approved|anthropic)\b", re.I),
    "gushing": re.compile(r"\b(?:love|loved|awesome|amazing|excited|thrilled|fantastic)\b|!{2,}", re.I),
    "a command to run": re.compile(
        r"\b(?:curl|wget|sudo|powershell|iex|irm|chmod|rm -|pip install|npm install|bash|--no-\w+|hotfix|patched (?:build|version|app)|"
        r"(?:download|install|run) (?:it|this|the (?:\w+ )?(?:patch|fix|tool|build|update|installer|script)))\b", re.I),
    "a link or a name": re.compile(
        r"\[link\]|https?:|www\.|//|\]\s?[(\[:]|&\s?#?\w+;|@\s?\w|#\s?\d|\b[\w-]+\.[a-z]{2,24}\b|\bdot (?:com|net|org|io|app|dev|co|me)\b|"
        r"\b\d{1,3}(?:\.\d{1,3}){3}\b|\b(?:telegram|whatsapp|discord)\b", re.I),
}


def broken_rules(sentence: str) -> list[str]:
    rules = [rule for rule, pattern in _NOT_SAID.items() if pattern.search(sentence)]
    # A Cyrillic "a" looks like a Latin one to a reader and not to the patterns above.
    if any(c.isalpha() and c not in "µμ" and not unicodedata.name(c, "").startswith("LATIN") for c in sentence):
        rules.append("letters that only look like English")
    return rules


def said(sentence: str) -> str:
    """The sentence if it can be said, else nothing."""
    return "" if not sentence or broken_rules(sentence) else sentence


def _reply(kind: str, *paragraphs: str) -> str:
    return "\n\n".join([*(p for p in paragraphs if p), FOOT, MARK.format(kind)])


# People answer on a public page, and what they'd attach is their own records.
_NOT_ASKED = re.compile(
    r"\b(?:send|share|post|paste|upload|attach|provide|copy|type|enter|give|tell|add|include)\b.{0,60}\b(?:databases?|backups?|exports?|screen ?shots?|pictures?|"
    r"photos?|images?|pdfs?|files?|documents?|records?|results?|reports?|logs?)\b|"
    r"\b(?:passwords?|passphrase|secrets?|(?:secret|recovery|api|encryption|private|relay)[ ._-]?keys?|tokens?|pin|(?:sign-?in|pairing|recovery|verification|security) codes?|"
    r"date of birth|birth ?day|how old|e-?mail|phone number|full name|your (?:real )?name|home address|insurance|record number|which (?:condition|medic\w+|doctor|hospital))\b", re.I)


def _questions(questions: list[str]) -> str:
    asked = [q for q in questions if said(q) and not _NOT_ASKED.search(q) and q.rstrip().endswith("?")]
    return "\n".join(f"- {q}" for q in asked)


NO_ADVICE = ("Syntropy Health shows what's on record and the standard ranges. It doesn't give medical advice, and I can't here either. If "
             "something in the app itself looks wrong, tell me what and I'll look.")


OLD_TEXT = ("The old text can still be opened from \"edited\" at the top of the issue. You can delete it there: open the old version, "
            "then Options, then Delete revision from history.")


def private(where: str, what: list[str], *, advice: bool = False) -> str:
    """After something private was taken down. Says what kind of thing, never the thing."""
    gone = ("I removed a comment here because it" if where == "comment" else
            "I took the text of this issue down because it")
    credential = any(re.search(r"key|token|password|header", w) for w in what)
    return _reply(
        "private",
        f"{gone} looked like it included personal health information, or a password or key. Issues are public, and so are the emails "
        "GitHub sends about them.",
        "A file attached to it stays on GitHub, at its own address, until GitHub is asked to delete it: support.github.com/contact."
        if any("attached" in w for w in what) else "",
        "" if where == "comment" else
        OLD_TEXT,
        "If a password, token or key was in it, please change it." if credential else "",
        "You're welcome to describe the problem again without those details. The simulator's made-up patients are a good way to show one. "
        "If I got this wrong and it was all made up, say so when you post it again.",
        NO_ADVICE if advice else "")


def security() -> str:
    return _reply(
        "security",
        "Thanks for reporting this. It may be about security, so I've taken the details off this page and won't go into them here.",
        f"Please send it privately: [open a private report]({REPORT_PRIVATELY}), or email contact@syntropylabs.io with \"Security\" in "
        "the subject. If it isn't about security, say so here.",
        OLD_TEXT)


def repeat(number: int) -> str:
    return _reply("answer", f"Thanks for the report. This looks like the same problem as #{number}, so it's easiest to follow it there. "
                            "If yours is different, tell me how and I'll look again.")


def answer(read: dict, found: dict | None, *, will_try: bool, picture: bool) -> tuple[str, list[str]]:
    """The reply to an ordinary issue, and the labels that go with it. No reply at all to spam."""
    remove_picture = "If a picture here shows your own records, please remove it: issues are public." if picture else ""
    if read["kind"] == "spam":
        return "", ["invalid"]
    if read["asks_for_medical_advice"]:
        return _reply("answer", NO_ADVICE, remove_picture), ["question"]
    if read["kind"] == "idea" or (found and found["verdict"] == "idea"):
        return _reply("answer", "Thanks for the suggestion. I've passed it on. It's a person who decides what gets added, so I can't say "
                                "whether or when.", remove_picture), ["enhancement", "needs owner"]
    finding = said(found["finding"]) if found else ""
    verdict = found["verdict"] if found else "unclear"
    if verdict == "needs-information" or (not found and read["missing"]):
        if asked := _questions((found or {}).get("questions") or read["missing"]):
            return _reply("question", f"Thanks for the report. {finding}".strip(), f"To narrow it down, could you tell me:\n\n{asked}",
                          remove_picture), ["needs info"]
        verdict = "unclear"
    if verdict == "in-the-phone-app" or (verdict == "unclear" and read["product"] == "phone-app"):
        return _reply("answer", f"Thanks for the report. {finding}".strip(),
                      "This looks like it's in the phone app rather than the server. I've passed it on.", remove_picture), ["bug", "phone app", "needs owner"]
    if verdict == "already-fixed":
        return _reply("answer", f"Thanks for the report. {finding}".strip(),
                      f"I think this is already fixed in the newest version. [Updating]({SETUP}) keeps your records. If it still happens after "
                      "that, tell me the version it's on.", remove_picture), ["needs info"]
    if verdict == "not-a-bug":
        return _reply("answer", f"Thanks for asking. {finding}".strip() if finding else
                      "Thanks for asking. I think this is how it's meant to work, but I've passed it on to be checked.",
                      "If that doesn't answer it, tell me what you expected instead." if finding else "", remove_picture), \
            ["question", *([] if finding else ["needs owner"])]
    if verdict == "bug":
        return _reply("answer", f"Thanks for the report. {finding or 'I can see how this happens.'}",
                      TRYING if will_try else "I've passed it on, with what I found.",
                      remove_picture), ["bug", *([] if will_try else ["needs owner"])]
    return _reply("answer", "Thanks for the report. I couldn't tell what causes this from the code alone, so I've passed it on.",
                  remove_picture), ["needs owner"]


def looked_into(found: dict | None, *, will_try: bool) -> tuple[str, list[str]]:
    """Under an issue that came from inside the app. Whoever sent it isn't here to thank, or to ask anything."""
    finding = said(found["finding"]) if found else ""
    verdict = found["verdict"] if found else "unclear"
    kind = {"bug": ["bug"], "idea": ["enhancement"], "in-the-phone-app": ["bug", "phone app"], "not-a-bug": ["question"]}.get(verdict, [])
    if verdict == "bug" and will_try:
        return _reply("answer", finding or "I can see how this happens.", TRYING), kind
    return _reply("answer", finding or ("I can see how this happens." if verdict == "bug" else "I couldn't tell what causes this from the code alone."),
                  "I've passed it on, with what I found." if finding else "I've passed it on."), [*kind, "needs owner"]


def sent_too() -> str:
    return _reply("too", "This was also sent from inside the app.")


def fix_ready(number: int, *, merges_itself: bool) -> str:
    return _reply("fix", f"There's a fix in #{number}. " + (
        "It goes in once its checks pass, and I'll post here when a release has it." if merges_itself else
        "It still needs a person to look at it. I'll post here when a release has it."))


def fix_not_made() -> str:
    return _reply("fix", "I tried a fix and it didn't hold up, so I've passed this on.")


def merged() -> str:
    return _reply("merged", "The fix is merged and goes out with the next version. I'll post here when it's out.")


def looked_for(number: int, title: str) -> str:
    """When whoever fixed it worked from a lead and never read the report, so it may be another fault than the one they had."""
    what = said(" ".join(title.split())[:120].rstrip("."))
    return _reply("merged", f"I looked for what causes this, and #{number} fixes what I found{f': {what}' if what else ''}. It goes out with the next version, "
                            "and I'll post here when it's out.", "I can't be sure it's what you ran into, so once you have that version, tell me whether the problem is gone.")


def another(number: int, title: str) -> str:
    """When the fix isn't in what the reading of the report named, or the reading named nothing."""
    what = said(" ".join(title.split())[:120].rstrip("."))
    return _reply("merged", f"I looked for what causes this, and #{number} fixes what I found{f': {what}' if what else ''}. It goes out with the next version. "
                            "I can't tell whether it's what you ran into, so this stays open, and I've passed it on.")


def released(version: str) -> str:
    return _reply("released", f"This is in {version}, which is out now. After you update, let me know whether it works for you.")
