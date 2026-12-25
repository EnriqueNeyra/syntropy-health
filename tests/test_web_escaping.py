"""The web app's pages escape what they show: html`…` in ui.js does it by itself. The few places that hand the browser HTML as it
is are listed here, so that a new one is looked at before it's added: a record's title can say anything."""

from __future__ import annotations

import re
from collections import Counter
from pathlib import Path

JS = Path(__file__).resolve().parents[1] / "app" / "static" / "js"
UNESCAPED = re.compile(r"\braw\((?!\))|\braw as\b|innerHTML|outerHTML|insertAdjacentHTML|setHTMLUnsafe|createContextualFragment|DOMParser|srcdoc"
                       r"|document\.write|\beval\(|\bnew Function\b")
WIDTH = 90      # how much of each is kept here

# One line for each: the file, and the start of what it hands over. It's the app's own drawing or words, or every value from a
# record, a source, a file or the person in it goes through esc().
AGREED = r"""
ai-logos.js: raw(svg.replace("<svg ", `<svg class="ai-logo ${cls}" aria-hidden="true" `));
brands.js: raw(`<svg viewBox="0 0 24 24" fill="currentColor">${PATHS[brand]}</svg>`)
ai-logos.js: raw(`<span class="ai-logo ai-logo-letter ${cls}" aria-hidden="true">${esc((label || id ||
app.js: innerHTML = "";
ask-panel.js: raw(text.split(new RegExp(`(${pattern})`, "gi")).map((part, i) => (i % 2 ? `<mark>${esc(pa
charts.js: innerHTML = `<summary class="small muted">Show as table</summary>`;
charts.js: insertAdjacentHTML("beforeend", `<div class="table-wrap" tabindex="0"><table class="table"
charts.js: innerHTML = `<div class="empty small">No data points yet.</div>`; return; }
charts.js: innerHTML = svg;
charts.js: innerHTML = svg;
charts.js: innerHTML = svg;
charts.js: innerHTML = svg;
charts.js: innerHTML = svg;
charts.js: innerHTML = found.event.items.map((m) => `<div class="tip-when">${esc(fmtDate(m.t))}</div>
charts.js: innerHTML = `<div class="tip-when">${esc(when)}</div>${rows.map(({ s, p }) => `<div><b>${e
charts.js: innerHTML = `<div class="empty small">No data for this range.</div>`; return; }
charts.js: innerHTML = event.items.map((m) => `<div class="tip-when">${esc(fmtDate(m.t))}</div><div c
charts.js: innerHTML = `<div class="tip-when">${esc(p.tipLabel || fmtDate(p.day))}${p.partial ? " · s
charts.js: innerHTML = `<div class="empty small">No nights in this range.</div>`; return; }
charts.js: innerHTML = `<div class="tip-when">${esc(fmtDate(r.day))}</div><b>${esc(fmt(r.from))} – ${
charts.js: innerHTML = ""; return; }
charts.js: innerHTML = `<div class="empty small">Not enough days with both measures.</div>`; return;
charts.js: innerHTML = `<div class="tip-when">${esc(fmtDate(p.day))}</div><div><b>${esc(fx(p.x))}</b>
model-picker.js: innerHTML = `<div class="model-menu-loading">Finding your models…</div>`;
ui.js: raw(out);
ui.js: innerHTML = render(content);
ui.js: raw(`<svg class="ic ${cls}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-w
ui.js: raw(`<svg class="wordmark" viewBox="21.4 -908.5 7682.6 1162.5" role="img" aria-label="Synt
ui.js: raw(out.join(""));
ui.js: innerHTML = render(html`
ui.js: innerHTML = render(message);   // an alert shows plain text
ui.js: innerHTML = button.querySelector(".info-text")?.innerHTML || "";
ui.js: innerHTML || "";
ui.js: innerHTML = render(html`<div class="menu">${items.map((it, i) => it === "-" ? html`<div cl
views/journal.js: raw(`<svg class="ic" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2
views/overview.js: raw(sparkline(m.spark))}
views/overview.js: raw(w.rows ? `data-rows="${w.rows}" style="--rows:${w.rows}"` : "")}>
views/settings.js: raw(inv.qr) : "";
views/sources.js: insertAdjacentHTML("beforeend", res.results.map((i) => institutionButton(i).value).join(""
views/sources.js: innerHTML = '<span class="spinner"></span> Preparing secure sign-in…';
views/sources.js: raw(res.qr) : "";
views/trends.js: insertAdjacentHTML("beforeend", '<span class="faint">Paler lines: home readings, daily</sp
views/workouts.js: raw(`<svg viewBox="0 0 ${w} ${h}" style="width:100%;background:var(--surface-2, var(--surf
"""


def _uses() -> dict[str, list[str]]:
    """Each use, as its line in AGREED, with where it is."""
    found: dict[str, list[str]] = {}
    for file in sorted(JS.rglob("*.js")):
        name = file.relative_to(JS).as_posix()
        for number, line in enumerate(file.read_text(encoding="utf-8").splitlines(), 1):
            if not line.lstrip().startswith(("//", "/*", "* ")):
                for use in UNESCAPED.finditer(line):
                    found.setdefault(f"{name}: {line[use.start():][:WIDTH].rstrip()}", []).append(f"{name}:{number}")
    return found


def test_only_agreed_places_hand_the_browser_html_as_it_is():
    uses, agreed = _uses(), Counter(line for line in AGREED.splitlines() if line)
    new = [f"{places[-1]} hands the browser HTML as it is. Use html`…`, or put esc() around every value and add this line to AGREED in "
           f"tests/test_web_escaping.py: {line}" for line, places in uses.items() if len(places) > agreed[line]]
    gone = [f"Take this line out of AGREED in tests/test_web_escaping.py, nothing uses it any more: {line}"
            for line, count in agreed.items() if count > len(uses.get(line, []))]
    assert not new + gone, "\n".join(new + gone)
