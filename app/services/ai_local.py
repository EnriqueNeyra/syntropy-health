"""
Local models: AI servers on this computer or another one on the home network.

Ollama, LM Studio, oMLX, Jan, llama.cpp's ``llama-server``, vLLM and LocalAI all serve the OpenAI Chat Completions API, so the
assistant talks to them with the same adapter as OpenAI; only the address differs. This module finds servers running on
the usual ports, tidies up addresses people type, tells private addresses from public ones (plain HTTP is fine on a
home network, not across the internet) and estimates how much of a model's context window a summary can use.
"""

from __future__ import annotations

import asyncio
import contextlib
import ipaddress
import re
import socket
from pathlib import Path
from typing import Any, Awaitable, Callable, Optional
from urllib.parse import urlsplit, urlunsplit

import httpx

# Port, name and how the server labels its models ("owned_by"), most common first.
KNOWN_SERVERS: list[tuple[int, str]] = [
    (11434, "Ollama"),
    (1234, "LM Studio"),
    (11435, "oMLX"),          # its own default is 8000, which this app has, so people move it to this one
    (1337, "Jan"),
    (9931, "llama.cpp"),
    (8080, "llama.cpp"),      # its default until 2026
    (8000, "vLLM"),
]
OWNER_NAMES = {"llamacpp": "llama.cpp", "vllm": "vLLM", "omlx": "oMLX", "localai": "LocalAI", "organization_owner": "LM Studio"}
# "owned_by" of a model that runs where it's listed. The last two are Jan's, which has "remote" for the ones it passes on. Any
# other label can be a gateway's: LiteLLM and Open WebUI say "openai" of whatever is behind them. So can LocalAI's.
RUNS_ITS_OWN = {*OWNER_NAMES, "llama.cpp", "mlx"} - {"localai"}
# Models a server lists beside the ones that can answer a question.
NOT_CHAT = re.compile(r"embed|rerank|whisper|(^|[-_/.])(bge|e5|gte|tts|colbert)([-_.]|$)", re.I)

# Tailscale gives each device an address in 100.64.0.0/10 (carrier-grade NAT space, never on the public internet).
TAILSCALE = ipaddress.ip_network("100.64.0.0/10")
PRIVATE_SUFFIXES = (".local", ".lan", ".home", ".internal", ".home.arpa", ".ts.net", ".localhost")

# A model in Ollama's list that runs on Ollama's own servers: this computer only passes the question on to them.
CLOUD_MODEL = re.compile(r":([\w.-]+-)?cloud$", re.I)
CLOUD_HOST, CLOUD_NAME = "ollama.com", "Ollama Cloud"
SHOWN_BY_OLLAMA = {"model_info", "details", "capabilities", "modelfile", "remote_host", "remote_model"}     # any of them in /api/show's answer

DEFAULT_CONTEXT_TOKENS = 8192
OLLAMA_DEFAULT_CONTEXT = 4096     # what Ollama uses when nothing sets it, on a computer with under 24 GB for the model
OLLAMA_ROOM = 16_384              # what's asked for instead: every lookup and a few results, in about 1 GB more for a 4B model
_little_room: set[str] = set()     # Ollama servers found to use that default: how much memory they have for models doesn't change
_not_ollama: set[str] = set()      # services on the internet that turned out to be something else, so they aren't asked again
ASK_TIMEOUT = httpx.Timeout(5.0)      # for what a server says about itself
LOAD_TIMEOUT = httpx.Timeout(300.0, connect=5.0)      # a large model read from a slow disk
WHERE_WAIT = (5.0, 2.0)               # to say where a model runs, and for the next answer once one of them didn't come


def in_docker() -> bool:
    return Path("/.dockerenv").exists()


def normalize_base_url(text: str) -> str:
    """'studio.local:11434' → 'http://studio.local:11434/v1'. Keeps a path the person typed (e.g. '/api/v1')."""
    text = (text or "").strip()
    if not text:
        raise ValueError("Enter the server's address, for example localhost:11434 or 192.168.1.20:1234.")
    if "://" not in text:
        text = f"http://{text}"
    parts = urlsplit(text)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise ValueError("That doesn't look like a server address. Try something like studio.local:11434.")
    if "@" in parts.netloc:
        # The address is shown to everyone who uses Ask; a key is kept encrypted and shown to no one.
        raise ValueError("Leave the user name and password out of the address. If the server needs a key, put it in "
                         "the key field.")
    path = parts.path.rstrip("/")
    for suffix in ("/chat/completions", "/models"):   # pasted a full endpoint
        path = path.removesuffix(suffix)
    if not path:
        path = "/v1"
    return urlunsplit((parts.scheme, parts.netloc, path, "", ""))


def shown_address(base_url: str) -> str:
    """An address as it's shown: a user name and password saved in one before they were refused become ***."""
    parts = urlsplit(base_url or "")
    if "@" not in parts.netloc:
        return base_url
    return urlunsplit((parts.scheme, "***@" + parts.netloc.rsplit("@", 1)[1], parts.path, parts.query, parts.fragment))


def _roots(base_url: str) -> list[str]:
    """Where the vendor's own endpoints can be: beside /v1, which isn't the server's root behind a proxy that gives it a path."""
    return list(dict.fromkeys((base_url.removesuffix("/v1").rstrip("/"), root_url(base_url))))


def root_url(base_url: str) -> str:
    """The server's root (without /v1), for the vendor's own endpoints such as Ollama's /api/show."""
    parts = urlsplit(base_url)
    return urlunsplit((parts.scheme, parts.netloc, "", "", ""))


def host_of(base_url: str) -> str:
    host = urlsplit(base_url).hostname or ""
    with contextlib.suppress(UnicodeError):
        host = host.encode("idna").decode()     # bücher.example is xn--bcher-kva.example, as the page's own vendorKey has it
    return host


def server_of(base_url: str) -> str:
    """The server at an address, as it's named to people and in what they agree to: its host, and its port unless that's
    HTTPS's own. Another port of the same computer is another server. The page's own vendorKey has it the same way."""
    parts, host = urlsplit(base_url), host_of(base_url)
    port = None
    with contextlib.suppress(ValueError):
        port = parts.port
    port = port or (80 if parts.scheme == "http" else 443)
    return host if port == 443 else f"[{host}]:{port}" if ":" in host else f"{host}:{port}"


def _private_ip(ip: str) -> bool:
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return False
    return addr.is_private or addr.is_loopback or addr.is_link_local or (addr.version == 4 and addr in TAILSCALE)


def is_private_host(host: str) -> bool:
    """True for this computer, the home network and Tailscale; false for anything reachable from the internet."""
    host = (host or "").strip("[]").lower()
    if (known := private_by_name(host)) is not None:
        return known
    try:
        infos = socket.getaddrinfo(host, None)
    except OSError:
        return False
    addresses = {info[4][0] for info in infos}
    return bool(addresses) and all(_private_ip(a) for a in addresses)


def private_by_name(host: str) -> Optional[bool]:
    """is_private_host as far as the name says it, or None when only looking it up would."""
    if not host:
        return False
    try:
        ipaddress.ip_address(host)
        return _private_ip(host)        # an address, not a name: nothing to look up
    except ValueError:
        pass
    return True if host in ("localhost", "host.docker.internal") or host.endswith(PRIVATE_SUFFIXES) or "." not in host else None


def runs_in_cloud(model: Optional[str]) -> bool:
    return bool(CLOUD_MODEL.search(model or ""))


def describe_address(base_url: str) -> dict[str, Any]:
    parts = urlsplit(base_url)
    private = is_private_host(parts.hostname or "")
    return {"base_url": base_url, "private": private, "https": parts.scheme == "https",
            # Plain HTTP across the internet exposes the questions and health data on the way.
            "needs_confirmation": parts.scheme == "http" and not private}


def _headers(key: Optional[str]) -> dict[str, str]:
    return {"authorization": f"Bearer {key}"} if key else {}


async def _models(client: httpx.AsyncClient, base_url: str,
                  key: Optional[str] = None) -> tuple[str, list[dict[str, Any]], list[dict[str, Any]]]:
    """(server name hint, models, all it lists as it lists them) from GET /models. Raises httpx errors when nothing answers."""
    resp = await client.get(f"{base_url}/models", headers=_headers(key))
    resp.raise_for_status()
    rows = _rows(resp.json()) or []
    models = [{"id": n, **({"cloud": True} if runs_in_cloud(n) else {})} for r in rows if not NOT_CHAT.search(n := str(r["id"]))]
    return next((OWNER_NAMES[o] for r in rows if (o := _label(r)) in OWNER_NAMES), ""), models, rows


def _rows(body: Any) -> Optional[list[dict[str, Any]]]:
    """The models in an answer to GET /models, or None if it isn't a list of them."""
    if isinstance(body, dict) and "data" in body:
        body = body["data"] or []
    return [r for r in body if isinstance(r, dict) and r.get("id")] if isinstance(body, list) else None


def _label(row: dict[str, Any]) -> str:
    return str(row.get("owned_by") or "").lower()


def _is_ollama(rows: Optional[list[dict[str, Any]]]) -> bool:
    """Ollama labels each model with the namespace in its name. Others answer at Ollama's addresses too, and LocalAI does so for
    models it passes on, without a word of that: only an Ollama's silence about it means that the model runs there."""
    return bool(rows) and all(_label(r) in ("library", *str(r["id"]).lower().split("/")[-2:-1]) for r in rows)


def _by_label(rows: list[dict[str, Any]], model: str, itself: Optional[str]) -> Optional[str]:
    """Where a model's questions are passed on to, going by how a server labels it: None when it runs there, and ``itself``
    when that can't be told. One that isn't listed is taken for any of them."""
    labels = {_label(r) for r in rows}
    own = {_label(r) for r in rows if str(r["id"]) == model} or labels
    if "library" in labels or "ollama" in own:      # an Ollama, or Open WebUI in front of one, that hasn't said where it runs
        return CLOUD_HOST
    return None if own and own <= RUNS_ITS_OWN else itself


def _elsewhere(described: dict[str, Any]) -> Optional[str]:
    """The server that Ollama passes a model's questions on to, from what it says about the model. The name needn't show it."""
    if not (described.get("remote_host") or described.get("remote_model")):
        return None
    address = str(described.get("remote_host") or "")
    address = address if "://" in address else f"https://{address}"
    return CLOUD_HOST if host_of(address) in ("", CLOUD_HOST) else server_of(address)


def _same_model(listed: dict[str, Any], model: str) -> bool:
    return model.lower().removesuffix(":latest") in {str(listed.get(k) or "").lower().removesuffix(":latest") for k in ("name", "model")}


def _body(resp: Optional[httpx.Response]) -> Any:
    """What a server answered, or None if that can't be read."""
    try:
        return resp.json() if resp is not None and resp.status_code == 200 else None
    except ValueError:
        return None


async def _tags(get: Callable[[str], Awaitable[Optional[httpx.Response]]], base_url: str) -> Optional[list[dict[str, Any]]]:
    """Ollama's own list of its models, which says more than /v1/models does. None from a server that isn't Ollama."""
    for root in _roots(base_url):
        body = _body(await get(f"{root}/api/tags"))
        if isinstance(body, dict) and isinstance(body.get("models"), list):
            return [m for m in body["models"] if isinstance(m, dict)]
    return None


async def _is_lmstudio(get: Callable[[str], Awaitable[Optional[httpx.Response]]], base_url: str) -> bool:
    """LM Studio lists nothing at /v1/models while no model is loaded, if it's set not to load one when it's asked for. Its own
    list has them all. Older versions have only the second address."""
    for root in _roots(base_url):
        for path, name in (("/api/v1/models", "models"), ("/api/v0/models", "data")):
            body = _body(await get(f"{root}{path}"))
            rows = body.get(name) if isinstance(body, dict) else None
            if isinstance(rows, list) and any(isinstance(r, dict) and "max_context_length" in r for r in rows):
                return True
    return False


async def _at_home(base_url: str) -> bool:
    return await asyncio.to_thread(is_private_host, urlsplit(base_url).hostname or "")


async def _describe(client: httpx.AsyncClient, base_url: str, models: list[dict[str, Any]], rows: list[dict[str, Any]],
                    key: Optional[str] = None) -> dict[str, Optional[str]]:
    """Where a server passes each of its models on to, as passes_on_to has it, from what it lists. Adds to the models what
    Ollama says of them: their size, and which ones run in its cloud."""
    async def get(url: str) -> Optional[httpx.Response]:
        try:
            return await client.get(url, headers=_headers(key))
        except httpx.HTTPError:
            return None
    itself = server_of(base_url) if await _at_home(base_url) else None
    where = {m["id"]: _by_label(rows, m["id"], itself) for m in models}
    listed = None if {_label(r) for r in rows} <= RUNS_ITS_OWN else await _tags(get, base_url)
    for m in models if listed is not None else []:
        if row := next((r for r in listed if _same_model(r, m["id"])), None):
            if to := _elsewhere(row):
                where[m["id"]], m["cloud"] = to, True
            else:
                if _is_ollama(rows):
                    where[m["id"]] = None
                if row.get("size") and not m.get("cloud"):
                    m["size"] = row["size"]
    return {m: CLOUD_HOST if not to and itself and runs_in_cloud(m) else to for m, to in where.items()}


async def models_passed_on(base_url: str, models: list[dict[str, Any]], rows: list[Any], key: Optional[str] = None) -> dict[str, Optional[str]]:
    """_describe for a list of models that came from somewhere else."""
    async with httpx.AsyncClient(timeout=ASK_TIMEOUT) as client:
        return await _describe(client, base_url, models, _rows(rows) or [], key)


async def passes_on_to(base_url: str, model: str, key: Optional[str] = None) -> Optional[str]:
    """The server that this one passes a model's questions on to, or None when the model runs on it, as the server says just now.

    Ollama answers for its cloud models as if they ran on this computer, and they can have any name; a gateway such as LiteLLM
    does for every company's. When a server at home doesn't say, the answer is Ollama's cloud if it's an Ollama, and otherwise
    the server itself: the person is asked once, about that server, rather than having their records leave without knowing.
    Raises httpx.TransportError when nothing is there, and httpx.HTTPStatusError when the server wants another key."""
    private = await _at_home(base_url)
    if private and runs_in_cloud(model):
        return CLOUD_HOST
    if not private and base_url in _not_ollama:       # a hosted service, already agreed to as itself
        return None
    itself = server_of(base_url) if private else None
    named_cloud = CLOUD_HOST if runs_in_cloud(model) else None
    quiet = missing = here = False
    async with httpx.AsyncClient() as client:
        async def ask(method: str, url: str, **more: Any) -> Optional[httpx.Response]:
            nonlocal quiet
            try:
                resp = await client.request(method, url, headers=_headers(key), timeout=WHERE_WAIT[quiet], **more)
            except (httpx.ConnectError, httpx.ConnectTimeout):
                raise
            except httpx.HTTPError:
                quiet = True
                return None
            quiet = quiet or resp.status_code >= 500
            return resp

        async def get(url: str) -> Optional[httpx.Response]:
            return await ask("GET", url)
        for root in _roots(base_url):
            resp = await ask("POST", f"{root}/api/show", json={"model": model})
            missing = missing or (resp is not None and resp.status_code == 404)
            shown = _body(resp)
            if isinstance(shown, dict) and SHOWN_BY_OLLAMA & shown.keys():
                if to := _elsewhere(shown) or named_cloud:
                    return to
                here = True
                break
        if not here and (listed := await _tags(get, base_url)) is not None:
            row = next((r for r in listed if _same_model(r, model)), None)
            if to := (_elsewhere(row) if row else None if missing else CLOUD_HOST) or named_cloud:
                return to
            here = True         # or it doesn't have the model, and says so when asked
        if here and not private:
            return None
        resp = await get(f"{base_url}/models")
        if private and resp is not None and resp.status_code == 401:
            resp.raise_for_status()
        rows = _rows(_body(resp))
        if here and (_is_ollama(rows) or rows == []):
            return None
        if rows == [] and private and await _is_lmstudio(get, base_url):
            return None
    further = _by_label(rows or [], model, itself)
    if rows and not (private or quiet or further):
        _not_ollama.add(base_url)
    return further


async def _probe(client: httpx.AsyncClient, host: str, port: int, name: str) -> Optional[dict[str, Any]]:
    base_url = f"http://{host}:{port}/v1"
    try:
        hint, models, rows = await _models(client, base_url)
    except (httpx.HTTPError, ValueError):
        return None
    where = await _describe(client, base_url, models, rows)
    shown_host = "this computer" if host in ("127.0.0.1", "localhost", "host.docker.internal") else host
    return {"name": hint or name, "base_url": base_url, "where": shown_host, "models": models, "passed_on": where}


async def detect(skip_port: Optional[int] = None) -> list[dict[str, Any]]:
    """AI servers answering on the usual ports of this computer (from Docker, the computer running the container)."""
    host = "host.docker.internal" if in_docker() else "localhost"
    timeout = httpx.Timeout(2.0, connect=0.5)
    async with httpx.AsyncClient(timeout=timeout) as client:
        found = await asyncio.gather(*(_probe(client, host, port, name) for port, name in KNOWN_SERVERS
                                       if port != skip_port))
    return [f for f in found if f]


async def check(base_url: str, key: Optional[str] = None) -> dict[str, Any]:
    """Connects to a server the person named and lists its models."""
    async with httpx.AsyncClient(timeout=httpx.Timeout(8.0, connect=4.0)) as client:
        try:
            hint, models, rows = await _models(client, base_url, key)
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code in (401, 403):
                raise ValueError("The server wants an API key. Add the key it was started with.") from exc
            raise ValueError(f"The server answered with an error ({exc.response.status_code}). Check the address; "
                             "most servers expect it to end in /v1.") from exc
        except httpx.HTTPError as exc:
            raise ValueError(f"Nothing answered at {shown_address(base_url)} ({exc.__class__.__name__}). Check that the server is "
                             "running and allows connections from other devices.") from exc
        except ValueError as exc:
            raise ValueError("Something answered, but it isn't an OpenAI-compatible AI server.") from exc
        where = await _describe(client, base_url, models, rows, key)
    return {"name": hint, "models": models, "passed_on": where, **(await asyncio.to_thread(describe_address, base_url)),
            "base_url": shown_address(base_url)}


async def context_info(base_url: str, model: str, key: Optional[str] = None) -> dict[str, Any]:
    """{"tokens", "server": "ollama" | "lmstudio" | "llamacpp" | "openai" | None, "measured": whether the server said what
    the model really has}. Otherwise tokens is a cautious guess, or None for a model that runs in a cloud, which has room."""
    if runs_in_cloud(model):
        return {"tokens": None, "server": "ollama", "measured": False}
    root = root_url(base_url)
    async with httpx.AsyncClient(timeout=ASK_TIMEOUT) as client:
        for ask in (_ollama_context, _lmstudio_context, _listed_context, _llamacpp_context):
            try:
                if found := await ask(client, _headers(key), root, base_url, model):
                    return found
            except (httpx.ConnectError, httpx.ConnectTimeout):
                break           # nothing's there to ask the rest of
            except (httpx.HTTPError, ValueError, AttributeError, TypeError):
                continue
    return {"tokens": DEFAULT_CONTEXT_TOKENS, "server": None, "measured": False}


async def make_room(base_url: str, model: str, key: Optional[str] = None) -> dict[str, Any]:
    """context_info for a question about to be asked, with the model loaded: until it is, nothing says what it will hold,
    and the first request would be cut to fit without a word.

    Ollama gives every model 4,096 tokens on a computer with under 24 GB for them, whatever the model can take, which is
    less than the instructions and one lookup. Left at that, it's loaded with more, and "num_ctx" says what each request
    has to ask for. A length the person chose, on the model or for Ollama, is theirs and stays.

    The length that counts is the request's, not the one it's loaded with: when another app loaded it with 8,192, a request
    that doesn't ask for the same has it loaded again with Ollama's own, and is cut to that. So what it has is asked for."""
    info = await context_info(base_url, model, key)
    if info["tokens"] is None:
        return info
    known = info["server"] == "ollama" and base_url in _little_room       # so it isn't loaded twice, once to find that out
    by_itself = False           # loaded just now with what Ollama gives it, which a request that asks for nothing gets too
    if not info["measured"] and not known and info["server"] in ("ollama", "lmstudio") and await _load(info["server"], base_url, model, key):
        info, by_itself = await context_info(base_url, model, key), True
    if info["server"] != "ollama" or not (info["measured"] or known):
        return info
    limits = await _ollama_limits(base_url, model, key)
    if limits is None:
        return info
    chosen, most = limits
    if info["measured"] and info["tokens"] != chosen and not by_itself and (chosen or info["tokens"] > OLLAMA_DEFAULT_CONTEXT):
        return {**info, "num_ctx": info["tokens"]}
    room = min(OLLAMA_ROOM, most or OLLAMA_ROOM)
    if chosen or room <= info["tokens"]:
        return info
    if info["tokens"] == OLLAMA_DEFAULT_CONTEXT:
        _little_room.add(base_url)
    if not await _load("ollama", base_url, model, key, room):
        # Not enough memory for it, say: as it was.
        if not info["measured"] and await _load("ollama", base_url, model, key):
            info = await context_info(base_url, model, key)
        return info
    return {**info, "tokens": room, "measured": True, "num_ctx": room}


def _room(tokens: Any, server: str, measured: bool) -> Optional[dict[str, Any]]:
    if isinstance(tokens, bool) or not isinstance(tokens, int) or tokens <= 0:
        return None
    return {"tokens": tokens, "server": server, "measured": measured}


def _num_ctx(shown: dict[str, Any]) -> Optional[int]:
    """The context length set on the model itself, from what Ollama shows of it."""
    for line in (shown.get("parameters") or "").splitlines():
        bits = line.split()
        if len(bits) == 2 and bits[0] == "num_ctx" and bits[1].isdigit():
            return int(bits[1])
    return None


async def _ollama_context(client: httpx.AsyncClient, headers: dict[str, str], root: str, base_url: str, model: str) -> Optional[dict[str, Any]]:
    """What the loaded model really has (it depends on the server's settings and the computer's memory, and can change on
    a reload), else what was set for it, else Ollama's small default."""
    resp = await client.get(f"{root}/api/ps", headers=headers)
    if resp.status_code == 200:
        for loaded in resp.json().get("models") or []:
            if model in (loaded.get("name"), loaded.get("model"), str(loaded.get("name")).removesuffix(":latest")):
                if found := _room(loaded.get("context_length"), "ollama", True):
                    return found
    resp = await client.post(f"{root}/api/show", json={"model": model}, headers=headers)
    if resp.status_code != 200:
        return None
    shown = resp.json()
    if _elsewhere(shown):       # a cloud model under a name that doesn't say so
        return {"tokens": None, "server": "ollama", "measured": False}
    return (_room(shown.get("serving_context_length"), "ollama", True) or _room(_num_ctx(shown), "ollama", False)
            or _room(OLLAMA_DEFAULT_CONTEXT, "ollama", False))


async def _ollama_limits(base_url: str, model: str, key: Optional[str]) -> Optional[tuple[Optional[int], Optional[int]]]:
    """(the context length someone chose for this model, the most it can take). None when Ollama doesn't say: nothing is
    changed on a guess."""
    try:
        async with httpx.AsyncClient(timeout=ASK_TIMEOUT) as client:
            resp = await client.post(f"{root_url(base_url)}/api/show", json={"model": model}, headers=_headers(key))
        if resp.status_code != 200:
            return None
        shown = resp.json()
        most = next((v for k, v in (shown.get("model_info") or {}).items() if k.endswith(".context_length") and isinstance(v, int)), None)
        return shown.get("serving_context_length") or _num_ctx(shown), most
    except (httpx.HTTPError, ValueError, AttributeError, TypeError):
        return True, None


async def _lmstudio_context(client: httpx.AsyncClient, headers: dict[str, str], root: str, base_url: str, model: str) -> Optional[dict[str, Any]]:
    """The length the model was loaded with, or the most it could have. Older versions have only the second address."""
    resp = await client.get(f"{root}/api/v1/models", headers=headers)
    if resp.status_code == 200:
        for m in resp.json().get("models") or []:
            loaded = m.get("loaded_instances") or []
            if model != m.get("key") and model not in [i.get("id") for i in loaded]:
                continue
            for i in sorted(loaded, key=lambda i: i.get("id") != model):
                if found := _room((i.get("config") or {}).get("context_length"), "lmstudio", True):
                    return found
            return _room(m.get("max_context_length"), "lmstudio", False)
    resp = await client.get(f"{root}/api/v0/models/{model}", headers=headers)
    if resp.status_code != 200:
        return None
    info = resp.json()
    return _room(info.get("loaded_context_length"), "lmstudio", True) or _room(info.get("max_context_length"), "lmstudio", False)


async def _listed_context(client: httpx.AsyncClient, headers: dict[str, str], root: str, base_url: str, model: str) -> Optional[dict[str, Any]]:
    """vLLM and oMLX say it in their list of models."""
    resp = await client.get(f"{base_url}/models", headers=headers)
    if resp.status_code != 200:
        return None
    return next((_room(m.get("max_model_len"), "openai", True) for m in resp.json().get("data") or [] if m.get("id") == model), None)


async def _llamacpp_context(client: httpx.AsyncClient, headers: dict[str, str], root: str, base_url: str, model: str) -> Optional[dict[str, Any]]:
    """What one conversation has: the server's context, shared among its slots. It asks which model if it has several."""
    resp = await client.get(f"{root}/props", params={"model": model}, headers=headers)
    if resp.status_code != 200:
        return None
    return _room((resp.json().get("default_generation_settings") or {}).get("n_ctx"), "llamacpp", True)


async def _load(server: str, base_url: str, model: str, key: Optional[str], num_ctx: Optional[int] = None) -> bool:
    """Has the server load a model as a question would, with the settings the person gave it (and num_ctx, for Ollama)."""
    if server == "ollama":
        url, body = f"{root_url(base_url)}/api/generate", {"model": model, "stream": False, **({"options": {"num_ctx": num_ctx}} if num_ctx else {})}
    else:
        url, body = f"{base_url}/chat/completions", {"model": model, "max_tokens": 1, "messages": [{"role": "user", "content": "Hi"}]}
    try:
        async with httpx.AsyncClient(timeout=LOAD_TIMEOUT) as client:
            return (await client.post(url, json=body, headers=_headers(key))).status_code == 200
    except httpx.HTTPError:
        return False
