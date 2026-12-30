"""
The few pages the server writes itself, for when the app isn't there to be shown: a browser that isn't paired yet, a server that
can't start, a question asked on the way back from a health system. They look like the app's sign-in screen, and carry everything
they need: whoever sees one may not be allowed anything else, and some have a policy that lets nothing load.
"""

from __future__ import annotations

import html
from functools import lru_cache
from typing import Optional

from app.core import config

# The colors are the app's own (app.css): the card, the fields and the main button of its sign-in screen.
STYLE = """
:root{color-scheme:light dark;--bg:#f6f7f9;--surface:#fff;--border:#e3e6eb;--strong:#cfd4dc;--text:#111827;--muted:#5f6673;--fill:#d6204a;--ring:#d6204a;--glow:#fbe9ed;--bad:#c81e1e}
@media (prefers-color-scheme:dark){:root{--bg:#0b0b0e;--surface:#131317;--border:#26262c;--strong:#37373f;--text:#f4f4f5;--muted:#96969f;--fill:#e0294f;--ring:#ff6b8b;--glow:#39212a;--bad:#f87171}}
*{box-sizing:border-box}
body{margin:0;min-height:100vh;display:grid;place-items:center;padding:20px;background:var(--bg);color:var(--text);font:14px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,"Helvetica Neue",Arial,sans-serif;-webkit-text-size-adjust:100%}
main{width:100%;max-width:420px;padding:28px;background:var(--surface);border:1px solid var(--border);border-radius:12px;box-shadow:0 1px 2px rgba(16,24,40,.05),0 1px 3px rgba(16,24,40,.06);overflow-wrap:anywhere}
.wordmark{display:block;height:22px;margin-bottom:22px}
h1{font-size:21px;line-height:1.25;font-weight:650;letter-spacing:-.01em;margin:0 0 6px}
p{margin:0 0 12px;color:var(--muted)}
form{margin:18px 0 0}main>:last-child{margin-bottom:0}form>:last-child{margin-bottom:0}
label{display:block;margin-bottom:6px;color:var(--muted)}
input:not([type=hidden]){display:block;width:100%;font:inherit;font-size:16px;color:inherit;background:var(--surface);border:1px solid var(--strong);border-radius:9px;padding:9px 11px;outline:none;margin-bottom:12px}
@media (forced-colors:active){input:focus{outline:2px solid Highlight!important;outline-offset:1px}}
input:focus{border-color:var(--ring);box-shadow:0 0 0 3px var(--glow)}
input.code{letter-spacing:.08em;text-transform:uppercase}input.code::placeholder{color:var(--muted);opacity:.7}
button{display:block;width:100%;font:inherit;font-weight:600;padding:9px 13px;margin-bottom:10px;border-radius:9px;border:1px solid var(--strong);background:var(--surface);color:var(--text);cursor:pointer}
button.main{background:var(--fill);border-color:var(--fill);color:#fff}
button:focus-visible{outline:2px solid var(--ring);outline-offset:2px}
.bad{color:var(--bad)}.small{font-size:12.5px;margin-top:14px}
code{font:.92em ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;color:var(--text)}
"""


@lru_cache(maxsize=1)
def _wordmark() -> str:
    try:
        return (config.APP_DIR / "static" / "img" / "wordmark.svg").read_text(encoding="utf-8").strip()
    except OSError:
        return f"<p><b>{html.escape(config.APP_NAME)}</b></p>"


def page(title: str, body: str, tab: str = "") -> str:
    """A whole page: ``title`` is its heading, as plain text, and ``body`` the HTML under it. ``tab`` is what the browser's tab says."""
    return ('<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<meta name="referrer" content="no-referrer"><title>{html.escape(tab or title, quote=False)}</title><style>{STYLE}</style></head>'
            f"<body><main>{_wordmark()}<h1>{html.escape(title, quote=False)}</h1>{body}</main></body></html>")


def said(text: str) -> str:
    """What went wrong with what was just sent, above the form that takes it again."""
    return f'<p class="bad" role="alert" id="said">{html.escape(text)}</p>' if text else ""


def wrong(text: Optional[str]) -> str:
    """For the field that goes with it: a screen reader, which starts in the field, says it there."""
    return ' aria-invalid="true" aria-describedby="said"' if text else ""
