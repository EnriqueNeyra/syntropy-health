// UI primitives: escaped templating, formatting, icons, toasts, modals, drawers.
import { whenBack } from "./api.js";

// ---------------------------------------------------------------- templating
const RAW = Symbol("raw");
export const raw = (s) => ({ [RAW]: true, value: String(s ?? "") });

export function esc(value) {
  return String(value ?? "")
    .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
}

function render(value) {
  if (value === null || value === undefined || value === false) return "";
  if (Array.isArray(value)) return value.map(render).join("");
  if (typeof value === "object" && value[RAW]) return value.value;
  return esc(value);
}

/** Tagged template: interpolations are escaped unless wrapped in raw() or produced by html``. */
export function html(strings, ...values) {
  let out = strings[0];
  for (let i = 0; i < values.length; i++) {
    // A state that's off is still a state: aria-checked="" would leave a screen reader guessing.
    out += (values[i] === false && /\saria-[a-z]+="$/.test(strings[i]) ? "false" : render(values[i])) + strings[i + 1];
  }
  return raw(out);
}

/** How to find the focused control again after its part of the page is drawn afresh. */
export function focusKey(el) {
  if (el.id) return `#${CSS.escape(el.id)}`;
  const attrs = [...el.attributes].map((a) => a.name).filter((a) => a.startsWith("data-") || a === "name" || a === "aria-label")
    .map((a) => `[${a}="${CSS.escape(el.getAttribute(a))}"]`);
  return attrs.length ? el.localName + attrs.join("") : null;
}

/** Puts the keyboard back on `el`. When that's gone: on the same control drawn again, or on the dialog or the page it would be on. */
function focusAgain(el, key, orHeading = true) {
  const dialog = dialogStack.at(-1), within = dialog || document.getElementById("view");
  const to = el.isConnected ? el : (key && within?.querySelector(key)) || (orHeading && (dialog ? dialog.firstElementChild : within?.querySelector("h1")));
  if (!to) return;
  if (to !== el && to.tabIndex < 0) to.tabIndex = -1;       // a heading takes the keyboard only when told to
  to.focus({ preventScroll: true });
}

/** What drawing adds, wherever it's drawn. */
function finish(root) {
  // Cards sit directly under the page's heading, whatever tag they're drawn with.
  for (const h of root.querySelectorAll(".card-head h3")) h.setAttribute("aria-level", "2");
  // A table wider than a phone scrolls in its own box, which the keyboard has to be able to reach.
  for (const t of root.querySelectorAll(".table-wrap")) t.tabIndex = 0;
}

export function mount(el, content) {
  if (!el) return el;
  const active = document.activeElement;
  const key = active && active !== el && el.contains(active) ? focusKey(active) : null;
  el.innerHTML = render(content);
  finish(el);
  // Keyboard users stay where they were when a control redraws the section it's in.
  if (key) el.querySelector(key)?.focus({ preventScroll: true });
  return el;
}

/**
 * Draws `content` into `el` by changing only what's different, for a page drawn again every moment while something updates. What
 * stays the same is the same element: a spinner keeps turning, a press isn't cut off half way, and the keyboard stays where it
 * is. An element with an id is followed when it moves. One with `data-own` is drawn by someone else, and left alone.
 */
export function remount(el, content) {
  matchChildren(el, mount(el.cloneNode(false), content));
  return el;
}

function matchChildren(now, next) {
  let at = now.firstChild;
  for (const want of [...next.childNodes]) {
    let have = at;
    if (want.id) have = [...now.children].find((c) => c.id === want.id) || null;
    else while (have?.id && have.nodeType === 1) have = have.nextSibling;       // that one is someone's: it's looked for by name
    if (!have || have.nodeName !== want.nodeName || (have.id || "") !== (want.id || "")) { now.insertBefore(want, at); continue; }
    if (have !== at) now.insertBefore(have, at); else at = at.nextSibling;
    if (want.nodeType !== 1) { if (have.nodeValue !== want.nodeValue) have.nodeValue = want.nodeValue; continue; }
    if (want.hasAttribute("data-own")) continue;
    for (const { name } of [...have.attributes]) if (!want.hasAttribute(name) && !IN_USE.has(name)) have.removeAttribute(name);
    for (const { name, value } of want.attributes) if (have.getAttribute(name) !== value && !(IN_USE.has(name) && have.hasAttribute(name))) have.setAttribute(name, value);
    matchChildren(have, want);
  }
  while (at) { const gone = at; at = at.nextSibling; gone.remove(); }
}
// Changed by using the page, not by drawing it: a menu that's open, and what markControls adds.
const IN_USE = new Set(["aria-expanded", "open", "role", "tabindex"]);

export const $ = (sel, root = document) => root.querySelector(sel);
export const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));

// Every onAction in force, so the tests can ask whether each control on a page has something behind it.
const actionRoots = new Set();

/** The controls on the page that name an action nothing handles: shown, and dead when clicked. */
export function unhandledActions() {
  return $$("[data-action]").filter((el) =>
    ![...actionRoots].some(({ root, handlers }) => root.contains(el) && handlers[el.dataset.action]));
}

/** Delegated click handling: <button data-action="name" data-id="..."> */
export function onAction(root, handlers) {
  // Pages drawn over without saying so. One still being drawn isn't on screen yet either.
  for (const old of actionRoots) {
    if (old.root.isConnected) old.shown = true;
    else if (old.shown) actionRoots.delete(old);
  }
  const entry = { root, handlers };
  actionRoots.add(entry);
  const listener = async (ev) => {
    const target = ev.target.closest("[data-action]");
    if (!target || !root.contains(target)) return;
    const fn = handlers[target.dataset.action];
    if (!fn) return;
    ev.preventDefault();
    try { await heldBy(target, () => fn(target.dataset, target, ev)); } catch (err) { toast(err.message || String(err), "bad"); console.error(err); }
  };
  // Non-button elements with an action (cards, rows) work from the keyboard too.
  const keys = (ev) => {
    if ((ev.key === "Enter" || ev.key === " ") && ev.target.matches?.(`[data-action][tabindex]:not(${NATIVE})`)) listener(ev);
  };
  root.addEventListener("click", listener);
  root.addEventListener("keydown", keys);
  markControls(root);
  const watcher = new MutationObserver(() => markControls(root));
  watcher.observe(root, { childList: true, subtree: true });
  return () => {
    actionRoots.delete(entry);
    watcher.disconnect(); root.removeEventListener("click", listener); root.removeEventListener("keydown", keys);
  };
}

/** Runs an action, with its button held for as long as that takes: on a slow server, a press that shows nothing is pressed again. Not
 * while it asks something in a dialog first. A choice among several (a period, a kind) isn't held: another can be made meanwhile. */
const byAction = new WeakSet();
async function heldBy(button, run) {
  const dialogs = openDialogs.size, out = run();
  if (typeof out?.then !== "function" || !button.matches("button.btn")) return out;
  let over = false, letGo = null;
  const begin = () => {
    if (over || button.disabled) return;
    if (openDialogs.size > dialogs) { afterDialog.add(begin); return; }
    byAction.add(button);
    letGo = hold(button);
  };
  begin();
  try { return await out; } finally {
    over = true;
    afterDialog.delete(begin);
    byAction.delete(button);
    letGo?.();
  }
}
const afterDialog = new Set();       // told when a dialog has closed

const NATIVE = "button, a[href], input, select, textarea, summary, label";

/** Rows and cards that act as buttons take focus and say so, wherever a page draws them. A table row keeps its role. */
function markControls(root) {
  for (const el of root.querySelectorAll(`[data-action]:not(${NATIVE}, [tabindex])`)) {
    el.tabIndex = 0;
    if (el.localName !== "tr" && !el.hasAttribute("role") && !el.querySelector(NATIVE)) el.setAttribute("role", "button");
  }
  for (const group of root.querySelectorAll("[role=radiogroup]")) rovingRadios(group);
}

function rovingRadios(group) {
  const radios = [...group.querySelectorAll("[role=radio]")];
  const on = radios.find((r) => r.getAttribute("aria-checked") === "true") || radios[0];
  for (const r of radios) if (r.tabIndex !== (r === on ? 0 : -1)) r.tabIndex = r === on ? 0 : -1;
}

// The arrow keys move through a set of options and choose as they go, as native radio buttons do.
document.addEventListener("keydown", (ev) => {
  if (!ev.target.matches?.("[role=radio]") || ev.altKey || ev.ctrlKey || ev.metaKey) return;
  const step = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 }[ev.key];
  if (!step) return;
  const group = ev.target.closest("[role=radiogroup]");
  const radios = group ? [...group.querySelectorAll("[role=radio]")] : [];
  if (radios.length < 2) return;
  ev.preventDefault();
  const next = radios[(radios.indexOf(ev.target) + step + radios.length) % radios.length];
  next.focus();
  next.click();
});

// ---------------------------------------------------------------- formatting
const DATE_FMT = new Intl.DateTimeFormat(undefined, { year: "numeric", month: "short", day: "numeric" });
const DATE_SHORT = new Intl.DateTimeFormat(undefined, { month: "short", day: "numeric" });
const DATETIME_FMT = new Intl.DateTimeFormat(undefined, { year: "numeric", month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });
const DAY_TIME_FMT = new Intl.DateTimeFormat(undefined, { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });

const MONTH_FMT = new Intl.DateTimeFormat(undefined, { year: "numeric", month: "short" });

export function parseDate(value) {
  if (!value) return null;
  if (typeof value === "number") return new Date(value * 1000);
  const s = String(value);
  // A date with no time is that day here, wherever "here" is: read as UTC, 2015 is Dec 31, 2014 in New York.
  const d = /^\d{4}-\d{2}-\d{2}$/.test(s) ? new Date(s + "T12:00:00") : /^\d{4}-\d{2}$/.test(s) ? new Date(s + "-15T12:00:00")
    : /^\d{4}$/.test(s) ? new Date(s + "-07-01T12:00:00") : new Date(s);
  return isNaN(d) ? null : d;
}
const twoDigits = (n) => String(n).padStart(2, "0");
/** A date as YYYY-MM-DD where the person is. (toISOString() says it in UTC, which on an American evening is tomorrow.) */
export const isoDay = (d = new Date()) => `${d.getFullYear()}-${twoDigits(d.getMonth() + 1)}-${twoDigits(d.getDate())}`;
/** A date at the precision it was given: "Mar 1, 2024", "Jun 2015", "2015". Free text is shown as it was written. */
export function fmtDate(value) {
  if (typeof value === "string" && /^\d{4}$/.test(value)) return value;
  const d = parseDate(value);
  if (d && typeof value === "string" && /^\d{4}-\d{2}$/.test(value)) return MONTH_FMT.format(d);
  return d ? DATE_FMT.format(d) : (value ? String(value) : "—");
}
/** When a record happened: its date, or what the source wrote where a date belongs ("as a child"). */
export function recordDate(r) { return r.effective_at || !r.details?.date_text ? fmtDate(r.effective_at) : r.details.date_text; }
export function fmtShortDate(value) { const d = parseDate(value); return d ? DATE_SHORT.format(d) : "—"; }
/** With its clock time, when it has one: a value with only a date shows only the date, not a time nobody recorded. */
export function fmtDateTime(value) {
  if (typeof value === "string" && /^\d{4}(-\d{2}(-\d{2})?)?$/.test(value)) return fmtDate(value);
  const d = parseDate(value);
  return d ? DATETIME_FMT.format(d) : "—";
}
/** Without the year, for a list under headings that say it. */
export const fmtDayTime = (value) => { const d = parseDate(value); return d ? DAY_TIME_FMT.format(d) : "—"; };
export function fmtAgo(value) {
  const d = parseDate(value);
  if (!d) return "never";
  const s = (Date.now() - d.getTime()) / 1000;
  if (s < 45) return "just now";
  if (s < 3600) return `${Math.round(s / 60)} min ago`;
  if (s < 86400) return `${Math.round(s / 3600)} h ago`;
  if (s < 86400 * 30) return `${Math.round(s / 86400)} d ago`;
  return fmtDate(d);
}
/** How long ago, in words that read as a sentence: "just now", "2 hours ago", "3 days ago", then the date. */
export function fmtSince(value) {
  const d = parseDate(value);
  if (!d) return "";
  const s = (Date.now() - d.getTime()) / 1000;
  if (s < 90) return "just now";
  if (s < 3600) return `${plural(Math.round(s / 60), "minute")} ago`;
  if (s < 86400) return `${plural(Math.round(s / 3600), "hour")} ago`;
  if (s < 86400 * 14) return `${plural(Math.round(s / 86400), "day")} ago`;
  return fmtDate(d);
}
export function fmtNum(v, digits) {
  if (v === null || v === undefined || isNaN(v)) return "—";
  const n = Number(v);
  const d = digits ?? (Math.abs(n) >= 100 ? 0 : Math.abs(n) >= 10 ? 1 : 2);
  return minus(n.toLocaleString(undefined, { maximumFractionDigits: d, minimumFractionDigits: 0 }), n.toFixed(d));
}
/** A number's text with a real minus sign, and none on a zero: −0.04 to one place is 0. `rounded` is the number as it's shown. */
export const minus = (text, rounded) => text.replace("-", Number(rounded) === 0 ? "" : "−");
/** "70–99", and "−8 to −4" where a dash would read as another minus. */
export const fromTo = (low, high) => ([low, high].some((n) => /^\P{N}*−/u.test(n)) ? `${low} to ${high}` : `${low}–${high}`);     // some languages put a mark before the minus
/** A count's unit as people write it: "10*6/uL", the code for it, is ×10⁶/µL. */
export const powers = (text) => String(text ?? "").replace(/(^|[^\w.]|\d(?=[xX×]))(?:[xX×]\s?)?10(?:[*^eE]|\()(\d{1,2})\)?\/(uL|L|mm3)\b/g,
  (code, before, n, per) => `${before}${/\d/.test(before) ? " " : ""}×10${[...n].map((d) => "⁰¹²³⁴⁵⁶⁷⁸⁹"[d]).join("")}/${{ uL: "µL", mm3: "mm³" }[per] || per}`);
/** What a lab wrote, with a real minus sign and its unit as people write it. */
export const signed = (text) => powers(text).replace(/^([<>≤≥]=?\s*)?-(?=[\d.])/, "$1−");
/** A reference range as the server says it ("-8–-4 mmol/L"), written as the ranges on a chart are. */
export function rangeSaid(text) {
  const m = String(text ?? "").match(/^(-?[\d.,]+)–(-?[\d.,]+)(?![\d–-])([^]*)$/);
  return m ? `${fromTo(signed(m[1]), signed(m[2]))}${powers(m[3])}` : signed(text);
}
export function age(birthDate) {
  const d = parseDate(birthDate);
  if (!d) return null;
  const now = new Date();
  let a = now.getFullYear() - d.getFullYear();
  if (now < new Date(now.getFullYear(), d.getMonth(), d.getDate())) a--;
  return a;
}
/** An age as it's said: months until two years old, then years. */
export function ageText(birthDate) {
  const d = parseDate(birthDate);
  const years = age(birthDate);
  if (years == null) return null;
  if (years >= 2) return `${years} years`;
  const now = new Date();
  const months = (now.getFullYear() - d.getFullYear()) * 12 + now.getMonth() - d.getMonth() - (now.getDate() < d.getDate() ? 1 : 0);
  return `${Math.max(months, 0)} ${months === 1 ? "month" : "months"}`;
}
export function initials(name) {
  return String(name || "?").split(/[\s\-–(]+/).filter(Boolean).slice(0, 2).map((w) => w[0].toUpperCase()).join("");
}
export function capitalize(s) { s = String(s || ""); return s.charAt(0).toUpperCase() + s.slice(1); }
export function plural(n, word, pluralWord) { return `${fmtNum(n, 0)} ${n === 1 ? word : (pluralWord || word + "s")}`; }

/** A result that may still change, or that did: anything but a plain final result says so wherever its value is shown. */
export function resultStatus(status) {
  const s = String(status || "").toLowerCase();
  const label = { preliminary: "Preliminary", registered: "Preliminary", partial: "Partial", amended: "Amended", corrected: "Corrected", appended: "Amended" }[s];
  return label ? html`<span class="badge warn">${label}</span>` : "";
}

// ---------------------------------------------------------------- icons
const P = {
  home: '<path d="M3 10.5 12 3l9 7.5V20a1 1 0 0 1-1 1h-5v-6H9v6H4a1 1 0 0 1-1-1z"/>',
  timeline: '<path d="M12 8v4l3 2"/><circle cx="12" cy="12" r="9"/>',
  records: '<path d="M7 3h8l4 4v13a1 1 0 0 1-1 1H7a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1z"/><path d="M14 3v5h5M9 13h6M9 17h6"/>',
  trends: '<path d="M3 17l6-6 4 4 8-8"/><path d="M15 7h6v6"/>',
  activity: '<path d="M3 12h4l3-8 4 16 3-8h4"/>',
  sources: '<path d="M10 14a4 4 0 0 0 5.66 0l3-3a4 4 0 0 0-5.66-5.66l-1 1"/><path d="M14 10a4 4 0 0 0-5.66 0l-3 3a4 4 0 0 0 5.66 5.66l1-1"/>',
  report: '<path d="M6 9V3h12v6"/><rect x="3" y="9" width="18" height="8" rx="2"/><path d="M6 14h12v7H6z"/>',
  settings: '<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z"/>',
  search: '<circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  minus: '<path d="M5 12h14"/>',
  x: '<path d="M18 6 6 18M6 6l12 12"/>',
  sync: '<path d="M21 12a9 9 0 0 1-15.5 6.3L3 16"/><path d="M3 12a9 9 0 0 1 15.5-6.3L21 8"/><path d="M21 3v5h-5M3 21v-5h5"/>',
  sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/>',
  moon: '<path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z"/>',
  logout: '<path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4M16 17l5-5-5-5M21 12H9"/>',
  heart: '<path d="M20.8 4.6a5.5 5.5 0 0 0-7.8 0L12 5.7l-1-1.1a5.5 5.5 0 0 0-7.8 7.8l1 1.1L12 21l7.8-7.5 1-1.1a5.5 5.5 0 0 0 0-7.8z"/>',
  pill: '<rect x="3" y="9" width="18" height="6" rx="3" transform="rotate(-45 12 12)"/><path d="m9 9 6 6"/>',
  flask: '<path d="M9 3h6M10 3v6L4.5 18.5A1.7 1.7 0 0 0 6 21h12a1.7 1.7 0 0 0 1.5-2.5L14 9V3"/><path d="M7 15h10"/>',
  alert: '<path d="M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z"/><path d="M12 9v4M12 17h.01"/>',
  syringe: '<path d="m18 2 4 4M17 7l3-3M19 9 8.7 19.3a1 1 0 0 1-1.4 0l-2.6-2.6a1 1 0 0 1 0-1.4L15 5M9 11l4 4M5 19l-3 3M14 4l6 6"/>',
  stethoscope: '<path d="M4.8 2.3A.3.3 0 1 0 5 2H4a2 2 0 0 0-2 2v5a6 6 0 0 0 6 6 6 6 0 0 0 6-6V4a2 2 0 0 0-2-2h-1a.2.2 0 1 0 .3.3"/><path d="M8 15v1a6 6 0 0 0 6 6 6 6 0 0 0 6-6v-4"/><circle cx="20" cy="10" r="2"/>',
  scissors: '<circle cx="6" cy="6" r="3"/><circle cx="6" cy="18" r="3"/><path d="M20 4 8.1 15.9M14.5 14.5 20 20M8.1 8.1 12 12"/>',
  book: '<path d="M2 4h6a4 4 0 0 1 4 4v13a3 3 0 0 0-3-3H2z"/><path d="M22 4h-6a4 4 0 0 0-4 4v13a3 3 0 0 1 3-3h7z"/>',
  note: '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><path d="M14 2v6h6M16 13H8M16 17H8M10 9H8"/>',
  image: '<rect x="3" y="3" width="18" height="18" rx="2"/><circle cx="9" cy="9" r="2"/><path d="m21 15-5-5L5 21"/>',
  shield: '<path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/>',
  phone: '<rect x="6" y="2" width="12" height="20" rx="2"/><path d="M11 18h2"/>',
  upload: '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4M17 8l-5-5-5 5M12 3v12"/>',
  download: '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4M7 10l5 5 5-5M12 15V3"/>',
  watch: '<circle cx="12" cy="12" r="6"/><path d="M12 10v2l1 1M16.1 7.5 15.5 2h-7l-.6 5.5M7.9 16.5l.6 5.5h7l.6-5.5"/>',
  user: '<circle cx="12" cy="8" r="4"/><path d="M4 21a8 8 0 0 1 16 0"/>',
  users: '<circle cx="9" cy="8" r="3.5"/><path d="M2.5 20a6.5 6.5 0 0 1 13 0"/><path d="M16 4.5a3.5 3.5 0 0 1 0 7M18 14.2a6.5 6.5 0 0 1 3.5 5.8"/>',
  eye: '<path d="M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/>',
  eyeOff: '<path d="M10.6 5.1A10.6 10.6 0 0 1 12 5c6.4 0 10 7 10 7a17.6 17.6 0 0 1-2.3 3.2M6.6 6.6A17.3 17.3 0 0 0 2 12s3.6 7 10 7a10.3 10.3 0 0 0 5.4-1.6"/><path d="M9.9 9.9a3 3 0 0 0 4.2 4.2M3 3l18 18"/>',
  ticket: '<path d="M3 8a2 2 0 0 0 2-2h14a2 2 0 0 0 2 2v2a2 2 0 0 0 0 4v2a2 2 0 0 0-2 2H5a2 2 0 0 0-2-2v-2a2 2 0 0 0 0-4z"/><path d="M13 6v2M13 11v2M13 16v2"/>',
  building: '<rect x="4" y="2" width="16" height="20" rx="2"/><path d="M9 22v-4h6v4M8 6h.01M16 6h.01M12 6h.01M12 10h.01M12 14h.01M16 10h.01M16 14h.01M8 10h.01M8 14h.01"/>',
  arrowUp: '<path d="M12 19V5M5 12l7-7 7 7"/>',
  arrowDown: '<path d="M12 5v14M19 12l-7 7-7-7"/>',
  arrowRight: '<path d="M5 12h14M12 5l7 7-7 7"/>',
  printer: '<path d="M6 9V2h12v7M6 18H4a2 2 0 0 1-2-2v-5a2 2 0 0 1 2-2h16a2 2 0 0 1 2 2v5a2 2 0 0 1-2 2h-2"/><rect x="6" y="14" width="12" height="8"/>',
  check: '<path d="M20 6 9 17l-5-5"/>',
  sparkles: '<path d="M12 3l1.9 5.1L19 10l-5.1 1.9L12 17l-1.9-5.1L5 10l5.1-1.9z"/><path d="M19 15l.8 2.2L22 18l-2.2.8L19 21l-.8-2.2L16 18l2.2-.8z"/>',
  send: '<path d="m22 2-7 20-4-9-9-4z"/><path d="M22 2 11 13"/>',
  stop: '<rect x="6.5" y="6.5" width="11" height="11" rx="2.5" fill="currentColor" stroke="none"/>',
  play: '<path d="M8 5.5v13a1 1 0 0 0 1.5.86l10.4-6.5a1 1 0 0 0 0-1.72L9.5 4.64A1 1 0 0 0 8 5.5z" fill="currentColor" stroke="none"/>',
  pause: '<rect x="6.5" y="5" width="3.6" height="14" rx="1.2" fill="currentColor" stroke="none"/><rect x="13.9" y="5" width="3.6" height="14" rx="1.2" fill="currentColor" stroke="none"/>',
  key: '<circle cx="7.5" cy="15.5" r="5.5"/><path d="m21 2-9.6 9.6M15.5 7.5l3 3L22 7l-3-3"/>',
  message: '<path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/>',
  copy: '<rect x="9" y="9" width="13" height="13" rx="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/>',
  trash: '<path d="M3 6h18M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6M10 11v6M14 11v6M9 6V4a1 1 0 0 1 1-1h4a1 1 0 0 1 1 1v2"/>',
  cpu: '<rect x="4" y="4" width="16" height="16" rx="2"/><rect x="9" y="9" width="6" height="6"/><path d="M9 1v3M15 1v3M9 20v3M15 20v3M20 9h3M20 14h3M1 9h3M1 14h3"/>',
  shieldCheck: '<path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/><path d="m9 12 2 2 4-4"/>',
  bell: '<path d="M6 8a6 6 0 0 1 12 0c0 7 3 9 3 9H3s3-2 3-9"/><path d="M10.3 21a1.94 1.94 0 0 0 3.4 0"/>',
  chevronDown: '<path d="m6 9 6 6 6-6"/>',
  chevronLeft: '<path d="m15 18-6-6 6-6"/>',
  chevronRight: '<path d="m9 18 6-6-6-6"/>',
  menu: '<path d="M4 6h16M4 12h16M4 18h16"/>',
  lock: '<rect x="4" y="11" width="16" height="10" rx="2"/><path d="M8 11V7a4 4 0 0 1 8 0v4"/>',
  monitor: '<rect x="2" y="3" width="20" height="14" rx="2"/><path d="M8 21h8M12 17v4"/>',
  globe: '<circle cx="12" cy="12" r="10"/><path d="M2 12h20M12 2a15.3 15.3 0 0 1 4 10 15.3 15.3 0 0 1-4 10 15.3 15.3 0 0 1-4-10 15.3 15.3 0 0 1 4-10z"/>',
  code: '<path d="m16 18 6-6-6-6M8 6l-6 6 6 6"/>',
  list: '<path d="M8 6h13M8 12h13M8 18h13M3 6h.01M3 12h.01M3 18h.01"/>',
  target: '<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="5"/><circle cx="12" cy="12" r="1"/>',
  compare: '<circle cx="6" cy="6" r="3"/><circle cx="18" cy="18" r="3"/><path d="M13 6h3a2 2 0 0 1 2 2v7M11 18H8a2 2 0 0 1-2-2V9"/>',
  lightbulb: '<path d="M9 18h6M10 22h4M12 2a7 7 0 0 0-4 12.7V17h8v-2.3A7 7 0 0 0 12 2z"/>',
  trophy: '<path d="M6 9H4a2 2 0 0 1 0-4h2M18 9h2a2 2 0 0 0 0-4h-2M4 22h16M10 14.7V17c0 .6-.5 1-1 1.2C7.9 18.8 7 20.2 7 22M14 14.7V17c0 .6.5 1 1 1.2 1.2.6 2 2 2 3.8M18 2H6v7a6 6 0 0 0 12 0z"/>',
  run: '<circle cx="15" cy="4" r="2"/><path d="m5 21 3.5-5 3 2.5 1.5-6 4 3.5h3M8.5 11 11 8l4 1.5 2.5 3.5"/>',
  bike: '<circle cx="5.5" cy="17.5" r="3.5"/><circle cx="18.5" cy="17.5" r="3.5"/><circle cx="15" cy="5" r="1.5"/><path d="M12 17.5V14l-3-3 4-3 2 3h2"/>',
  walk: '<circle cx="13" cy="4" r="2"/><path d="m9 21 2.5-6.5L14 17v4M9.5 12l1.5-4 3.5 2 2.5 3M11 8l-3 3v3"/>',
  swim: '<path d="M2 18c1.5 1 3 1 4.5 0s3-1 4.5 0 3 1 4.5 0 3-1 4.5 0M2 14c1.5 1 3 1 4.5 0s3-1 4.5 0 3 1 4.5 0 3-1 4.5 0"/><circle cx="17" cy="6" r="2"/><path d="m6 11 4-4 3 3"/>',
  dumbbell: '<path d="M6.5 6.5v11M17.5 6.5v11M3 9v6M21 9v6M6.5 12h11"/>',
  yoga: '<circle cx="12" cy="4" r="2"/><path d="M4 20h16M12 6v7M6 9l6 4 6-4M8 20l4-7 4 7"/>',
  mountain: '<path d="m8 3 4 8 5-5 5 15H2z"/>',
  flame: '<path d="M8.5 14.5A2.5 2.5 0 0 0 11 12c0-1.4-.5-2-1-3-1.1-2.1-.2-4.1 2-6 .5 2.5 2 4.9 4 6.5 2 1.6 3 3.5 3 5.5a7 7 0 1 1-14 0c0-1.2.4-2.3 1-3a2.5 2.5 0 0 0 2.5 2.5z"/>',
  history: '<path d="M3 12a9 9 0 1 0 3-6.7L3 8"/><path d="M3 3v5h5M12 7v5l3 2"/>',
  bed: '<path d="M2 4v16M2 8h18a2 2 0 0 1 2 2v10M2 17h20M6 8v9"/>',
  sliders: '<path d="M4 21v-7M4 10V3M12 21v-9M12 8V3M20 21v-5M20 12V3M1 14h6M9 8h6M17 16h6"/>',
  grip: '<circle cx="9" cy="6" r="1"/><circle cx="15" cy="6" r="1"/><circle cx="9" cy="12" r="1"/><circle cx="15" cy="12" r="1"/><circle cx="9" cy="18" r="1"/><circle cx="15" cy="18" r="1"/>',
  more: '<circle cx="12" cy="12" r="1"/><circle cx="19" cy="12" r="1"/><circle cx="5" cy="12" r="1"/>',
  info: '<circle cx="12" cy="12" r="9"/><path d="M12 11v5M12 7.5v.01"/>',
  pin: '<path d="M12 17v5"/><path d="M9 10.8a2 2 0 0 1-1.1 1.8l-1.8.9A2 2 0 0 0 5 15.2v.8a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1v-.8a2 2 0 0 0-1.1-1.8l-1.8-.9a2 2 0 0 1-1.1-1.8V7a1 1 0 0 1 1-1 2 2 0 0 0 0-4H8a2 2 0 0 0 0 4 1 1 0 0 1 1 1z"/>',
  pencil: '<path d="M17 3a2.8 2.8 0 1 1 4 4L7.5 20.5 2 22l1.5-5.5z"/><path d="m15 5 4 4"/>',
  sidebar: '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M9 4v16"/>',
  scan: '<path d="M3 7V5a2 2 0 0 1 2-2h2M17 3h2a2 2 0 0 1 2 2v2M21 17v2a2 2 0 0 1-2 2h-2M7 21H5a2 2 0 0 1-2-2v-2"/><rect x="8" y="8" width="8" height="8" rx="1.5"/>',
  layers: '<path d="m12 3 9 5-9 5-9-5z"/><path d="m3 13 9 5 9-5"/>',
  bookmark: '<path d="M18 21l-6-4-6 4V5a2 2 0 0 1 2-2h8a2 2 0 0 1 2 2z"/>',
  bookmarkOn: '<path d="M18 21l-6-4-6 4V5a2 2 0 0 1 2-2h8a2 2 0 0 1 2 2z" fill="currentColor"/>',
  expand: '<path d="M8 3H5a2 2 0 0 0-2 2v3M21 8V5a2 2 0 0 0-2-2h-3M16 21h3a2 2 0 0 0 2-2v-3M3 16v3a2 2 0 0 0 2 2h3"/>',
  shrink: '<path d="M8 3v3a2 2 0 0 1-2 2H3M21 8h-3a2 2 0 0 1-2-2V3M16 21v-3a2 2 0 0 1 2-2h3M3 16h3a2 2 0 0 1 2 2v3"/>',
  reset: '<path d="M3 12a9 9 0 1 0 3-6.7L3 8"/><path d="M3 3v5h5"/>',
  scale: '<path d="M16 16l3-8 3 8c-.87.65-1.92 1-3 1s-2.13-.35-3-1zM2 16l3-8 3 8c-.87.65-1.92 1-3 1s-2.13-.35-3-1zM7 21h10M12 3v18M3 7h2c2 0 5-1 7-2 2 1 5 2 7 2h2"/>',
};
export function icon(name, cls = "") {
  return raw(`<svg class="ic ${cls}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${P[name] || ""}</svg>`);
}
// The Syntropy Health wordmark: Satoshi Black outlined, with the brand S (small-size version) as its first letter
// and the pink heart behind it. Generated from the brand files, which live outside this repository: replace the paths
// rather than editing them.
const WORDMARK_PATH = "M3224 240V-500H3369L3377 -439C3405 -485 3468 -516 3539 -516C3678 -516 3775 -419 3775 -258C3775 -100 3689 14 3540 14C3471 14 3407 -12 3378 -50V240ZM4855 0H4693V-740H4855V-448H5141V-740H5303V0H5141V-298H4855ZM2584 -251C2584 -409 2700 -515 2860 -515C3019 -515 3135 -409 3135 -251C3135 -93 3019 12 2860 12C2700 12 2584 -93 2584 -251ZM36 -525C36 -659 149 -754 308 -754C467 -754 567 -666 567 -526H406C406 -578 367 -610 306 -610C240 -610 198 -580 198 -531C198 -486 221 -464 273 -453L384 -430C516 -403 579 -340 579 -223C579 -80 467 13 297 13C236.9 13 184.5 1.2 142.1 -20.6L247.2 -137.3C261.8 -133.1 278.7 -131 298 -131C371 -131 417 -160 417 -207C417 -248 398 -269 349 -279L236 -302C104 -329 36 -404 36 -525ZM7362 0H7208V-754H7363V-448C7394 -491 7451 -516 7516 -516C7635 -516 7704 -440 7704 -309V0H7550V-272C7550 -335 7515 -376 7462 -376C7401 -376 7362 -336 7362 -274ZM6159 13C6053 13 5987 -49 5987 -147C5987 -239 6052 -296 6172 -305L6312 -316V-324C6312 -373 6282 -399 6227 -399C6162 -399 6127 -374 6127 -329H5999C5999 -442 6092 -516 6235 -516C6380 -516 6462 -435 6462 -292V0H6326L6316 -66C6300 -20 6234 13 6159 13ZM5670 13C5519 13 5411 -97 5411 -251C5411 -407 5516 -516 5667 -516C5824 -516 5922 -413 5922 -250V-211L5559 -209C5568 -143 5605 -112 5673 -112C5731 -112 5772 -133 5783 -169H5924C5906 -58 5807 13 5670 13ZM627 240V111H712C764 111 786 95 806 41L815 17L614 -500H779L888 -179L1009 -500H1169L915 109C873 211 817 254 729 254C692 254 657 249 627 240ZM3804 240V111H3889C3941 111 3963 95 3983 41L3992 17L3791 -500H3956L4065 -179L4186 -500H4346L4092 109C4050 211 3994 254 3906 254C3869 254 3834 249 3804 240ZM1386 0H1232V-500H1377L1387 -448C1418 -491 1475 -516 1540 -516C1659 -516 1728 -440 1728 -309V0H1574V-272C1574 -335 1539 -376 1486 -376C1425 -376 1386 -336 1386 -274ZM2040 0H1886V-372H1791V-500H1886V-655H2040V-500H2135V-372H2040ZM7044 0H6890V-372H6795V-500H6890V-655H7044V-500H7139V-372H7044ZM6726 0H6572V-754H6726ZM2548 -500V-355H2499C2411 -355 2358 -316 2358 -217V0H2204V-499H2349L2357 -425C2378 -474 2422 -507 2489 -507C2507 -507 2527 -505 2548 -500ZM2739 -252C2739 -176 2788 -126 2860 -126C2931 -126 2980 -176 2980 -252C2980 -327 2931 -377 2860 -377C2788 -377 2739 -327 2739 -252ZM3379 -250C3379 -175 3429 -125 3501 -125C3574 -125 3620 -176 3620 -250C3620 -324 3574 -375 3501 -375C3429 -375 3379 -325 3379 -250ZM6213 -101C6272 -101 6313 -130 6313 -187V-214L6235 -207C6168 -201 6144 -186 6144 -154C6144 -118 6166 -101 6213 -101ZM5668 -391C5607 -391 5573 -364 5561 -304H5769C5769 -357 5730 -391 5668 -391ZM36.3 -147.1C25.5 -174.7 20.4 -205.4 21.5 -238.9L182.4 -233.3C182.1 -223.9 183 -215.2 185.1 -207.2ZM120.2 -44.1C98.7 -58.3 80.5 -75.6 66 -95.7L214.2 -164.8C216.3 -163.1 218.6 -161.4 220.9 -159.9Z";
const WORDMARK_HEART = "M625.4 -284.2 342.5 -567.1C329.8 -579.8 318.8 -594.2 309.9 -610C368.6 -608.6 406 -576.9 406 -526H567C567 -666 467 -754 308 -754C301.6 -754 295.3 -753.8 289 -753.5C309.5 -842.3 389 -908.5 483.9 -908.5C539.2 -908.5 589.2 -886.1 625.4 -849.9C661.6 -886.1 711.6 -908.5 766.8 -908.5C877.2 -908.5 966.8 -818.9 966.8 -708.5C966.8 -653.3 944.4 -603.3 908.2 -567.1L794.8 -453.6L779 -500H614L677.6 -336.4Z";
let wordmarkCount = 0;
export function wordmark() {
  // Each copy gets its own gradient id, so a hidden copy can't take the heart's colour with it.
  const id = `wordmark-heart-${++wordmarkCount}`;
  return raw(`<svg class="wordmark" viewBox="21.4 -908.5 7682.6 1162.5" role="img" aria-label="Syntropy Health"><defs><linearGradient id="${id}" gradientUnits="userSpaceOnUse" x1="0" y1="-908.5" x2="0" y2="-284.2"><stop offset="0" stop-color="#FF6B8B"/><stop offset="1" stop-color="#FF2D55"/></linearGradient></defs><path fill="url(#${id})" d="${WORDMARK_HEART}"/><path fill="currentColor" d="${WORDMARK_PATH}"/></svg>`);
}
export const CATEGORY_ICON = {
  conditions: "stethoscope", medications: "pill", allergies: "alert", labs: "flask", vitals: "heart",
  immunizations: "syringe", encounters: "building", procedures: "scissors", notes: "note", reports: "image",
  care_team: "user", care_plans: "records", goals: "check", devices: "watch", coverage: "shield", observations: "records", other: "records",
};
const RECORD_KIND = {
  conditions: "Condition", medications: "Medication", allergies: "Allergy", labs: "Lab result", vitals: "Vital sign", immunizations: "Immunization",
  encounters: "Visit", procedures: "Procedure", notes: "Note", reports: "Report", care_team: "Care team", care_plans: "Care plan", goals: "Goal",
  devices: "Device", coverage: "Insurance", observations: "Observation", other: "Other record",
};
/** What one record is, in a word or two. */
export function recordKind(r) {
  if (r.resource_type === "ImagingStudy") return "Scan";
  if (r.category === "reports") return { lab: "Lab report", imaging: "Imaging report" }[r.details?.kind] || "Report";
  return RECORD_KIND[r.category] || capitalize(String(r.category || "record").replace(/_/g, " "));
}

/** A source as it's shown: an imported file is kept as "Imported · chart.json", a phone's data as "Apple Health · Alex's iPhone". */
export const sourceName = (name) => String(name || "").replace(/^Imported · /, "Imported ").replaceAll(" · ", ", ");

/** A line of facts under a name, told apart by space. Nothing when there are none. */
export const facts = (...list) => { const said = list.filter(Boolean); return said.length ? html`<div class="meta facts">${said.map((f) => html`<span>${f}</span>`)}</div>` : ""; };

// ---------------------------------------------------------------- markdown (assistant replies)
/** Small, safe Markdown subset: everything is escaped first, then headings, lists, tables, bold, italics,
 *  inline code and code blocks are formatted. Links are shown as text (no navigation from model output). */
export function markdown(text) {
  const lines = esc(text || "").split("\n");
  const inline = (s) => s
    .replace(/`([^`]+)`/g, "<code>$1</code>")
    .replace(/\*\*([^*]+)\*\*/g, "<b>$1</b>")
    .replace(/(^|[^*\w])\*([^*\s](?:[^*]*[^*\s])?)\*(?![*\w])/g, "$1<i>$2</i>")
    .replace(/\[([^\]]+)\]\(([^)]+)\)/g, "$1");
  const ITEM = /^(\s*)(?:[-*•]|(\d+)[.)])\s+(.*)$/, RULE = /^\s*([-*_])(\s*\1){2,}\s*$/;
  const out = [];
  let i = 0;
  /** The list at line i, with the lists inside its items. Blank lines between items don't end it, and a numbered one that
   * goes on after something else keeps its numbers. */
  const list = () => {
    const [, pad, number] = lines[i].match(ITEM);
    const items = [];
    while (i < lines.length) {
      let next = i;
      while (next < lines.length && !lines[next].trim()) next++;
      const m = RULE.test(lines[next] ?? "") ? null : lines[next]?.match(ITEM);
      if (!m) {       // an indented line right under an item is more of it
        if (next !== i || !/^\s{2,}[^\s|`]/.test(lines[i])) break;
        items.push(`${items.pop()}<br>${inline(lines[i++].trim())}`);
      } else if (items.length && m[1].length > pad.length + 1) {
        i = next;
        items.push(items.pop() + list());
      } else if (m[1].length + 1 < pad.length || !m[2] !== !number) break;
      else { items.push(inline(m[3])); i = next + 1; }
    }
    const tag = number ? "ol" : "ul";
    return `<${tag} class="md-list"${Number(number) > 1 ? ` start="${Number(number)}"` : ""}>${items.map((it) => `<li>${it}</li>`).join("")}</${tag}>`;
  };
  while (i < lines.length) {
    const line = lines[i];
    if (/^```/.test(line)) {
      const block = [];
      for (i++; i < lines.length && !/^```/.test(lines[i]); i++) block.push(lines[i]);
      out.push(`<pre class="md-code">${block.join("\n")}</pre>`); i++; continue;
    }
    if (/^\s*\|.*\|\s*$/.test(line) && i + 1 < lines.length && /^\s*\|?[\s:|-]+\|?\s*$/.test(lines[i + 1])) {
      const cells = (l) => l.trim().replace(/^\||\|$/g, "").split("|").map((c) => inline(c.trim()));
      const head = cells(line);
      const rows = [];
      for (i += 2; i < lines.length && /^\s*\|.*\|\s*$/.test(lines[i]); i++) rows.push(cells(lines[i]));
      out.push(`<div class="table-wrap"><table class="table md-table"><thead><tr>${head.map((c) => `<th>${c}</th>`).join("")}</tr></thead>`
        + `<tbody>${rows.map((r) => `<tr>${r.map((c) => `<td${/^\d.{0,13}$/.test(c) ? ' class="nowrap"' : ""}>${c}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`);
      continue;
    }
    const heading = line.match(/^(#{1,4})\s+(.*)$/);
    if (heading) { out.push(`<h4 class="md-h">${inline(heading[2])}</h4>`); i++; continue; }
    if (RULE.test(line)) { out.push(`<hr class="md-rule">`); i++; continue; }
    if (ITEM.test(line)) { out.push(list()); continue; }
    if (!line.trim()) { i++; continue; }
    const para = [];
    for (; i < lines.length && lines[i].trim() && !RULE.test(lines[i]) && !/^(#{1,4}\s|```|\s*([-*•]|\d+[.)])\s|\s*\|)/.test(lines[i]); i++) para.push(inline(lines[i]));
    if (!para.length) { para.push(inline(lines[i])); i++; }
    out.push(`<p>${para.join("<br>")}</p>`);
  }
  return raw(out.join(""));
}

// ---------------------------------------------------------------- scrolling
/** What scrolls the page: the document, or in the Mac app the main column (so the sidebar stays put, as in Mac apps). */
export function pageScroller() {
  return (document.documentElement.getAttribute("data-shell") === "mac" && document.querySelector(".main")) || document.scrollingElement;
}
/**
 * Runs `change`, which draws what's in `within` again, and leaves the person where they were. What's at the top of the screen stays
 * there (or what they're using, if that's in view), even when something above it came or went. And the page keeps its height until it's laid out: for a moment it's shorter
 * than it's going to be, which had the browser go to its top. `within` is what stays; `change` may replace everything inside it.
 */
export function holdPlace(within, change) {
  const scroller = pageScroller(), from = scroller.scrollTop;
  if (!from || !within.isConnected) return change();
  const at = (el) => el.getBoundingClientRect().top;
  const marks = [];         // the first few with a name of their own: one of them may be gone afterwards
  const find = (key) => $("#view")?.querySelector(key);
  const used = document.activeElement !== document.body && within.contains(document.activeElement) ? [document.activeElement] : [];      // first of all
  for (const el of [...used, ...$$("#view :is([data-id], [data-day], [id])")]) {
    const top = at(el), key = el.offsetHeight && top >= 0 && top < window.innerHeight ? focusKey(el) : null;     // not a hidden one
    if (key && find(key) === el) marks.push([key, top]);
    if (marks.length === 5) break;
  }
  within.style.minHeight = `${within.offsetHeight}px`;
  let out;
  try { out = change(); } finally { within.style.minHeight = ""; }
  const [key, top] = marks.find(([k]) => find(k)) || [];
  const to = key ? scroller.scrollTop + at(find(key)) - top : from;
  if (Math.abs(scroller.scrollTop - to) >= 1) scroller.scrollTop = to;
  return out;
}
export function scrollToTop() {
  // In the iPhone app's companion mode the page sits in the app's scroll view, below its title bar: the app scrolls it.
  const app = document.documentElement.hasAttribute("data-native-nav") && window.webkit?.messageHandlers?.syntropy;
  if (app) { app.postMessage({ type: "scrollTop" }); return; }
  window.scrollTo(0, 0);
  pageScroller().scrollTop = 0;
}

// ---------------------------------------------------------------- toasts
// The sign-in screen says this itself, so a request that was turned away adds no message on top.
export const SIGNED_OUT = "You were signed out. Sign in to carry on.";

/** A short message in the corner. One with `stays` is there until what this returns is called. */
export function toast(message, kind = "", { stays = false } = {}) {
  if (message === SIGNED_OUT) return () => {};
  const box = document.getElementById("toasts");
  const el = document.createElement("div");
  el.className = `toast ${kind}`;
  el.textContent = message;
  el.setAttribute("role", kind === "bad" ? "alert" : "status");
  box.appendChild(el);
  // Fades out (or goes when clicked) rather than vanishing.
  const leave = () => {
    if (el.classList.contains("going")) return;
    el.classList.add("going");
    el.addEventListener("animationend", () => el.remove(), { once: true });
    setTimeout(() => el.remove(), 400);
  };
  el.addEventListener("click", leave);
  if (!stays) setTimeout(leave, kind === "bad" ? 7000 : 4000);
  return leave;
}

/** Copies from a click, and says so. Without https a browser has no clipboard to ask, and the apps' windows can refuse: the old way
 * still works there. False when nothing would: `refused` is what's said then, or done instead. */
export async function copyText(text, said = "Copied", refused = "Couldn't copy that. Select the text and copy it instead.") {
  let done = false;
  try {
    await navigator.clipboard.writeText(text);
    done = true;
  } catch {
    const back = document.activeElement;
    const box = Object.assign(document.createElement("textarea"), { value: text });
    box.style.cssText = "position:fixed;top:0;left:0;opacity:0";
    document.body.appendChild(box);
    box.select();
    try { done = document.execCommand("copy"); } catch { /* said below */ }
    box.remove();
    back?.focus?.({ preventScroll: true });
  }
  if (done) { if (said) toast(said, "good"); }
  else if (typeof refused === "function") refused();
  else toast(refused, "bad");
  return done;
}

export const prefersStill = () => window.matchMedia("(prefers-reduced-motion: reduce)").matches;
export const EASE_OUT = "cubic-bezier(.2, .8, .2, 1)";
// A touch past the mark and back, the way things settle on a phone's home screen.
export const SPRING = window.CSS?.supports?.("animation-timing-function", "linear(0, 1)")
  ? "linear(0, .07 4%, .27 10%, .6 19%, .88 29%, 1.02 39%, 1.05 47%, 1.04 56%, 1.01 70%, 1)" : "cubic-bezier(.2, .9, .3, 1)";

/** How fast something held at `y` scrolls what it's in, in px per second: 0 until it's within `margin` of either edge, then
 * faster the further past that it goes. The edges are those of `box`, or of the part of the window that shows the page (in
 * the iPhone app it runs under the title and tab bars). */
export function edgeSpeed(y, { box, margin = 80, fastest = 1100 } = {}) {
  const vv = window.visualViewport;
  const top = (box ? box.top : vv?.offsetTop || 0) + margin;
  const bottom = (box ? box.bottom : vv ? vv.offsetTop + vv.height : window.innerHeight) - margin;
  const past = y < top ? y - top : y > bottom ? y - bottom : 0;
  return Math.max(-1, Math.min(1, past / margin)) * fastest;
}

/** Runs `change`, which alters what's in `el`, and eases `el` from its old height to its new one instead of letting it jump. */
export function easeHeight(el, change) {
  if (!el?.isConnected || prefersStill() || !el.animate) return change();
  el.getAnimations().filter((a) => a.id === "ease-height").forEach((a) => a.cancel());
  const from = el.getBoundingClientRect().height;
  const out = change();
  const to = el.getBoundingClientRect().height;
  if (Math.abs(from - to) < 2) return out;
  const overflow = el.style.overflow;
  el.style.overflow = "hidden";
  const run = el.animate([{ height: `${from}px` }, { height: `${to}px` }], { duration: 200, easing: EASE_OUT, id: "ease-height" });
  const done = () => { el.style.overflow = overflow; };
  run.finished.then(done, done);
  return out;
}

/** Removes an element after its closing animation (`.closing` in app.css), or straight away without one. */
export function closeAnimated(el, done) {
  if (!el?.isConnected) { done?.(); return; }
  el.classList.add("closing");
  let finished = false;
  const finish = () => { if (finished) return; finished = true; el.remove(); done?.(); };
  const style = getComputedStyle(el);
  if (style.animationName === "none" || parseFloat(style.animationDuration) === 0) return finish();
  el.addEventListener("animationend", (e) => { if (e.target === el) finish(); });
  setTimeout(finish, 350);
}

// ---------------------------------------------------------------- modal & drawer
const openDialogs = new Set();
// An app's own message field makes way while a dialog is open: it would keep the keyboard, and what's typed.
const tellAppAboutDialogs = (open) => window.webkit?.messageHandlers?.syntropy?.postMessage({ type: "dialog", open });

/** Closes every open dialog and drawer: they belong to the page they were opened from (see route in app.js). */
export function closeDialogs() { for (const close of [...openDialogs]) close(); }
/** Whether one is open, for a page that has keys of its own. */
export const dialogOpen = () => openDialogs.size > 0;

// Everything behind the dialog on top is out of reach, for the keyboard and screen readers alike.
const dialogStack = [];
let drawerSeq = 0;
// Going back takes a moment. A drawer opened meanwhile waits, or Back would land on the old drawer's entry, under the new one.
let afterLeaving = null;
function leaveEntry() {
  afterLeaving = [];
  window.addEventListener("popstate", () => {
    const waiting = afterLeaving;
    afterLeaving = null;
    waiting.forEach((take) => take());
  }, { once: true });
  history.back();
}
let dialogsHeld = false;
function holdBehind() {
  const root = document.getElementById("root");
  if (root) root.inert = dialogStack.length > 0 && !dialogsHeld;
  dialogStack.forEach((el, i) => { el.inert = i < dialogStack.length - 1; });
}

/** While someone signs in again, open dialogs wait out of sight (app.css), with what's typed in them. */
export function holdDialogs(on) {
  dialogsHeld = on;
  document.documentElement.toggleAttribute("data-dialogs-held", on);
  holdBehind();
}

/** Whether a dialog's fields differ from what they were drawn with. */
export function fieldsChanged(el) {
  return [...el.querySelectorAll("input, textarea, select")].some((f) => {
    if (f.type === "checkbox" || f.type === "radio") return f.checked !== f.defaultChecked;
    if (f.localName === "select") return f.selectedIndex !== Math.max(0, [...f.options].findIndex((o) => o.defaultSelected));
    return f.type !== "hidden" && f.value !== f.defaultValue;
  });
}

/**
 * `dirty`: true (its fields changed) or a function. While it holds, a stray click outside does nothing, and Escape and the
 * close button ask first. Cancel and the like call close() and go straight away.
 */
// A phone's keyboard covers the page without changing its size. Dialogs fit what's left, so their title and buttons stay in view.
if (window.visualViewport && window.matchMedia("(pointer: coarse)").matches) {
  const viewport = window.visualViewport;
  // With another keyboard attached, the iPhone app still shows a bar of its own above the bottom of the screen.
  const least = document.documentElement.hasAttribute("data-native-nav") ? 40 : 120;
  // Against the tallest it's been on this side of the phone: with a phone app's own keyboard up, the window's height shrinks as well.
  let tallest = 0, wide = window.innerWidth, keyboardAway = false;
  const fitToKeyboard = () => {
    const root = document.documentElement;
    if (viewport.height < 120) return;        // mid-way through a change of keyboard, with nothing to fit to
    // Turned, or an iPhone Duo opened or closed, maybe with the keyboard still up: measured again from the window, which
    // the iPhone's keyboard leaves its full height (Android's shrinks it, and then this is no worse than starting afresh).
    if (window.innerWidth !== wide) { wide = window.innerWidth; tallest = window.innerHeight; }
    tallest = Math.max(tallest, viewport.height);
    // Only while something is being typed in: the window's height isn't always announced when the keyboard goes.
    const field = document.activeElement;
    const typing = !!field?.matches?.("input, textarea, select, [contenteditable]");
    root.classList.toggle("keyboard-up", typing && !keyboardAway && viewport.scale < 1.01 && tallest - viewport.height > least);
    root.style.setProperty("--viewport-top", `${viewport.offsetTop}px`);
    root.style.setProperty("--viewport-height", `${viewport.height}px`);
    // The dialog just got shorter, and may have left the field being typed in out of view. Only the dialog scrolls for it.
    let box = root.classList.contains("keyboard-up") && field.closest(".modal-body") && field.parentElement;
    const scrolls = (el) => el.scrollHeight > el.clientHeight + 1 && /auto|scroll/.test(getComputedStyle(el).overflowY);
    while (box && !box.matches(".modal-body") && !scrolls(box)) box = box.parentElement;   // a part of it may scroll by itself
    if (box) {
      const f = field.getBoundingClientRect(), b = box.getBoundingClientRect();
      // A field taller than what's left shows its start.
      if (f.top < b.top || f.height > b.height) box.scrollTop -= b.top - f.top + 12;
      else if (f.bottom > b.bottom) box.scrollTop += f.bottom - b.bottom + 12;
    }
  };
  // The iPhone app knows whether its keyboard is up; the page's own height can still say so once it has gone.
  window.SyntropyKeyboard = (up) => { keyboardAway = !up; fitToKeyboard(); };
  viewport.addEventListener("resize", fitToKeyboard);
  viewport.addEventListener("scroll", fitToKeyboard);
  // From one field to the next the keyboard stays, and so nothing changes size.
  let soon;
  for (const moved of ["focusin", "focusout"]) document.addEventListener(moved, () => { clearTimeout(soon); soon = setTimeout(fitToKeyboard, 80); });
  window.addEventListener("resize", fitToKeyboard);   // an iPhone Duo opened or closed with the keyboard up resizes only the window
  fitToKeyboard();
}

export function modal({ title, body, footer = "", wide = false, drawer = false, onClose, dirty, enter = true } = {}) {
  const overlay = document.createElement("div");
  overlay.className = `overlay${drawer ? " drawer-overlay" : ""}`;
  overlay.innerHTML = render(html`
    <div class="${drawer ? "drawer" : `modal${wide ? " wide" : ""}`}" role="dialog" aria-modal="true" aria-label="${title}">
      <div class="modal-head">${title ? html`<h2 class="grow">${title}</h2>` : html`<span class="grow"></span>`}
        <button class="btn btn-ghost btn-icon" data-close aria-label="Close">${icon("x")}</button></div>
      <div class="modal-body">${body}</div>
      ${footer ? html`<div class="modal-foot">${footer}</div>` : ""}
    </div>`);
  const opener = document.activeElement, openerKey = opener && focusKey(opener);
  let closed = false;
  const close = () => {
    if (closed) return;
    closed = true;
    openDialogs.delete(close);
    if (!openDialogs.size) tellAppAboutDialogs(false);
    dialogStack.splice(dialogStack.indexOf(overlay), 1);
    holdBehind();
    if (entry) {
      window.removeEventListener("popstate", onBack);
      if (history.state?.drawer === entry) leaveEntry();    // closed on the page, not with Back
    }
    document.removeEventListener("keydown", onKey);
    closeAnimated(overlay);
    // Keyboard focus goes back where it was before the dialog opened.
    if (opener instanceof HTMLElement) focusAgain(opener, openerKey);
    for (const told of [...afterDialog]) { afterDialog.delete(told); told(); }
    onClose && onClose();
  };
  // Escape closes the dialog on top (a confirmation over an editor closes alone).
  const onKey = (e) => { if (e.key === "Escape" && !dialogsHeld && [...openDialogs].at(-1) === close) askClose(); };
  const unsaved = () => (typeof dirty === "function" ? dirty() : dirty && fieldsChanged(overlay));
  let asking = false;
  const askClose = async () => {
    if (!unsaved()) return close();
    if (asking) return;
    asking = true;
    const leave = await confirmDialog("Discard what you entered?", "It hasn't been saved.", { confirmLabel: "Discard", cancelLabel: document.documentElement.hasAttribute("data-native-nav") ? "Keep Editing" : "Keep editing", danger: true });
    asking = false;
    if (leave) close();
  };
  overlay.addEventListener("mousedown", (e) => { if (e.target === overlay && !unsaved()) close(); });
  // Enter in a field is the dialog's main button, in every dialog. Never one that deletes, and not in a search or a table being filled in.
  if (enter) overlay.addEventListener("keydown", (e) => {
    if (e.key !== "Enter" || e.defaultPrevented || e.isComposing || !e.target.matches("input:not([type=search], [type=checkbox], [type=radio], [type=file], [type=button], [type=submit], [type=range])")) return;
    const main = overlay.querySelector(".modal-foot .btn-primary");
    if (!main || overlay.querySelector(".modal-body form [type=submit]")) return;
    e.preventDefault();
    main.click();
  });
  overlay.querySelector("[data-close]").addEventListener("click", askClose);
  // In the iPhone app Cancel asks as well, as it does in the phone's own forms.
  if (document.documentElement.hasAttribute("data-native-nav")) {
    overlay.addEventListener("click", (e) => {
      if (!e.target.closest?.(".modal-foot [data-cancel]") || !unsaved()) return;
      e.stopPropagation();
      askClose();
    }, true);
  }
  // Back closes a drawer rather than leaving the page it's over. The app's own screens have their own back button.
  const entry = drawer && !document.documentElement.hasAttribute("data-native-nav") ? ++drawerSeq : 0;
  const onBack = () => { if (history.state?.drawer !== entry) close(); };
  const takeEntry = () => {
    if (closed) return;
    history.pushState({ drawer: entry }, "");
    window.addEventListener("popstate", onBack);
  };
  // A link in a drawer opens its page in the drawer's place, so Back from there is the page the drawer was over. (Closing
  // the drawer first would go back once the link had been followed, and undo it.)
  overlay.addEventListener("click", (e) => {
    const link = e.target.closest?.('a[href^="#/"]');
    if (!link || link.target || e.defaultPrevented || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey || !entry || history.state?.drawer !== entry) return;
    e.preventDefault();
    if (link.hash === location.hash) return close();
    // The entry stops being the drawer's first: Safari and the phones' web views keep what an entry holds when its address is
    // replaced, and closing the drawer would take it for its own and go back.
    history.replaceState(null, "");
    location.replace(link.hash);
  });
  if (entry) {
    if (afterLeaving) afterLeaving.push(takeEntry);
    else takeEntry();
  }
  document.addEventListener("keydown", onKey);
  openDialogs.add(close);
  tellAppAboutDialogs(true);
  document.body.appendChild(overlay);
  dialogStack.push(overlay);
  holdBehind();
  const panel = overlay.firstElementChild;
  // A dialog that draws its own heading takes its name from that.
  if (!title) panel.setAttribute("aria-label", panel.querySelector("h1, h2, h3")?.textContent.trim() || "Dialog");
  // Focus moves into the dialog: its first field, or the dialog itself (so Tab and Escape work from the keyboard). Also when that
  // field is a date: on a phone, focus alone opens its picker over what the dialog is for.
  panel.setAttribute("tabindex", "-1");
  const takeFocus = () => requestAnimationFrame(() => {
    if (!closed && (document.activeElement === panel || !panel.contains(document.activeElement))) {
      const first = panel.querySelector(".modal-body :is(input:not([type=hidden]), textarea, select, [autofocus])");
      (!first || /^(date|time|month)/.test(first.type) ? panel : first).focus({ preventScroll: true });
    }
  });
  takeFocus();
  // One whose contents are still coming would open small and then grow. They're nearly always here in a moment, so it comes in
  // with them, at its own size; only when they take longer does it come in without.
  let waiting = !drawer && Boolean(panel.querySelector(".modal-body > .stack > .skeleton"));
  const arrive = () => { if (!waiting) return; waiting = false; panel.classList.remove("waiting"); takeFocus(); };
  if (waiting) { panel.classList.add("waiting"); setTimeout(arrive, 400); }
  return { el: panel, body: panel.querySelector(".modal-body"), close,
           // Keeps the dialog from jumping when its contents change: a dialog that's already open eases to its new size.
           setBody: (content) => {
             const change = () => mount(panel.querySelector(".modal-body"), content);
             if (!waiting) return easeHeight(panel, change);
             const out = change();
             arrive();
             return out;
           } };
}

// In the iPhone app's companion mode, confirmations are the system's own alerts (with a red button for deleting).
const pendingConfirms = new Map();
let confirmSeq = 0;
if (document.documentElement.hasAttribute("data-native-nav")) {
  window.SyntropyConfirm = { resolve(id, ok) { pendingConfirms.get(id)?.(!!ok); pendingConfirms.delete(id); } };
}

export function confirmDialog(title, message, { confirmLabel = "Confirm", cancelLabel = "Cancel", danger = false } = {}) {
  const app = document.documentElement.hasAttribute("data-native-nav") && window.webkit?.messageHandlers?.syntropy;
  if (app) {
    return new Promise((resolve) => {
      const id = ++confirmSeq;
      pendingConfirms.set(id, resolve);
      const text = document.createElement("div");
      text.innerHTML = render(message);   // an alert shows plain text
      app.postMessage({ type: "confirm", id, title, message: text.textContent.replace(/\s+/g, " ").trim(), confirmLabel, cancelLabel, danger });
    });
  }
  return new Promise((resolve) => {
    let done = false;
    const m = modal({
      title, body: html`<p>${message}</p>`,
      footer: html`<button class="btn" data-no>${cancelLabel === "Keep Editing" ? "Keep editing" : cancelLabel}</button><button class="btn ${danger ? "btn-danger" : "btn-primary"}" data-yes>${confirmLabel}</button>`,
      onClose: () => { if (!done) resolve(false); },
    });
    m.el.querySelector("[data-no]").addEventListener("click", () => m.close());
    m.el.querySelector("[data-yes]").addEventListener("click", () => { done = true; m.close(); resolve(true); });
  });
}

/** Why something wasn't done. In a dialog when there's more to read, or to follow, than the seconds a toast gives. */
export function whyNot(title, err) {
  if (err.message === SIGNED_OUT || err.message.length < 140) return toast(err.message, "bad");
  const m = modal({ title, body: html`<p>${err.message}</p>`, footer: html`<button class="btn" data-ok>Close</button>` });
  m.el.querySelector("[data-ok]").addEventListener("click", m.close);
}

export function loading(lines = 3) {
  return html`<div class="stack">${Array.from({ length: lines }, () => html`<div class="skeleton" style="height:64px"></div>`)}</div>`;
}

/** A name that may go on to the next line after a slash ("Albumin/creatinine"), which browsers otherwise break inside a word. */
export const breakable = (name) => String(name ?? "").replace(/(\p{L}\/)(?=\p{L}|\d[\d.,]*\s?\p{L})/gu, "$1\n").split("\n").map((part, i) => (i ? html`<wbr>${part}` : html`${part}`));

export function emptyState(title, text, action = "") {
  return html`<div class="empty"><h3>${title}</h3><p>${text}</p>${action}</div>`;
}

// ---------------------------------------------------------------- info tips
/**
 * An "i" beside a label: what's worth knowing once, but not worth reading every time the page is opened. It opens on
 * hover, on keyboard focus and on a tap. `about` names what it explains, for a screen reader.
 */
export function info(text, about = "") {
  return html`<button type="button" class="info-tip" aria-label="${about ? `About ${about}` : "More information"}">${icon("info")}<span class="info-text" hidden>${text}</span></button>`;
}

/** A title with its "i", which goes to the next line with the title's last word rather than alone. */
export function withInfo(title, text) {
  const at = title.lastIndexOf(" ") + 1;
  return html`${title.slice(0, at)}<span class="nowrap">${title.slice(at)}${info(text, title)}</span>`;
}

let tip = null;   // { button, el, pinned }: pinned by a click or tap, so it stays until something else is pressed
let tipTimer = 0;
function closeTip() {
  clearTimeout(tipTimer);
  if (!tip) return;
  tip.button.removeAttribute("aria-describedby");
  tip.button.setAttribute("aria-expanded", "false");
  tip.el.remove();
  tip = null;
}
function openTip(button, pinned = false) {
  clearTimeout(tipTimer);
  if (tip?.button === button) { tip.pinned ||= pinned; return; }
  closeTip();
  const el = document.createElement("div");
  el.className = "popover info-pop";
  el.id = "info-pop";
  el.setAttribute("role", "tooltip");
  el.innerHTML = button.querySelector(".info-text")?.innerHTML || "";
  document.body.appendChild(el);
  const r = button.getBoundingClientRect();
  const below = r.bottom + 8 + el.offsetHeight < window.innerHeight - 8 || r.top < el.offsetHeight + 16;
  el.style.top = `${below ? r.bottom + 8 : r.top - 8 - el.offsetHeight}px`;
  el.style.left = `${Math.max(8, Math.min(r.left + r.width / 2 - el.offsetWidth / 2, window.innerWidth - el.offsetWidth - 8))}px`;
  button.setAttribute("aria-describedby", el.id);
  button.setAttribute("aria-expanded", "true");
  tip = { button, el, pinned };
}
if (typeof document !== "undefined") {
  const overTip = (t) => t instanceof Element && (t.closest(".info-tip") || t.closest(".info-pop"));
  document.addEventListener("click", (e) => {
    const b = e.target instanceof Element && e.target.closest(".info-tip");
    if (b) {
      e.preventDefault();   // an "i" inside a label or a link explains it rather than pressing it
      e.stopPropagation();
      if (tip?.button === b && tip.pinned) closeTip(); else openTip(b, true);
    } else if (tip && !tip.el.contains(e.target)) closeTip();
  }, true);
  document.addEventListener("mouseover", (e) => {
    if (!window.matchMedia("(hover: hover)").matches) return;
    const b = e.target instanceof Element && e.target.closest(".info-tip");
    if (b) openTip(b);
    else if (tip && !tip.pinned) {
      clearTimeout(tipTimer);
      // A moment to cross the gap to the tip, where a link may be.
      if (!overTip(e.target)) tipTimer = setTimeout(() => { if (tip && !tip.pinned) closeTip(); }, 160);
    }
  });
  document.addEventListener("focusin", (e) => { if (e.target instanceof Element && e.target.matches(".info-tip:focus-visible")) openTip(e.target); });
  document.addEventListener("focusout", (e) => { if (tip && !tip.pinned && e.target === tip.button) closeTip(); });
  document.addEventListener("keydown", (e) => {
    if (e.key !== "Escape" || !tip) return;
    e.stopPropagation();   // the tip alone, not the dialog it's in
    closeTip();
  }, true);
  document.addEventListener("scroll", (e) => { if (tip && !tip.el.contains(e.target)) closeTip(); }, true);
  window.addEventListener("resize", closeTip);
  window.addEventListener("hashchange", closeTip);
}

/**
 * Holds a button while what it started goes on, and gives back what lets it go. It can't be pressed again meanwhile, and keeps its
 * look unless that takes a while (.btn[aria-busy]), so a quick save doesn't flash. `text` is said on it if given. The keyboard is
 * back on it afterwards if it was there: a browser takes it off a disabled button.
 */
export function hold(button, text = "") {
  const had = document.activeElement === button, key = had && focusKey(button), was = [...button.childNodes];
  button.disabled = true;
  button.setAttribute("aria-busy", "true");
  if (text) { button.style.minWidth = `${button.offsetWidth}px`; mount(button, text); }
  return () => {
    button.disabled = false;
    button.removeAttribute("aria-busy");
    if (text) { button.replaceChildren(...was); button.style.minWidth = ""; }
    if (had && (!document.activeElement || document.activeElement === document.body)) focusAgain(button, key, false);      // or the one drawn in its place
  };
}

/** Runs what a button started, holding it meanwhile. */
export async function busy(button, fn, text = "") {
  if (!button) return fn();
  if (button.disabled && !byAction.has(button)) return undefined;
  const letGo = hold(button, text);
  try { return await fn(); } finally { letGo(); }
}

/**
 * Loads into a part of a page, with a placeholder meanwhile. If that fails the part says so with a Try again button, rather
 * than keeping the placeholder for good.
 */
export function loadInto(el, draw, { lines = 3 } = {}) {
  const seq = String(Number(el.dataset.loadSeq || 0) + 1);
  el.dataset.loadSeq = seq;
  // What's there stays, dimmed, until the new answer is ready: dropping to a placeholder for a moment makes the page jump.
  if (el.childElementCount && !el.querySelector(":scope > .stack > .skeleton, :scope > .page-error")) el.classList.add("refreshing");
  else mount(el, loading(lines));
  const settled = () => { if (el.dataset.loadSeq === seq) el.classList.remove("refreshing"); };
  const loaded = Promise.resolve().then(draw).then(settled, (err) => {
    settled();
    if (err?.name === "AbortError" || el.dataset.loadSeq !== seq) return;
    const again = () => loadInto(el, draw, { lines });
    const page = el.closest("main");
    if (err?.status === 0) {
      // Still part of a page being drawn: that's what can't be shown, or stays as it was.
      if (page?.hasAttribute("aria-busy")) throw err;
      whenBack(() => { if (el.isConnected && el.dataset.loadSeq === seq) again(); });
    }
    mount(el, html`<div class="empty page-error" role="alert">${icon("alert")}<h3>This couldn't be loaded</h3>
      <p>${err?.message || String(err)}</p><button class="btn" type="button" data-retry>${icon("sync")}<span>Try again</span></button></div>`);
    el.querySelector("[data-retry]").addEventListener("click", again);
  });
  loaded.catch(() => {});      // for a page that doesn't wait for this part
  return loaded;
}

/** Waits for what usually comes at once, so the page arrives whole and nothing moves down to make room. Not for long: when it's slow it
 * comes into its own place later. */
export const atOnce = (asked, ms = 400) => Promise.race([asked, new Promise((r) => { setTimeout(r, ms); })]);

/** For a part too small for all that: what went wrong, and a button that asks once more. */
export function askAgain(el, err, again, look = "set-none") {
  mount(el, html`<p class="${look}" role="alert">${err?.message || String(err)} <button class="btn btn-sm" type="button">Try again</button></p>`);
  el.querySelector("button").addEventListener("click", (e) => busy(e.currentTarget, again));
}

/**
 * Runs `fn(field)` when someone is done with a date field matching `selector` in `root`. A browser says "change" at every key typed in
 * one, as soon as what's there is some date: the 3 of March, or the year 20. So one being typed counts when they leave it, press
 * Enter or stop for a moment (`paused`), and never before its year is whole. One picked from the calendar counts at once.
 */
export function onDate(root, selector, fn) {
  let typedAt = -Infinity, waiting = null, timer = 0;
  const settle = (paused = false) => {
    clearTimeout(timer);
    const field = waiting;
    if (!field || (field.value && field.value < "1900")) return;
    waiting = null;
    fn(field, paused);
  };
  root.addEventListener("keydown", (e) => {
    if (!e.target.matches?.(selector)) return;
    if (e.key === "Enter") settle();
    else if (e.key !== "Tab") typedAt = performance.now();
  });
  root.addEventListener("change", (e) => {
    if (!e.target.matches?.(selector)) return;
    waiting = e.target;
    clearTimeout(timer);
    if (performance.now() - typedAt < 1000) timer = setTimeout(settle, 1500, true); else settle();
  });
  root.addEventListener("focusout", (e) => { if (e.target === waiting) settle(); });
}

/** One of a few buttons answers the moment it's pressed, whatever the page is still waiting for. */
export function markPressed(btn) {
  for (const b of $$("button", btn.parentElement)) {
    b.classList.toggle("active", b === btn);
    b.setAttribute("aria-pressed", String(b === btn));
  }
}

/** A search field, with a button that empties it (Escape does too). That counts as typing: the page only listens to the field. */
export const searchField = ({ id, says, value = "", look = "", more = "" }) => html`<div class="search ${look}">${icon("search")}<input class="input" id="${id}" type="search"
    enterkeyhint="search" autocomplete="off" placeholder="${says}" aria-label="${says}" value="${value}" ${more}>
  <button class="filter-x" type="button" data-clear-search aria-label="Clear the search" ${value ? "" : html`hidden`}>${icon("x")}</button></div>`;
const clearerOf = (field) => field.parentElement?.querySelector?.(":scope > [data-clear-search]");
function clearSearch(field) {
  field.value = "";
  for (const type of ["input", "change"]) field.dispatchEvent(new Event(type, { bubbles: true }));
  field.focus({ preventScroll: true });
}
document.addEventListener("input", (e) => { const x = clearerOf(e.target); if (x) x.hidden = !e.target.value; });
document.addEventListener("click", (e) => { const x = e.target.closest?.("[data-clear-search]"); if (x) clearSearch(x.parentElement.querySelector("input")); });
window.addEventListener("keydown", (e) => {
  if (e.key !== "Escape" || !e.target.value || !clearerOf(e.target)) return;
  e.stopPropagation();        // not the dialog or the menu it's in
  clearSearch(e.target);
}, true);
/** Whether every word typed is somewhere in `text`: "rate heart" finds Heart rate. */
export const hasWords = (text, typed) => typed.toLowerCase().split(/\s+/).every((w) => String(text).toLowerCase().includes(w));

export function debounce(fn, ms = 250) {
  let t;
  return (...args) => { clearTimeout(t); t = setTimeout(() => fn(...args), ms); };
}

// In the iPhone app a menu is the phone's own, when the app can show one (see appCan in app.js).
let appMenuItems = null;
let appMenuSeq = 0;

function appMenu(items, button) {
  const handler = window.webkit?.messageHandlers?.syntropy;
  if (!handler || !document.documentElement.hasAttribute("data-native-nav") || !(window.SyntropyApp?.capabilities || []).includes("menu")) return false;
  const entries = [];
  const shown = [];
  items.forEach((it, i) => {
    if (it === "-") return;
    entries.push(it);
    shown.push({ title: it.label, destructive: !!it.danger, checked: it.icon === "check", divided: items[i - 1] === "-" && shown.length > 0 });
  });
  appMenuItems = { id: ++appMenuSeq, entries };
  const r = button?.getBoundingClientRect();       // where the menu points from
  handler.postMessage({ type: "menu", id: appMenuItems.id, items: shown,
                        rect: r ? { x: r.left, y: r.top, width: r.width, height: r.height } : null });
  return true;
}

/** The app's menu was answered: the chosen item's index, or -1 when it was cancelled. */
export function appMenuChosen(id, index) {
  if (appMenuItems?.id !== id) return;
  const item = appMenuItems.entries[index];
  appMenuItems = null;
  if (!item) return;
  if (item.href) {
    // Through a link, so a link to another section opens as a new screen.
    const a = Object.assign(document.createElement("a"), { href: item.href });
    document.body.appendChild(a);
    a.click();
    a.remove();
  } else runItem(item);
}

/** A menu choice runs like a button's action: a failure is shown, not lost. */
function runItem(item) {
  Promise.resolve().then(() => item.run?.()).catch((err) => { toast(err.message || String(err), "bad"); console.error(err); });
}

/**
 * A small menu under `button`: items are { label, icon, run, href, danger } or "-" for a divider. Closes on a choice,
 * a click elsewhere, Escape or scrolling the page. Opening it again from the same button closes it. With `at` ({ x, y }, a
 * right-click) it opens there instead, still belonging to the button.
 */
let openMenu = null;
export function dropdown(button, items, at = null) {
  if (appMenu(items, button)) return;
  const same = openMenu?.button === button;
  openMenu?.close();
  if (same) return;
  const el = document.createElement("div");
  el.className = "popover dropdown";
  el.setAttribute("role", "menu");
  // Where one row is checked, the others leave the check's space, so their words line up.
  const checks = items.some((it) => it.icon === "check");
  const role = (it) => (checks && it.run ? html`role="menuitemradio" aria-checked="${String(it.icon === "check")}"` : html`role="menuitem"`);
  const mark = (it) => (it.icon ? icon(it.icon) : checks ? html`<svg aria-hidden="true"></svg>` : "");
  el.innerHTML = render(html`<div class="menu">${items.map((it, i) => it === "-" ? html`<div class="menu-sep" role="separator"></div>`
    : it.href ? html`<a class="menu-item ${it.danger ? "danger" : ""}" role="menuitem" href="${it.href}">${mark(it)}<span>${it.label}</span></a>`
    : html`<button class="menu-item ${it.danger ? "danger" : ""}" ${role(it)} data-i="${i}">${mark(it)}<span>${it.label}</span></button>`)}</div>`);
  document.body.appendChild(el);
  const r = button.getBoundingClientRect();
  const below = r.bottom + 6 + el.offsetHeight < window.innerHeight - 8;
  el.style.top = below ? `${r.bottom + 6}px` : "";
  el.style.bottom = below ? "" : `${window.innerHeight - r.top + 6}px`;
  el.style.right = `${Math.max(8, window.innerWidth - r.right)}px`;
  el.style.left = "auto";
  // Right-aligned to the button, unless that pushes it off the left edge (a button on the left of a phone screen).
  if (el.getBoundingClientRect().left < 8) {
    el.style.left = `${Math.max(8, r.left)}px`;
    el.style.right = "auto";
  }
  if (at) {
    el.style.left = `${Math.max(8, Math.min(at.x, window.innerWidth - el.offsetWidth - 8))}px`;
    el.style.right = el.style.bottom = "auto";
    el.style.top = `${Math.max(8, Math.min(at.y, window.innerHeight - el.offsetHeight - 8))}px`;
  }
  button.setAttribute("aria-expanded", "true");
  button.setAttribute("aria-haspopup", "menu");
  const entries = [...el.querySelectorAll(".menu-item")];
  entries.forEach((it, i) => { it.tabIndex = i ? -1 : 0; });
  entries[0]?.focus({ preventScroll: true });
  const startY = button.getBoundingClientRect().top;
  const close = () => {
    closeAnimated(el);
    button.setAttribute("aria-expanded", "false");
    document.removeEventListener("mousedown", outside, true);
    document.removeEventListener("keydown", key, true);
    document.removeEventListener("scroll", scrolled, true);
    window.removeEventListener("hashchange", close);
    if (openMenu?.el === el) openMenu = null;
  };
  const outside = (e) => { if (!el.contains(e.target) && !button.contains(e.target)) close(); };
  // Escape closes the menu alone, not the dialog it was opened in (this listener runs first).
  const key = (e) => {
    if (e.key === "Escape") { e.stopPropagation(); close(); button.focus(); return; }
    if (e.key === "Tab") { close(); button.focus(); return; }   // Tab goes on from the button, not from the end of the page
    const at = entries.indexOf(document.activeElement);
    const to = { ArrowDown: at + 1, ArrowUp: at - 1, Home: 0, End: entries.length - 1 }[e.key];
    if (to === undefined) return;
    e.preventDefault();
    e.stopPropagation();
    entries[(to + entries.length) % entries.length]?.focus();
  };
  // The menu is pinned to the screen, so it goes once its button has really moved, with the page or a list inside it
  // (not a nudge while tapping).
  const scrolled = () => { if (Math.abs(button.getBoundingClientRect().top - startY) > 30) close(); };
  el.addEventListener("click", (e) => {
    const b = e.target.closest("[data-i], a");
    if (!b) return;
    close();
    button.focus({ preventScroll: true });
    if (b.dataset.i != null) runItem(items[Number(b.dataset.i)]);
  });
  document.addEventListener("keydown", key, true);
  window.addEventListener("hashchange", close);        // Back, with the menu still open
  setTimeout(() => {
    document.addEventListener("mousedown", outside, true);
    document.addEventListener("scroll", scrolled, { passive: true, capture: true });
  });
  openMenu = { el, button, close };
}

/** `fn` each time the person comes back to this window. A browser says so twice, once for the tab and once for the window. */
export function onReturn(fn) {
  let last = 0;
  const back = () => {
    if (document.hidden || Date.now() - last < 1000) return;
    last = Date.now();
    fn();
  };
  window.addEventListener("focus", back);
  document.addEventListener("visibilitychange", back);
  return () => { window.removeEventListener("focus", back); document.removeEventListener("visibilitychange", back); };
}
