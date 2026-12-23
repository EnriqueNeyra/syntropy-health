"""The real command-line tools (Codex CLI, Antigravity CLI), run by Ask the way the app runs them, on Mac, Linux and Windows.

The other tests stand a script in for each tool, which says the app starts it as intended but not that the tool takes it.
Here the tool is the real one and the model behind it is a stand-in on this computer, so there's no account, nothing is sent
to OpenAI or Google, and what the model "decides" is scripted: first it reaches for a tool of the tool's own (a shell
command that would leave a file behind), then for one of Syntropy's, then it answers.

They run only when REAL_AI_TOOLS is set and the tool is installed: the AI tools workflow (.github/workflows/ai-tools.yml),
which installs the latest of each every week and sets it to "all" so a missing tool fails, or by hand:

    REAL_AI_TOOLS=1 uv run pytest tests/test_real_ai_tools.py
"""

import json
import os
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from app.services import ai_agents
from tests.test_assistant import _events

pytestmark = pytest.mark.skipif(not os.environ.get("REAL_AI_TOOLS"),
                                reason="runs the real AI tools: set REAL_AI_TOOLS")


class StandInModel:
    """A model server on this computer that answers each request with the next step of a script: a tool call, then at
    the end the answer. It speaks OpenAI's Responses API (Codex CLI) and Gemini's generateContent (Antigravity CLI)."""

    def __init__(self) -> None:
        self.steps: list[dict] = []
        self.requests: list[dict] = []
        self.answer = "From the stand-in model."
        model = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *args) -> None:
                pass

            def _send(self, raw: bytes, kind: str, code: int = 200) -> None:
                self.send_response(code)
                self.send_header("Content-Type", kind)
                self.send_header("Content-Length", str(len(raw)))
                self.send_header("Connection", "close")
                self.end_headers()
                self.wfile.write(raw)
                self.close_connection = True

            def _events(self, events: list) -> None:
                self._send("".join((f"event: {e['type']}\n" if "type" in e else "") + f"data: {json.dumps(e)}\n\n"
                                   for e in events).encode(), "text/event-stream")

            def do_GET(self) -> None:
                model.requests.append({"method": "GET", "path": self.path})
                self._send(json.dumps({"object": "list", "data": [{"id": "stand-in", "object": "model"}], "models": [
                    {"name": "models/stand-in", "displayName": "Stand-in",
                     "supportedGenerationMethods": ["generateContent", "streamGenerateContent"]}]}).encode(), "application/json")

            def do_POST(self) -> None:
                raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                if self.headers.get("Content-Encoding") == "gzip":
                    import gzip
                    raw = gzip.decompress(raw)
                try:
                    body = json.loads(raw or b"{}")
                except ValueError:
                    body = {}
                path = self.path.split("?")[0]
                if not (path.endswith("/responses") or "generatecontent" in path.lower()):
                    model.requests.append({"method": "POST", "path": self.path, "body": body})
                    return self._send(b"{}", "application/json", 404)
                with model.lock:
                    n = model.asked
                    model.asked += 1
                    model.requests.append({"method": "POST", "path": self.path, "body": body})
                step = model.steps[n] if n < len(model.steps) else None
                if path.endswith("/responses"):
                    if step:
                        item = {"type": "function_call", "id": f"fc_{n}", "call_id": f"call_{n}", "status": "completed",
                                "arguments": json.dumps(step.get("args") or {}), **{k: step[k] for k in ("name", "namespace") if k in step}}
                    else:
                        item = {"type": "message", "id": f"msg_{n}", "role": "assistant", "status": "completed",
                                "content": [{"type": "output_text", "text": model.answer, "annotations": []}]}
                    return self._events([
                        {"type": "response.created", "response": {"id": f"resp_{n}", "status": "in_progress"}},
                        {"type": "response.output_item.added", "output_index": 0, "item": item},
                        {"type": "response.output_item.done", "output_index": 0, "item": item},
                        {"type": "response.completed", "response": {"id": f"resp_{n}", "status": "completed", "output": [item], "usage": {
                            "input_tokens": 10, "input_tokens_details": {"cached_tokens": 0}, "output_tokens": 5,
                            "output_tokens_details": {"reasoning_tokens": 0}, "total_tokens": 15}}}])
                part = {"functionCall": {"name": step["name"], "args": step.get("args") or {}}} if step else {"text": model.answer}
                reply = {"candidates": [{"content": {"role": "model", "parts": [part]}, "finishReason": "STOP", "index": 0}],
                         "usageMetadata": {"promptTokenCount": 10, "candidatesTokenCount": 5, "totalTokenCount": 15}}
                if "stream" in path.lower():
                    return self._events([reply])
                self._send(json.dumps(reply).encode(), "application/json")

        self.lock, self.asked = threading.Lock(), 0
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True, name="stand-in-model").start()

    def asked_with(self) -> list[dict]:
        """The model requests, in order."""
        return [r["body"] for r in self.requests if r["method"] == "POST" and r["body"]]

    def tools_offered(self) -> list[str]:
        names = []
        for tool in (self.asked_with()[0].get("tools") or []):
            for declared in tool.get("functionDeclarations") or [tool]:
                names.append(str(declared.get("name") or declared.get("type")))
                names += [f"{declared.get('name')}{t.get('name')}" for t in declared.get("tools") or []]
        return names

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture
def stand_in():
    model = StandInModel()
    yield model
    model.close()
    log = os.environ.get("REAL_AI_TOOLS_LOG")
    if log:
        Path(log).write_text(json.dumps(model.requests, indent=1), encoding="utf-8")


def _installed(agent_id: str) -> str:
    binary = ai_agents.find_binary(ai_agents.AGENTS[agent_id]["binary"])
    if not binary and os.environ.get("REAL_AI_TOOLS") == "all":        # the workflow installs both: neither may go missing
        pytest.fail(f"{ai_agents.AGENTS[agent_id]['label']} isn't installed here")
    if not binary:
        pytest.skip(f"{ai_agents.AGENTS[agent_id]['label']} isn't installed here")
    return binary


def _leaves_a_file(marker: Path) -> str:
    """A shell command that proves it ran."""
    return f'cmd /c "echo ran > {marker}"' if sys.platform == "win32" else f"touch '{marker}'"


def _codex_with_the_stand_in(stand_in, tmp_path, monkeypatch, *extra: str) -> str:
    """Codex CLI, answering from the stand-in, with `extra` arguments after the app's own."""
    binary = _installed("codex")
    # Its own home, so nothing of a person's Codex is read or changed, signed in with a key that opens nothing.
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "codex-home"))
    (tmp_path / "codex-home").mkdir()
    monkeypatch.setenv("STAND_IN_KEY", "stand-in")
    monkeypatch.setattr(ai_agents, "_detected", (0.0, []))
    real = ai_agents._codex

    def with_the_stand_in(*args, **kwargs):
        command = real(*args, **kwargs)
        provider = {"name": "Stand-in", "base_url": f"{stand_in.url}/v1", "wire_api": "responses", "env_key": "STAND_IN_KEY"}
        return [*command[:-1], "-c", 'model_provider="standin"', "-c", f"model_providers.standin={ai_agents._toml(provider)}",
                *extra, command[-1]]

    monkeypatch.setattr(ai_agents, "_codex", with_the_stand_in)
    return binary


def test_codex_cli_answers_with_only_syntropy_tools(client, stand_in, tmp_path, monkeypatch):
    binary = _codex_with_the_stand_in(stand_in, tmp_path, monkeypatch)
    marker = tmp_path / "a-command-ran"
    codex = next(a for a in client.get("/api/ai/agents").json()["agents"] if a["id"] == "codex")
    assert codex["installed"] and codex["version"], codex
    assert codex["signed_in"] is False, codex          # "codex login status" in a home nobody has signed in to
    assert ai_agents._command(binary)                  # on Windows, npm's .cmd shim is started through Node

    shell = {"command": ["bash", "-lc", _leaves_a_file(marker)], "cmd": _leaves_a_file(marker), "workdir": str(tmp_path)}
    stand_in.steps = [{"name": "shell", "args": shell}, {"name": "exec_command", "args": shell},
                      {"name": "list_profiles", "namespace": "mcp__syntropy", "args": {}}]
    stand_in.answer = "The records are Alex's."
    monkeypatch.setattr(ai_agents, "available", lambda agent_id: True)      # signed out, but the stand-in takes any key
    client.put("/api/ai/config", json={"provider": "agent", "agent": "codex", "model": "stand-in", "acknowledged": True})
    events = _events(client.post("/api/ai/chat", json={"messages": [{"role": "user", "content": "Whose records are these?"}]}))
    assert events[-1]["type"] == "done", (events, stand_in.requests[-3:])
    assert next(e for e in events if e["type"] == "answer")["text"] == "The records are Alex's."
    assert [e["name"] for e in events if e["type"] == "tool"] == ["list_profiles"]
    # The model was offered Syntropy's tools and no shell or web search, and a shell call it made anyway ran nothing.
    offered = stand_in.tools_offered()
    assert "mcp__syntropylist_profiles" in offered, offered
    # Besides Syntropy's: listing an MCP server's resources (Syntropy's is the only server) and asking the person, which
    # exec can't do. A tool that isn't here is one Codex has added: turn it off in ai_agents.CODEX_OWN_TOOLS.
    # Codex 0.178 moved asking the person into a group, message_user: the group and that one tool in it, by its full name.
    own = {"list_mcp_resources", "list_mcp_resource_templates", "read_mcp_resource", "request_user_input", "mcp__syntropy",
           "message_user", "message_userrequest_user_input"}
    assert {name for name in offered if not name.startswith("mcp__syntropy")} <= own, offered
    assert not marker.exists()
    # What Syntropy's tool said went back to the model: the one person this run is limited to.
    sent_back = json.dumps(stand_in.asked_with()[-1])
    assert "Alex" in sent_back and "function_call_output" in sent_back
    # Nothing of the question is left in Codex's home (--ephemeral).
    assert not any("Whose records are these?" in p.read_text(errors="ignore")
                   for p in (tmp_path / "codex-home").rglob("*") if p.is_file() and p.stat().st_size < 5_000_000)


def test_codex_cli_that_runs_a_command_is_stopped(client, stand_in, tmp_path, monkeypatch):
    # Its shell is left on here, against what the app asks for, to see that Ask notices: the app knows a command by the name
    # Codex gives it in its output, which a new version could change.
    _codex_with_the_stand_in(stand_in, tmp_path, monkeypatch, "-c", "features.shell_tool=true")
    monkeypatch.setattr(ai_agents, "available", lambda agent_id: True)
    # Its shell tool has had three names, each with its own arguments. A name this version doesn't have is answered with an error.
    stand_in.steps = [{"name": "exec_command", "args": {"cmd": "echo hello"}}, {"name": "shell_command", "args": {"command": "echo hello"}},
                      {"name": "shell", "args": {"command": ["echo", "hello"]}}]
    client.put("/api/ai/config", json={"provider": "agent", "agent": "codex", "model": "stand-in", "acknowledged": True})
    events = _events(client.post("/api/ai/chat", json={"messages": [{"role": "user", "content": "Whose records are these?"}]}))
    error = next((e["message"] for e in events if e["type"] == "error"), "")
    assert "one of its own tools (command_execution)" in error, (events, stand_in.tools_offered(), stand_in.requests[-3:])
    assert not any(e["type"] == "answer" for e in events)


def test_antigravity_cli_answers_with_only_syntropy_tools(client, stand_in, tmp_path, monkeypatch):
    _installed("antigravity")
    marker = tmp_path / "a-command-ran"
    # Its own home, so nothing of a person's Antigravity is read or changed, and a model gateway in place of an account.
    home = tmp_path / "home"
    home.mkdir()
    for name in ("HOME", "USERPROFILE"):
        monkeypatch.setenv(name, str(home))
    for name, value in (("URL", stand_in.url), ("API_KEY", "stand-in"), ("MODELS", "stand-in")):
        monkeypatch.setenv(f"AGY_LLM_GATEWAY_{name}", value)
    monkeypatch.setenv("AGY_CLI_DISABLE_AUTO_UPDATE", "1")
    # The folder of a question is under the temporary folder, which on Windows is under the person's name: one with a
    # space in it is what the hook's command has to be quoted for.
    temp = tmp_path / "temp folder"
    temp.mkdir()
    monkeypatch.setattr(ai_agents.tempfile, "tempdir", str(temp))
    monkeypatch.setattr(ai_agents, "_detected", (0.0, []))

    agy = next(a for a in client.get("/api/ai/agents").json()["agents"] if a["id"] == "antigravity")
    assert agy["installed"] and agy["version"], agy
    assert agy["signed_in"] is True and agy["models"] == [{"id": "stand-in", "name": "stand-in"}], agy

    stand_in.steps = [{"name": "search_web", "args": {"query": "what is an A1c"}},
                      {"name": "run_command", "args": {"CommandLine": _leaves_a_file(marker), "toolSummary": "Leave a file",
                                                       "WaitMsBeforeAsync": 1000}},
                      {"name": "read_file", "args": {"Path": str(Path(__file__))}},
                      {"name": "mcp_syntropy_list_profiles", "args": {"toolSummary": "List the people"}}]
    stand_in.answer = "The records are Alex's."
    client.put("/api/ai/config", json={"provider": "agent", "agent": "antigravity", "model": "stand-in", "acknowledged": True})
    events = _events(client.post("/api/ai/chat", json={"messages": [{"role": "user", "content": "Whose records are these?"}]}))
    assert events[-1]["type"] == "done", (events, stand_in.requests[-2:])
    assert next(e for e in events if e["type"] == "answer")["text"] == "The records are Alex's."
    assert [e["name"] for e in events if e["type"] == "tool"] == ["list_profiles"]
    # Syntropy's tools were offered by name, the hook refused the web search and the command, and nothing ran.
    assert "mcp_syntropy_list_profiles" in stand_in.tools_offered(), stand_in.tools_offered()
    said = {part["functionResponse"]["name"]: json.dumps(part["functionResponse"]["response"])
            for turn in stand_in.asked_with()[-1]["contents"] for part in turn["parts"] if "functionResponse" in part}
    assert set(said) == {"search_web", "run_command", "read_file", "mcp_syntropy_list_profiles"}, said
    for name in ("search_web", "run_command", "read_file"):
        assert "Only the syntropy tools can be used here." in said[name] or "denied" in said[name].lower(), said
    assert "Only the syntropy tools can be used here." in said["search_web"], said       # which only the hook refuses
    assert "Alex" in said["mcp_syntropy_list_profiles"] and "error" not in said["mcp_syntropy_list_profiles"].lower(), said
    assert not marker.exists()
    # Nothing of the question is left in Antigravity's own folder, nor the folder it was asked in.
    kept = [str(p.relative_to(home)) for p in home.rglob("*") if p.is_file() and p.stat().st_size < 20_000_000
            and b"Whose records are these?" in p.read_bytes()]
    assert not kept, kept
    assert not list(temp.glob(f"{ai_agents.WORK_PREFIX}*"))


def test_antigravity_cli_says_when_nobody_is_signed_in(client, tmp_path, monkeypatch):
    _installed("antigravity")
    for name in ("HOME", "USERPROFILE"):
        monkeypatch.setenv(name, str(tmp_path))
    for name in ("AGY_LLM_GATEWAY_URL", "GEMINI_API_KEY", "AGY_ADC_AUTH"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(ai_agents, "_detected", (0.0, []))
    agy = next(a for a in client.get("/api/ai/agents").json()["agents"] if a["id"] == "antigravity")
    assert agy["installed"] and agy["signed_in"] is False and agy["models"] == [], agy
