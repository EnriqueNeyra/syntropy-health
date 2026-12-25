"""
Agents on this machine: the assistant runs on an AI agent the person already has installed and signed in to, so
questions use their existing Claude, ChatGPT or Gemini plan.

Syntropy starts the vendor's own, unmodified command-line tool as a subprocess, in an empty temporary folder, with
Syntropy's read-only MCP server (limited to one person) as its only tool source: no shell, no file edits, no web. It
never reads or copies the tool's sign-in files and never calls the vendor's servers itself; signing in happens in the
tool's own flow, as the vendors' terms require.
"""

from __future__ import annotations

import asyncio
import functools
import json
import logging
import os
import re
import shutil
import sqlite3      # the standard one, for Antigravity CLI's own index: never the app's database
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, AsyncIterator, Optional
from urllib.parse import urlsplit
from urllib.request import url2pathname

from app import mcp_server
from app.core import context, settings
from app.services.ai_local import in_docker

log = logging.getLogger("syntropy.ai")

SERVER = "syntropy"          # the MCP server's name inside the agent
RUN_TIMEOUT_S = 300
STATUS_TIMEOUT_S = 15

AGENTS: dict[str, dict[str, Any]] = {
    "claude": {
        "label": "Claude Code", "vendor": "Anthropic", "binary": "claude", "plan": "Claude",
        # Offered in Ask's model menu (the tool's own aliases, which follow its latest models); any --model value works.
        "models": ["fable", "opus", "sonnet", "haiku"],
        "install": "Install it from claude.com/claude-code.",
        # The Claude app's own Claude Code keeps its own sign-in, so someone using that daily can still find this one signed out.
        "sign_in": "Run claude auth login in a terminal and sign in, then come back. Being signed in to the Claude app "
                   "doesn't sign in the claude command.",
        "usage": "Counts toward your Claude plan's usage limits, like using Claude Code yourself.",
        "terms": "Questions fall under Anthropic's consumer terms and your Claude privacy settings (for example, "
                 "whether chats may be used to improve Claude), not API terms.",
    },
    "codex": {
        "label": "Codex CLI", "vendor": "OpenAI", "binary": "codex", "plan": "ChatGPT",
        "install": "Install it from developers.openai.com/codex.",
        "sign_in": "Run codex login in a terminal and sign in, then come back.",
        "usage": "Counts toward your ChatGPT plan's Codex usage.",
        "terms": "Questions fall under OpenAI's consumer terms and your ChatGPT data controls (for example, whether "
                 "chats may be used to train models), not API terms.",
    },
    # Google's command-line agent since it retired Gemini CLI for personal plans (June 2026). Its models are whatever
    # "agy models" lists for the account, Google's own and others'.
    "antigravity": {
        "label": "Antigravity CLI", "vendor": "Google", "binary": "agy", "plan": "Google AI",
        "install": "Install it from antigravity.google/download.",
        "sign_in": "Run agy in a terminal and sign in with Google, then come back.",
        "usage": "Counts toward your Google AI plan's Antigravity usage, like using Antigravity CLI yourself.",
        "terms": "Questions fall under Google's terms for Antigravity and your Google account's data settings, not API "
                 "terms. If you keep your own instructions for it (~/.gemini/GEMINI.md or AGENTS.md), it sends them "
                 "with every question too: Ask can't leave them out. Models from other makers in its list (Claude, for "
                 "one) are reached through Google. Antigravity CLI saves every conversation on this computer; Ask "
                 "removes its own from there after each answer.",
    },
}


class AgentError(Exception):
    pass


# A model name is passed on the tool's command line, and only a plain name may reach it: no flags, no shell characters.
MODEL_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/@+\[\]-]{0,100}$")


def valid_model(name: str) -> bool:
    return bool(MODEL_NAME.match(name))


# ---------------------------------------------------------------------------
# Finding the tools
# ---------------------------------------------------------------------------

def _search_dirs() -> list[str]:
    """PATH plus the usual install folders: apps started from the Dock or Start menu get a short PATH."""
    home = Path.home()
    dirs = os.environ.get("PATH", "").split(os.pathsep)
    extra = [home / ".local/bin", home / ".claude/local", home / ".npm-global/bin", home / ".bun/bin",
             home / ".volta/bin", home / ".cargo/bin", Path("/opt/homebrew/bin"), Path("/usr/local/bin"), Path("/usr/bin")]
    extra += sorted((home / ".nvm/versions/node").glob("*/bin"), reverse=True)
    if sys.platform == "win32":
        appdata, local = os.environ.get("APPDATA", ""), os.environ.get("LOCALAPPDATA", "")
        extra += [Path(appdata) / "npm", Path(local) / "Programs/claude", home / ".local/bin", Path(local) / "agy/bin",
                  Path(local) / "Microsoft/WinGet/Links", Path(os.environ.get("ProgramFiles", "")) / "nodejs"]
    out: list[str] = []
    for d in [*dirs, *map(str, extra)]:
        if d and d not in out:
            out.append(d)
    return out


def find_binary(name: str) -> Optional[str]:
    return shutil.which(name, path=os.pathsep.join(_search_dirs()))


def _command(path: str) -> list[str]:
    """How to start a tool. npm's Windows shims (.cmd) are run through Node directly, which avoids cmd.exe's quoting."""
    if sys.platform == "win32" and path.lower().endswith((".cmd", ".bat")):
        try:
            text = Path(path).read_text(errors="ignore")
        except OSError:
            text = ""
        match = re.search(r'"%(?:~)?dp0%?\\?([^"]+?\.(?:js|mjs|cjs))"', text)
        node = shutil.which("node", path=os.pathsep.join([str(Path(path).parent), *_search_dirs()]))
        if match and node:
            return [node, str(Path(path).parent / match.group(1))]
        return ["cmd", "/d", "/s", "/c", path]
    return [path]


def _env(binary: str) -> dict[str, str]:
    """The person's environment (the tool needs HOME and its own settings), without Syntropy's own secrets."""
    env = {k: v for k, v in os.environ.items()
           if not (k.startswith("SYNTROPY_") or k.endswith(("_CLIENT_SECRET", "_SECRET")))}
    env["PATH"] = os.pathsep.join([str(Path(binary).parent), *_search_dirs()])
    env.setdefault("NO_COLOR", "1")
    return env


def _run_quick(args: list[str], binary: str, timeout: float = STATUS_TIMEOUT_S) -> tuple[int, str]:
    try:
        proc = subprocess.run(args, capture_output=True, text=True, timeout=timeout, env=_env(binary),
                              stdin=subprocess.DEVNULL, cwd=tempfile.gettempdir(),
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.SubprocessError):
        return -1, ""
    return proc.returncode, (proc.stdout or "") + (proc.stderr or "")


_help_cache: dict[tuple[str, float, str], str] = {}


def _help(binary: str, *sub: str) -> str:
    """A tool's --help text, to use only the flags this version has."""
    try:
        key = (binary, os.path.getmtime(binary), " ".join(sub))
    except OSError:
        return ""
    if key not in _help_cache:
        _help_cache[key] = _run_quick([*_command(binary), *sub, "--help"], binary)[1]
    return _help_cache[key]


def _signed_in(agent_id: str, binary: str) -> Optional[bool]:
    """Asks the tool itself (never reads its credential files). None when the tool can't say."""
    cmd = _command(binary)
    if agent_id == "claude":
        code, out = _run_quick([*cmd, "auth", "status", "--json"], binary)
        try:
            data = json.loads(out[out.index("{"):out.rindex("}") + 1])
            return bool(data.get("loggedIn", data.get("logged_in")))
        except (ValueError, AttributeError):
            return None if code != 0 or not out else "not logged in" not in out.lower()
    if agent_id == "codex":
        code, out = _run_quick([*cmd, "login", "status"], binary)
        if code == -1:
            return None
        return code == 0 and "not logged in" not in out.lower()
    return None


def _named(models: list[str]) -> list[dict[str, str]]:
    return [{"id": m, "name": m[:1].upper() + m[1:]} for m in models]


NOT_SIGNED_IN = ("authentication required", "not authenticated", "not signed in", "not logged in", "sign in", "log in")


def _antigravity_models(binary: str) -> tuple[list[dict[str, str]], Optional[bool]]:
    """What "agy models" lists for this account, a name and its label on each line, and whether that says it's signed in:
    a list means yes, being told to sign in means no, and anything else (no network, an old version) says nothing."""
    code, out = _run_quick([*_command(binary), "models"], binary)
    models = []
    for line in out.splitlines():
        name, _, label = line.strip().partition("\t")
        if label.strip() and valid_model(name):
            models.append({"id": name, "name": label.strip()})
    if models:
        return models, True
    return [], False if any(s in out.lower() for s in NOT_SIGNED_IN) else None


_detected: tuple[float, list[dict[str, Any]]] = (0.0, [])
# Looking starts each tool two or three times. One look at a time, and one asked for is skipped if the last was this recent.
_detecting = threading.Lock()
DETECT_FRESH_S = 60
REFRESH_MIN_S = 10


_FOUND = "ai.agents_found"       # what the last look found, so a restart doesn't begin with nothing connected


def _known() -> tuple[float, list[dict[str, Any]]]:
    """What the last look found, this run's or an earlier one's. A tool removed since then isn't counted as installed."""
    global _detected
    if not _detected[0] and (saved := settings.get(_FOUND)):
        agents = [_entry(a, find_binary(spec["binary"]), **(saved.get("agents") or {}).get(a, {})) for a, spec in AGENTS.items()]
        _detected = (saved.get("at") or 0.0, agents)
    return _detected


def last_detected() -> Optional[tuple[float, dict[str, Any]]]:
    """When the agents were last looked for, and what was found; None before the first look (or inside Docker)."""
    if in_docker() or not _known()[0]:
        return None
    return _detected[0], {"available": True, "agents": _detected[1]}


def models(agent_id: str) -> list[dict[str, str]]:
    """An agent's models as last found here (for Antigravity CLI, what the account lists), without looking again."""
    found = next((a["models"] for a in _known()[1] if a["id"] == agent_id), None)
    return found if found is not None else _named(AGENTS.get(agent_id, {}).get("models", []))


def model_name(agent_id: str, model: Optional[str]) -> str:
    """A model in the words people see: its label where the tool gives one, "Default model" for the tool's own choice."""
    if not model:
        return "Default model"
    return next((m["name"] for m in models(agent_id) if m["id"] == model), model[:1].upper() + model[1:])


def available(agent_id: str) -> bool:
    """Whether this agent could answer here: known, installed, and not known to be signed out."""
    if agent_id not in AGENTS or in_docker() or not find_binary(AGENTS[agent_id]["binary"]):
        return False
    return not any(a["id"] == agent_id and a.get("signed_in") is False for a in _known()[1])


def detect(refresh: bool = False) -> dict[str, Any]:
    """The agents installed here, whether each is signed in, and what using it means."""
    if in_docker():
        return {"available": False, "reason": "Agents run on the computer itself, not inside Docker. Use the Mac or "
                "Windows app, or run Syntropy Health without Docker, to use them.", "agents": []}

    def recent() -> bool:
        return time.time() - _detected[0] < (REFRESH_MIN_S if refresh else DETECT_FRESH_S)

    if recent():
        return {"available": True, "agents": _detected[1]}
    with _detecting:
        if recent():            # someone else just looked
            return {"available": True, "agents": _detected[1]}
        return {"available": True, "agents": _look()}


def _entry(agent_id: str, binary: Optional[str], version: Optional[str] = None, signed_in: Optional[bool] = None,
           models: Optional[list[dict[str, str]]] = None) -> dict[str, Any]:
    """An agent as the app shows it. What only the tool itself can say counts while the tool is there."""
    spec = AGENTS[agent_id]
    return {"id": agent_id, **{k: spec[k] for k in ("label", "vendor", "plan", "install", "sign_in", "usage", "terms")},
            "models": (models if binary else None) or _named(spec.get("models", [])), "installed": bool(binary), "path": binary,
            "version": version if binary else None, "signed_in": signed_in if binary else None}


def _version(binary: str) -> Optional[str]:
    code, out = _run_quick([*_command(binary), "--version"], binary)
    match = re.search(r"\d+\.\d+(?:\.\d+)?", out)
    return match.group(0) if code == 0 and match else None


def _account(agent_id: str, binary: str) -> dict[str, Any]:
    if agent_id == "antigravity":
        listed, signed_in = _antigravity_models(binary)
        return {"models": listed, "signed_in": signed_in}
    return {"signed_in": _signed_in(agent_id, binary)}


def _look() -> list[dict[str, Any]]:
    """Asks every tool everything at once: one that has to reach its maker first (seconds) doesn't hold up the others."""
    global _detected
    binaries = {a: find_binary(spec["binary"]) for a, spec in AGENTS.items()}
    there = {a: b for a, b in binaries.items() if b}
    with ThreadPoolExecutor(max_workers=2 * len(AGENTS)) as pool:
        versions = {a: pool.submit(_version, b) for a, b in there.items()}
        accounts = {a: pool.submit(_account, a, b) for a, b in there.items()}
        said = {a: {"version": versions[a].result(), **accounts[a].result()} for a in there}
    agents = [_entry(a, binaries[a], **said.get(a, {})) for a in AGENTS]
    _detected = (time.time(), agents)
    settings.set(_FOUND, {"at": _detected[0], "agents": said})
    return agents


# ---------------------------------------------------------------------------
# Running a question
# ---------------------------------------------------------------------------

def _transcript(turns: list[dict[str, Any]]) -> str:
    *earlier, latest = turns
    parts = []
    if earlier:
        parts.append("Conversation so far:\n\n" + "\n\n".join(
            f"{'Person' if t['role'] == 'user' else 'You'}: {t['content']}" for t in earlier))
    parts.append(f"The person's new message:\n\n{latest['content']}")
    return "\n\n".join(parts)


AGENT_NOTE = (f"\n\nYou're answering inside the Syntropy Health app. Your only tools are the {SERVER} tools, which read "
              "this person's records; you have no shell, files or web. Reply with the answer only, in markdown.")
# For work on what it's handed and nothing else (reading a report into rows): no tools at all, the records included.
PLAIN_NOTE = "\n\nYou're working inside the Syntropy Health app. You have no tools: no shell, files, web or records. Reply with the answer only."
# The tools that can be handed a picture with the question, with no tool of their own to open one.
TAKES_PICTURES = {"claude"}


def _claude(binary: str, work: Path, mcp: Optional[dict[str, Any]], system: str, model: Optional[str],
            pictures: bool = False) -> tuple[list[str], bool]:
    """The command line, and whether it carries the instructions. They name the person, so they don't go on a command line
    anyone on this computer can read: in a private file where the tool can read one, otherwise with the question.
    Without ``mcp`` it has no tools at all. With ``pictures`` the question comes as a message that can hold them."""
    help_text = _help(binary)
    if pictures and "--input-format" not in help_text:
        raise AgentError("This version of Claude Code can't be given a picture. Update it (claude update) and try again.")
    (work / "mcp.json").write_text(json.dumps({"mcpServers": {SERVER: {"type": "stdio", **mcp}} if mcp else {}}))
    args = [*_command(binary), "-p", "--output-format", "stream-json", "--verbose",
            "--strict-mcp-config", "--mcp-config", str(work / "mcp.json")]
    if mcp:
        args += ["--allowedTools", f"mcp__{SERVER}"]
    if pictures:
        args += ["--input-format", "stream-json"]
    in_file = "--system-prompt-file" in help_text or "--system-prompt[-file]" in help_text
    if in_file:
        (work / "instructions.txt").write_text(system + (AGENT_NOTE if mcp else PLAIN_NOTE), encoding="utf-8")
        args += ["--system-prompt-file", str(work / "instructions.txt")]
    if "--tools" in help_text:
        args += ["--tools", ""]          # none of Claude Code's own tools
    else:
        args += ["--disallowedTools", "Bash,Edit,Write,MultiEdit,NotebookEdit,Read,Glob,Grep,WebFetch,WebSearch,Task"]
    if "dontAsk" in help_text:
        args += ["--permission-mode", "dontAsk"]    # anything not allowed above is refused, never asked
    if "--no-session-persistence" in help_text:
        args.append("--no-session-persistence")
    if "--setting-sources" in help_text:
        # Not the person's own settings, which hold their CLAUDE.md instructions (sent with every question otherwise)
        # and hooks. Signing in doesn't depend on them. This empty folder has no project or local settings.
        args += ["--setting-sources", "project,local"]
    if "--include-partial-messages" in help_text:
        args.append("--include-partial-messages")  # the answer as it's written, shown in Ask while it streams
    if model:
        args += ["--model", model]
    return args, in_file


def _toml(value: Any) -> str:
    if isinstance(value, dict):
        return "{" + ", ".join(f"{k} = {_toml(v)}" for k, v in value.items()) + "}"
    if isinstance(value, list):
        return "[" + ", ".join(_toml(v) for v in value) + "]"
    return json.dumps(value)        # a JSON string is a valid TOML basic string


CODEX_OWN_TOOLS = ("view_image", "multi_agent", "goals", "image_generation", "apps", "plugins", "remote_plugin", "browser_use",
                   "browser_use_external", "in_app_browser", "computer_use", "hooks", "tool_suggest", "sleep_tool",
                   "skill_mcp_dependency_install")


def _codex(binary: str, work: Path, mcp: Optional[dict[str, Any]], model: Optional[str]) -> list[str]:
    help_text = _help(binary, "exec")
    server = {f"mcp_servers.{SERVER}.command": mcp["command"], f"mcp_servers.{SERVER}.args": mcp["args"],
              f"mcp_servers.{SERVER}.env": mcp["env"],
              # exec can't ask for approval, so without this every MCP call is cancelled.
              f"mcp_servers.{SERVER}.default_tools_approval_mode": "approve"} if mcp else {}
    over = {**server,
            "features.shell_tool": False, "web_search": "disabled",
            # The rest of what Codex offers a model by itself: reading an image file, helper agents, the account's
            # connected apps and plugins, a browser, the screen. A name this version doesn't have is passed over.
            **{f"features.{name}": False for name in CODEX_OWN_TOOLS}}
    args = [*_command(binary), "exec", "--json", "--skip-git-repo-check", "--sandbox", "read-only", "--cd", str(work)]
    for key, value in over.items():
        args += ["-c", f"{key}={'false' if value is False else _toml(value)}"]
    if "--ephemeral" in help_text:
        args.append("--ephemeral")
    if "--ignore-user-config" in help_text:
        args.append("--ignore-user-config")     # none of the person's other MCP servers or settings
    if model:
        args += ["--model", model]
    return [*args, "-"]                          # the prompt comes on stdin


WORK_PREFIX = "syntropy-agent-"
ANTIGRAVITY_TOOL = f"mcp_{SERVER}_"       # how Antigravity CLI names an MCP server's tools it's told to load at the start


def _not_starting(prefix: str) -> str:
    """A pattern for every name that doesn't start with ``prefix``. Antigravity CLI's patterns have no way to say "not"."""
    return "^(?:" + "|".join(f"{re.escape(prefix[:i])}(?:[^{re.escape(prefix[i])}].*)?" for i in range(len(prefix))) + ")$"


def _runs_quoted_hooks(version_text: str, platform: str = sys.platform) -> bool:
    """Whether this Antigravity CLI runs a hook whose command has quotes in it, as the one that refuses its own tools does.
    On Windows, before 1.5.8, it skipped such a hook without a word and the tools went ahead (its own changelog)."""
    if platform != "win32":
        return True
    found = re.search(r"(\d+)\.(\d+)(?:\.(\d+))?", version_text)
    return bool(found) and tuple(int(n or 0) for n in found.groups()) >= (1, 5, 8)


def _antigravity(binary: str, work: Path, mcp: Optional[dict[str, Any]], model: Optional[str]) -> list[str]:
    help_text = _help(binary)
    # The question comes on standard input and the limits in a settings file for this run only: without both it doesn't run.
    if ("--input-format" not in help_text or "--settings" not in help_text
            or not _runs_quoted_hooks(_run_quick([*_command(binary), "--version"], binary)[1])):
        raise AgentError("This version of Antigravity CLI can't be limited to read-only lookups, so Ask won't run it. "
                         "Update it (agy update) and try again.")
    (work / ".agents").mkdir()
    # Syntropy's tools are loaded by name at the start. Left to load when wanted, they'd go through the one tool that calls
    # any MCP server, the person's others included.
    (work / ".agents/mcp_config.json").write_text(json.dumps({"mcpServers": {SERVER: {
        **mcp, "tools": {name: {"eager": True} for name in mcp_server.TOOLS}}} if mcp else {}}))
    # Its permission rules cover its shell, files and web pages, but not its web search, images, helpers or schedules.
    # A hook is asked before every tool: this one refuses each that isn't one of Syntropy's.
    (work / "refused.json").write_text(json.dumps({"decision": "deny", "reason": f"Only the {SERVER} tools can be used here."}))
    show = "type" if sys.platform == "win32" else "cat"
    (work / ".agents/hooks.json").write_text(json.dumps({"syntropy-only": {"PreToolUse": [{
        "matcher": _not_starting(ANTIGRAVITY_TOOL),
        "hooks": [{"type": "command", "command": f'{show} "{work / "refused.json"}"', "timeout": 10}]}]}}))
    (work / "settings.json").write_text(json.dumps({"agentMode": "", "permissions": {
        "allow": [f"mcp({SERVER}/*)"] if mcp else [],
        "deny": ["read_file(*)", "write_file(*)", "command(*)", "read_url(*)", "execute_url(*)"]}}))
    args = [*_command(binary), "--input-format", "stream-json", "--output-format", "stream-json", "-p=",
            "--settings", str(work / "settings.json"), "--print-timeout", f"{RUN_TIMEOUT_S}s"]
    if model:
        args += ["--model", model]
    return args


# Antigravity CLI has no switch to stop it saving a conversation. It keeps each one under ~/.gemini/antigravity-cli: the
# conversation in conversations/<id>.db, its transcript (with what was looked up) in brain/<id>, and its title and first
# words in an index (conversation_summaries.db), a summaries file and two lists in cache/.
CONVERSATION_ID = re.compile(r"^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$")


def _antigravity_dir() -> Path:
    return Path.home() / ".gemini" / "antigravity-cli"


def _same_path(path: str) -> str:
    return os.path.normcase(os.path.abspath(path))


def _was_ours(project: str) -> bool:
    """Whether a folder was one of Syntropy's working folders that's been removed: the folder of a question that has
    finished, here or before, and never one that's still being answered."""
    temp = {_same_path(tempfile.gettempdir()), _same_path(os.path.realpath(tempfile.gettempdir()))}
    path = _same_path(project)
    return (os.path.dirname(path) in temp and os.path.basename(path).startswith(WORK_PREFIX)
            and not os.path.exists(path))


def _rewrite(path: Path, change: Any, binary: bool = False) -> None:
    """Replaces a file of Antigravity CLI's with ``change(its contents)``, whole, unless that's None or it can't be read."""
    try:
        fresh = change(path.read_bytes() if binary else json.loads(path.read_text(encoding="utf-8")))
        if fresh is None:
            return
        temp = path.with_name(f"{path.name}.{os.getpid()}.syntropy.tmp")
        with open(os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "wb") as out:
            out.write(fresh if binary else json.dumps(fresh, indent=2).encode())
        os.replace(temp, path)
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        pass


def _without_entries(data: bytes, ids: set[str]) -> Optional[bytes]:
    """Antigravity CLI's summaries file without these conversations. It's a run of entries, each a 0x0A byte, its length,
    then its fields, the conversation's id first. None when nothing changes, or it isn't that."""
    out, at, changed = bytearray(), 0, False
    while at < len(data):
        start = at
        if data[at] != 0x0A:
            return None
        at += 1
        length = shift = 0
        while True:
            if at >= len(data) or shift > 28:
                return None
            byte = data[at]
            at += 1
            length |= (byte & 0x7F) << shift
            shift += 7
            if not byte & 0x80:
                break
        at += length
        if at > len(data):
            return None
        if any(data[start:at].find(b"\n$" + i.encode(), 0, 60) != -1 for i in ids):
            changed = True
        else:
            out += data[start:at]
    return bytes(out) if changed else None


def _forget_antigravity_runs(conversation: Optional[str]) -> None:
    """Removes what Antigravity CLI saved of this question and of any earlier one asked here, and nothing of the person's
    own conversations with it: only this conversation, and those whose only folder was one of Syntropy's."""
    base = _antigravity_dir()
    if not base.is_dir():
        return
    ids = {conversation} if conversation and CONVERSATION_ID.match(conversation) else set()
    index = None
    if (base / "conversation_summaries.db").exists():
        try:
            index = sqlite3.connect(base / "conversation_summaries.db", timeout=2)
            index.execute("PRAGMA secure_delete = ON")       # what's deleted is overwritten, not left in the file
            for found, folders in index.execute("SELECT conversation_id, workspace_uris FROM conversation_summaries "
                                                "WHERE workspace_uris LIKE ?", (f"%{WORK_PREFIX}%",)):
                paths = [url2pathname(urlsplit(uri).path) for uri in json.loads(folders or "[]")]
                if paths and all(_was_ours(p) for p in paths) and CONVERSATION_ID.match(found or ""):
                    ids.add(found)
        except (sqlite3.Error, ValueError, TypeError):
            pass
    if ids:
        for found in ids:
            shutil.rmtree(base / "brain" / found, ignore_errors=True)
            for name in (f"conversations/{found}.db", f"conversations/{found}.db-wal", f"conversations/{found}.db-shm",
                         f"presence/{found}.lock"):
                (base / name).unlink(missing_ok=True)
        for table in ("conversation_summaries", "conversations_fts", "conversation_parents"):
            try:
                if index is not None:
                    index.executemany(f"DELETE FROM {table} WHERE conversation_id = ?", [(i,) for i in ids])
                    index.commit()
            except sqlite3.Error:      # a table this version doesn't have, or one this Python can't write
                pass
        _rewrite(base / "jetbox_summaries_proto.pb", lambda data: _without_entries(data, ids), binary=True)
        _rewrite(base / "cache/conversation_metadata.json", lambda data: (
            {**data, "conversations": {k: v for k, v in data["conversations"].items() if k not in ids}}
            if ids & set(data["conversations"]) else None))
    # The last conversation in each folder: Syntropy's folders are gone, so their lines go, whichever conversation they name.
    _rewrite(base / "cache/last_conversations.json", lambda data: (
        {k: v for k, v in data.items() if not (v in ids or _was_ours(k))}
        if any(v in ids or _was_ours(k) for k, v in data.items()) else None))
    if index is not None:
        index.close()


def _stop(proc: subprocess.Popen) -> None:
    """Stops the tool and what it started (the MCP server, and whatever else the tool runs to answer). Asked to stop, a tool
    passes that on; on Windows, where it can't be asked, the whole tree is ended."""
    if proc.poll() is not None:
        return
    if sys.platform == "win32":
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], capture_output=True,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    else:
        proc.terminate()
    try:
        proc.wait(timeout=3)
    except subprocess.TimeoutExpired:
        proc.kill()
        try:
            proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            pass


def _finish(agent_id: str, proc: subprocess.Popen, work: Path, conversation: Optional[str] = None) -> None:
    """After a question, answered or not: the tool is stopped, then nothing it was given or wrote is left behind."""
    _stop(proc)
    shutil.rmtree(work, ignore_errors=True)
    if agent_id == "antigravity":
        try:
            _forget_antigravity_runs(conversation)
        except Exception:  # noqa: BLE001 - the answer stands; the log says what was left
            log.warning("Couldn't remove what Antigravity CLI kept of a question", exc_info=True)


def _short_tool(name: str) -> str:
    """'mcp__syntropy__get_daily_metric' or 'syntropy__get_daily_metric' → 'get_daily_metric'."""
    return name.rsplit("__", 1)[-1]


def _signin_error(agent_id: str, text: str) -> Optional[str]:
    lowered = text.lower()
    # "authenticat" covers Claude Code's "Failed to authenticate: OAuth session expired and could not be refreshed".
    if any(s in lowered for s in ("not logged in", "please run /login", "login required", "not signed in", "401",
                                  "unauthorized", "authenticat", "session expired", "please log in", "invalid api key")):
        return f"{AGENTS[agent_id]['label']} isn't signed in. {AGENTS[agent_id]['sign_in']}"
    return None


# What Claude Code keeps whatever --tools says: finding and waiting for the tools of the MCP servers it was given (Syntropy's is
# the only one) and ending the conversation. The rest is a list it keeps for itself, in versions too old for --tools.
CLAUDE_HARMLESS = {"ToolSearch", "WaitForMcpServers", "ListMcpResourcesTool", "ReadMcpResourceTool", "EndConversation",
                   "TodoWrite", "TaskCreate", "TaskGet", "TaskList", "TaskUpdate"}


def _claude_used(event: dict[str, Any], state: dict[str, Any]) -> Optional[str]:
    """A tool of Claude Code's own that this line says it used. It lists what it has at the start. A tool that isn't there can
    still be asked for, which Claude Code answers with an error: only one it has, or one that gave an answer, was used."""
    if event.get("type") == "system" and event.get("subtype") == "init":
        state["offered"] = {name for name in event.get("tools") or [] if isinstance(name, str)}
        return None
    if event.get("type") not in ("assistant", "user"):      # on other lines "message" can be a sentence
        return None
    asked = state.setdefault("asked", {})
    content = (event.get("message") or {}).get("content")
    for block in content if isinstance(content, list) else []:
        name = str(block.get("name") or "")
        if block.get("type") == "tool_use" and not name.startswith(f"mcp__{SERVER}__") and name not in CLAUDE_HARMLESS:
            if name in state.get("offered", ()):
                return name
            asked[block.get("id")] = name
        elif block.get("type") == "tool_result" and block.get("tool_use_id") in asked and not block.get("is_error"):
            return asked[block["tool_use_id"]]
    return None


def _codex_used(event: dict[str, Any]) -> Optional[str]:
    """A tool of Codex's own that this line says it used. One it refused doesn't count, so a line that only says something was
    tried ("tool_call") says nothing here. Listing what its MCP servers hold is harmless: Syntropy's is the only one."""
    item = event.get("item") or {}
    kind, status = item.get("type"), item.get("status")
    if kind in ("command_execution", "web_search", "collab_tool_call"):
        return kind if status != "declined" else None
    if kind == "file_change" and status == "completed":
        return kind
    if (kind == "mcp_tool_call" and status == "completed" and item.get("server", SERVER) != SERVER
            and item.get("tool") not in ("list_mcp_resources", "list_mcp_resource_templates", "read_mcp_resource")):
        return f"{item['server']} {item.get('tool')}"
    return None


def _parse(agent_id: str, event: dict[str, Any], state: dict[str, Any]) -> list[dict[str, Any]]:
    """One line of the tool's JSON output → assistant events. `state` collects the answer text, and in "broke_out" the name of
    a tool of its own that it used: they're all switched off, so one that ran anyway means that wasn't in force."""
    kind = event.get("type")
    out: list[dict[str, Any]] = []
    if agent_id == "claude":
        if used := _claude_used(event, state):
            state["broke_out"] = used
        if kind == "stream_event" and not event.get("parent_tool_use_id"):
            ev = event.get("event") or {}
            if ev.get("type") == "message_start":
                # Each message after a lookup starts over: only the last one is the answer.
                if state.pop("drafted", False):
                    out.append({"type": "reset"})
            elif ev.get("type") == "content_block_delta" and (ev.get("delta") or {}).get("type") == "text_delta":
                text = str(ev["delta"].get("text") or "")
                if text:
                    state["drafted"] = True
                    out.append({"type": "delta", "text": text})
        elif kind == "assistant":
            for block in (event.get("message") or {}).get("content") or []:
                if block.get("type") == "tool_use" and str(block.get("name")).startswith(f"mcp__{SERVER}__"):
                    out.append({"type": "tool", "name": _short_tool(block["name"]), "args": block.get("input") or {}})
        elif kind == "result":
            text = str(event.get("result") or "")
            if event.get("is_error") or str(event.get("subtype", "")).startswith("error"):
                state["error"] = text or str(event.get("subtype"))
            else:
                state["answer"] = text
    elif agent_id == "codex":
        item = event.get("item") or {}
        if used := _codex_used(event):
            state["broke_out"] = used
        if kind == "item.started" and item.get("type") == "mcp_tool_call" and item.get("server", SERVER) == SERVER:
            out.append({"type": "tool", "name": _short_tool(str(item.get("tool", ""))), "args": item.get("arguments") or {}})
        elif kind == "item.completed" and item.get("type") == "agent_message":
            state["answer"] = str(item.get("text") or "")
        elif kind == "turn.failed":
            state["error"] = str((event.get("error") or {}).get("message") or "The turn failed.")
        elif kind == "error":
            state.setdefault("notices", []).append(str(event.get("message") or ""))
    elif agent_id == "antigravity":
        kind = event.get("event")
        if kind == "init":
            state["conversation"] = str(event.get("conversation_id") or "")
        elif kind == "step_update":
            step = event.get("step_update") or {}
            name = str(step.get("tool_name") or (step.get("tool_info") or {}).get("name") or "")
            if step.get("step_type") == "agent_response":
                # Each message after a lookup starts over: only the last one is the answer.
                if step.get("step_index") != state.get("step"):
                    if state.get("answer"):
                        out.append({"type": "reset"})
                    state["step"], state["answer"] = step.get("step_index"), ""
                text = str(step.get("text_delta") or "")
                if text:
                    state["answer"] += text
                    out.append({"type": "delta", "text": text})
            elif name.startswith(ANTIGRAVITY_TOOL):
                if step.get("state") == "ACTIVE":
                    out.append({"type": "tool", "name": name[len(ANTIGRAVITY_TOOL):],
                                "args": (step.get("tool_info") or {}).get("parameters") or {}})
            elif name and step.get("state") == "DONE":
                # The hook refuses every other tool before it runs.
                state["broke_out"] = name
        elif kind == "result":
            result = event.get("result") or {}
            if result.get("status") != "SUCCESS":
                state["error"] = str(result.get("error") or result.get("status") or "Antigravity CLI reported an error.")
            elif not state.get("answer"):
                state["answer"] = str(result.get("response") or "")
    return out


def _picture_message(text: str, pictures: list[bytes]) -> str:
    """The question with its pictures (JPEGs), as the one line of JSON Claude Code reads a message from."""
    import base64

    content: list[dict[str, Any]] = [{"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": base64.b64encode(p).decode()}}
                                     for p in pictures]
    return json.dumps({"type": "user", "message": {"role": "user", "content": [*content, {"type": "text", "text": text}]}}) + "\n"


def _start(agent_id: str, profile_id: Optional[str], system: str, turns: list[dict[str, Any]], model: Optional[str],
           actor: str, tools: bool = True, pictures: Optional[list[bytes]] = None) -> tuple[subprocess.Popen, Path, str]:
    """Starts the tool in a new empty folder: (the process, the folder, what goes on its standard input). With ``tools``
    off it gets no tools at all, the records' included: only what it's handed."""
    if in_docker():
        raise AgentError(detect()["reason"])
    spec = AGENTS[agent_id]
    binary = find_binary(spec["binary"])
    if not binary:
        raise AgentError(f"{spec['label']} isn't installed on this computer. {spec['install']}")
    if pictures and agent_id not in TAKES_PICTURES:
        raise AgentError(f"{spec['label']} can't be given a picture.")
    if tools and not profile_id:
        raise AgentError("Choose whose records to ask about.")
    work = Path(tempfile.mkdtemp(prefix=WORK_PREFIX))
    mcp = None
    if tools:
        mcp = mcp_server.stdio_command(profile_id, actor=actor)
        mcp["args"] = [*mcp["args"], "--profile", profile_id]       # besides its environment: either limits it to one person
    note = AGENT_NOTE if tools else PLAIN_NOTE
    prompt = system + note + "\n\n" + _transcript(turns)
    try:
        if agent_id == "claude":
            args, in_file = _claude(binary, work, mcp, system, model, bool(pictures))
            if in_file:
                prompt = _transcript(turns)
            if pictures:
                prompt = _picture_message(prompt, pictures)
        elif agent_id == "codex":
            args = _codex(binary, work, mcp, model)
        else:
            args = _antigravity(binary, work, mcp, model)
            # One message, as a line of JSON: the instructions name the person, so they don't go on the command line.
            prompt = json.dumps({"event": "user", "message": {"role": "user", "content": prompt}}) + "\n"
    except (AgentError, OSError):
        shutil.rmtree(work, ignore_errors=True)
        raise
    try:
        proc = subprocess.Popen(args, cwd=work, env=_env(binary), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace",
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except OSError as exc:
        shutil.rmtree(work, ignore_errors=True)
        raise AgentError(f"Couldn't start {spec['label']} ({exc}).") from exc
    return proc, work, prompt


def _stop_unused(agent_id: str, starting: asyncio.Future) -> None:
    if starting.cancelled() or starting.exception() is not None:
        return
    proc, work, _ = starting.result()
    threading.Thread(target=_finish, args=(agent_id, proc, work), daemon=True).start()


async def run(agent_id: str, profile_id: Optional[str], system: str, turns: list[dict[str, Any]],
              model: Optional[str] = None, tools: bool = True, pictures: Optional[list[bytes]] = None) -> AsyncIterator[dict[str, Any]]:
    """Asks the agent; yields {"type": "tool", "name", "args"} as it looks things up, {"type": "delta", "text"} (and
    {"type": "reset"}) as the answer is written, where the tool reports that, then {"type": "answer"}. With ``tools``
    off it can look nothing up: it works on what the question holds, and on ``pictures`` where it can be given them."""
    if agent_id not in AGENTS:
        raise AgentError("Unknown agent.")
    if model and not valid_model(model):
        raise AgentError(f"The model saved for {AGENTS[agent_id]['label']} isn't a model name. Choose another in Ask's model menu.")
    spec = AGENTS[agent_id]
    principal = context.principal()
    # Named in the access log, so what was looked up shows to the account that asked.
    actor = f"agent:{agent_id}:{principal.account_id}" if principal and principal.account_id else f"agent:{agent_id}"
    # Beside the server, which keeps answering: finding the tool and reading its --help start other programs.
    starting = asyncio.ensure_future(asyncio.to_thread(_start, agent_id, profile_id, system, turns, model, actor, tools, pictures))
    try:
        proc, work, prompt = await asyncio.shield(starting)
    except asyncio.CancelledError:
        # The person stopped before it started: it's stopped once it has.
        starting.add_done_callback(functools.partial(_stop_unused, agent_id))
        raise

    # A thread reads the tool's output so this works on every event loop (Windows' default can't run subprocesses
    # under every server configuration).
    loop = asyncio.get_running_loop()
    lines: asyncio.Queue[Optional[str]] = asyncio.Queue()
    stderr_tail: list[str] = []

    def pump() -> None:
        try:
            proc.stdin.write(prompt)
            proc.stdin.close()
        except OSError:
            pass
        try:
            for line in proc.stdout:
                loop.call_soon_threadsafe(lines.put_nowait, line)
            loop.call_soon_threadsafe(lines.put_nowait, None)
        except RuntimeError:        # the server closed meanwhile: nobody is waiting for this
            pass

    def drain_stderr() -> None:
        for line in proc.stderr:
            stderr_tail.append(line)
            del stderr_tail[:-40]

    threading.Thread(target=pump, daemon=True).start()
    threading.Thread(target=drain_stderr, daemon=True).start()
    state: dict[str, Any] = {}
    deadline = time.monotonic() + RUN_TIMEOUT_S
    try:
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise AgentError(f"{spec['label']} took longer than {RUN_TIMEOUT_S // 60} minutes. Try a narrower question.")
            try:
                line = await asyncio.wait_for(lines.get(), timeout=remaining)
            except asyncio.TimeoutError:
                continue
            if line is None:
                break
            line = line.strip()
            if not line.startswith("{"):
                continue
            try:
                event = json.loads(line)
            except ValueError:
                continue
            for out in _parse(agent_id, event, state):
                yield out
            if state.get("broke_out"):
                raise AgentError(f"{spec['label']} used one of its own tools ({state['broke_out']}), which Ask doesn't "
                                 "allow, so it was stopped. Update it and try again, or choose another AI for Ask.")
        await asyncio.get_running_loop().run_in_executor(None, proc.wait)
        if state.get("answer") and not state.get("error"):
            yield {"type": "answer", "text": state["answer"].strip()}
            return
        detail = state.get("error") or " ".join(state.get("notices", [])) or "".join(stderr_tail[-8:]).strip()
        raise AgentError(_signin_error(agent_id, detail) or
                         f"{spec['label']} stopped without an answer{f': {detail[:400]}' if detail else '.'}")
    finally:
        # In a thread, which finishes even if this is stopped again while it waits.
        await asyncio.to_thread(_finish, agent_id, proc, work, state.get("conversation"))
