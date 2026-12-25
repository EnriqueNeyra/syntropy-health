// Send feedback: what someone writes goes to Syntropy Labs from inside the app, with no GitHub account. The server passes it
// on (app/api/feedback.py). Everything that goes is on this page before it does. A public issue on GitHub is the other way,
// and the only one for a copy built from the source code. The iPhone app has no form: it offers an email.
import { api, get } from "./api.js";
import { state } from "./app.js";
import { PRIVACY_URL, SOURCE_URL } from "./consent.js";
import { $, busy, html, icon, modal, mount, toast } from "./ui.js";

const MOST = 4000;      // as in app/api/feedback.py
const CONTACT = "contact@syntropylabs.io";

/** "Safari on Mac", "The Windows app"... from a browser's user agent. */
export function browserName(ua) {
  if (!ua) return "Unknown browser";
  const app = /SyntropyHealthDesktop\/[\d.]+ \((Mac|Windows)\)/.exec(ua);
  if (app) return `The ${app[1]} app`;
  const os = /iPhone|iPad/.test(ua) ? (/iPad/.test(ua) ? "iPad" : "iPhone") : /Android/.test(ua) ? "Android"
    : /Mac OS X|Macintosh/.test(ua) ? "Mac" : /Windows/.test(ua) ? "Windows" : /CrOS/.test(ua) ? "ChromeOS" : /Linux/.test(ua) ? "Linux" : "";
  const browser = /Edg\//.test(ua) ? "Edge" : /Firefox\/|FxiOS/.test(ua) ? "Firefox" : /OPR\//.test(ua) ? "Opera"
    : /Chrome\/|CriOS/.test(ua) ? "Chrome" : /Safari\//.test(ua) ? "Safari" : "";
  return browser ? `${browser}${os ? ` on ${os}` : ""}` : os || ua.slice(0, 60);
}

/** Its page in the App Store says that it collects nothing, and Apple counts a form in a page the app shows. As in app/api/feedback.py. */
const inIphoneApp = () => /SyntropyHealthApp\//.test(navigator.userAgent) && !/Android/.test(navigator.userAgent);

/** What this page is open in, from a short list of words: a browser's own text can say more than feedback should. */
function openIn() {
  const ua = navigator.userAgent;
  const phone = /SyntropyHealthApp\/([\d.]+)/.exec(ua);
  if (phone) return `The ${inIphoneApp() ? "iPhone" : "Android"} app ${phone[1]}`;
  const name = browserName(ua);
  return name === ua.slice(0, 60) ? "" : name;
}

// What's been written and not sent, for as long as the page is open: closing the dialog, or a relay that can't be reached,
// loses nothing. It has the same id until the words change, so that sending it twice still leaves one of it.
let draft = null;
const newId = () => Array.from(crypto.getRandomValues(new Uint8Array(16)), (b) => b.toString(16).padStart(2, "0")).join("");
function currentDraft() {
  const whose = state.status?.account?.id ?? null;
  if (draft?.whose !== whose) draft = { whose, id: newId(), words: "", email: "" };
  return draft;
}

let opening = false;
/** `button` is what was pressed. It shows that something's happening while the server asks whether feedback is open, which
 * takes a few seconds when it can't reach anyone. `ready` is called just before the dialog opens. */
export async function openFeedback(button, ready) {
  if (opening) return;
  opening = true;
  try {
    const about = await busy(button, () => get("/api/feedback", undefined, { fresh: true }));
    // A button that's off for a moment loses the keyboard's place, which the dialog gives back when it closes.
    if (button?.isConnected && document.activeElement === document.body) button.focus({ preventScroll: true });
    ready?.();
    if (inIphoneApp()) writeAnEmail(about); else if (about.available) writeHere(about); else reportOnGitHub(about);
  } catch (err) { ready?.(); toast(err.message, "bad"); }
  finally { opening = false; }
}

function writeHere(about) {
  const kept = currentDraft(), browser = openIn();
  const goes = [`Syntropy Health ${about.version}`, about.install, about.system, browser].filter(Boolean).join(", ");
  const m = modal({
    title: "Send feedback",
    body: html`<form id="fb-form" class="stack" novalidate>
      <div><label class="label" for="fb-words">What happened, or what would you like?</label>
        <textarea class="input" id="fb-words" rows="6" maxlength="${MOST}" aria-describedby="fb-care fb-left">${kept.words}</textarea>
        <div class="hint" id="fb-care">Leave out names and health details.</div>
        <div class="hint" id="fb-left" aria-live="polite" hidden></div></div>
      <div><label class="label" for="fb-email">Email, in case we reply (optional)</label>
        <input class="input" id="fb-email" type="email" autocomplete="email" autocapitalize="off" spellcheck="false" maxlength="254" value="${kept.email}" aria-describedby="fb-email-wrong">
        <div class="hint fb-wrong" id="fb-email-wrong" role="alert"></div></div>
      <div class="fb-terms"><p>Sent with it: ${goes}.</p>
        <p>Read by Claude, Anthropic's AI, and by Syntropy Labs, which deletes its copy within 60 days. A reworded summary, with the version
          and system, may be public on GitHub. <a href="${PRIVACY_URL}" target="_blank" rel="noopener">Privacy</a></p></div>
      <div id="fb-problem" role="alert"></div>
    </form>`,
    footer: html`<button class="btn btn-ghost fb-github" type="button" data-github>Report on GitHub instead</button>
      <button class="btn" type="button" data-cancel>Cancel</button>
      <button class="btn btn-primary" type="submit" form="fb-form" data-send>Send</button>`,
  });
  const words = $("#fb-words", m.el), email = $("#fb-email", m.el), left = $("#fb-left", m.el), send = $("[data-send]", m.el);
  const problem = $("#fb-problem", m.el), wrong = $("#fb-email-wrong", m.el);
  const typed = () => {
    if (words.value !== kept.words || email.value !== kept.email) Object.assign(kept, { id: newId(), words: words.value, email: email.value });
    send.disabled = !words.value.trim();
    const room = MOST - words.value.length;
    left.hidden = room > 200;
    left.textContent = room > 200 ? "" : room === 1 ? "1 character left" : `${room} characters left`;
  };
  typed();
  words.addEventListener("input", typed);
  email.addEventListener("input", () => { wrong.textContent = ""; email.removeAttribute("aria-invalid"); typed(); });
  $("[data-cancel]", m.el).addEventListener("click", m.close);
  $("[data-github]", m.el).addEventListener("click", () => { m.close(); reportOnGitHub(about); });
  $("#fb-form", m.el).addEventListener("submit", (e) => {
    e.preventDefault();
    if (!words.value.trim() || send.disabled) return;
    if (email.value.trim() && !/^[^\s@<>"',;:]+@[^\s@<>"',;:]+\.[^\s@<>"',;:.]+$/.test(email.value.trim())) {
      wrong.textContent = "Check this address.";
      email.setAttribute("aria-invalid", "true");
      email.focus();
      return;
    }
    mount(problem, "");
    // What's being sent is what's on the page until it's known whether it went.
    words.readOnly = email.readOnly = true;
    send.textContent = "Sending…";
    busy(send, async () => {
      try {
        await api("/api/feedback", { method: "POST", keepCache: true, body: { id: kept.id, words: kept.words, email: kept.email.trim(), browser } });
        if (draft === kept) draft = null;
        m.close();
        toast("Sent. Thank you.", "good");
      } catch (err) {
        // No answer from this server at all, or none it could read from the relay: nobody can say whether it went.
        const maybe = err.body?.maybe ?? !err.status;
        if (!m.el.isConnected) { toast(`Your feedback ${maybe ? "may not have been" : "wasn't"} sent. It's kept under Send feedback.`, "bad"); return; }
        mount(problem, html`<div class="banner bad"><div class="grow"><p><b>${maybe ? "It may not have been sent." : "It wasn't sent."}</b> ${err.message}</p>
          <p>${maybe ? "Trying again won't send it twice. " : ""}What you wrote stays here until you close Syntropy Health.</p></div>
          <button class="btn btn-sm" type="button" data-copy>${icon("copy")}<span>Copy it</span></button></div>`);
        $("[data-copy]", problem).addEventListener("click", () => copy(kept.words));
        problem.scrollIntoView({ block: "nearest" });
      } finally {
        words.readOnly = email.readOnly = false;
        send.textContent = problem.childElementCount ? "Try again" : "Send";
      }
    });
  });
}

/** In the iPhone app: the person writes it in their own mail app, and sends it from there or doesn't. */
function writeAnEmail(about) {
  const filled = filledIn(about);
  const body = ["", "", "", ...filled.map(([name, value]) => `${name}: ${value}`)].join("\r\n");
  const m = modal({
    title: "Send feedback",
    body: html`<div class="stack">
      <div><div class="label">Email</div>
        <div class="addr-list"><div class="addr-row"><code class="grow">${CONTACT}</code>
          <button class="btn btn-ghost btn-sm btn-icon" type="button" data-copy aria-label="Copy" title="Copy">${icon("copy")}</button></div></div>
        <div class="hint">Leave out names and health details.</div></div>
      ${filledInForYou(filled)}
    </div>`,
    // The dialog stays after it's tapped, with the address to copy, for a phone that has no mail app.
    footer: html`<button class="btn btn-ghost fb-github" type="button" data-github>Report on GitHub instead</button>
      <button class="btn" type="button" data-cancel>Close</button>
      <a class="btn btn-primary" href="${`mailto:${CONTACT}?subject=${encodeURIComponent("Syntropy Health feedback")}&body=${encodeURIComponent(body)}`}" data-mail>Write an email</a>`,
  });
  $("[data-cancel]", m.el).addEventListener("click", m.close);
  $("[data-copy]", m.el).addEventListener("click", () => copy(CONTACT));
  $("[data-github]", m.el).addEventListener("click", () => { m.close(); reportOnGitHub(about); });
}

/** What a report says about this copy, in the person's words for each. Nothing from the record or about this server's address. */
function filledIn({ version, install, system }) {
  return [["Version", version], ["Installed as", install], ["Open in", [openIn(), system ? `server on ${system}` : ""].filter(Boolean).join(", ")]];
}

const filledInForYou = (filled) => html`<div><div class="label">Filled in for you</div>
  <dl class="kv">${filled.map(([name, value]) => html`<dt>${name}</dt><dd>${value}</dd>`)}</dl></div>`;

async function copy(text) {
  try { await navigator.clipboard.writeText(text); toast("Copied", "good"); }
  catch { toast("This browser didn't allow copying. Select the text instead.", "bad"); }
}

/** The address of a new issue on GitHub, with the bug form's own fields filled in (.github/ISSUE_TEMPLATE/bug_report.yml).
 * Issues are public, so it carries these three and nothing from the record, this server's address, its log or the draft. */
function problemReportUrl(filled) {
  const [version, install, browser] = filled.map(([, value]) => value);
  return `${SOURCE_URL}/issues/new?${new URLSearchParams({ template: "bug_report.yml", version, install, browser })}`;
}

function reportOnGitHub(about) {
  const filled = filledIn(about);
  const { log } = about, place = log?.file || log?.command, { words } = currentDraft();
  const m = modal({
    title: "Report on GitHub",
    body: html`<div class="stack">
      <div class="banner warn">${icon("shield")}<div class="grow"><p><b>Reports on GitHub are public.</b> Leave out health information, names,
        and screenshots of your records. You need a GitHub account.</p></div></div>
      ${words.trim() ? html`<div><button class="btn btn-sm" type="button" data-copy-words>${icon("copy")}<span>Copy what you wrote</span></button></div>` : ""}
      ${filledInForYou(filled)}
      ${log ? html`<div><div class="label">Log, on this server's computer</div>
        ${place ? html`<div class="addr-list"><div class="addr-row"><code class="grow">${place}</code>
          <button class="btn btn-ghost btn-sm btn-icon" type="button" data-copy aria-label="Copy" title="Copy">${icon("copy")}</button></div></div>`
          : html`<p class="small">In the window Syntropy Health was started from.</p>`}
        <div class="hint">It isn't sent. If you paste lines from it, check them for personal details first.</div></div>` : ""}
    </div>`,
    footer: html`<button class="btn" data-cancel>Cancel</button><a class="btn btn-primary" href="${problemReportUrl(filled)}" target="_blank" rel="noopener noreferrer" data-go>Continue on GitHub</a>`,
  });
  $("[data-cancel]", m.el).addEventListener("click", m.close);
  $("[data-go]", m.el).addEventListener("click", () => setTimeout(m.close));
  $("[data-copy]", m.el)?.addEventListener("click", () => copy(place));
  $("[data-copy-words]", m.el)?.addEventListener("click", () => copy(words));
}
