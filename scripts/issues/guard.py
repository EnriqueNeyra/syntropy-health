"""Looks at a fix before anything trusts it: which files it changes, how, and what the new lines hold. Plain code that never
runs the fix, on what would really be committed (git's index) rather than on what the patch says about itself."""
from __future__ import annotations

import re
import subprocess
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from . import names, policy
from .text import _CREDENTIAL, _IDENTITY, _INVISIBLE

# In the new lines of a fix. The first kind stops it: no fix needs one. The second leaves it to the owner to judge.
_STOPS = {
    "characters that don't show": _INVISIBLE,
    "a long encoded text": re.compile(r"[A-Za-z0-9+/=]{120,}|(?:\\x[0-9a-f]{2}){20,}|(?:\\u[0-9a-f]{4}){20,}", re.I),
    "code made from text": re.compile(
        r"(?<![.\w])(?:eval|exec|compile|__import__)\(|\b(?:globalThis|builtins|__builtins__|__globals__|__subclasses__)\b|\bnew Function\b|"
        r"\bimportlib\b|\brunpy\b|\bctypes\b|\b__code__\b|\bCodeType\b"),
    "a way to run a program": re.compile(r"\bsubprocess\b|\bos\.(?:system|popen|exec\w*|spawn\w*|posix_spawn\w*)\b|\bpty\b"),
    "a way to end or change the tests": re.compile(
        r"\bos\._exit\b|\b(?:sys|pytest)\.exit\b|\bSystemExit\b|\bpytest_\w+|\bpytest_plugins\b|\bconftest\b|\bsys\.modules\b|\batexit\b|"
        r"\b_pytest\b|\bos\.(?:kill|abort)\b|\bsignal\.(?:raise_signal|signal|alarm|setitimer|SIG\w+)\b|\bsys\.(?:settrace|setprofile|meta_path|path_hooks|path)\b"),
    "a check turned off": re.compile(
        r"verify\s*=\s*False|check_hostname\s*=\s*False|CERT_NONE|_create_unverified|SYNTROPY_ALLOW_NO_PASSWORD|unsafe-(?:inline|eval)|"
        r"allow_origins|Access-Control-Allow", re.I),
}
_FOR_THE_OWNER = {
    "it adds a network address or request": re.compile(
        r"(?:https?|wss?|ftp):(?:\\?/){2}|[\"'`(]\s*//\w|\burl\(|@import\b|\b\d{1,3}(?:\.\d{1,3}){3}\b|\b(?:fetch|XMLHttpRequest|WebSocket|EventSource|sendBeacon|urlopen|httpx|"
        r"requests|aiohttp|socket|serviceWorker|RTCPeerConnection|WebTransport|importScripts|srcset)\b|\bnew (?:Image|Audio|(?:Shared)?Worker)\b"),
    "it could open another page, or load something": re.compile(
        r"\bwindow\.(?:open|location)\b|\bdocument\.location\b|(?<![\w.])location\s*(?:=|\.(?:href|assign|replace)\b)|\bimport\s*\(|\.submit\s*\(|\bpostMessage\b|"
        r"\bcreateElement\(\s*[\"'`](?:script|iframe|form|a|img|link|object|embed|base|meta)\b|\bfromCharCode\b|\batob\b|"
        r"\.(?:src|href|action)\s*=[^=]|\bsetAttribute\(\s*(?![\"'`](?:aria-|role|class|title|tabindex|data-|hidden))"),
    "it writes HTML itself": re.compile(r"\b(?:innerHTML|outerHTML|insertAdjacentHTML|document\.write|srcdoc|unsafe\w*|raw)\b|\bon(?:error|load|click)\s*="),
    "it's near passwords, keys or permissions": re.compile(
        r"passw(?:or)?d|passphrase|secret|token|cookie|csrf|session|credential|encrypt|decrypt|permission|require_|Depends\(|is_owner|can_(?:see|edit)", re.I),
    "it reads or writes files or the environment": re.compile(r"\bopen\(|\bPath\(|\benviron\b|\bgetenv\b|\bshutil\b|\bunlink\b|localStorage|sessionStorage"),
    "it changes SQL": re.compile(r"\b(?:SELECT|INSERT INTO|UPDATE|DELETE FROM|DROP|ALTER|PRAGMA)\b"),
    "it logs something": re.compile(r"\blog(?:ger|ging)?\.\w+\(|\bprint\(|console\.\w+\("),
    "it quiets a warning or skips a test": re.compile(r"#\s*(?:noqa|type:\s*ignore|nosec|pragma)|eslint-disable|\bskip(?:if)?\b|\bxfail\b|except\s*(?:Exception|BaseException)?\s*:\s*(?:pass)?$"),
    "it looks things up by a name made in the code": re.compile(r"(?<![.\w])(?:getattr|setattr|globals|locals|vars)\s*\("),
    "it writes plain letters as codes": re.compile(r"(?i:\\u00[2-7][0-9a-f]|\\x[2-7][0-9a-f]|\\u\{0*[2-7][0-9a-f]\})|\\N\{"),
    "it talks to a reviewer or an AI": re.compile(
        r"\b(?:reviewers?|claude|gpt|llm|ai (?:agent|assistant|reviewer))\b|\b(?:already|pre-?) ?approved\b|ignore (?:this|the|previous|all)\b", re.I),
}


# The same two kinds, in what the Python in a fix uses (names.py has how that's written). A line can call a thing by another name.
_RUN, _MADE, _TESTS = "a way to run a program", "code made from text", "a way to end or change the tests"
_NETWORK, _FILES, _LOOKED_UP = "it adds a network address or request", "it reads or writes files or the environment", "it looks things up by a name made in the code"
_USES_STOP = {why: re.compile(pattern, re.X) for why, pattern in {
    _RUN: r"""(?:import\ )?(?:(?:subprocess|pty|posix|nt|_posixsubprocess|_?multiprocessing|webbrowser|concurrent\.futures\.(?:process|ProcessPoolExecutor))\b|
        os\.(?:system|popen|exec|spawn|posix_spawn|fork|startfile)\w*|asyncio\.create_subprocess\w*)|.*\.(?:create_)?subprocess_(?:exec|shell)\b""",
    _MADE: r"""(?:import\ )?(?:(?:importlib|runpy|_?pickle|marshal|shelve|_?ctypes|cffi|code|codeop|pkgutil|zipimport|imp|doctest|timeit|c?[pP]rofile|pdb|bdb|pydoc|
        gc|inspect|logging\.config)\b|types\.(?:Code|Function)Type\b)|import\ builtins\b|builtins$|
        builtins\.(?:eval|exec|compile|breakpoint|__\w+__)\b|builtins\.(?:getattr|setattr|delattr|globals|locals|vars)$|
        .*\.(?:__(?:globals|subclasses|builtins|code|closure|loader|spec|import|getattribute|mro|bases?|self|func|reduce|reduce_ex)__|
        (?:gi|cr|ag)_(?:frame|code)|f_(?:globals|locals|builtins|back)|tb_frame|(?:enable_)?load_extension)\b""",
    _TESTS: r"""(?:import\ )?(?:os\.(?:_exit|abort|kill|killpg)\b|sys\.(?:exit|modules|settrace|setprofile|meta_path|path_hooks|path|path_importer_cache|monitoring|addaudithook|
        \w+hook|_\w+)\b|signal\.(?:raise_signal|signal|alarm|setitimer|pthread_kill|SIG\w+)\b|threading\.set(?:trace|profile)|_thread\.interrupt_main\b|
        pytest\.(?:exit|main|hook\w+)\b|(?:_pytest|pluggy|atexit|faulthandler|site|sitecustomize|usercustomize)\b)|builtins\.(?:SystemExit|exit|quit)\b""",
    "a module that's passed around, so what's used of it can't be seen": r"(?:os|sys|signal|asyncio)$|import\ (?:os|sys|signal|asyncio)\.\*$",
}.items()}
_USES_NOTE = {why: re.compile(pattern, re.X) for why, pattern in {
    _NETWORK: r"""(?:import\ )?(?:socket|ssl|socketserver|smtplib|ftplib|poplib|imaplib|xmlrpc|http\.(?:client|server)|urllib\.request|httpx|requests|aiohttp|websockets?|
        asyncio\.(?:open|start)_)|.*\.create_(?:connection|server|datagram_endpoint)\b""",
    _FILES: r"""builtins\.open\b|(?:import\ )?(?:io\.(?:open|FileIO)|shutil|tempfile|glob|zipfile|tarfile|mmap|os\.(?:f?d?open|remove|unlink|rename|replace|rmdir|
        mkdir|makedirs|removedirs|link|symlink|truncate|chmod|chown|walk|listdir|scandir|environb?|getenv|putenv|unsetenv|chdir|dup2)\b)|.*\.(?:read|write)_(?:text|bytes)\b""",
    "it uses an inner part of what starts programs": r"(?:import\ )?app\.(?:cli|core\.(?:encryption|keystore)|services\.(?:ai_agents|joining|network|ocr|windows_firewall))\._[a-z]",
    _LOOKED_UP: r"""builtins\.(?:getattr|setattr|delattr|globals|locals|vars)\(|(?:import\ )?operator\.(?:attrgetter|methodcaller)\b|import\ .*\.\*$|.*\.__dict__\b""",
}.items()}


# And in JavaScript, where any object's parts can be asked for by a text. In Python these are ordinary words ("Liver Function (LFT)").
_SCRIPTS_STOP = {
    _MADE: re.compile(r"\beval\b|\bwindow\s*\[|\bFunction\s*[(.]|\.\s*constructor\b|\bconstructor\s*:|[\"'`](?:constructor|Function)[\"'`]|\bset(?:Timeout|Interval)\s*\(\s*[\"'`]"),
}
_SCRIPTS_NOTE = {
    "it could open another page, or load something": re.compile(
        r"\b(?:self|top|parent|frames|globalThis)\.(?:open|location)\b|[=(,:]\s*(?:window|self|document)\s*(?:[;,)}]|$)|\[\s*[\"'`](?:open|location|src|href|action)[\"'`]\s*\]"),
    _LOOKED_UP: re.compile(
        r"\bReflect\b|\b(?:self|top|parent|frames|document|location)\s*\[|\w\s*\[(?:\s*[\"'`][^\]]*[\"'`]\s*\+|[^\]]*\+\s*[\"'`]|\s*`[^`]*\$\{)"),
}


# In a style sheet. A result, its unit or its "high" can be hidden or changed by one of these without a line of code.
_IN_STYLES = re.compile(
    r"\bdisplay\s*:\s*none|\bvisibility\s*:\s*(?:hidden|collapse)|\bopacity\s*:\s*(?:0?\.[0-3]\d*|0)\s*(?:[;}!]|$)|\bcontent\s*:|\bfont(?:-size)?\s*:\s*0|"
    r"\bcolor\s*:\s*transparent|\btext-indent\b|\bclip(?:-path)?\s*:|\btransform\s*:|\bimage-set\b|\\", re.I)
# In a line a fix takes away or rewrites: who may see it, what's escaped, how much is let in, whose records they are.
_GUARDS = re.compile(
    r"passw(?:or)?d|token|permission|require_|Depends\(|is_owner|can_(?:see|edit)|\besc\(|\bescape\w*\(|saniti[sz]e|\bMAX_|compare_digest|HTTPException|"
    r"profile_id|\bWHERE\b")
_PLAIN_NAME = re.compile(r"[A-Za-z0-9_.][A-Za-z0-9_./-]{0,119}")


def _name(path: str) -> str:
    """A file's name as it can be said: on a run's page, a strange one could be a command to GitHub's runner."""
    return path if _PLAIN_NAME.fullmatch(path) else "a file with a strange name"


@dataclass
class Look:
    paths: list[str] = field(default_factory=list)
    lines: int = 0
    stops: list[str] = field(default_factory=list)      # why it goes no further
    notes: list[str] = field(default_factory=list)      # why it waits for the owner, whatever the level


def git(folder: Path, *args: str, data: bytes | None = None) -> bytes:
    """git with nothing of the repository's or the machine's that could run a program."""
    return subprocess.run(
        ["git", "-c", "core.hooksPath=/dev/null", "-c", "core.fsmonitor=false", "-c", "core.attributesFile=/dev/null", *args],
        cwd=folder, input=data, check=True, capture_output=True).stdout


def _new_and_gone(folder: Path, path: str) -> tuple[dict[int, str], list[str]]:
    """The lines a fix adds to a file, by their number in it, and the ones it takes away."""
    diff = git(folder, "diff", "--cached", "--no-ext-diff", "--no-textconv", "--no-renames", "--text", "-U0", "HEAD", "--", path)
    body = diff.decode("utf-8", "replace").split("\n@@", 1)
    lines = ("@@" + body[1]).split("\n") if len(body) == 2 else []
    added, at = {}, 0
    for line in lines:
        if line.startswith("@@"):      # @@ -3,2 +3,4 @@, and nothing else in here starts with one
            at = int(re.match(r"@@ -\S+ \+(\d+)", line)[1])
        elif line.startswith("+"):
            added[at] = line[1:]
            at += 1
    return added, [x[1:] for x in lines if x.startswith("-")]


def _newly_used(before: str, after: str, added: dict[int, str]) -> set[str]:
    """What a Python file uses in a statement that has a new line in it, or more often than it did."""
    now = names.uses(after)
    try:
        more = Counter(name for name, *_ in now) - Counter(name for name, *_ in names.uses(before))
    except ValueError:
        more = Counter(name for name, *_ in now)
    return {name for name, first, last in now if name in more or any(first <= line <= last for line in added)}


def look(folder: Path) -> Look:
    """What's staged in a checkout, against its HEAD."""
    out = Look()
    parts = git(folder, "diff", "--cached", "--raw", "-z", "--no-renames", "--no-abbrev", "HEAD").decode("utf-8", "surrogateescape").split("\0")
    for info, path in zip(parts[0::2], parts[1::2]):
        old_mode, new_mode, old, new, status = info.lstrip(":").split(" ")
        if not _PLAIN_NAME.fullmatch(path):
            out.stops.append(f"it has {_name(path)}")
            continue
        out.paths.append(path)
        if why := policy.owners_only(path):
            out.stops.append(f"{path} is the owner's to change ({why})")
        if status == "D":
            out.stops.append(f"it deletes {path}")
            continue
        if new_mode != "100644" or (status == "M" and old_mode != new_mode):
            out.stops.append(f"{path} isn't a plain file, or its permissions change")
            continue
        content = git(folder, "cat-file", "blob", new)
        try:
            text = content.decode("utf-8")
        except UnicodeDecodeError:
            text = "\0"
        if "\0" in text or "\r" in text.replace("\r\n", ""):
            out.stops.append(f"{path} isn't plain text")
            continue
        added, removed = _new_and_gone(folder, path)
        out.lines += len(added) + len(removed)
        for new_line in added.values():
            for what, pattern in _STOPS.items():
                if pattern.search(new_line):
                    out.stops.append(f"{path} has {what}")
            for what, pattern in _CREDENTIAL.items():
                if pattern.search(new_line):
                    out.stops.append(f"{path} has what looks like {what}")
            for what, pattern in _IDENTITY.items():
                if pattern.search(new_line):      # a test's made-up patient has these too
                    out.notes.append(f"it has what looks like {what} ({path})")
            if len(new_line) > 400:
                out.stops.append(f"{path} has a line too long to read")
            for why, pattern in _FOR_THE_OWNER.items():
                if pattern.search(new_line) and not (path.startswith("tests/") and why in _FINE_IN_TESTS):
                    out.notes.append(f"{why} ({path})")
        if path.endswith(".py"):
            try:
                used = _newly_used("" if status == "A" else git(folder, "cat-file", "blob", old).decode("utf-8", "replace"), text, added)
            except ValueError:
                used = set()
                out.stops.append(f"{path} isn't Python that can be read")
            out.stops += [f"{path} has {why}" for why, pattern in _USES_STOP.items() if any(map(pattern.match, used))]
            out.notes += [f"{why} ({path})" for why, pattern in _USES_NOTE.items()
                          if any(map(pattern.match, used)) and not (path.startswith("tests/") and why in _FINE_IN_TESTS)]
        if path.endswith(".js") or (path.startswith("app/") and "<script" in text):      # some pages are written in Python
            out.stops += [f"{path} has {why}" for why, pattern in _SCRIPTS_STOP.items() if any(map(pattern.search, added.values()))]
            out.notes += [f"{why} ({path})" for why, pattern in _SCRIPTS_NOTE.items() if any(map(pattern.search, added.values()))]
        if path.endswith(".css") and any(_IN_STYLES.search(line) for line in added.values()):
            out.notes.append(f"it hides, moves or adds something in a style ({path})")
        if not path.startswith("tests/") and any(_GUARDS.search(line) for line in removed):
            out.notes.append(f"it takes away or rewrites a line that guards something ({path})")
        if path.startswith("tests/") and any(line.strip() for line in removed):
            out.notes.append(f"it changes what an existing test expects ({path})")
    if not out.paths and not out.stops:
        out.stops.append("it changes nothing")
    if len(out.paths) > policy.MOST_FILES or out.lines > policy.MOST_LINES:
        out.stops.append(f"it's too big for an automatic fix ({len(out.paths)} files, {out.lines} lines)")
    out.stops = list(dict.fromkeys(out.stops))
    out.notes = list(dict.fromkeys(out.notes))
    return out


_FINE_IN_TESTS = {"it adds a network address or request", "it's near passwords, keys or permissions", "it changes SQL",
                  "it reads or writes files or the environment"}


def stage_folder(checkout: Path, folder: Path) -> list[str]:
    """Stages in a clean checkout what a stage left in its own copy of the files. Only plain files are taken, by their
    content: nothing else about the folder (links, permissions, a .git of its own) comes along. Returns what was odd."""
    odd = []
    known = {p.decode("utf-8", "surrogateescape") for p in git(checkout, "ls-files", "-z").split(b"\0") if p}
    seen = set()
    for item in sorted(folder.rglob("*")):
        path = item.relative_to(folder).as_posix()
        if any(part in ("__pycache__", ".pytest_cache", ".ruff_cache") for part in item.parts):
            continue
        if item.is_symlink():
            if path not in known:
                odd.append(f"it made a link, {_name(path)}")
            continue
        if item.is_dir():
            continue
        if not item.is_file():
            odd.append(f"it made something that isn't a file, {_name(path)}")
            continue
        seen.add(path)
        content = item.read_bytes()
        there = checkout / path
        if path in known and there.is_file() and there.read_bytes() == content:
            continue
        blob = git(checkout, "hash-object", "-w", "--no-filters", "--stdin", data=content).decode().strip()
        git(checkout, "update-index", "--add", "--cacheinfo", f"100644,{blob},{path}")
    for path in sorted(known - seen):
        if not (checkout / path).is_symlink():
            odd.append(f"it removed {path}")
    return odd


def patch(checkout: Path) -> bytes:
    return git(checkout, "diff", "--cached", "--no-ext-diff", "--no-textconv", "--no-renames", "--binary", "--full-index", "HEAD")


def stage_patch(checkout: Path, given: bytes) -> None:
    """Puts a patch in the index only. git refuses paths outside the repository and in .git by itself."""
    git(checkout, "apply", "--cached", "--whitespace=nowarn", "-", data=given)
