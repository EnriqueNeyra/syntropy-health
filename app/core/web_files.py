"""The web app's own files, as browsers get them.

There is no build step, so a script asks for the next by its plain name (``./ui.js``), and an upgrade must never leave a browser with
some old scripts and some new. Asking again for every file at every start did that, at the price of about thirty questions to the
server before anything could be drawn: a long wait on a phone away from home, for each of its tabs.

So the page names its files under an address that changes when any of them does (``/static/v-3f9c…/js/app.js``), and a script's own
imports follow it there. What's at such an address never changes, so a browser keeps it for good and asks for nothing. The plain
addresses still work, and are asked about each time as before. Scripts and styles are sent packed, a third of their size or less, and
the page lists the scripts the first screen needs, which the browser would otherwise find out about one level at a time.
"""
from __future__ import annotations

import asyncio
import gzip
import hashlib
import mimetypes
import re
import stat
import threading
from pathlib import Path, PurePosixPath
from typing import NamedTuple, Optional

from starlette.datastructures import Headers
from starlette.exceptions import HTTPException
from starlette.responses import Response
from starlette.staticfiles import StaticFiles
from starlette.types import Scope

FOR_GOOD = "public, max-age=31536000, immutable"
_VERSIONED = re.compile(r"v-([0-9a-f]{16})/(.+)", re.S)
_PACKED = {".js", ".css", ".svg", ".webmanifest", ".json"}
# The first screen's scripts: the app, and Overview, whose parts most other sections share.
_FIRST = ("js/app.js", "js/views/overview.js")
_IMPORT = re.compile(r"""^\s*(?:import|export)\b[^"';]*?(?:\bfrom\s*)?["'](\.{1,2}/[^"']+)["']""", re.M)


class _File(NamedTuple):
    signature: tuple[int, int]      # what the disk says about it: changed means read it again
    body: bytes
    packed: bytes
    etag: str


class WebFiles(StaticFiles):
    def __init__(self, directory: Path) -> None:
        super().__init__(directory=directory)
        self.root = directory
        self._lock = threading.Lock()
        self._files: dict[str, _File] = {}
        self._known: dict[str, tuple[int, int]] = {}        # the files `_version` stands for, as they were then
        self._version = ""
        self._page = ""

    # --- the page -----------------------------------------------------------------------------------------------------

    def page(self) -> str:
        """index.html, naming its files where they can be kept for good. Looks at the disk each time, so a file edited while
        the server runs is new at the next reload. One that can't be read, or that an update under way is just replacing, is left
        out: it's asked about each time, and doesn't take the page with it."""
        with self._lock:
            found = {p.relative_to(self.root).as_posix(): sign for p in self.root.rglob("*") if (sign := _signature(p))}
            if found != self._known or not self._page:
                digest, known = hashlib.sha256(), {}
                for name in sorted(found):      # what's in them: a reinstall can leave the dates and sizes as they were
                    try:
                        body = (self.root / name).read_bytes()
                    except OSError:
                        continue
                    digest.update(f"{name}\0{len(body)}\0".encode())
                    digest.update(body)
                    known[name] = found[name]
                version = digest.hexdigest()[:16]
                base = f"/static/v-{version}/"
                ahead = "".join(f'  <link rel="modulepreload" href="{base}{name}">\n' for name in self._first_scripts())
                page = (self.root / "index.html").read_text(encoding="utf-8").replace('="/static/', f'="{base}')
                self._page = page.replace("</head>", f"{ahead}</head>", 1)
                self._version, self._known = version, known
            return self._page

    def _first_scripts(self) -> list[str]:
        """The scripts `_FIRST` need, each with all it imports, in the order a browser would come across them."""
        found: list[str] = []
        waiting = list(_FIRST)
        while waiting:
            name = waiting.pop(0)
            if name in found or not (self.root / name).is_file():
                continue
            try:
                script = (self.root / name).read_text(encoding="utf-8")
            except OSError:
                continue
            found.append(name)
            for wanted in _IMPORT.findall(script):
                parts: list[str] = []
                for part in (PurePosixPath(name).parent / wanted).parts:
                    if part == ".." and parts:
                        parts.pop()
                    elif part != ".":
                        parts.append(part)
                waiting.append("/".join(parts))
        return found

    # --- the files ----------------------------------------------------------------------------------------------------

    async def get_response(self, path: str, scope: Scope) -> Response:
        versioned = _VERSIONED.fullmatch(path.replace("\\", "/"))
        name = versioned[2] if versioned else path
        response = await self._answer(name, scope)
        # An address from before an upgrade gets what's here now, which isn't what it stands for: not to be kept. Nor is a file that
        # changed since the page was last looked at, whose new address nobody has yet: it was kept as the old one, for good.
        if versioned and versioned[1] == self._version and response.status_code in (200, 206, 304) and self._as_known(name):
            response.headers["Cache-Control"] = FOR_GOOD
        return response

    def _as_known(self, name: str) -> bool:
        return name in self._known and self._known[name] == _signature(self.root / name)

    async def _answer(self, name: str, scope: Scope) -> Response:
        if scope["method"] not in ("GET", "HEAD") or Path(name).suffix not in _PACKED:
            return await super().get_response(name, scope)
        file = await asyncio.to_thread(self._read, name)
        if file is None:
            raise HTTPException(status_code=404)
        asked = Headers(scope=scope)
        headers = {"ETag": file.etag, "Vary": "Accept-Encoding"}
        if file.etag in [tag.strip().removeprefix("W/") for tag in asked.get("if-none-match", "").split(",")]:
            return Response(status_code=304, headers=headers)
        body = file.body
        if "gzip" in asked.get("accept-encoding", "").lower():
            body, headers["Content-Encoding"] = file.packed, "gzip"
        kind = "application/manifest+json" if name.endswith(".webmanifest") else mimetypes.guess_type(name)[0]
        return Response(body, headers=headers, media_type="text/javascript" if name.endswith(".js") else kind)

    def _read(self, name: str) -> Optional[_File]:
        try:
            full, _ = self.lookup_path(name)         # keeps to the folder, whatever the name says
            signature = _signature(Path(full)) if full else None
            if signature is None:
                return None
            kept = self._files.get(name)
            if kept and kept.signature == signature:
                return kept
            body = Path(full).read_bytes()
        except (OSError, ValueError):       # no file can be called that, or it can't be read
            return None
        file = _File(signature, body, gzip.compress(body, 9, mtime=0), f'"{hashlib.sha256(body).hexdigest()[:32]}"')
        if name in self._known:             # by its own name only: some disks have a file under every way of writing it
            self._files[name] = file
        return file


def _signature(path: Path) -> Optional[tuple[int, int]]:
    """Changed means it's another file. None: there's no such file, or not for us."""
    try:
        about = path.stat()
    except (OSError, ValueError):
        return None
    return (about.st_size, about.st_mtime_ns) if stat.S_ISREG(about.st_mode) else None
