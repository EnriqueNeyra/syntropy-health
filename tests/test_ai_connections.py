"""Local models, other OpenAI-compatible services, models without tools, agents on this computer and MCP last calls."""

import asyncio
import base64
import json
import os
import stat
import sys
import textwrap
import time

import httpx
import pytest

from app.services import ai, ai_agents, ai_local
from tests.test_ai_providers import LoopTurns
from tests.test_assistant import _events, fake_model  # noqa: F401 - fixture
from tests import pauses


def test_addresses_are_tidied_and_classified():
    assert ai_local.normalize_base_url("studio.local:11434") == "http://studio.local:11434/v1"
    assert ai_local.normalize_base_url("http://192.168.1.20:1234/v1/chat/completions") == "http://192.168.1.20:1234/v1"
    assert ai_local.normalize_base_url("https://api.groq.com/openai/v1/") == "https://api.groq.com/openai/v1"
    with pytest.raises(ValueError):
        ai_local.normalize_base_url("")
    for private in ("localhost", "127.0.0.1", "192.168.1.20", "10.0.0.5", "100.101.102.103", "studio.local", "nas",
                    "host.docker.internal", "my-mac.tail1234.ts.net"):
        assert ai_local.is_private_host(private), private
    assert not ai_local.is_private_host("8.8.8.8")
    assert not ai_local.is_private_host("[2001:4860:4860::8888]") and ai_local.is_private_host("[::1]")
    assert ai_local.describe_address("http://8.8.8.8:11434/v1")["needs_confirmation"]
    assert not ai_local.describe_address("https://8.8.8.8/v1")["needs_confirmation"]


def test_local_model_without_a_key(client, fake_model, only_an_address):
    calls, script = fake_model
    r = client.put("/api/ai/config", json={"provider": "local", "base_url": "localhost:11434", "model": "qwen3:8b",
                                           "label": "Ollama"}).json()
    assert r["configured"] and r["label"] == "Ollama" and r["base_url"] == "http://localhost:11434/v1"
    assert r["kind"] == "local" and r["address"] == {"home": True, "private": False}       # private once it has said it runs there
    script.append({"choices": [{"message": {"content": "Hello from a local model."}}]})
    client.put("/api/ai/config", json={"provider": "local", "model": "qwen3:8b"})    # address kept
    events = _events(client.post("/api/ai/chat", json={"messages": [{"role": "user", "content": "Hi"}]}))
    assert events[-2]["text"] == "Hello from a local model." and client.get("/api/ai/config").json()["address"]["private"]
    assert calls[-1]["url"] == "http://localhost:11434/v1/chat/completions" and "authorization" not in calls[-1]["headers"]
    assert [m["id"] for m in client.post("/api/ai/models", json={"provider": "local"}).json()["models"]] == ["model-a", "model-b"]


def test_plain_http_to_the_internet_needs_confirmation(client, monkeypatch):
    monkeypatch.setattr(ai_local.socket, "getaddrinfo", lambda host, port: [(2, 1, 6, "", ("104.18.2.161", 0))])    # a public name
    body = {"provider": "custom", "base_url": "http://8.8.8.8:8000/v1", "model": "m"}
    r = client.put("/api/ai/config", json=body)
    assert r.status_code == 400 and "unencrypted" in r.json()["detail"]
    assert client.put("/api/ai/config", json={**body, "allow_public_http": True}).status_code == 200
    r = client.put("/api/ai/config", json={"provider": "custom", "base_url": "https://api.groq.com/openai/v1", "model": "m",
                                           "label": "Groq", "api_key": "gsk-test"}).json()
    assert r["configured"] and r["label"] == "Groq" and not r["address"]["private"]


def test_model_without_tools_answers_from_a_snapshot(client, monkeypatch, only_an_address):
    requests = []

    async def says_nothing(base_url, model, key=None):
        return {"tokens": ai_local.DEFAULT_CONTEXT_TOKENS, "server": None, "measured": False}
    monkeypatch.setattr(ai_local, "make_room", says_nothing)

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        requests.append(body)
        if body.get("tools"):
            return httpx.Response(400, json={"error": {"message": "gemma3:4b does not support tools"}})
        return httpx.Response(200, json={"choices": [{"message": {"content": "Your recent labs look fine."}}]})

    monkeypatch.setattr(ai, "_client", lambda: httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    client.post("/api/connections/wearable", json={"provider": "oura", "mode": "simulated"})
    client.put("/api/ai/config", json={"provider": "custom", "base_url": "http://192.168.1.9:1234", "model": "gemma3:4b"})
    events = _events(client.post("/api/ai/chat", json={"messages": [{"role": "user", "content": "How are my labs?"}]}))
    assert [e["type"] for e in events] == ["note", "tool", "answer", "done"]
    assert events[-1]["mode"] == "snapshot" and events[2]["text"] == "Your recent labs look fine."
    system = requests[-1]["messages"][0]["content"]
    assert "Health data snapshot" in system and "wearables_latest_and_7_30_day_averages" in system and "tools" not in requests[-1]
    assert client.get("/api/ai/config").json()["tools"] is False
    requests.clear()
    _events(client.post("/api/ai/chat", json={"messages": [{"role": "user", "content": "And sleep?"}]}))
    assert len(requests) == 1        # remembered: straight to the snapshot


def test_snapshot_fits_the_budget(client):
    client.post("/api/connections/wearable", json={"provider": "oura", "mode": "simulated"})
    profile = client.get("/api/profiles").json()["profiles"][0]["id"]
    big = ai.summary_context(profile, 80_000)
    small = ai.summary_context(profile, 1500)
    assert len(small) <= 1600 and len(small) < len(big) and small.startswith("person:")
    assert "not_included_for_space" in small


# ---------------------------------------------------------------------------
# Agents on this computer, with stand-ins for the real tools
# ---------------------------------------------------------------------------

FAKE_CLAUDE = """
import json, subprocess, sys, os
args = sys.argv[1:]
if args[:1] == ["--version"]:
    print("2.9.0 (Claude Code)"); sys.exit(0)
if args[:2] == ["auth", "status"]:
    print(json.dumps({"loggedIn": True})); sys.exit(0)
if args[:1] == ["--help"]:
    print("--tools --permission-mode dontAsk --no-session-persistence " + os.environ.get("FAKE_HELP", "--system-prompt-file")); sys.exit(0)
prompt = sys.stdin.read()
instructions = args[args.index("--system-prompt-file") + 1] if "--system-prompt-file" in args else None
json.dump({"args": args, "prompt": prompt, "cwd": os.getcwd(), "files": sorted(os.listdir(".")),
           "mcp": json.load(open(args[args.index("--mcp-config") + 1])),
           "instructions": open(instructions).read() if instructions else None}, open(os.environ["FAKE_LOG"], "w"))
if os.environ.get("FAKE_ERROR"):
    print(json.dumps({"type": "result", "subtype": "success", "is_error": True, "result": os.environ["FAKE_ERROR"]}))
    sys.exit(1)
if os.environ.get("FAKE_ANSWER"):
    print(json.dumps({"type": "result", "subtype": "success", "is_error": False, "result": os.environ["FAKE_ANSWER"]})); sys.exit(0)
for line in json.loads(os.environ.get("FAKE_LINES", "[]")):
    print(json.dumps(line), flush=True)
config = json.load(open(args[args.index("--mcp-config") + 1]))["mcpServers"]["syntropy"]
# Talk to Syntropy's MCP server the way the real tool would, and ask for another person's records.
server = subprocess.Popen([config["command"], *config["args"]], env={**os.environ, **config["env"]},
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
out, _ = server.communicate(json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {
    "name": "list_profiles", "arguments": {}}}) + "\\n", timeout=60)
people = json.loads(json.loads(out)["result"]["content"][0]["text"])["people"]
print(json.dumps({"type": "system", "subtype": "init"}))
print(json.dumps({"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "mcp__syntropy__list_profiles", "input": {}}]}}))
print(json.dumps({"type": "result", "subtype": "success", "is_error": False, "result": "People: " + ", ".join(p["name"] for p in people)}))
"""

FAKE_CODEX = """
import json, sys, os
args = sys.argv[1:]
if args[:1] == ["--version"]:
    print("codex-cli 0.130.0"); sys.exit(0)
if args[:2] == ["login", "status"]:
    print("Not logged in"); sys.exit(1)
if "--help" in args:
    print("--ephemeral --ignore-user-config"); sys.exit(0)
json.dump({"args": args, "prompt": sys.stdin.read()}, open(os.environ["FAKE_LOG"], "w"))
print(json.dumps({"type": "thread.started", "thread_id": "t"}))
for line in json.loads(os.environ.get("FAKE_LINES", "[]")):
    print(json.dumps(line), flush=True)
if os.environ.get("FAKE_ANSWER"):
    print(json.dumps({"type": "item.completed", "item": {"type": "agent_message", "text": os.environ["FAKE_ANSWER"]}})); sys.exit(0)
print(json.dumps({"type": "turn.failed", "error": {"message": "401 Unauthorized: please log in"}}))
"""


@pytest.fixture
def fake_tools(tmp_path, monkeypatch):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for name, body in (("claude", FAKE_CLAUDE), ("codex", FAKE_CODEX)):
        path = bin_dir / name
        path.write_text(f"#!{sys.executable}\n{textwrap.dedent(body)}")
        path.chmod(path.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setattr(ai_agents, "_search_dirs", lambda: [str(bin_dir)])
    monkeypatch.setattr(ai_agents, "_detected", (0.0, []))
    log = tmp_path / "fake.json"
    monkeypatch.setenv("FAKE_LOG", str(log))
    monkeypatch.setenv("WHOOP_CLIENT_SECRET", "must-not-leak")
    return log


@pytest.mark.skipif(sys.platform == "win32", reason="the stand-in tools are shell scripts")
def test_agents_are_detected(client, fake_tools):
    agents = {a["id"]: a for a in client.get("/api/ai/agents").json()["agents"]}
    assert agents["claude"]["installed"] and agents["claude"]["signed_in"] is True and agents["claude"]["version"] == "2.9.0"
    assert agents["codex"]["installed"] and agents["codex"]["signed_in"] is False
    assert not agents["antigravity"]["installed"] and agents["antigravity"]["label"] == "Antigravity CLI"
    # Every model Claude Code has a name for, Fable included.
    assert [m["id"] for m in agents["claude"]["models"]] == ["fable", "opus", "sonnet", "haiku"]
    assert agents["claude"]["models"][0] == {"id": "fable", "name": "Fable"}


@pytest.mark.skipif(sys.platform == "win32", reason="the stand-in tools are shell scripts")
def test_claude_code_answers_with_only_syntropy_tools(client, fake_tools):
    client.post("/api/profiles", json={"name": "Sam", "relationship": "child"})
    assert client.put("/api/ai/config", json={"provider": "agent", "agent": "claude", "acknowledged": True}).json()["configured"]
    cfg = client.get("/api/ai/config").json()
    assert cfg["kind"] == "agent" and cfg["label"] == "Claude Code"
    events = _events(client.post("/api/ai/chat", json={"messages": [
        {"role": "user", "content": "Hi"}, {"role": "assistant", "content": "Hello!"}, {"role": "user", "content": "Who's here?"}]}))
    assert [e["type"] for e in events] == ["tool", "answer", "done"]
    assert events[1]["text"] == "People: Alex"          # the MCP server was limited to the person being viewed
    assert events[-1]["mode"] == "agent"
    run = json.loads(fake_tools.read_text())
    args = run["args"]
    assert args[args.index("--tools") + 1] == "" and args[args.index("--allowedTools") + 1] == "mcp__syntropy"
    assert "--strict-mcp-config" in args and args[args.index("--permission-mode") + 1] == "dontAsk"
    assert "Alex" in run["instructions"] and "Alex" not in json.dumps(args)
    assert "Who's here?" in run["prompt"] and "Hello!" in run["prompt"]
    assert run["files"] == ["instructions.txt", "mcp.json"] and "syntropy-agent-" in run["cwd"]
    config = json.loads(json.dumps(args))
    assert "must-not-leak" not in json.dumps(config)
    log = client.get("/api/audit").json()["events"]
    assert any(e["actor"].startswith("agent:claude") and e["action"] == "mcp.list_profiles" for e in log)
    assert any(e["action"] == "ai.chat" and "agent:claude" in (e["detail"] or "") for e in log)


@pytest.mark.skipif(sys.platform == "win32", reason="the stand-in tools are shell scripts")
def test_a_claude_code_without_a_prompt_file_gets_the_instructions_with_the_question(client, fake_tools, monkeypatch):
    monkeypatch.setenv("FAKE_HELP", "")
    monkeypatch.setattr(ai_agents, "_help_cache", {})
    client.put("/api/ai/config", json={"provider": "agent", "agent": "claude", "acknowledged": True})
    _events(client.post("/api/ai/chat", json={"messages": [{"role": "user", "content": "Hi"}]}))
    run = json.loads(fake_tools.read_text())
    assert "Alex" in run["prompt"] and "Alex" not in json.dumps(run["args"])


@pytest.mark.skipif(sys.platform == "win32", reason="the stand-in tools are shell scripts")
def test_a_claude_code_whose_sign_in_ran_out_says_how_to_sign_in_again(client, fake_tools, monkeypatch):
    # What Claude Code 2.1 answers once its sign-in has expired and can't be renewed.
    monkeypatch.setenv("FAKE_ERROR", "Failed to authenticate: OAuth session expired and could not be refreshed")
    client.put("/api/ai/config", json={"provider": "agent", "agent": "claude", "acknowledged": True})
    events = _events(client.post("/api/ai/chat", json={"messages": [{"role": "user", "content": "Hi"}]}))
    assert events[0]["type"] == "error" and "isn't signed in" in events[0]["message"]
    assert "claude auth login" in events[0]["message"]


@pytest.mark.skipif(sys.platform == "win32", reason="the stand-in tools are shell scripts")
def test_an_antigravity_cli_that_cant_be_limited_doesnt_run(client, fake_tools, tmp_path, monkeypatch):
    path = tmp_path / "bin" / "agy"
    path.write_text(f"#!{sys.executable}\nimport os, sys\nif '--help' in sys.argv: print('--output-format'); sys.exit(0)\nopen(os.environ['FAKE_LOG'], 'w').write('ran')\n")
    path.chmod(path.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setattr(ai_agents, "_help_cache", {})
    client.put("/api/ai/config", json={"provider": "agent", "agent": "antigravity", "acknowledged": True})
    events = _events(client.post("/api/ai/chat", json={"messages": [{"role": "user", "content": "Hi"}]}))
    assert events[0]["type"] == "error" and "can't be limited" in events[0]["message"] and not fake_tools.exists()


def test_an_antigravity_cli_that_skips_the_hook_on_windows_doesnt_run():
    """Before 1.5.8, on Windows, a hook command with quotes in it was skipped and its tools went ahead."""
    assert not ai_agents._runs_quoted_hooks("1.5.7", "win32") and not ai_agents._runs_quoted_hooks("agy 1.4.30\n", "win32")
    assert not ai_agents._runs_quoted_hooks("", "win32")            # a version it won't give is one that isn't known to
    assert ai_agents._runs_quoted_hooks("1.5.8", "win32") and ai_agents._runs_quoted_hooks("1.10.0", "win32")
    assert ai_agents._runs_quoted_hooks("1.5.7", "darwin") and ai_agents._runs_quoted_hooks("", "linux")


@pytest.mark.skipif(sys.platform == "win32", reason="the stand-in tools are shell scripts")
def test_codex_runs_read_only_and_explains_sign_in(client, fake_tools):
    client.put("/api/ai/config", json={"provider": "agent", "agent": "codex", "model": "gpt-5-codex", "acknowledged": True})
    events = _events(client.post("/api/ai/chat", json={"messages": [{"role": "user", "content": "Hi"}]}))
    assert events[0]["type"] == "error" and "isn't signed in" in events[0]["message"] and "codex login" in events[0]["message"]
    args = json.loads(fake_tools.read_text())["args"]
    assert args[:2] == ["exec", "--json"] and args[args.index("--sandbox") + 1] == "read-only" and args[-1] == "-"
    overrides = [args[i + 1] for i, a in enumerate(args) if a == "-c"]
    assert "features.shell_tool=false" in overrides and 'web_search="disabled"' in overrides
    assert 'mcp_servers.syntropy.default_tools_approval_mode="approve"' in overrides
    # Codex's other own tools are off too: an image file, helper agents, the account's connected apps, a browser.
    assert {"features.view_image=false", "features.multi_agent=false", "features.apps=false", "features.browser_use=false"} <= set(overrides)
    assert any(o.startswith("mcp_servers.syntropy.env={") and "SYNTROPY_MCP_PROFILE" in o for o in overrides)
    assert "--ignore-user-config" in args and args[args.index("--model") + 1] == "gpt-5-codex"


def _claude_asks(name, id="t1"):
    return {"type": "assistant", "message": {"content": [{"type": "tool_use", "id": id, "name": name, "input": {"query": "made up"}}]}}


def _claude_told(is_error=False, id="t1"):
    return {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": id, "content": "x", **({"is_error": True} if is_error else {})}]}}


def _claude_has(*tools):
    return {"type": "system", "subtype": "init", "tools": ["mcp__syntropy__list_profiles", *tools]}


def _codex_item(kind, status=None, line="item.completed", **more):
    return {"type": line, "item": {"id": "item_1", "type": kind, **({"status": status} if status else {}), **more}}


# What each prints when it uses a tool of its own: Claude Code one it says it has, or one that gave it an answer; Codex a command
# or a search as it starts, helpers, a changed file, or another MCP server's tool.
USED = [("claude", [_claude_has("WebSearch"), _claude_asks("WebSearch")], "WebSearch"),
        ("claude", [_claude_has(), _claude_asks("Bash"), _claude_told()], "Bash"),
        ("claude", [_claude_asks("mcp__notion__search"), _claude_told()], "mcp__notion__search"),
        ("codex", [_codex_item("web_search", line="item.started", query="made up")], "web_search"),
        ("codex", [_codex_item("command_execution", "in_progress", line="item.started", command="ls")], "command_execution"),
        ("codex", [_codex_item("collab_tool_call", "in_progress", line="item.started")], "collab_tool_call"),
        ("codex", [_codex_item("file_change", "completed")], "file_change"),
        ("codex", [_codex_item("mcp_tool_call", "completed", server="notion", tool="search")], "notion search")]
# And what isn't that: being refused one, finding Syntropy's own tools, and keeping a list.
NOT_USED = [("claude", [_claude_has("EndConversation"), _claude_asks("Bash"), _claude_told(is_error=True)]),
            ("claude", [_claude_has("ToolSearch", "WebSearch"), _claude_asks("ToolSearch"), _claude_told()]),
            ("claude", [_claude_has("TodoWrite"), _claude_asks("TodoWrite"), _claude_told()]),
            ("claude", [_claude_has("WebSearch"), {"type": "system", "subtype": "permission_denied", "tool_name": "WebSearch", "message": "A rule says no."}]),
            ("codex", [_codex_item("tool_call", line="item.started", tool="shell"), _codex_item("tool_call", tool="shell")]),
            ("codex", [_codex_item("command_execution", "declined", command="ls"), _codex_item("file_change", "failed")]),
            ("codex", [_codex_item("mcp_tool_call", "completed", server="codex", tool="list_mcp_resources"), _codex_item("todo_list"),
                       _codex_item("mcp_tool_call", "failed", server="notion", tool="search")])]


def _asked_with(client, monkeypatch, agent, lines):
    monkeypatch.setenv("FAKE_LINES", json.dumps(lines))
    if agent == "codex":
        monkeypatch.setenv("FAKE_ANSWER", "Fine.")
    monkeypatch.setattr(ai_agents, "available", lambda agent_id: True)      # the stand-in for Codex says it's signed out
    client.put("/api/ai/config", json={"provider": "agent", "agent": agent, "acknowledged": True})
    return _events(client.post("/api/ai/chat", json={"messages": [{"role": "user", "content": "Who's here?"}]}))


@pytest.mark.skipif(sys.platform == "win32", reason="the stand-in tools are shell scripts")
@pytest.mark.parametrize("agent,lines,used", USED)
def test_an_agent_that_used_a_tool_of_its_own_is_stopped(client, fake_tools, monkeypatch, agent, lines, used):
    events = _asked_with(client, monkeypatch, agent, lines)
    error = next(e for e in events if e["type"] == "error")["message"]
    assert f"one of its own tools ({used})" in error and ai_agents.AGENTS[agent]["label"] in error
    assert not any(e["type"] in ("answer", "tool") for e in events)     # nor is it shown as a lookup in the records


@pytest.mark.skipif(sys.platform == "win32", reason="the stand-in tools are shell scripts")
@pytest.mark.parametrize("agent,lines", NOT_USED)
def test_an_agent_refused_a_tool_of_its_own_still_answers(client, fake_tools, monkeypatch, agent, lines):
    events = _asked_with(client, monkeypatch, agent, lines)
    assert events[-1]["type"] == "done" and next(e for e in events if e["type"] == "answer")["text"] == ("Fine." if agent == "codex" else "People: Alex")
    assert [e["name"] for e in events if e["type"] == "tool"] == (["list_profiles"] if agent == "claude" else [])


# Reading a lab report: the app is handed the pages with its question, and has no tools at all, the records' included.
REPORT_ANSWER = '{"collected": "2026-09-12", "results": [{"page": 1, "test": "Glucose", "value": 92, "unit": "mg/dL"}]}'
SCAN = [{"number": 1, "text": "Glucose   92   mg/dL", "scan": True, "picture": b"\xff\xd8 a page"}]


def _reads_a_report(client, monkeypatch, agent, **more):
    monkeypatch.setenv("FAKE_ANSWER", REPORT_ANSWER)
    monkeypatch.setattr(ai_agents, "_help_cache", {})
    assert client.put("/api/ai/config", json={"provider": "agent", "agent": agent, "acknowledged": True, **more}).json()["configured"]
    me = client.get("/api/status").json()["account"]["profile_id"]
    out = asyncio.run(ai.extract_lab_results(SCAN, me))
    assert out["collected"] == "2026-09-12" and [(r["test"], r["value"], r["unit"], r["page"]) for r in out["results"]] == [("Glucose", 92, "mg/dL", 1)]
    return out


@pytest.mark.skipif(sys.platform == "win32", reason="the stand-in tools are shell scripts")
def test_claude_code_reads_a_report_from_its_picture_with_no_tools_at_all(client, fake_tools, monkeypatch):
    monkeypatch.setenv("FAKE_HELP", "--system-prompt-file --input-format")
    _reads_a_report(client, monkeypatch, "claude")
    run = json.loads(fake_tools.read_text())
    args = run["args"]
    # No MCP server, Syntropy's included, and none of its own tools: what a report says can't make it look anything up.
    assert run["mcp"] == {"mcpServers": {}} and "--allowedTools" not in args and args[args.index("--tools") + 1] == ""
    assert "--strict-mcp-config" in args and args[args.index("--permission-mode") + 1] == "dontAsk" and "--no-session-persistence" in args
    assert args[args.index("--input-format") + 1] == "stream-json"
    # The page's picture comes with the question, on standard input: there's no file for it to open.
    sent = json.loads(run["prompt"])
    picture, question = sent["message"]["content"]
    assert sent["type"] == "user" and picture == {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": base64.b64encode(b"\xff\xd8 a page").decode()}}
    assert "Glucose   92   mg/dL" in question["text"] and "Extract every lab test result" in question["text"]
    assert run["files"] == ["instructions.txt", "mcp.json"] and "You have no tools" in run["instructions"]
    # Nobody is named: it isn't told whose report it is.
    assert "Alex" not in run["instructions"] and "Alex" not in run["prompt"]
    assert not any(e["actor"].startswith("agent:") for e in client.get("/api/audit").json()["events"])


@pytest.mark.skipif(sys.platform == "win32", reason="the stand-in tools are shell scripts")
def test_a_claude_code_too_old_to_be_given_a_picture_says_so(client, fake_tools, monkeypatch):
    monkeypatch.setenv("FAKE_ANSWER", REPORT_ANSWER)
    monkeypatch.setattr(ai_agents, "_help_cache", {})
    client.put("/api/ai/config", json={"provider": "agent", "agent": "claude", "acknowledged": True})
    me = client.get("/api/status").json()["account"]["profile_id"]
    with pytest.raises(ai.AIError, match="claude update"):
        asyncio.run(ai.extract_lab_results(SCAN, me))
    assert not fake_tools.exists()


@pytest.mark.skipif(sys.platform == "win32", reason="the stand-in tools are shell scripts")
def test_codex_reads_a_report_from_its_text_with_no_tools_at_all(client, fake_tools, monkeypatch):
    _reads_a_report(client, monkeypatch, "codex", model="gpt-5-codex")
    run = json.loads(fake_tools.read_text())
    overrides = [run["args"][i + 1] for i, a in enumerate(run["args"]) if a == "-c"]
    assert not any(o.startswith("mcp_servers") for o in overrides)
    assert {"features.shell_tool=false", "features.view_image=false", 'web_search="disabled"'} <= set(overrides)
    assert "Glucose   92   mg/dL" in run["prompt"] and "You have no tools" in run["prompt"] and "Alex" not in run["prompt"]


@pytest.mark.skipif(sys.platform == "win32", reason="the stand-in tools are shell scripts")
def test_antigravity_cli_reads_a_report_from_its_text_with_no_tools_at_all(client, fake_agy, fake_tools, monkeypatch):
    _reads_a_report(client, monkeypatch, "antigravity")
    run = json.loads(fake_tools.read_text())
    assert run["mcp"] == {"mcpServers": {}} and run["settings"]["permissions"]["allow"] == []
    assert "command(*)" in run["settings"]["permissions"]["deny"] and all(run["refuses"][name] for name in ("search_web", "call_mcp_tool", "run_command", "mcp_notion_search"))
    assert "Glucose   92   mg/dL" in run["sent"]["message"]["content"] and "Alex" not in run["sent"]["message"]["content"]
    # Nothing of the report stays in what Antigravity CLI saves.
    assert _kept(fake_agy) == {place: [OWN] for place in ("index", "brain", "conversations", "summaries", "listed", "last")}


def test_agents_need_a_known_agent(client):
    assert client.put("/api/ai/config", json={"provider": "agent", "agent": "hal"}).status_code == 400


def test_mcp_tokens_remember_their_last_call(client):
    token = client.post("/api/agents/tokens", json={"name": "Cursor"}).json()
    headers = {"Authorization": f"Bearer {token['token']}"}
    client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                              "params": {"name": "get_health_summary", "arguments": {}}}, headers=headers)
    [listed] = client.get("/api/agents/tokens").json()["tokens"]
    assert listed["last_call"] == "get_health_summary" and listed["last_call_at"]


@pytest.mark.skipif(sys.platform == "win32", reason="the stand-in tools are shell scripts")
def test_starting_an_agent_doesnt_hold_up_the_server(client, fake_tools, monkeypatch):
    help_text = "--tools --permission-mode dontAsk --no-session-persistence --system-prompt-file"
    loop = LoopTurns()
    monkeypatch.setattr(ai_agents, "_help", lambda binary, *sub: (loop(), help_text)[1])   # a slow --help
    me = client.get("/api/status").json()["account"]["profile_id"]

    async def ask():
        return [e async for e in ai_agents.run("claude", me, "Instructions", [{"role": "user", "content": "Hi"}])]
    events = loop.run(ask)
    assert loop.turned and all(loop.turned), "the event loop was held up"
    assert events[-1] == {"type": "answer", "text": "People: Alex"}


# What Antigravity CLI 1.5 saves of a conversation, under ~/.gemini/antigravity-cli: the conversation and its transcript
# by id, a line in an index, an entry in a summaries file and in two lists in cache/.
FAKE_AGY = """
import json, os, re, sqlite3, sys, time
args = sys.argv[1:]
if "--help" in args:
    print("--input-format --output-format --settings --print-timeout --model"); sys.exit(0)
if args[:1] == ["--version"]:
    print("1.5.25"); sys.exit(0)
if args[:1] == ["models"]:
    print("Fetching available models...")
    print("gemini-4-neon-high\\tGemini 4 Neon (High)")
    print("claude-opus-5-5-high\\tClaude Opus 5.5 (High)"); sys.exit(0)
here, cid = os.getcwd(), "11111111-2222-3333-4444-555555555555"
sent = json.loads(sys.stdin.read())
hook = json.load(open(".agents/hooks.json"))["syntropy-only"]["PreToolUse"][0]
json.dump({"args": args, "cwd": here, "sent": sent, "files": sorted(os.listdir(".") + os.listdir(".agents")),
           "mcp": json.load(open(".agents/mcp_config.json")), "settings": json.load(open(args[args.index("--settings") + 1])),
           "refuses": {name: bool(re.match(hook["matcher"], name)) for name in
                       ("search_web", "call_mcp_tool", "run_command", "invoke_subagent", "mcp_notion_search", "mcp_syntropy_get_lab_trend")},
           "hook": hook["hooks"][0]["command"], "refusal": json.load(open("refused.json"))}, open(os.environ["FAKE_LOG"], "w"))
base = os.path.join(os.environ["HOME"], ".gemini", "antigravity-cli")
os.makedirs(os.path.join(base, "brain", cid, ".system_generated", "logs"))
open(os.path.join(base, "brain", cid, ".system_generated", "logs", "transcript.jsonl"), "w").write('{"content": "What is my A1c?"}')
open(os.path.join(base, "conversations", cid + ".db"), "w").write("What is my A1c?")
db = sqlite3.connect(os.path.join(base, "conversation_summaries.db"))
db.execute("INSERT INTO conversation_summaries VALUES (?, ?, ?)", (cid, "What is my A1c?", json.dumps(["file://" + here])))
db.commit()
entry = b"\\n$" + cid.encode() + b"\\x12\\x0fWhat is my A1c?"
open(os.path.join(base, "jetbox_summaries_proto.pb"), "ab").write(b"\\n" + bytes([len(entry)]) + entry)
for name, change in (("conversation_metadata.json", lambda d: d["conversations"].update({cid: {"summary": {"Preview": "What is my A1c?"}}})),
                     ("last_conversations.json", lambda d: d.update({here: cid}))):
    path = os.path.join(base, "cache", name)
    data = json.load(open(path)); change(data); json.dump(data, open(path, "w"))
if os.environ.get("FAKE_SLOW"):
    time.sleep(30)
def step(**fields):
    print(json.dumps({"event": "step_update", "step_update": {"conversation_id": cid, **fields}}), flush=True)
print(json.dumps({"event": "init", "conversation_id": cid, "init": {"cwd": here, "tools": []}}), flush=True)
if os.environ.get("FAKE_ANSWER"):
    print(json.dumps({"event": "result", "result": {"conversation_id": cid, "status": "SUCCESS", "response": os.environ["FAKE_ANSWER"]}})); sys.exit(0)
step(step_index=1, state="ACTIVE", step_type="agent_response", text_delta="Let me look.")
step(step_index=2, state="ACTIVE", step_type="tool", tool_name=os.environ.get("FAKE_TOOL", "mcp_syntropy_get_lab_trend"),
     tool_info={"name": os.environ.get("FAKE_TOOL", "mcp_syntropy_get_lab_trend"), "parameters": {"test": "A1c"}})
step(step_index=2, state="DONE", step_type="tool", tool_name=os.environ.get("FAKE_TOOL", "mcp_syntropy_get_lab_trend"))
step(step_index=3, state="ACTIVE", step_type="agent_response", text_delta="Your A1c ")
step(step_index=3, state="DONE", step_type="agent_response", text_delta="was 5.4.")
print(json.dumps({"event": "result", "result": {"conversation_id": cid, "status": "SUCCESS", "response": "Let me look.Your A1c was 5.4."}}))
"""

OWN = "99999999-8888-7777-6666-555555555555"       # the person's own conversation with Antigravity CLI
OLD = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"       # one Ask left behind before, in a folder that's gone


@pytest.fixture
def fake_agy(fake_tools, tmp_path, monkeypatch):
    import sqlite3
    path = tmp_path / "bin" / "agy"
    path.write_text(f"#!{sys.executable}\n{textwrap.dedent(FAKE_AGY)}")
    path.chmod(path.stat().st_mode | stat.S_IEXEC)
    home = tmp_path / "home"
    base = home / ".gemini" / "antigravity-cli"
    temp = os.path.realpath(ai_agents.tempfile.gettempdir())
    folders = {OWN: "/Users/me/garden", OLD: f"{temp}/syntropy-agent-old"}
    for sub in ("brain", "conversations", "cache"):
        (base / sub).mkdir(parents=True)
    db = sqlite3.connect(base / "conversation_summaries.db")
    db.execute("CREATE TABLE conversation_summaries (conversation_id TEXT PRIMARY KEY, preview TEXT, workspace_uris TEXT)")
    summaries = b""
    for cid, folder in folders.items():
        (base / "brain" / cid).mkdir()
        (base / "conversations" / f"{cid}.db").write_text("kept")
        db.execute("INSERT INTO conversation_summaries VALUES (?, ?, ?)", (cid, "Tomatoes", json.dumps([f"file://{folder}"])))
        entry = b"\n$" + cid.encode() + b"\x12\x08Tomatoes"
        summaries += b"\n" + bytes([len(entry)]) + entry
    db.commit()
    db.close()
    (base / "jetbox_summaries_proto.pb").write_bytes(summaries)
    (base / "cache/conversation_metadata.json").write_text(json.dumps({"conversations": {cid: {} for cid in folders}}))
    (base / "cache/last_conversations.json").write_text(json.dumps({folder: cid for cid, folder in folders.items()}))
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setattr(ai_agents, "_help_cache", {})
    return base


def _kept(base):
    """The conversations Antigravity CLI still has anything of, in each place it keeps them."""
    import sqlite3
    db = sqlite3.connect(base / "conversation_summaries.db")
    rows = sorted(r[0] for r in db.execute("SELECT conversation_id FROM conversation_summaries"))
    db.close()
    summaries = (base / "jetbox_summaries_proto.pb").read_bytes()
    return {"index": rows, "brain": sorted(p.name for p in (base / "brain").iterdir()),
            "conversations": sorted(p.stem for p in (base / "conversations").iterdir()),
            "summaries": sorted(i for i in (OWN, OLD, "11111111-2222-3333-4444-555555555555") if i.encode() in summaries),
            "listed": sorted(json.loads((base / "cache/conversation_metadata.json").read_text())["conversations"]),
            "last": sorted(json.loads((base / "cache/last_conversations.json").read_text()).values())}


@pytest.mark.skipif(sys.platform == "win32", reason="the stand-in tools are shell scripts")
def test_antigravity_cli_answers_with_only_syntropy_tools(client, fake_agy, fake_tools):
    agy = next(a for a in client.get("/api/ai/agents").json()["agents"] if a["id"] == "antigravity")
    # Its models are the ones the account lists, by name; that it lists any says it's signed in.
    assert agy["signed_in"] is True and agy["version"] == "1.5.25"
    assert agy["models"] == [{"id": "gemini-4-neon-high", "name": "Gemini 4 Neon (High)"}, {"id": "claude-opus-5-5-high", "name": "Claude Opus 5.5 (High)"}]
    cfg = client.put("/api/ai/config", json={"provider": "agent", "agent": "antigravity", "model": "gemini-4-neon-high", "acknowledged": True}).json()
    assert cfg["label"] == "Antigravity CLI" and cfg["model_name"] == "Gemini 4 Neon (High)"
    events = _events(client.post("/api/ai/chat", json={"messages": [{"role": "user", "content": "What is my A1c?"}]}))
    assert [e["type"] for e in events if e["type"] != "delta"] == ["tool", "reset", "answer", "done"]
    assert events[0]["type"] == "delta" and next(e for e in events if e["type"] == "tool")["name"] == "get_lab_trend"
    assert next(e for e in events if e["type"] == "answer")["text"] == "Your A1c was 5.4."      # the last message, not the aside before it
    assert events[-1]["by"] == "Gemini 4 Neon (High) · Antigravity CLI"
    run = json.loads(fake_tools.read_text())
    args = run["args"]
    # The question and the instructions, which name the person, come on standard input and never on the command line.
    assert args[:5] == ["--input-format", "stream-json", "--output-format", "stream-json", "-p="]
    assert args[args.index("--model") + 1] == "gemini-4-neon-high" and "Alex" not in json.dumps(args)
    assert run["sent"]["event"] == "user" and "What is my A1c?" in run["sent"]["message"]["content"] and "Alex" in run["sent"]["message"]["content"]
    # Syntropy's server is its only MCP server here, limited to one person, with every tool loaded by name.
    server = run["mcp"]["mcpServers"]["syntropy"]
    assert "SYNTROPY_MCP_PROFILE" in server["env"] and server["tools"]["get_lab_trend"] == {"eager": True}
    assert set(server["tools"]) == set(ai_agents.mcp_server.TOOLS)
    # A hook refuses every tool that isn't one of Syntropy's: its web search, shell, helpers, and other MCP servers.
    assert run["refuses"] == {"search_web": True, "call_mcp_tool": True, "run_command": True, "invoke_subagent": True,
                              "mcp_notion_search": True, "mcp_syntropy_get_lab_trend": False}
    assert run["refusal"]["decision"] == "deny" and "refused.json" in run["hook"]
    assert run["settings"]["permissions"]["allow"] == ["mcp(syntropy/*)"] and "command(*)" in run["settings"]["permissions"]["deny"]
    assert run["settings"]["agentMode"] == "" and "syntropy-agent-" in run["cwd"]


@pytest.mark.skipif(sys.platform == "win32", reason="the stand-in tools are shell scripts")
def test_antigravity_cli_keeps_nothing_of_a_question(client, fake_agy):
    client.put("/api/ai/config", json={"provider": "agent", "agent": "antigravity", "acknowledged": True})
    events = _events(client.post("/api/ai/chat", json={"messages": [{"role": "user", "content": "What is my A1c?"}]}))
    assert next(e for e in events if e["type"] == "answer")["text"] == "Your A1c was 5.4."
    # This question and the one left before are gone from everywhere it keeps them; the person's own conversation stays.
    assert _kept(fake_agy) == {place: [OWN] for place in ("index", "brain", "conversations", "summaries", "listed", "last")}
    assert not [p for p in fake_agy.rglob("*") if p.is_file() and b"A1c" in p.read_bytes()]


@pytest.mark.skipif(sys.platform == "win32", reason="the stand-in tools are shell scripts")
def test_antigravity_cli_keeps_nothing_of_a_question_that_ran_out_of_time(client, fake_agy, monkeypatch):
    monkeypatch.setenv("FAKE_SLOW", "1")
    monkeypatch.setattr(ai_agents, "RUN_TIMEOUT_S", 2)
    client.put("/api/ai/config", json={"provider": "agent", "agent": "antigravity", "acknowledged": True})
    started = time.monotonic()
    events = _events(client.post("/api/ai/chat", json={"messages": [{"role": "user", "content": "What is my A1c?"}]}))
    assert events[0]["type"] == "error" and "took longer" in events[0]["message"] and pauses.elapsed(started) < 15
    # It never said which conversation this was: it's found by the folder it was asked in.
    assert _kept(fake_agy)["index"] == [OWN] and _kept(fake_agy)["brain"] == [OWN]


@pytest.mark.skipif(sys.platform == "win32", reason="the stand-in tools are shell scripts")
def test_an_antigravity_cli_that_used_a_tool_of_its_own_is_stopped(client, fake_agy, monkeypatch):
    monkeypatch.setenv("FAKE_TOOL", "search_web")       # the hook wasn't in force
    client.put("/api/ai/config", json={"provider": "agent", "agent": "antigravity", "acknowledged": True})
    events = _events(client.post("/api/ai/chat", json={"messages": [{"role": "user", "content": "What is my A1c?"}]}))
    error = next(e for e in events if e["type"] == "error")
    assert "search_web" in error["message"] and "doesn't" in error["message"] and not any(e["type"] == "answer" for e in events)


def test_the_summaries_file_is_left_alone_when_it_isnt_what_it_was():
    entry = b"\n$" + OWN.encode() + b"\x12\x03abc"
    whole = b"\n" + bytes([len(entry)]) + entry
    assert ai_agents._without_entries(whole, {OWN}) == b"" and ai_agents._without_entries(whole, {OLD}) is None
    assert ai_agents._without_entries(b"\x12\x05hello", {OWN}) is None and ai_agents._without_entries(whole[:-2], {OWN}) is None


@pytest.mark.skipif(sys.platform == "win32", reason="the stand-in tools are shell scripts")
def test_claude_code_leaves_out_the_persons_own_instructions(client, fake_tools, monkeypatch):
    monkeypatch.setenv("FAKE_HELP", "--system-prompt-file --setting-sources")
    monkeypatch.setattr(ai_agents, "_help_cache", {})
    client.put("/api/ai/config", json={"provider": "agent", "agent": "claude", "acknowledged": True})
    _events(client.post("/api/ai/chat", json={"messages": [{"role": "user", "content": "Hi"}]}))
    args = json.loads(fake_tools.read_text())["args"]
    assert args[args.index("--setting-sources") + 1] == "project,local"     # not "user": no ~/.claude/CLAUDE.md


def test_antigravity_cli_says_it_sends_the_persons_own_instructions(client):
    agy = next(a for a in client.get("/api/ai/agents").json()["agents"] if a["id"] == "antigravity")
    assert "GEMINI.md" in agy["terms"] and "removes its own" in agy["terms"]


@pytest.mark.skipif(sys.platform == "win32", reason="the stand-in tools are shell scripts")
def test_only_an_owner_can_make_the_server_look_for_agents_again_and_not_over_and_over(raw_client, fake_tools, monkeypatch):
    from tests.test_access_matrix import _app_with_people
    owner, maria, _ = _app_with_people(raw_client)
    started = []
    real = ai_agents._run_quick
    monkeypatch.setattr(ai_agents, "_run_quick", lambda args, *rest, **kw: (started.append(args), real(args, *rest, **kw))[1])
    assert owner.get("/api/ai/agents").json()["agents"][0]["installed"]
    looked = len(started)
    assert looked
    for _ in range(3):
        maria.get("/api/ai/agents", params={"refresh": True})
        owner.get("/api/ai/agents", params={"refresh": True})        # just looked
    assert len(started) == looked
    now = time.time()
    monkeypatch.setattr(ai_agents.time, "time", lambda: now + ai_agents.REFRESH_MIN_S + 1)
    maria.get("/api/ai/agents", params={"refresh": True})
    assert len(started) == looked
    owner.get("/api/ai/agents", params={"refresh": True})
    assert len(started) == 2 * looked


@pytest.mark.skipif(sys.platform == "win32", reason="the stand-in tools are shell scripts")
def test_looking_for_agents_at_once_looks_once(fake_tools, monkeypatch):
    import threading
    started = []
    real = ai_agents._run_quick

    def slow(args, *rest, **kw):
        started.append(args)
        time.sleep(0.05)
        return real(args, *rest, **kw)
    monkeypatch.setattr(ai_agents, "_run_quick", slow)
    ai_agents.detect(True)
    once = len(started)
    monkeypatch.setattr(ai_agents, "_detected", (0.0, []))
    threads = [threading.Thread(target=ai_agents.detect, args=(True,)) for _ in range(5)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(started) == 2 * once



@pytest.mark.skipif(sys.platform == "win32", reason="the stand-in tools are shell scripts")
def test_what_was_found_is_shown_at_once_after_a_restart(client, fake_tools, monkeypatch):
    started = []
    real = ai_agents._run_quick
    monkeypatch.setattr(ai_agents, "_run_quick", lambda args, *rest, **kw: (started.append(args), real(args, *rest, **kw))[1])
    assert client.get("/api/ai/agents", params={"last": True}).json() == {"available": True, "agents": []}     # nobody has looked
    assert not started
    found = client.get("/api/ai/agents").json()
    looked = len(started)
    monkeypatch.setattr(ai_agents, "_detected", (0.0, []))                  # the app starts again
    assert client.get("/api/ai/agents", params={"last": True}).json() == found
    assert len(started) == looked                                          # and no tool was
    # One removed while the app was closed isn't shown as connected.
    real_find = ai_agents.find_binary
    monkeypatch.setattr(ai_agents, "_detected", (0.0, []))
    monkeypatch.setattr(ai_agents, "find_binary", lambda name: None if name == "claude" else real_find(name))
    claude = next(a for a in client.get("/api/ai/agents", params={"last": True}).json()["agents"] if a["id"] == "claude")
    assert not claude["installed"] and claude["signed_in"] is None and claude["version"] is None


def test_a_slow_ai_app_does_not_hold_up_the_others(client, monkeypatch):
    import threading
    together = threading.Barrier(2 * len(ai_agents.AGENTS), timeout=20)      # passes only when every question is out at once

    def ask(*_args, **_kw):
        together.wait()
        return 0, "1.2.3"
    monkeypatch.setattr(ai_agents, "_detected", (0.0, []))
    monkeypatch.setattr(ai_agents, "find_binary", lambda name: f"/somewhere/{name}")
    monkeypatch.setattr(ai_agents, "_run_quick", ask)
    assert [a["version"] for a in ai_agents.detect(True)["agents"]] == ["1.2.3"] * len(ai_agents.AGENTS)


def _mcp_people(isolated_data, *args, **env):
    """Whom the stdio MCP server lists, started with these arguments and environment: (0, names), or (exit code, error)."""
    import subprocess
    from tests.test_mcp_protocol import _WINDOWS_BASICS, _msg
    basics = {k: os.environ[k] for k in _WINDOWS_BASICS if k in os.environ} if sys.platform == "win32" else {}
    out = subprocess.run([sys.executable, "-m", "app.mcp_server", *args], capture_output=True, timeout=60,
                         input=json.dumps(_msg("tools/call", name="list_profiles", arguments={})).encode() + b"\n",
                         env={**basics, "SYNTROPY_DATA_DIR": str(isolated_data), "PATH": "/usr/bin:/bin",
                              "SYNTROPY_NO_DOTENV": "1", "SYNTROPY_KEY_STORE": "file", **env})
    if out.returncode:
        return out.returncode, out.stderr.decode()
    return 0, [p["name"] for p in json.loads(json.loads(out.stdout)["result"]["content"][0]["text"])["people"]]


def test_the_mcp_server_an_agent_uses_never_reads_everyone(client, isolated_data):
    sam = client.post("/api/profiles", json={"name": "Sam", "relationship": "child"}).json()["id"]
    alex = client.get("/api/status").json()["account"]["profile_id"]
    # Started for the assistant with the person lost: it doesn't start.
    code, said = _mcp_people(isolated_data, SYNTROPY_MCP_ACTOR="agent:claude:acc_1")
    assert code == 2 and "won't start" in said
    # Either the command line or the environment limits it; two that disagree don't start.
    assert _mcp_people(isolated_data, "--profile", sam, SYNTROPY_MCP_ACTOR="agent:claude") == (0, ["Sam"])
    assert _mcp_people(isolated_data, SYNTROPY_MCP_ACTOR="agent:claude", SYNTROPY_MCP_PROFILE=sam) == (0, ["Sam"])
    assert _mcp_people(isolated_data, "--profile", sam, SYNTROPY_MCP_ACTOR="agent:codex", SYNTROPY_MCP_PROFILE=alex)[0] == 2
    # An app set up for everyone, as the setup offers, still reads everyone.
    assert sorted(_mcp_people(isolated_data)[1]) == ["Alex", "Sam"]


@pytest.mark.skipif(sys.platform == "win32", reason="the stand-in tools are shell scripts")
def test_an_agents_mcp_server_is_told_who_on_its_command_line_too(client, fake_tools):
    me = client.get("/api/status").json()["account"]["profile_id"]
    client.put("/api/ai/config", json={"provider": "agent", "agent": "codex", "acknowledged": True})
    _events(client.post("/api/ai/chat", json={"messages": [{"role": "user", "content": "Hi"}]}))
    args = json.loads(fake_tools.read_text())["args"]
    server_args = next(args[i + 1] for i, a in enumerate(args) if a == "-c" and args[i + 1].startswith("mcp_servers.syntropy.args="))
    assert server_args.endswith(f'"--profile", "{me}"]')
    assert "--profile" not in ai_agents.mcp_server.stdio_command(me)["args"]       # an app's offered setup is unchanged
