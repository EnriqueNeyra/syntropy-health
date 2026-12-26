"""A stand-in for a local AI server, for tests: Ollama, LM Studio, llama.cpp or vLLM, answering the way each one's own
documentation and source say it does. The part that matters most is how much a model has room for: Ollama cuts what
doesn't fit without saying so, and LM Studio and llama.cpp refuse it."""

from __future__ import annotations

import json
import re
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Callable, Optional

CHARS = 3       # characters in a token, about
PICTURE = 1_500     # tokens in a picture, about


class LocalAI:
    """``answer(messages, tools)`` says what the model does: {"text", "calls": [(name, args)], "thinking"}. It sees only what
    its context let through."""

    def __init__(self, kind: str = "ollama", *, model: str = "small:4b", default_context: int = 4096, most: int = 32768,
                 answer: Optional[Callable[[list, list], dict[str, Any]]] = None):
        self.kind, self.model, self.default, self.most = kind, model, default_context, most
        self.answer = answer or (lambda messages, tools: {"text": "Fine."})
        self.loaded: Optional[int] = None           # the context it was loaded with
        self.memory: Optional[int] = None           # the largest context there's memory for
        self.set_on_model: Optional[int] = None     # num_ctx in the model's own settings
        self.supports_tools, self.sees_pictures = True, True
        self.remote_host: Optional[str] = "https://ollama.com:443" if model.endswith("cloud") else None     # only passes questions on to there
        self.owner: Optional[str] = None            # what it says of its models instead of its usual ("" for nothing)
        self.lists_nothing = False                  # as LM Studio does with no model loaded, set not to load one that's asked for
        self.hidden: set[str] = set()               # paths that a proxy in front of it doesn't let through
        self.stuck: set[str] = set()                # paths that fail
        self.garbled: set[str] = set()              # paths that a proxy answers with a page of its own
        self.silent: set[str] = set()               # paths that take their time to answer
        self.key: Optional[str] = None              # the key it wants
        self.load_s = self.pause_s = 0.0
        self.loads: list[int] = []
        self.asked: list[tuple[str, dict[str, Any]]] = []       # (path, body) of every chat request
        self.cut = 0                                # how many requests had something cut
        self.hung_up = threading.Event()
        outer = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *args):
                pass

            def send(self, status: int, body: Any, kind: str = "application/json"):
                data = body if isinstance(body, bytes) else json.dumps(body).encode()
                self.send_response(status)
                self.send_header("content-type", kind)
                self.send_header("content-length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def stream(self, pieces, kind: str):
                self.send_response(200)
                self.send_header("content-type", kind)
                self.send_header("connection", "close")
                self.end_headers()
                try:
                    for piece in pieces:
                        self.wfile.write(piece)
                        self.wfile.flush()
                        time.sleep(outer.pause_s)
                except OSError:
                    outer.hung_up.set()
                self.close_connection = True

            def turned_away(self) -> bool:
                outer.wait(self.path)
                if self.path in outer.garbled:
                    self.send(200, b"<!doctype html><title>Home</title>", "text/html")
                    return True
                if outer.key and self.headers.get("authorization") != f"Bearer {outer.key}":
                    self.send(401, {"error": {"message": "invalid api key"}})
                    return True
                return False

            def do_GET(self):
                if not self.turned_away():
                    self.send(*outer.get(self.path.partition("?")[0]))

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers.get("content-length", 0))) or b"{}")
                if not self.turned_away():
                    outer.post(self, self.path, body)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.server.server_address[1]
        self.url = f"http://127.0.0.1:{self.port}"
        threading.Thread(target=self.server.serve_forever, args=(0.01,), daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()

    def wait(self, path: str) -> None:
        if path in self.silent:
            time.sleep(1.0)

    # ---- what each server says about itself
    def get(self, path: str) -> tuple[int, Any]:
        owner = self.owner if self.owner is not None else {"ollama": "library", "lmstudio": "organization_owner", "llamacpp": "llamacpp", "vllm": "vllm"}[self.kind]
        if path in self.hidden or path in self.stuck:
            return (404, {"error": "not found"}) if path in self.hidden else (500, {"error": "internal server error"})
        if path == "/v1/models" and self.lists_nothing:
            return 200, {"object": "list", "data": []}
        if path == "/v1/models":
            row = {"id": self.model, "object": "model", "owned_by": owner}
            if self.kind == "vllm":
                row["max_model_len"] = self.default
            return 200, {"object": "list", "data": [{"id": "text-embedding-nomic-embed-text-v1.5", "object": "model", "owned_by": owner}, row]}
        if self.kind == "ollama" and path == "/api/tags":
            return 200, {"models": [{"name": self.model, "model": self.model, "size": 2_500_000_000,
                                     **({"remote_host": self.remote_host, "remote_model": "large"} if self.remote_host else {})}]}
        if self.kind == "ollama" and path == "/api/ps":
            return 200, {"models": [{"name": self.model, "model": self.model, "context_length": self.loaded}] if self.loaded else []}
        if self.kind == "lmstudio" and path == "/api/v1/models":
            loaded = [{"id": self.model, "config": {"context_length": self.loaded}}] if self.loaded else []
            return 200, {"models": [{"type": "llm", "key": self.model, "loaded_instances": loaded, "max_context_length": self.most,
                                     "capabilities": {"vision": self.sees_pictures, "trained_for_tool_use": self.supports_tools}}]}
        if self.kind == "llamacpp" and path == "/props":
            return 200, {"default_generation_settings": {"n_ctx": self.default}, "total_slots": 1}
        if self.kind == "lmstudio":
            return 200, {"error": f"Unexpected endpoint or method. (GET {path})"}
        return 404, {"error": "not found"}

    def load(self, asked: Optional[int] = None) -> bool:
        want = min(asked or self.set_on_model or self.default, self.most)
        if self.memory and want > self.memory:
            self.loaded = None
            return False
        if self.loaded != want:
            time.sleep(self.load_s)
            self.loaded = want
            self.loads.append(want)
        return True

    # ---- answering
    def post(self, http, path: str, body: dict[str, Any]) -> None:
        if path in self.hidden or path in self.stuck:
            return http.send(404 if path in self.hidden else 500, {"error": "not found" if path in self.hidden else "internal server error"})
        if self.kind == "ollama" and path == "/api/show":
            if body.get("model") != self.model:
                return http.send(404, {"error": f"model '{body.get('model')}' not found"})
            return http.send(200, {"parameters": f"num_ctx {self.set_on_model}" if self.set_on_model else "temperature 0.7",
                                   "model_info": {"general.architecture": "small", "small.context_length": self.most},
                                   "capabilities": ["completion", *(["tools"] if self.supports_tools else [])],
                                   **({"remote_host": self.remote_host} if self.remote_host else {}),
                                   **({"serving_context_length": self.set_on_model} if self.set_on_model else {})})
        if body.get("model") != self.model:
            message = f"model '{body.get('model')}' not found"
            return http.send(404, {"error": message} if path.startswith("/api/") else {"error": {"message": message, "type": "not_found_error"}})
        num_ctx = (body.get("options") or {}).get("num_ctx")
        if self.kind == "ollama" and path == "/api/generate":
            if not self.load(num_ctx):
                return http.send(500, {"error": "model requires more system memory (11.2 GiB) than is available (6.0 GiB)"})
            return http.send(200, {"model": self.model, "response": "", "done": True, "done_reason": "load"})
        native = self.kind == "ollama" and path == "/api/chat"
        if not native and path != "/v1/chat/completions":
            return http.send(404, {"error": "not found"})
        messages, tools = body["messages"], body.get("tools") or []
        pictures = len(re.findall(r'[A-Za-z0-9+/=]{5000,}', json.dumps(messages)))
        if body.get("max_tokens") != 1:         # not the one that only loads it
            self.asked.append((path, body))
        if any(m["role"] == "user" and before["role"] in ("user", "tool") for before, m in zip(messages, messages[1:])):
            # As Mistral's own chat templates have it. Most others let it pass.
            return http.send(500, {"error": {"message": "conversation roles must alternate user and assistant roles except for tool calls and results"}})
        if tools and not self.supports_tools:
            message = f"registry.ollama.ai/library/{self.model} does not support tools"
            return http.send(400, {"error": message} if native else {"error": {"message": message}})
        if not self.sees_pictures and "base64," in json.dumps(messages) or (native and not self.sees_pictures and any(m.get("images") for m in messages)):
            return http.send(500, {"error": {"message": "image input is not supported - hint: you may need to provide the mmproj"}})
        if not self.remote_host and not self.load(num_ctx):
            return http.send(500, {"error": "model requires more system memory (11.2 GiB) than is available (6.0 GiB)"})
        window = 262_144 if self.remote_host else self.loaded if self.kind in ("ollama", "lmstudio") else self.default
        # A picture takes the same room whatever the length it's sent as.
        size = lambda sent: (len(re.sub(r'[A-Za-z0-9+/=]{5000,}', "", json.dumps(sent))) + len(json.dumps(tools))) // CHARS + pictures * PICTURE
        if size(messages) > window:
            self.cut += 1
            if self.kind != "ollama":
                return http.send(400, {"error": {"message": f"request ({size(messages)} tokens) exceeds the available context size ({window} tokens), "
                                                            "try increasing it", "type": "exceed_context_size_error"}})
            start = messages[:1]
            while len(messages) > 2 and size(messages) > window:        # the instructions and the last message always stay
                messages = [*start, *messages[2:]]
        does = self.answer(messages, tools)
        text, calls = does.get("text", ""), does.get("calls") or []
        words = [text[i:i + 12] for i in range(0, len(text), 12)]
        if native:
            say = lambda message, **end: (json.dumps({"model": self.model, "message": {"role": "assistant", "content": "", **message}, "done": False, **end}) + "\n").encode()
            made = [{"id": f"call_{i}", "function": {"index": i, "name": n, "arguments": a}} for i, (n, a) in enumerate(calls)]
            if not body.get("stream"):
                return http.send(200, {"message": {"role": "assistant", "content": text, **({"tool_calls": made} if made else {})}, "done": True, "done_reason": "stop"})
            return http.stream([*([say({"thinking": does["thinking"]})] if does.get("thinking") else []), *[say({"content": w}) for w in words],
                                *([say({"tool_calls": made})] if made else []), say({}, done=True, done_reason="stop")], "application/x-ndjson")
        made = [{"index": i, "id": f"call_{i}", "type": "function", "function": {"name": n, "arguments": json.dumps(a)}} for i, (n, a) in enumerate(calls)]
        ending = "tool_calls" if made else "stop"
        if not body.get("stream"):
            return http.send(200, {"choices": [{"message": {"role": "assistant", "content": text, **({"tool_calls": made} if made else {})}, "finish_reason": ending}]})
        say = lambda delta, end=None: f"data: {json.dumps({'choices': [{'index': 0, 'delta': delta, 'finish_reason': end}]})}\n\n".encode()
        return http.stream([*([say({"reasoning_content": does["thinking"]})] if does.get("thinking") else []), *[say({"content": w}) for w in words],
                            *([say({"tool_calls": made})] if made else []), say({}, ending), b"data: [DONE]\n\n"], "text/event-stream")
