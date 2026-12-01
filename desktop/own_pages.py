"""The pages the app writes itself, for when there's nothing else to show: starting up, can't start, can't reach the
household's server, a site that won't open. Their buttons reach the app with sites.OWN_PAGE_TOKEN (see sites.py)."""

from __future__ import annotations

import html
import json
from typing import Optional

import sites

APP_NAME = "Syntropy Health"

# Kinds of db.StartupProblem a backup can help with. A key that doesn't fit, or a newer version's data, isn't damage.
RESTORABLE = {"damaged", "upgrade_failed", "unavailable", "key"}


def _page(body: str) -> str:
    token = json.dumps(sites.OWN_PAGE_TOKEN)
    return f"""<!doctype html><html lang="en"><meta charset="utf-8"><title>{APP_NAME}</title>
<style>
  :root {{ color-scheme: light dark; font: 14px -apple-system, "Segoe UI", system-ui, sans-serif; }}
  body {{ margin: 0; min-height: 100vh; display: grid; place-items: center; background: Canvas; color: CanvasText; }}
  main {{ max-width: 460px; padding: 24px; text-align: center; overflow-wrap: anywhere; }}
  h1 {{ font-size: 20px; margin: 0 0 8px; }} p {{ opacity: .75; line-height: 1.45; }} p.small {{ font-size: 12px; }}
  button {{ font: inherit; padding: 7px 14px; margin: 6px 4px 0; border-radius: 7px; border: 1px solid #8884; background: none; color: inherit; }}
  button.primary {{ background: #d6204a; border-color: #d6204a; color: white; }}
  .wait {{ width: 22px; height: 22px; margin: 0 auto 14px; border-radius: 50%; border: 3px solid #8884; border-top-color: #d6204a; animation: spin 1s linear infinite; }}
  .later {{ opacity: 0; animation: appear .4s 6s forwards; }}
  main.quietly {{ opacity: 0; animation: appear .3s 1s forwards; }}
  @keyframes spin {{ to {{ transform: rotate(1turn); }} }}
  @keyframes appear {{ to {{ opacity: 1; }} }}
</style>
{body}
<script>function send(t) {{
  var m = JSON.stringify({{type: t, token: {token}}});
  if (window.webkit && webkit.messageHandlers.syntropyDesktop) webkit.messageHandlers.syntropyDesktop.postMessage(m);
  else if (window.chrome && chrome.webview) chrome.webview.postMessage(m);
}}</script></html>"""


def _button(label: str, action: str, primary: bool = False) -> str:
    return f"""<button{' class="primary"' if primary else ''} onclick="send('{action}')">{html.escape(label)}</button>"""


def starting_page() -> str:
    """Shown until the server answers. Usually gone within a second or two, so it stays out of sight that long. The
    first start after an update copies and upgrades the database first, which takes minutes with several GB."""
    return _page(f"""<main class="quietly"><div class="wait"></div><h1>Starting {APP_NAME}…</h1>
<p class="later">The first start after an update keeps a copy of your data and then upgrades it. With a lot of data this can take
several minutes. Your records are safe. Leave this open, and keep the computer on and plugged in.</p></main>""")


def encrypting_page(stage: str, percent: Optional[int]) -> str:
    """Once, on the first start of a version that encrypts the database. If it's interrupted, nothing is lost."""
    done = f"{percent}%" if percent is not None else ""
    return _page(f"""<main><div class="wait"></div><h1>{html.escape(stage)}… {done}</h1>
<p>This happens once, and with a lot of data it can take several minutes. Your records are safe, and if this is interrupted it
simply starts again next time. Leave this open, and keep the computer on and plugged in.</p></main>""")


def working_page(title: str, detail: str) -> str:
    return _page(f"""<main><div class="wait"></div><h1>{html.escape(title)}</h1><p>{html.escape(detail)}</p></main>""")


def problem_page(problem: str, kind: str, folder: str, log_file: str, can_unlock: bool = False) -> str:
    buttons = [_button("Try Again", "problem-retry", True)]
    if kind in RESTORABLE:
        buttons.append(_button("Restore from a Backup…", "problem-restore"))
    if kind == "key" and can_unlock:
        buttons.insert(0, _button("Unlock with Your Password", "problem-unlock", True))
    if kind in ("damaged", "key"):
        buttons.append(_button("Set It Aside and Start Fresh…", "problem-fresh"))
    if kind == "too_new":
        buttons.append(_button("Get the Latest Version", "problem-latest"))
    buttons.append(_button("Show Data Folder", "problem-folder"))
    buttons.append(_button("Quit", "problem-quit"))
    return _page(f"""<main><h1>{APP_NAME} can't start</h1><p>{html.escape(problem)}</p>
{''.join(buttons)}
<p class="small">Your data folder is {html.escape(folder)}. Details are in {html.escape(log_file)}.</p></main>""")


def connecting_page(name: str) -> str:
    """While the app asks the household's server to let its window in. Usually gone before it can be seen."""
    return _page(f"""<main class="quietly"><div class="wait"></div><h1>Opening {html.escape(name)}…</h1></main>""")


def unreachable_page(name: str, url: str, reason: str = "") -> str:
    """Shown in the window when the household's server doesn't answer (its computer is asleep, or this one is away)."""
    why = f"<p>{html.escape(reason)}</p>" if reason else ""
    return _page(f"""<main><h1>Can't reach {html.escape(name)}</h1>
<p>{APP_NAME} runs on {html.escape(name)} ({html.escape(url)}). Make sure that computer is on and awake, and that this
computer is on the same network (or on Tailscale).</p>{why}
{_button("Try Again", "retry", True)}{_button("Use a Different Server…", "switch")}</main>""")


def removed_page(name: str, reason: str = "") -> str:
    """The household's server no longer knows this computer: removed in Settings → Security there, or set up again."""
    why = html.escape(reason) if reason else (f"Someone removed it in Settings → Security on {html.escape(name)}, or "
                                              f"{html.escape(name)} was set up again.")
    return _page(f"""<main><h1>This computer isn't paired with {html.escape(name)} any more</h1>
<p>{why} To use it from here again, pair this computer again with a new code from Settings → Security → Pair a computer
on {html.escape(name)}.</p>
{_button("Pair Again…", "pair-again", True)}</main>""")


def webview_too_old_page(name: str) -> str:
    """Windows, with a WebView2 too old to hold the household's server to the key this computer paired with."""
    return _page(f"""<main><h1>Update Microsoft Edge WebView2 to open {html.escape(name)}</h1>
<p>{APP_NAME}'s window is drawn by Microsoft Edge WebView2, and the version on this PC can't check that it's talking to
the {html.escape(name)} this computer paired with, so it doesn't open it. Update WebView2 from Windows Update, or install
it again from Microsoft, then open {APP_NAME} again.</p>
{_button("Use a Different Server…", "switch")}</main>""")


def server_changed_page(name: str, url: str) -> str:
    """Something answered at the household's server's address with another key than the one this computer paired with.
    Nothing was sent to it, and there's no way past this but pairing again (or the real server coming back)."""
    return _page(f"""<main><h1>That isn't the {html.escape(name)} this computer paired with</h1>
<p>The server answering at {html.escape(url)} has a different key from the one this computer paired with, so nothing was
sent to it. Another device may have taken its address on the network, or {html.escape(name)} was reinstalled or
replaced.</p>
<p>If {html.escape(name)} was set up again, pair this computer again with a code from Settings → Security → Pair a computer
there. Otherwise, try again once it's back.</p>
{_button("Try Again", "retry")}{_button("Pair Again…", "pair-again", True)}</main>""")


def load_failed_page(site: str, reason: str) -> str:
    return _page(f"""<main><h1>{html.escape(site)} didn't open</h1><p>{html.escape(reason)}</p>
{_button(f"Back to {APP_NAME}", "go-home", True)}</main>""")
