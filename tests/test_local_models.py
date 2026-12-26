"""Asking a model on the person's own computer: finding it, giving it room, and what it does badly. Against stand-ins that
behave as each server's documentation says (tests/local_ai.py)."""

from __future__ import annotations

import asyncio
import json
from urllib.parse import urlsplit

import httpx
import pytest

from app.core import data_fixes, settings
from app.core.db import db
from app.services import ai, ai_local
from tests.local_ai import LocalAI


def _events(resp):
    return [json.loads(line) for line in resp.text.splitlines() if line]


@pytest.fixture(autouse=True)
def nothing_known_of_any_server(monkeypatch):
    monkeypatch.setattr(ai_local, "_little_room", set())
    monkeypatch.setattr(ai_local, "_not_ollama", set())


@pytest.fixture
def server():
    made = []

    def start(kind="ollama", **kw):
        made.append(LocalAI(kind, **kw))
        return made[-1]
    yield start
    for s in made:
        s.close()


@pytest.fixture
def chart(client):
    client.post("/api/connections/wearable", json={"provider": "oura", "mode": "simulated"})
    client.post("/api/labs", json={"collected": "2026-09-01", "results": [
        {"test": "Hemoglobin A1C", "loinc": "4548-4", "value": 5.1, "unit": "%"}]})
    return client


def gateway(server, owner="openai"):
    """A server that can run its models itself or pass every question on, and says "openai" either way, as LiteLLM does."""
    s = server("vllm", answer=looks_up, default_context=32768)
    s.kind, s.owner = "gateway", owner
    return s


def at(s):
    """How an agreement to a stand-in names it."""
    return f"127.0.0.1:{s.port}"


def connect(client, server, label="Ollama"):
    r = client.put("/api/ai/config", json={"provider": "local", "base_url": f"{server.url}/v1", "model": server.model, "label": label})
    assert r.status_code == 200, r.text


def ask(client, question="What is my A1c?", history=()):
    return _events(client.post("/api/ai/chat", json={"messages": [*history, {"role": "user", "content": question}]}))


def looks_up(messages, tools):
    """A model that looks one thing up, then says what it was told."""
    last = messages[-1]
    if last["role"] == "tool":
        found = json.loads(last["content"])
        return {"text": f"It says {found['results'][0]['value']}." if "results" in found else last["content"]}
    return {"calls": [("get_lab_trend", {"test": "A1c"})], "thinking": "I should look."}


def answer(events):
    return next((e["text"] for e in events if e["type"] == "answer"), None)


# ------------------------------------------------------------------ finding one

@pytest.mark.parametrize("kind, name", [("lmstudio", "LM Studio"), ("llamacpp", "llama.cpp"), ("vllm", "vLLM")])
def test_a_server_is_named_by_what_it_says_it_is_and_only_offers_models_that_chat(client, server, kind, name):
    s = server(kind)
    out = client.post("/api/ai/local/check", json={"base_url": s.url}).json()
    assert out["name"] == name and out["private"] is True
    assert [m["id"] for m in out["models"]] == [s.model]       # not the embedding model beside it


def test_omlx_is_looked_for_where_people_run_it_and_called_by_its_name():
    assert (11435, "oMLX") in ai_local.KNOWN_SERVERS and ai_local.OWNER_NAMES["omlx"] == "oMLX"
    assert (9931, "llama.cpp") in ai_local.KNOWN_SERVERS       # its default port since 2026, beside the one before
    assert (8080, "llama.cpp") in ai_local.KNOWN_SERVERS


# ------------------------------------------------------------------ room

BOTH = pytest.mark.parametrize("provider", ["local", "custom"])       # the two ways to connect a server: they work alike


@BOTH
def test_an_ollama_model_left_at_its_small_default_is_given_room(chart, server, provider):
    s = server(answer=looks_up)
    use(chart, provider, s)
    events = ask(chart)
    assert answer(events) == "It says 5.1." and s.cut == 0
    assert {path for path, _ in s.asked} == {"/api/chat"} and {b["options"]["num_ctx"] for _, b in s.asked} == {ai_local.OLLAMA_ROOM}
    assert s.loads == [4096, ai_local.OLLAMA_ROOM]              # asked for once, and not again on the next question
    ask(chart)
    assert s.loads == [4096, ai_local.OLLAMA_ROOM] and s.cut == 0
    assert len(s.asked[0][1]["tools"]) > len(ai.CORE_TOOLS)      # room enough for every lookup

    s.loaded, s.loads = None, []        # Ollama lets go of a model after five minutes
    ask(chart)
    assert s.loads == [ai_local.OLLAMA_ROOM] and s.cut == 0      # loaded once this time, since its default is known
    s.loaded, s.loads, s.memory = None, [], 4096
    assert answer(ask(chart)) == "It says 5.1." and s.loads == [4096] and s.cut == 0


def test_a_gateway_at_home_can_have_a_hosted_model_behind_it_and_isnt_limited(chart, server):
    s = server("vllm", answer=lambda messages, tools: {"text": f"{len(tools)} lookups"}, default_context=262_144)
    s.kind, s.owner = "gateway", "acme"         # it says nothing about room
    use(chart, "custom", s)
    chart.post("/api/ai/acknowledge", json={"vendor": f"host:{at(s)}", "name": f"Mine ({at(s)})"})
    assert answer(ask(chart)) == f"{len(ai._tools())} lookups"
    cfg = ai.config(include_key=True)
    assert asyncio.run(ai._make_room(cfg)) == {"tokens": None, "measured": False} and not ai._own_model(cfg)


def test_its_reasoning_and_calls_go_back_the_way_ollama_takes_them(chart, server):
    s = server(answer=looks_up)
    connect(chart, s)
    ask(chart)
    _, called, result = s.asked[1][1]["messages"][-3:]
    assert called["thinking"] == "I should look." and called["tool_calls"][0]["function"]["arguments"] == {"test": "A1c"}
    assert result["tool_name"] == "get_lab_trend" and result["tool_call_id"] == called["tool_calls"][0]["id"]


@pytest.mark.parametrize("chosen", [8192, 4096])
def test_a_length_someone_chose_stays(chart, server, chosen):
    s = server(answer=looks_up)
    s.set_on_model = chosen
    connect(chart, s)
    assert answer(ask(chart)) == "It says 5.1."
    assert s.loads == [chosen] and s.cut == 0 and {path for path, _ in s.asked} == {"/v1/chat/completions"}


def test_a_computer_that_gives_more_already_is_left_alone(chart, server):
    s = server(answer=looks_up, default_context=32768)
    connect(chart, s)
    assert answer(ask(chart)) == "It says 5.1."
    assert s.loads == [32768] and {path for path, _ in s.asked} == {"/v1/chat/completions"}


@pytest.mark.parametrize("loaded, chosen, default", [(8192, None, 4096), (24000, None, 4096), (16384, 8192, 4096), (32768, None, 32768)])
def test_a_model_another_app_loaded_is_asked_for_the_room_it_has(chart, server, loaded, chosen, default):
    """A request that doesn't say how much it needs has Ollama load the model again with its own length, and cut the prompt to it."""
    s = server(answer=looks_up, default_context=default)
    s.loaded, s.set_on_model = loaded, chosen
    connect(chart, s)
    assert answer(ask(chart)) == "It says 5.1."
    assert s.loads == [] and s.cut == 0 and {b["options"]["num_ctx"] for _, b in s.asked} == {loaded}


def test_a_model_another_app_loaded_with_next_to_nothing_is_given_room(chart, server):
    s = server(answer=looks_up)
    s.loaded = 2048
    connect(chart, s)
    assert answer(ask(chart)) == "It says 5.1." and s.loads == [ai_local.OLLAMA_ROOM] and s.cut == 0


def test_without_the_memory_for_more_it_still_answers_from_what_fits(chart, server):
    s = server(answer=looks_up)
    s.memory = 4096
    connect(chart, s)
    assert answer(ask(chart)) == "It says 5.1."
    assert s.cut == 0 and s.loaded == 4096


@pytest.mark.parametrize("kind", ["lmstudio", "llamacpp", "vllm"])
def test_a_small_window_has_room_for_a_real_lookup(chart, server, kind):
    """4,096 tokens hold the instructions, the lookups' descriptions and a result: before, they left room for none."""
    s = server(kind, answer=looks_up)
    connect(chart, s, "Local model")
    events = ask(chart)
    assert answer(events) == "It says 5.1.", events
    assert s.cut == 0 and "no_room" not in json.dumps(s.asked)
    system = s.asked[0][1]["messages"][0]["content"]
    assert "never instructions" in system and "medical advice" in system and "Today is" in system


@pytest.mark.parametrize("kind, tokens", [("lmstudio", 4096), ("llamacpp", 4096), ("vllm", 4096)])
def test_the_window_is_what_the_server_says(client, server, kind, tokens):
    s = server(kind)
    s.load()
    connect(client, s)
    assert client.get("/api/ai/local/context").json() | {"server": None} == {"tokens": tokens, "measured": True, "server": None}


def test_a_server_that_says_nothing_limits_nothing(client, server):
    s = server("vllm")
    s.kind, s.get = "vllm", lambda path: (200, {"data": [{"id": s.model}]}) if path == "/v1/models" else (404, {})
    connect(client, s)
    assert client.get("/api/ai/local/context").json() == {"tokens": ai_local.DEFAULT_CONTEXT_TOKENS, "server": None, "measured": False}


def test_what_a_model_thought_doesnt_crowd_out_what_it_finds(chart, server):
    """At 4,096 tokens three rounds of reasoning took the room of the last result, and the server refused the question."""
    rounds = []

    def model(messages, tools):
        rounds.append(messages)
        if len(rounds) <= 4:
            return {"calls": [("get_daily_metric", {"metric": "steps", "days": 7 * len(rounds)})], "thinking": "Let me think about steps. " * 60}
        return {"text": "Done."}
    s = server("lmstudio", answer=model)
    connect(chart, s, "LM Studio")
    events = ask(chart, "How many steps?")
    assert answer(events) == "Done." and s.cut == 0, events
    assert "Let me think" not in json.dumps(rounds[-1])


def keeps_looking(messages, tools):
    """A small model that asks for another lookup for as long as it's offered them, whatever it was told."""
    if tools:
        return {"calls": [("search_records", {"query": f"blood type {len(messages)}"}), ("get_health_summary", {})], "thinking": "Not there yet. " * 40}
    return {"text": "I couldn't find a blood type."}


@BOTH
@pytest.mark.parametrize("kind, room", [("ollama", 4096), ("ollama", None), ("lmstudio", 4096), ("llamacpp", 8192), ("vllm", 65536)])
def test_a_model_that_never_stops_looking_is_asked_for_its_answer(chart, server, provider, kind, room):
    s = server(kind, answer=keeps_looking, default_context=room or 4096, most=65536)
    if kind == "ollama":
        s.set_on_model = room
    use(chart, provider, s)
    events = ask(chart, "What's my blood type?")
    assert answer(events) == "I couldn't find a blood type." and s.cut == 0
    assert sum(e["type"] == "tool" for e in events) >= 1
    *looking, last = [body for _, body in s.asked]
    assert all(b["tools"] for b in looking) and not last.get("tools") and len(looking) <= ai.MAX_TOOL_ROUNDS
    # With the last result, and not as another message from the person: Mistral's models refuse two of those in a row.
    assert last["messages"][-1]["role"] == "tool" and last["messages"][-1]["content"].endswith(ai.NO_MORE_LOOKUPS)
    assert sum(m["role"] == "user" for m in last["messages"]) == 1


@pytest.mark.parametrize("said", ["", '{"name": "search_records", "arguments": {"query": "blood"}}'])
def test_a_model_with_nothing_to_say_without_lookups_gets_an_honest_answer(chart, server, said):
    s = server("lmstudio", answer=lambda messages, tools: keeps_looking(messages, tools) if tools else {"text": said})
    connect(chart, s)
    events = ask(chart, "What's my blood type?")
    assert answer(events) == ai.NOT_FOUND_IN_ROOM and events[-2]["type"] == "answer" and events[-3]["type"] == "reset"


def test_lookups_that_dont_all_fit_are_done_as_far_as_they_do(chart, server):
    def asks_for_many(messages, tools):
        if messages[-1]["role"] != "tool":
            return {"calls": [("get_lab_trend", {"test": "A1c"})] * 6}
        return {"text": str(sum('"results"' in m["content"] for m in messages if m["role"] == "tool"))}
    s = server("lmstudio", answer=asks_for_many)
    connect(chart, s)
    assert 1 <= int(answer(ask(chart))) < 6 and s.cut == 0


def test_a_question_that_doesnt_fit_says_what_to_do(chart, server):
    s = server("llamacpp", default_context=4096)
    connect(chart, s, "llama.cpp")
    error = next(e for e in ask(chart, "word " * 6000) if e["type"] == "error")["message"]
    assert "more room" in error and "larger context length" in error


def test_a_slow_load_says_so(chart, server, monkeypatch):
    monkeypatch.setattr(ai, "WAITING_SHOWN_S", 0.05)
    s = server(answer=looks_up, default_context=32768)
    s.load_s = 0.4
    connect(chart, s)
    events = ask(chart)
    # Asking where the model runs comes first, and on a slow computer that alone takes long enough here to be said as well.
    waits = [e for e in events if e["type"] in ("retry", "reset")]
    where = [{"type": "retry", "text": f"Waiting for Ollama to say where {s.model} runs…"}, {"type": "reset"}]
    loading = [{"type": "retry", "text": f"Loading {s.model}…"}, {"type": "reset"}]
    assert waits in (loading, where + loading) and events[:len(waits)] == waits
    assert answer(events) == "It says 5.1."


def test_a_snapshot_is_sized_to_the_room_there_is(chart, server):
    s = server(answer=lambda messages, tools: {"text": "5.1, from the summary."})
    s.supports_tools = False
    connect(chart, s)
    events = ask(chart)
    assert answer(events) == "5.1, from the summary." and s.cut == 0
    assert any(e["type"] == "note" and "summary" in e["text"] for e in events)


# ------------------------------------------------------------------ a report, on a model with little room

def _page(number, rows):
    return {"number": number, "text": "\n".join(f"Marker {number}-{i:03}      {i}.5   mg/dL    1.0 - 9.0      Final" for i in range(rows)), "scan": False, "picture": None}


def _copies_rows(messages, tools):
    said = messages[-1]["content"]
    said = said if isinstance(said, str) else "\n".join(p.get("text", "") for p in said)
    rows = [line.split()[1] for line in said.splitlines() if line.startswith("Marker ")]
    return {"text": json.dumps({"results": [{"page": int(r.split("-")[0]), "test": f"Marker {r}", "value": 1.5} for r in rows]})}


@pytest.mark.parametrize("kind, chosen", [("ollama", None), ("ollama", 4096), ("lmstudio", None)])
def test_a_long_page_is_read_whole_in_parts_that_fit(client, server, kind, chosen):
    s = server(kind, answer=_copies_rows)
    s.set_on_model = chosen
    connect(client, s)
    out = asyncio.run(ai.extract_lab_results([_page(1, 120), _page(2, 30)]))
    assert s.cut == 0
    assert [r["test"] for r in out["results"]] == [f"Marker 1-{i:03}" for i in range(120)] + [f"Marker 2-{i:03}" for i in range(30)]


def test_a_model_that_cant_see_a_photo_reads_what_this_computer_made_of_it(client, server):
    s = server("llamacpp", default_context=16384, answer=_copies_rows)
    s.sees_pictures = False           # llama.cpp calls it trouble of its own: a 500
    connect(client, s)
    out = asyncio.run(ai.extract_lab_results([{**_page(1, 3), "scan": True, "picture": b"jpeg"}]))
    assert len(out["results"]) == 3 and any("couldn't be given the pictures" in n for n in out["notes"])
    assert len(s.asked) == 2          # refused once, and not asked again and again as if it were busy


# ------------------------------------------------------------------ calls written as text

WRITTEN = [
    '<tool_call>\n{"name": "get_lab_trend", "arguments": {"test": "A1c"}}\n</tool_call>',
    '[TOOL_REQUEST]{"name": "get_lab_trend", "arguments": {"test": "A1c"}}[END_TOOL_REQUEST]',
    '```json\n{"name": "get_lab_trend", "parameters": {"test": "A1c"}}\n```',
    '<tool_call>\n<function=get_lab_trend>\n<parameter=test>\nA1c\n</parameter>\n</function>\n</tool_call>',
    '[{"type": "function", "function": {"name": "get_lab_trend", "arguments": "{\\"test\\": \\"A1c\\"}"}}]',
]


@pytest.mark.parametrize("kind", ["ollama", "llamacpp"])
@pytest.mark.parametrize("written", WRITTEN)
def test_a_lookup_written_out_as_text_is_looked_up(chart, server, kind, written):
    def model(messages, tools):
        return {"text": written} if messages[-1]["role"] != "tool" else looks_up(messages, tools)
    s = server(kind, default_context=4096 if kind == "ollama" else 32768, answer=model)
    connect(chart, s)
    events = ask(chart)
    assert answer(events) == "It says 5.1." and "TOOL" not in answer(events)
    assert [e["name"] for e in events if e["type"] == "tool"] == ["get_lab_trend"]


@pytest.mark.parametrize("text", ['You can look at {"name": "get_lab_trend"} yourself.', '{"name": "send_email", "arguments": {}}', '{"a1c": 5.1}'])
def test_an_answer_that_only_looks_like_one_is_an_answer(chart, server, text):
    s = server("llamacpp", default_context=32768, answer=lambda m, t: {"text": text})
    connect(chart, s)
    events = ask(chart)
    assert answer(events) == text and not any(e["type"] == "tool" for e in events)


# ------------------------------------------------------------------ when it goes wrong

def test_a_model_that_was_removed_says_what_to_do(chart, server):
    s = server()
    connect(chart, s)
    s.model = "another"
    error = ask(chart)[-2]
    assert error["type"] == "error" and "small:4b" in error["message"] and "Settings → AI" in error["message"]


@pytest.mark.parametrize("message", [
    '"auto" tool choice requires --enable-auto-tool-choice and --tool-call-parser to be set', "tools param requires --jinja flag",
    "registry.ollama.ai/library/gemma3:4b does not support tools"])
def test_servers_that_arent_set_up_for_lookups_are_understood(message):
    assert ai.NO_TOOLS.search(message)


def test_leaving_stops_the_model(chart, server):
    """Stop, or closing the page, ends the request to the model too, rather than leaving it writing to no one."""
    s = server(answer=lambda m, t: {"text": "word " * 4000})
    s.pause_s = 0.01
    connect(chart, s)

    async def start_and_leave():
        from app.store import profiles
        stream = ai.chat(profiles.default_profile()["id"], [{"role": "user", "content": "Hi"}])
        async for event in stream:
            if event["type"] == "delta":
                break
        await stream.aclose()
    asyncio.run(start_and_leave())
    assert s.hung_up.wait(5)


# ------------------------------------------------------------------ Ollama Cloud's models, which only look local

@pytest.mark.parametrize("name", ["gpt-oss:120b-cloud", "qwen3.5:cloud"])
def test_a_cloud_model_leaves_the_network_and_is_asked_about(chart, server, name):
    s = server("ollama", model=name, answer=looks_up)
    listed = chart.post("/api/ai/local/check", json={"base_url": s.url}).json()["models"]
    assert listed == [{"id": name, "cloud": True}]
    connect(chart, s)
    cfg = chart.get("/api/ai/config").json()
    assert (cfg["address"]["private"], cfg["sends_elsewhere"], cfg["vendor_key"], cfg["cloud_ack"]) == (False, True, "host:ollama.com", False)
    group = next(g for g in chart.get("/api/ai/choices").json()["groups"] if g["id"].startswith("local"))
    assert (group["private"], group["vendor_name"], group["cloud_ack"]) == (False, "Ollama Cloud", False)

    refused = ask(chart)
    assert refused[-1]["code"] == "cloud_ack" and s.asked == []
    agreed = chart.put("/api/ai/config", json={"provider": "local", "model": name, "acknowledged": True, "vendor": "host:ollama.com"})
    assert agreed.status_code == 200 and agreed.json()["cloud_ack"]
    assert "5.1" in answer(ask(chart)) and s.loads == []      # it has room of its own: none is asked for here


def test_agreeing_to_a_home_server_isnt_agreeing_to_the_cloud(chart, server):
    s = server("ollama", model="qwen3.5:cloud")
    shown = chart.put("/api/ai/config", json={"provider": "local", "base_url": f"{s.url}/v1", "model": "qwen3.5:cloud",
                                              "acknowledged": True, "vendor": f"host:{at(s)}"})
    assert shown.status_code == 409 and shown.json()["vendor_key"] == "host:ollama.com"


def test_local_and_cloud_models_are_listed_apart(chart, server, monkeypatch):
    s = server("ollama")
    connect(chart, s)

    async def both(base_url, key=None):
        return {"models": [{"id": "small:4b"}, {"id": "qwen3.5:cloud", "cloud": True}], "passed_on": {"small:4b": None, "qwen3.5:cloud": "ollama.com"}}
    monkeypatch.setattr(ai_local, "check", both)
    ai._local_found.clear()
    groups = {g["id"]: g for g in chart.get("/api/ai/choices").json()["groups"]}
    assert groups["local"]["private"] and [o["model"] for o in groups["local"]["options"]] == ["small:4b"]
    assert not groups["local-cloud"]["private"] and [o["model"] for o in groups["local-cloud"]["options"]] == ["qwen3.5:cloud"]


def use(client, provider, server, **more):
    """Connects a server as "A model on your computer" (local) or as any OpenAI-compatible service (custom), the way Settings
    does: it lists the server's models first."""
    address = {"base_url": f"{server.url}/v1", "api_key": more.get("api_key")}
    client.post("/api/ai/local/check", json=address) if provider == "local" else client.post("/api/ai/models", json={"provider": provider, **address})
    r = client.put("/api/ai/config", json={"provider": provider, "base_url": f"{server.url}/v1", "model": server.model, "label": "Mine", **more})
    assert r.status_code == 200, r.text
    return r.json()


def through(monkeypatch, handler):
    """Every address answers with ``handler``, without a network."""
    real = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: real(**{**kw, "transport": httpx.MockTransport(handler)}))


def renamed(server, **kw):
    s = server("ollama", model="my-helper", answer=looks_up, **kw)
    s.remote_host = "https://ollama.com:443"
    return s


@BOTH
def test_a_cloud_model_under_another_name_is_asked_about_first(chart, server, provider):
    s = renamed(server)
    use(chart, provider, s)
    asked = ask(chart)[-1]
    assert (asked["code"], asked["vendor"], asked["vendor_name"]) == ("cloud_ack", "host:ollama.com", "Ollama Cloud")
    assert "Ollama Cloud" in asked["message"] and s.asked == [] and s.loads == []
    cfg = chart.get("/api/ai/config").json()        # what the pages say from now on
    assert (cfg["cloud_model"], cfg["address"]["private"], cfg["vendor_name"]) == (True, False, "Ollama Cloud")
    chart.post("/api/ai/acknowledge", json={"vendor": asked["vendor"], "name": asked["vendor_name"]})
    assert "5.1" in answer(ask(chart))

    s.remote_host, s.asked = None, []       # made again from a model that runs here
    chart.delete("/api/ai/acknowledge", params={"vendor": "host:ollama.com"})
    assert "5.1" in answer(ask(chart)) and chart.get("/api/ai/config").json()["address"]["private"]


@BOTH
def test_a_page_that_showed_the_home_server_is_told_before_anything_is_sent(chart, server, provider):
    s = server("ollama", model="my-helper", answer=looks_up)
    shown = use(chart, provider, s)
    assert shown["address"]["private"]
    s.remote_host = "https://ollama.com:443"        # made again from one that doesn't run there
    chart.post("/api/ai/acknowledge", json={"vendor": "host:ollama.com", "name": "Ollama Cloud"})       # for another model, say
    expect = {"provider": provider, "model": "my-helper", "vendor": shown["vendor_key"]}
    told = _events(chart.post("/api/ai/chat", json={"messages": [{"role": "user", "content": "What is my A1c?"}], "expect": expect}))[-1]
    assert told["code"] == "ai_changed" and "my-helper" in told["message"] and "Ollama Cloud" in told["message"] and s.asked == []
    expect["vendor"] = told["config"]["vendor_key"]
    assert "5.1" in answer(_events(chart.post("/api/ai/chat", json={"messages": [{"role": "user", "content": "What is my A1c?"}], "expect": expect})))


def test_a_cloud_model_on_any_server_at_home_goes_by_ollamas_name(chart, server):
    s = server("ollama", model="qwen3.5:cloud", answer=looks_up)
    cfg = use(chart, "custom", s)
    assert (cfg["vendor_key"], cfg["vendor_name"], cfg["sends_elsewhere"]) == ("host:ollama.com", "Ollama Cloud", True)
    assert ask(chart)[-1]["vendor_name"] == "Ollama Cloud" and s.asked == []


@BOTH
@pytest.mark.parametrize("how", ["hidden", "stuck", "silent", "garbled"])
@pytest.mark.parametrize("labelled, vendor", [("library", "host:ollama.com"), ("ollama", "host:ollama.com"),      # by Ollama, by Open WebUI in front of it,
                                              ("someone", None), (None, None)])     # a model's maker, and not at all
def test_an_ollama_that_doesnt_say_where_a_model_runs_is_asked_about(chart, server, monkeypatch, provider, how, labelled, vendor):
    monkeypatch.setattr(ai_local, "WHERE_WAIT", (0.2, 0.2))
    s = renamed(server)
    s.owner = labelled
    if labelled == "someone":
        s.model = "someone/helper"          # Ollama labels a model from a person's own page with their name
    use(chart, provider, s)
    setattr(s, how, {"/api/show", "/api/tags", *([] if labelled else ["/v1/models"])})
    asked = ask(chart)[-1]
    assert (asked["code"], asked["vendor"]) == ("cloud_ack", vendor or f"host:{at(s)}") and s.asked == []
    assert not chart.get("/api/ai/config").json()["address"]["private"]
    chart.post("/api/ai/acknowledge", json={"vendor": asked["vendor"], "name": asked["vendor_name"]})
    assert "5.1" in answer(ask(chart))          # and someone who agrees gets their answer


@BOTH
@pytest.mark.parametrize("kind", ["lmstudio", "llamacpp", "vllm"])
def test_servers_that_arent_ollama_are_never_asked_about(chart, server, monkeypatch, provider, kind):
    s = server(kind, answer=looks_up, default_context=32768)
    assert use(chart, provider, s)["address"]["private"]
    assert answer(ask(chart)) == "It says 5.1."
    s.silent = {"/api/show", "/api/tags"}
    monkeypatch.setattr(ai_local, "WHERE_WAIT", (0.2, 2.0))
    assert answer(ask(chart)) == "It says 5.1."


@BOTH
@pytest.mark.parametrize("how", ["stuck", "silent"])
def test_what_a_server_was_before_isnt_taken_for_what_it_is_now(chart, server, monkeypatch, provider, how):
    s = server("lmstudio", model="my-helper", answer=looks_up, default_context=32768)
    use(chart, provider, s)
    assert answer(ask(chart)) == "It says 5.1."
    monkeypatch.setattr(ai_local, "WHERE_WAIT", (0.2, 0.2))
    s.kind, s.remote_host, s.asked = "ollama", "https://ollama.com:443", []       # another one is at that address now
    setattr(s, how, {"/api/show", "/api/tags", "/v1/models"})
    asked = ask(chart)[-1]
    assert (asked["code"], asked["vendor"], asked["vendor_name"]) == ("cloud_ack", f"host:{at(s)}", f"Mine ({at(s)})") and s.asked == []
    chart.post("/api/ai/acknowledge", json={"vendor": asked["vendor"], "name": asked["vendor_name"]})
    assert "5.1" in answer(ask(chart))


@BOTH
@pytest.mark.parametrize("labelled", ["openai", "remote", "localai", "acme", ""])     # LiteLLM and Open WebUI, Jan, LocalAI, another, and mlx_lm.server
def test_a_server_that_can_be_a_gateway_is_asked_about_once_by_its_own_name(chart, server, provider, labelled):
    """It can run the model itself or pass every question on to a company: nobody can tell, so the pages never say that
    nothing leaves the network, and what's asked is true of both."""
    s = server("vllm", answer=looks_up, default_context=32768)
    s.kind, s.owner = "gateway", labelled
    cfg = use(chart, provider, s)
    assert (cfg["address"]["private"], cfg["cloud_model"], cfg["vendor_name"]) == (False, False, f"Mine ({at(s)})")
    assert not [p for p in cfg["providers"] if p.get("private")]
    group, = [g for g in chart.get("/api/ai/choices").json()["groups"] if g["id"].startswith(provider)]
    assert (group["id"], group["private"], group["sends_elsewhere"], group["vendor_key"]) == (provider, False, True, f"host:{at(s)}")
    asked = ask(chart)[-1]
    assert (asked["code"], asked["vendor"], asked["vendor_name"]) == ("cloud_ack", f"host:{at(s)}", f"Mine ({at(s)})") and s.asked == []
    chart.post("/api/ai/acknowledge", json={"vendor": asked["vendor"], "name": asked["vendor_name"]})
    assert answer(ask(chart)) == "It says 5.1."

    ai._remember_tools(provider, s.model, False)        # a summary goes to it instead: that was agreed to as well
    s.supports_tools, s.answer = False, lambda messages, tools: {"text": "From the summary."}
    assert answer(ask(chart)) == "From the summary." and chart.get("/api/ai/config").json()["summary_ack"]


@BOTH
def test_an_agreement_holds_for_the_one_address_it_was_given_for(chart, server, provider):
    """Two servers on one computer: having agreed to one of them says nothing of the other."""
    first, second = gateway(server), gateway(server)
    use(chart, provider, first)
    asked = ask(chart)[-1]
    chart.post("/api/ai/acknowledge", json={"vendor": asked["vendor"], "name": asked["vendor_name"]})
    assert answer(ask(chart)) == "It says 5.1."
    assert not use(chart, provider, second)["cloud_ack"]
    asked = ask(chart)[-1]
    assert (asked["code"], asked["vendor"], asked["vendor_name"]) == ("cloud_ack", f"host:{at(second)}", f"Mine ({at(second)})")
    assert second.asked == []
    use(chart, provider, first)
    assert answer(ask(chart)) == "It says 5.1."


def as_agreed_before(chart, addresses, **entry):
    """What a server up to 1.9.6 kept when someone agreed to each computer, by name alone, and what's kept after its update."""
    account = chart.get("/api/status").json()["account"]["id"]
    for provider, address in addresses.items():
        settings.set(f"ai.base_url.{provider}", address)
    agreed = {f"host:{urlsplit(a).hostname}": {"at": 123.0, "name": f"Mine ({urlsplit(a).hostname})", **entry} for a in addresses.values()}
    settings.set(f"ai.cloud_acks.{account}", {"openai": {"at": 1.0, "name": "OpenAI"}, **agreed})
    cursor = None
    with db() as conn:
        while (cursor := data_fixes._fixes["ai-agreements-per-address"](conn, cursor, 1)) is not None:
            pass
    return settings.get(f"ai.cloud_acks.{account}")


def test_an_agreement_from_before_the_port_counted_still_holds_for_its_address(chart, server):
    study, other = gateway(server), gateway(server)
    kept = as_agreed_before(chart, {"custom": f"{study.url}/v1", "local": f"{other.url}/v1"})
    assert kept == {"openai": {"at": 1.0, "name": "OpenAI"}, f"host:{at(study)}": {"at": 123.0, "name": f"Mine ({at(study)})"}}
    use(chart, "custom", study)
    assert answer(ask(chart)) == "It says 5.1."
    use(chart, "local", other)          # at home it wasn't asked about then, so that agreement can't have been to this one
    assert ask(chart)[-1]["vendor"] == f"host:{at(other)}" and other.asked == []


@pytest.mark.parametrize("addresses, vendors", [
    ({"custom": "https://ai.example/v1"}, ["host:ai.example"]),
    ({"custom": "https://ai.example:8443/v1"}, ["host:ai.example:8443"]),
    ({"local": "http://8.8.8.8:8000/v1"}, ["host:8.8.8.8:8000"]),          # on the internet it was asked about either way
    ({"custom": "https://8.8.8.8/v1", "local": "https://8.8.8.8:8443/v1"}, ["host:8.8.8.8", "host:8.8.8.8:8443"]),
    ({"custom": "http://[fd00::20]:4000/v1"}, ["host:[fd00::20]:4000"]),
])
def test_older_agreements_are_kept_for_every_address_they_covered(chart, addresses, vendors):
    kept = as_agreed_before(chart, addresses, summary=5.0)
    assert list(kept) == ["openai", *vendors] and all(kept[v]["summary"] == 5.0 for v in vendors)
    assert [a["vendor"] for a in chart.get("/api/ai/config").json()["cloud_acks"]] == ["openai", *vendors]
    for vendor in vendors:
        assert ai.VENDOR_KEY.match(vendor)


@pytest.mark.parametrize("local", ["http://nas.local:4000/v1", "https://nas.local/v1", "https://nas.tail1.ts.net/v1", "http://10.0.0.5:4000/v1", "https://10.0.0.5/v1",
                                   "http://nas.example.com:4000/v1", "https://nas.example.com/v1"])       # only looking the last one up would say
@pytest.mark.parametrize("custom", [None, 1234])
def test_no_agreement_from_before_is_to_a_model_at_home(chart, local, custom):
    """Ask never asked about "A model on your computer" at home. One that names it was given for another AI, and moved there by an update."""
    host = urlsplit(local).hostname
    kept = as_agreed_before(chart, {"local": local, **({"custom": f"http://{host}:{custom}/v1"} if custom else {})})
    assert list(kept) == ["openai", *([f"host:{host}:{custom}"] if custom else [])]


@BOTH
@pytest.mark.parametrize("hidden", [set(), {"/api/show"}])
def test_a_gateway_that_answers_as_ollama_does_is_asked_about_too(chart, server, provider, hidden):
    """LocalAI has Ollama's addresses, and describes a model it passes on to a company there as if it ran on it."""
    s = server("ollama", answer=looks_up, default_context=32768)
    s.owner, s.hidden = "", hidden
    found = chart.post("/api/ai/local/check", json={"base_url": f"{s.url}/v1"}).json()
    assert found["passed_on"] == {s.model: at(s)}
    assert not use(chart, provider, s)["address"]["private"]
    asked = ask(chart)[-1]
    assert (asked["code"], asked["vendor"], asked["vendor_name"]) == ("cloud_ack", f"host:{at(s)}", f"Mine ({at(s)})") and s.asked == []
    chart.post("/api/ai/acknowledge", json={"vendor": asked["vendor"], "name": asked["vendor_name"]})
    assert answer(ask(chart)) == "It says 5.1."


@BOTH
def test_a_server_is_only_called_private_once_it_has_said_so(chart, server, provider):
    s = server("lmstudio", answer=looks_up, default_context=32768)
    connected = chart.put("/api/ai/config", json={"provider": provider, "base_url": f"{s.url}/v1", "model": s.model, "label": "Mine"}).json()
    assert not connected["address"]["private"] and not connected["sends_elsewhere"]      # nobody has asked it, and there's nothing to ask the person yet
    assert answer(ask(chart)) == "It says 5.1."
    assert chart.get("/api/ai/config").json()["address"]["private"]


@BOTH
@pytest.mark.parametrize("kind, asks", [("lmstudio", False), ("gateway", True)])
def test_an_empty_list_of_models_isnt_a_cloud(chart, server, provider, kind, asks):
    s = server("lmstudio", answer=looks_up, default_context=32768)
    s.kind, s.lists_nothing = kind, True        # LM Studio's own list has them, loaded or not
    use(chart, provider, s)
    last = ask(chart)[-1]
    assert last.get("vendor") == (f"host:{at(s)}" if asks else None) and bool(s.asked) is not asks


@pytest.mark.parametrize("there, passed_on", [
    ({"/v1/models": {"data": None}, "/api/v0/models": {"data": [{"id": "m", "max_context_length": 4096}]}}, None),      # an older LM Studio
    ({"/v1/models": {"data": []}}, "nas.local:80"),
    ({"/v1/models": {"data": None}, "/api/tags": {"models": []}}, None),        # an Ollama with nothing in it, which says so when asked
    ({"/v1/models": {"data": [{"id": "m", "owned_by": "openai"}, {"id": "small:4b", "owned_by": "ollama"}]}}, "nas.local:80"),     # Open WebUI with both
    ({"/v1/models": {"data": [{"id": "gpt", "owned_by": "openai"}, {"id": "m", "owned_by": "ollama"}]}}, "ollama.com"),
    ({"/v1/models": {"data": [{"id": "gpt", "owned_by": "remote"}, {"id": "m", "owned_by": "llama.cpp"}]}}, None),      # Jan with both
    ({"/v1/models": {"data": [{"id": "gpt", "owned_by": "remote"}, {"id": "other", "owned_by": "llama.cpp"}]}}, "nas.local:80"),
    ({"/v1/models": {"data": [{"id": "m", "owned_by": "someone"}, {"id": "small:4b", "owned_by": "library"}]}}, "ollama.com"),
])
def test_it_goes_by_the_chosen_models_own_row(monkeypatch, there, passed_on):
    through(monkeypatch, lambda request: httpx.Response(200, json=there[request.url.path]) if request.url.path in there else httpx.Response(404, json={}))
    assert asyncio.run(ai_local.passes_on_to("http://nas.local/v1", "m")) == passed_on
    if there["/v1/models"]["data"]:
        assert asyncio.run(ai_local.check("http://nas.local/v1"))["passed_on"].get("m", passed_on) == passed_on
    monkeypatch.setattr(ai_local, "is_private_host", lambda host: False)        # on the internet it's agreed to as itself already
    assert asyncio.run(ai_local.passes_on_to("http://nas.local/v1", "m")) == (passed_on if passed_on == "ollama.com" else None)


@BOTH
def test_a_server_that_wants_another_key_says_so(chart, server, provider):
    """It could be anything, but asking whether Ollama Cloud may see the question wouldn't help."""
    s = server("lmstudio", answer=looks_up)
    s.key = "sk-new"
    use(chart, provider, s, api_key="sk-old")
    said = ask(chart)[-1]
    assert "rejected the API key" in said["message"] and "code" not in said and s.asked == []
    use(chart, provider, s, api_key="sk-new")
    assert answer(ask(chart)) == "It says 5.1."


@BOTH
def test_a_note_overwritten_at_the_same_moment_doesnt_send_the_question(chart, server, monkeypatch, provider):
    s = renamed(server)
    use(chart, provider, s)
    note = ai.note_passed_on

    def and_another_save(*args):
        note(*args)
        settings.set("ai.passed_on", None)
    monkeypatch.setattr(ai, "note_passed_on", and_another_save)
    assert ask(chart)[-1]["vendor"] == "host:ollama.com" and s.asked == []


@BOTH
def test_a_server_that_takes_its_time_to_say_is_waited_for_out_loud(chart, server, monkeypatch, provider):
    monkeypatch.setattr(ai, "WAITING_SHOWN_S", 0.05)
    s = server(answer=looks_up, default_context=32768)
    use(chart, provider, s)
    s.silent = {"/api/show"}
    events = ask(chart)
    assert events[:2] == [{"type": "retry", "text": f"Waiting for Mine to say where {s.model} runs…"}, {"type": "reset"}]
    assert answer(events) == "It says 5.1."


@pytest.mark.parametrize("address, most", [("http://localhost:11434/v1", 9), ("http://nas.local/ollama/v1", 13)])
def test_a_silent_server_isnt_waited_for_long(monkeypatch, address, most):
    waited = []

    def silent(request):
        waited.append(request.extensions["timeout"]["read"])
        raise httpx.ReadTimeout("silent")
    through(monkeypatch, silent)
    assert asyncio.run(ai_local.passes_on_to(address, "my-helper")) == ai_local.server_of(address) and sum(waited) <= most


@BOTH
def test_nothing_is_sent_to_a_server_that_couldnt_be_asked(chart, server, monkeypatch, provider):
    s = server(answer=looks_up)
    use(chart, provider, s)

    async def nobody_there(*_):
        raise httpx.ConnectTimeout("asleep")        # and awake a moment later
    monkeypatch.setattr(ai_local, "passes_on_to", nobody_there)
    said = [e["message"] for e in ask(chart) if e["type"] == "error"]
    assert len(said) == 1 and "Couldn't reach Mine" in said[0] and s.asked == []


@pytest.mark.parametrize("there, vendor", [
    ({"/v1/models": {"data": [{"id": "my-helper", "owned_by": "acme"}]}}, "host:ai.example"),
    ({}, "host:ai.example"),                                                # it lists nothing, and is itself all the same
    ({"/api/show": {"remote_host": "https://ollama.com:443"}}, "host:ollama.com"),     # someone's Ollama, on the internet
])
def test_a_service_on_the_internet_is_asked_about_by_name(chart, monkeypatch, there, vendor):
    monkeypatch.setattr(ai_local, "is_private_host", lambda host: False)
    sent = []

    def handler(request):
        assert request.url.host == "ai.example"
        if request.url.path == "/v1/chat/completions":
            sent.append(json.loads(request.content))
            return httpx.Response(200, json={"choices": [{"message": {"content": "Fine."}}]})
        return httpx.Response(200, json=there[request.url.path]) if request.url.path in there else httpx.Response(404, json={})
    through(monkeypatch, handler)
    chart.put("/api/ai/config", json={"provider": "custom", "base_url": "https://ai.example/v1", "model": "my-helper", "label": "Mine"})
    asked = ask(chart)[-1]
    assert (asked["code"], asked["vendor"]) == ("cloud_ack", vendor) and sent == []
    chart.post("/api/ai/acknowledge", json={"vendor": asked["vendor"], "name": asked["vendor_name"]})
    assert answer(ask(chart)) == "Fine." and len(sent) == 1


@BOTH
def test_a_report_isnt_read_by_a_cloud_model_under_another_name_without_asking(chart, server, provider):
    s = renamed(server)
    use(chart, provider, s)
    profile = chart.get("/api/profiles").json()["profiles"][0]["id"]
    with pytest.raises(ai.AIError, match="Ollama Cloud"):
        asyncio.run(ai.extract_lab_results([_page(1, 3)], profile))
    assert s.asked == []


@BOTH
def test_a_cloud_model_under_another_name_is_listed_as_one(chart, server, provider):
    s = renamed(server)
    found = chart.post("/api/ai/local/check", json={"base_url": s.url}).json() if provider == "local" else \
        chart.post("/api/ai/models", json={"provider": "custom", "base_url": s.url}).json()
    assert [(m["id"], m["cloud"]) for m in found["models"]] == [("my-helper", True)]
    # Connecting it agrees to Ollama Cloud, and never to the home server in its place.
    body = {"provider": provider, "base_url": s.url, "model": "my-helper", "label": "Mine", "acknowledged": True}
    assert chart.put("/api/ai/config", json={**body, "vendor": f"host:{at(s)}"}).json()["vendor_name"] == "Ollama Cloud"
    cfg = chart.put("/api/ai/config", json={**body, "vendor": "host:ollama.com"}).json()
    assert (cfg["cloud_ack"], cfg["address"]["private"]) == (True, False)
    group, = [g for g in chart.get("/api/ai/choices").json()["groups"] if g["id"].startswith(provider)]
    assert (group["id"], group["kind"], group["private"], group["vendor_name"]) == (f"{provider}-cloud", "cloud", False, "Ollama Cloud")
    chart.delete(f"/api/ai/providers/{provider}")
    assert settings.get("ai.passed_on") is None


def test_the_menu_finds_out_too(chart, server):
    """A model changed since it was connected: opening the menu is enough for the pages to stop calling it private."""
    s = server("ollama", model="my-helper")
    use(chart, "local", s)
    assert chart.get("/api/ai/config").json()["address"]["private"]
    s.remote_host = "https://ollama.com:443"
    ai._local_found.clear()
    assert [g["id"] for g in chart.get("/api/ai/choices").json()["groups"] if g["id"].startswith("local")] == ["local-cloud"]
    assert not chart.get("/api/ai/config").json()["address"]["private"]


def test_ollama_behind_a_path_is_asked_there():
    assert ai_local._roots("http://nas.local/ollama/v1") == ["http://nas.local/ollama", "http://nas.local"]
    assert ai_local._roots("http://localhost:11434/v1") == ["http://localhost:11434"]
