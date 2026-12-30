// Application shell: session bootstrap, hash router, navigation and profile switching.

import { api, clearCache, codeArrives, fromBefore, get, onDataChanged, onSlow, onUnauthorized, post, put, reachable, unreachableMessage, whenBack } from "./api.js";
import { alertsFollow, markAllSeen, onAlertsChange, refreshAlerts, renderPanel, dismiss, unreadCount } from "./alerts.js";
import {
  $, $$, appMenuChosen, busy, closeAnimated, closeDialogs, dialogOpen, dropdown, focusKey, holdDialogs, html, icon, initials, loading, modal, mount, onAction,
  holdPlace, pageScroller, scrollToTop, toast, esc, wordmark, SIGNED_OUT, copyText, prefersStill,
} from "./ui.js";
import { renderOnboarding, renderPasswordGate, renderSetup, renderTermsGate } from "./onboarding.js";
import { termsCheckbox } from "./consent.js";
import { reload, startAgain, stopFiles, tellFiles } from "./incoming.js";
import { isSample, removeSample } from "./sample.js";
import { searchBox } from "./search-box.js";
import { arranged, canHide, editSections, glide, packed, phoneBar } from "./sidebar.js";
import { setUnitPreference } from "./units.js";

// `symbol` is the section's icon in the iPhone app (an SF Symbol name), and `tab` puts it in the app's tab bar until the
// person picks their own tabs.
const ROUTES = {
  overview: { label: "Overview", icon: "home", symbol: "house", tab: true, load: () => import("./views/overview.js") },
  ask: { label: "Ask", icon: "sparkles", symbol: "sparkles", tab: true, load: () => import("./views/ask.js") },
  timeline: { label: "Timeline", icon: "timeline", symbol: "clock", load: () => import("./views/timeline.js") },
  records: { label: "Records", icon: "records", symbol: "list.bullet.clipboard", tab: true, load: () => import("./views/records.js") },
  trends: { label: "Trends", icon: "trends", symbol: "chart.line.uptrend.xyaxis", tab: true, load: () => import("./views/trends.js") },
  workouts: { label: "Workouts", icon: "activity", symbol: "figure.run", load: () => import("./views/workouts.js") },
  journal: { label: "Journal", icon: "book", symbol: "book", load: () => import("./views/journal.js") },
  scans: { label: "Scans", icon: "layers", symbol: "square.stack.3d.up", load: () => import("./views/scans.js") },
  sources: { label: "Sources", icon: "sources", symbol: "point.3.connected.trianglepath.dotted", load: () => import("./views/sources.js") },
  report: { label: "Visit summary", icon: "printer", symbol: "doc.richtext", load: () => import("./views/report.js") },
  prepare: { label: "Prepare for a visit", icon: "note", symbol: "checklist", load: () => import("./views/prepare.js") },
  people: { label: "Your people", icon: "users", symbol: "person.2", load: () => import("./views/people.js") },
  settings: { label: "Settings", icon: "settings", symbol: "gearshape", load: () => import("./views/settings.js") },
  // A single record as a page: the iPhone app's record screen (elsewhere records open in a drawer).
  _record: { label: "Record", icon: "records", load: () => import("./views/record-detail.js") },
  // A workout as a page: the iPhone app's workout screen (elsewhere workouts open in a side panel).
  _workout: { label: "Workout", icon: "activity", load: () => import("./views/workout-detail.js") },
};
// Sidebar sections, by group: its id (kept with an arrangement, so it stays when the label changes), its label, what's in it.
// Everyone can put them in another order and hide some (sidebar.js). The visit summary is reached from Records and Settings
// rather than taking a place of its own (on phones and in the iPhone app too).
const NAV = [
  ["top", null, ["overview", "ask"]],
  ["health", "Your health", ["trends", "scans", "workouts", "journal", "timeline", "records"]],
  ["manage", "Manage", ["sources", "settings"]],
];
const SECTIONS = NAV.flatMap(([, , keys]) => keys);
/** The section a page belongs to: a visit summary is opened from Records, and has no place of its own in the menu. */
const sectionOf = (route) => ({ report: "records", prepare: "records" }[route] || route);
// The phone tab bar: the everyday places (checking in is a daily habit), the rest under More.
const MOBILE = ["overview", "trends", "journal", "ask"];
const MORE = ["records", "scans", "workouts", "timeline", "sources", "settings"];
// Old addresses (bookmarks, links from earlier versions) and where they live now.
const MOVED = { activity: "journal" };
const phoneWidth = window.matchMedia("(max-width: 820px)");
// Text much larger than the page's own sizes: a phone's text size, which its app applies to pages. What stands side by side
// at the usual size then goes one under the other (app.css, data-large-text).
{
  const probe = document.createElement("span");
  probe.className = "text-probe";
  probe.setAttribute("aria-hidden", "true");
  probe.textContent = "0";
  document.body.append(probe);
  new ResizeObserver(() => {
    document.documentElement.toggleAttribute("data-larger-text", probe.offsetHeight >= 24);
    document.documentElement.toggleAttribute("data-large-text", probe.offsetHeight >= 30);
  }).observe(probe);
}
/** No sidebar here: the sections are in a bar and a menu. */
export const noSidebar = () => embedded || phoneWidth.matches;

// Running inside the iPhone app's Syntropy tab (see theme.js).
export const embedded = document.documentElement.hasAttribute("data-embedded");
// ...in its companion mode, which draws native navigation: a tab bar, title bars and back buttons. The page shows only
// its content, and going to another section opens it as a new screen in the app (see nativeShell below).
export const nativeNav = document.documentElement.hasAttribute("data-native-nav");
/** About as many characters as a phone app's title bar shows beside its back button and actions. */
const LONG_APP_TITLE = 24;

// Asks the iPhone app to do something the web view can't (e.g. print). Returns false outside the app.
export function appBridge(message) {
  const handler = window.webkit?.messageHandlers?.syntropy;
  if (!handler) return false;
  handler.postMessage(message);
  return true;
}

// What the iPhone app can draw natively for a page, as it lists in window.SyntropyApp (apps before 2.1 list nothing,
// and the page then draws these itself). Checking for each one, rather than an app version, lets the server and the
// app be updated separately: a page uses what the app on this phone has, and the app ignores what it doesn't know.
//   toolbar   buttons and menus in the screen's navigation bar (setToolbar)
//   composer  a message field at the bottom of the screen, above the keyboard (setComposer)
//   sections  the app builds its tabs and More from the sections the server lists
//   scroll    scrolling the screen (appScroll)
//   haptics   a tap of the phone's haptics (haptic)
//   menu      a page's menus (the "⋯" on a source) as the phone's own (dropdown in ui.js)
//   unsent    keeping a page that's been left until the files added in it are sent (incoming.js)
export const appCan = (capability) => nativeNav && (window.SyntropyApp?.capabilities || []).includes(capability);

let toolbarActions = new Map();       // the page's toolbar items and menu choices → what each does
let toolbarItems = [];
let composerHandlers = null;

/**
 * Shows buttons in the app's navigation bar for this page. Each item is { id, title, symbol (SF Symbol), run } or
 * { id, title, symbol, menu: [{ title?, items: [{ id, title, subtitle?, symbol?, checked?, destructive?, run }] }] }.
 * Returns false when the app can't (the page shows its own controls then).
 */
export function setToolbar(items) {
  if (!appCan("toolbar")) return false;
  toolbarActions = new Map();
  toolbarItems = items;
  const plain = (item) => {
    if (item.run) toolbarActions.set(item.id, item.run);
    const { run, menu, ...rest } = item;
    return menu ? { ...rest, menu: menu.map((section) => ({ title: section.title || null, items: section.items.map(plain) })) } : rest;
  };
  return appBridge({ type: "toolbar", items: items.map(plain) });
}

/**
 * The app's message field at the bottom of the screen: { placeholder, busy, onSend(text), onStop() }, or null to remove
 * it. Returns false when the app can't (the page keeps its own field).
 */
export function setComposer(options) {
  if (!appCan("composer")) return false;
  composerHandlers = options;
  return appBridge(options ? { type: "composer", visible: true, placeholder: options.placeholder || "", busy: !!options.busy }
    : { type: "composer", visible: false });
}

/** Scrolls the app's screen: to the bottom (a conversation), only if it's already near there when `follow` is set. */
export function appScroll(to, { animated = true, follow = false } = {}) {
  // Where the page's content ends: a short page counts as a whole screen to the app, which would scroll it out of sight.
  const end = Math.ceil(($("#view")?.getBoundingClientRect().bottom ?? 0) + window.scrollY);
  return appCan("scroll") && appBridge({ type: "scroll", to, animated, follow, end });
}

/** A light tap of the phone's haptics: "selection" (moving through choices), "light", "medium" or "success". */
export function haptic(style = "selection") {
  return appCan("haptics") && appBridge({ type: "haptic", style });
}

// Running in the Mac or Windows app (see theme.js), which draws the window: title bar, menus, appearance.
export const shell = document.documentElement.getAttribute("data-shell");

/** Tells the desktop app something (the theme in use, the page title, a window drag; the Windows app only listens to the theme).
 *  Returns false elsewhere. */
export function desktopBridge(message) {
  const handler = window.webkit?.messageHandlers?.syntropyDesktop || (shell === "windows" && window.chrome?.webview);
  if (!handler) return false;
  try { handler.postMessage(JSON.stringify(message)); } catch { return false; }
  return true;
}

// The desktop apps behave like apps rather than web pages: no browser context menu except where it's useful (text,
// links), and on a Mac the top of the window drags it (the title bar is part of the page there).
if (shell) {
  document.addEventListener("contextmenu", (e) => {
    if (!e.target.closest("input, textarea, [contenteditable], a[href], pre, code") && !String(getSelection())) e.preventDefault();
  });
  window.addEventListener("syntropy-download", (e) => toast(`Saved ${e.detail}`));     // from mac_window.py, once the file is in place
  // The window's title bar (and a Mac's sidebar material) follows the page's theme, which may differ from the system's.
  const sendTheme = () => desktopBridge({ type: "theme", theme: document.documentElement.getAttribute("data-theme") });
  new MutationObserver(sendTheme).observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
  sendTheme();
}
if (shell === "windows") {
  // The keys a Mac has in its menus. WebView2 has its own for reload, zoom, print and back.
  const go = { "n": "#/ask?new=1", "N": "#/sources", "P": "#/report", ",": "#/settings" };
  window.addEventListener("keydown", (e) => {       // after the page itself, which may have used the key (Ask has a Ctrl+N of its own)
    if (e.defaultPrevented || !e.ctrlKey || e.altKey || e.metaKey || !$("#nav")) return;
    const key = e.shiftKey ? e.key.toUpperCase() : e.key.toLowerCase();
    const section = !e.shiftKey && /^[1-9]$/.test(key) && SECTIONS[key - 1];       // as in the Mac's menu, however the sidebar is arranged
    if (section) location.hash = `#/${section}`;
    else if (key === "f") [...document.querySelectorAll(".content input[type=search]"), $("#top-search input")].find((el) => el?.offsetParent)?.focus();   // this page's own first
    else if (go[key]) location.hash = go[key];
    else return;
    e.preventDefault();
  });
}
if (shell === "mac") {
  const TITLEBAR = 52;
  const inTitlebar = (e) => e.clientY <= TITLEBAR && e.button === 0
    && !e.target.closest("a, button, input, select, textarea, label, summary, [role=button], [data-action], .popover, .overlay");
  document.addEventListener("mousedown", (e) => { if (inTitlebar(e)) { e.preventDefault(); desktopBridge({ type: "drag" }); } });
  document.addEventListener("dblclick", (e) => { if (inTitlebar(e)) desktopBridge({ type: "titlebar-double-click" }); });
}

// The Mac's window stays hidden until there's something in it, so it never flashes blank. Nothing here can wait for a frame to be
// drawn: a hidden window draws none. A page that takes its time is shown as far as it has come.
let hiddenYet = shell === "mac";
function showWindow() {
  if (hiddenYet) desktopBridge({ type: "ready" });
  hiddenYet = false;
}
if (hiddenYet) setTimeout(showWindow, 600);

export const state = {
  status: null,
  profiles: [],
  profileId: null,
  get profile() { return this.profiles.find((p) => p.id === this.profileId) || this.profiles[0] || null; },
};

let cleanup = null;
let ownAddress = null;
let onScreen = null;       // what the page on screen had set, while the one to take its place is being drawn
/**
 * For a page that follows its own address itself rather than being drawn again (File → New Chat while on Ask): `fn(route,
 * params)` returns true if it did. Lasts until the page goes.
 */
export function followAddress(fn) { ownAddress = fn; }
let renderSeq = 0;
let shownRoute = null;       // the section on screen: only going to another section animates

function parseHash() {
  const raw = location.hash.replace(/^#\/?/, "");
  const [path, query = ""] = raw.split("?");
  const parts = path.split("/").filter(Boolean);
  return { route: parts[0] || "overview", parts: parts.slice(1), params: new URLSearchParams(query) };
}

/** The page again from what's stored now, where it is: after something on it was saved. */
export function redrawPage() { route({ keepScroll: true }); }

export function navigate(hash) {
  // In the iPhone app another section opens as its own screen, with a back button to this one.
  if (nativeNav && routeOf(hash) !== parseHash().route && appBridge({ type: "visit", hash })) return;
  if (location.hash !== hash) location.hash = hash; else route();
}

/** The section a "#/…" address belongs to. */
function routeOf(hash) { return hash.replace(/^#\/?/, "").split(/[/?]/)[0] || "overview"; }

/** What a page shows, said by its address: a link to it, a reload or Back opens the same, where it was. Not once another section has been
 * asked for: this page is on screen until that one is there, and an answer or a pause in typing can come in between. */
export function sayAddress(hash, more = null) {
  if (routeOf(hash) !== parseHash().route) return;
  const same = shownHash === location.hash;
  history.replaceState(more ? { ...history.state, ...more } : history.state, "", hash);
  if (same) shownHash = location.hash;       // how far down it is will be kept under this address
}

/** For something this page opens in its own place (a chart instead of the list, on a phone): Back comes to what it showed before, where
 * it was. */
export function openAddress(hash) {
  scrollMemo.set(location.hash, pageScroller().scrollTop);
  history.pushState({ seen: true, within: true }, "", hash);
  shownHash = location.hash;
}

/** Shows another address in place of this one: redirects from old addresses, which must not open a new screen. */
function redirect(hash) { history.replaceState(null, "", hash); route(); }

let wanted = null;         // whom the phone app asked for, while this page still has to find out who that is
export function setProfile(id) {
  wanted = null;
  state.profileId = id;
  try { localStorage.setItem("syntropy-profile", id); } catch {}
  // First, so the bell is already empty of the last person's alerts when the shell is drawn for this one.
  refreshAlerts(state.profile, state.status);
  renderShell();
  route({ person: true });
}

export async function refreshProfiles() {
  const res = await get("/api/profiles");
  state.profiles = res.profiles;
  if (!state.profiles.some((p) => p.id === state.profileId)) state.profileId = state.profiles[0]?.id || null;
  renderShell();
}

/** "light", "dark" or "system" (follow the device). */
export function themePreference() {
  try { return localStorage.getItem("syntropy-theme") || "system"; } catch { return "system"; }
}

export function setTheme(pref) {
  try { if (pref === "system") localStorage.removeItem("syntropy-theme"); else localStorage.setItem("syntropy-theme", pref); } catch {}
  const dark = pref === "system" ? window.matchMedia("(prefers-color-scheme: dark)").matches : pref === "dark";
  // Charts and everything else take their colors from CSS variables: nothing needs drawing again, so the page stays
  // where it is and the colors cross-fade.
  themeTransition(() => {
    document.documentElement.setAttribute("data-theme", dark ? "dark" : "light");
    renderShell();
  });
}


/** Changes colors (theme, accent) with a short cross-fade rather than a snap. */
export function themeTransition(apply) {
  if (prefersStill()) return apply();
  // Not with a View Transition in the Mac app: it snapshots the whole window, and over the see-through sidebar the
  // snapshot dims and flickers while the window's own sidebar material changes at once. The colors ease instead.
  if (document.startViewTransition && shell !== "mac") {
    document.documentElement.dataset.vt = "theme";
    const t = document.startViewTransition(apply);
    t.finished.finally(() => { if (document.documentElement.dataset.vt === "theme") delete document.documentElement.dataset.vt; });
    return;
  }
  const root = document.documentElement;
  root.classList.add("theme-anim");
  apply();
  clearTimeout(themeTransition.timer);
  themeTransition.timer = setTimeout(() => root.classList.remove("theme-anim"), 400);
}

// Accent colors: the swatches in Settings → General. The shades themselves are in app.css ([data-accent]); the
// iPhone app has the same list. "heart" is the logo's color and the default.
export const ACCENTS = [
  ["heart", "Heart", "#d6204a", "#ff6b8b"], ["orange", "Orange", "#c2410c", "#fb923c"], ["green", "Green", "#15803d", "#4ade80"],
  ["teal", "Teal", "#0f766e", "#2dd4bf"], ["blue", "Blue", "#2563eb", "#60a5fa"], ["indigo", "Indigo", "#4f46e5", "#818cf8"],
  ["purple", "Purple", "#7e22ce", "#c084fc"], ["graphite", "Graphite", "#4b5563", "#d1d5db"],
];

export function currentAccent() { return document.documentElement.getAttribute("data-accent") || "heart"; }

/** Shows an accent (from the server, or just chosen) and remembers it for the next first paint. */
export function applyAccent(id) {
  if (!ACCENTS.some(([k]) => k === id)) id = "heart";
  if (id === "heart") document.documentElement.removeAttribute("data-accent");
  else document.documentElement.setAttribute("data-accent", id);
  try { localStorage.setItem("syntropy-accent", id); } catch {}
  appBridge({ type: "accent", accent: id });          // the iPhone app tints its own screens to match
  desktopBridge({ type: "accent", accent: id });
}

/** Chooses the accent for every device: the web app, the desktop apps and the iPhone app. */
export async function setAccent(id) {
  themeTransition(() => applyAccent(id));
  await put("/api/preferences", { accent: id });
}

function toggleTheme() {
  setTheme(document.documentElement.getAttribute("data-theme") === "dark" ? "light" : "dark");
}

// The appearance button shows the other theme's icon, also when the device switches between light and dark by itself
// (theme.js follows it without drawing the shell again).
new MutationObserver(() => {
  const btn = document.getElementById("theme-btn");
  if (btn) mount(btn, icon(document.documentElement.getAttribute("data-theme") === "dark" ? "sun" : "moon"));
}).observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });

/** Lock, or sign out of a household's server. If the server can't be reached, say so rather than appear to have locked. */
async function signOut() {
  try { await post("/api/auth/logout"); }
  catch (err) { toast(err.message, "bad"); return; }
  try { sessionStorage.clear(); } catch {}      // drafts kept against a session running out stay with their session
  startAgain();
}

// ------------------------------------------------------------------ popovers (alerts, profile menu, mobile "More")
let openPopover = null;

function closePopover() {
  if (!openPopover) return;
  // Focus was in the panel: it goes back to what opened it rather than to the top of the page.
  if (openPopover.el.contains(document.activeElement)) openPopover.button?.focus({ preventScroll: true });
  openPopover.closed?.();
  closeAnimated(openPopover.el);
  openPopover.button?.setAttribute("aria-expanded", "false");
  openPopover = null;
  document.removeEventListener("mousedown", onOutside, true);
  document.removeEventListener("keydown", onEscape);
}
function onOutside(e) {
  if (openPopover && !openPopover.el.contains(e.target) && !openPopover.button?.contains(e.target) && !e.target.closest(".dropdown")) closePopover();
}
function onEscape(e) { if (e.key === "Escape") { const b = openPopover?.button; closePopover(); b?.focus(); } }

/** Opens a panel below `button` (a bottom sheet on phones). `fill(el)` draws its contents, `closed()` tidies up after them. */
function popover(name, button, fill, { align = "right", sheet = false, above = false, label = "", closed } = {}) {
  const same = openPopover?.name === name;
  closePopover();
  if (same) return null;
  const el = document.createElement("div");
  el.className = `popover ${sheet ? "sheet" : ""} align-${align}`;
  el.setAttribute("role", "dialog");
  el.setAttribute("aria-label", label);
  el.tabIndex = -1;
  fill(el);
  document.body.appendChild(el);
  if (!sheet && button && (embedded || window.matchMedia("(min-width: 821px)").matches)) {
    const r = button.getBoundingClientRect();
    if (above) el.style.bottom = `${window.innerHeight - r.top + 8}px`; else el.style.top = `${r.bottom + 8}px`;
    if (align === "right") el.style.right = `${Math.max(12, window.innerWidth - r.right)}px`;
    else el.style.left = `${Math.max(12, r.left)}px`;
  }
  button?.setAttribute("aria-expanded", "true");
  openPopover = { name, el, button, closed };
  (el.querySelector("button, a[href], input") || el).focus({ preventScroll: true });
  // Tabbing past either end of the panel closes it, and carries on from what opened it.
  el.addEventListener("keydown", (e) => {
    if (e.key !== "Tab") return;
    const all = [...el.querySelectorAll("button, a[href], input")].filter((c) => c.offsetParent !== null);
    if (document.activeElement === (e.shiftKey ? all[0] : all.at(-1)) || !all.length) closePopover();
  });
  el.addEventListener("click", (e) => {
    const dismissBtn = e.target.closest("[data-dismiss]");
    if (dismissBtn) { dismiss(dismissBtn.dataset.dismiss); fill(el); return; }
    if (e.target.closest("a[href], [data-close-popover]")) closePopover();
  });
  document.addEventListener("keydown", onEscape);
  // After this click has finished, or it would count as a click outside.
  setTimeout(() => document.addEventListener("mousedown", onOutside, true));
  return el;
}

function openAlerts(button) {
  const el = popover("alerts", button, renderPanel, { sheet: !button, label: "Alerts" });
  if (el) markAllSeen();
}

const avatarOf = (p) => html`<span class="avatar" style="--c:${p.color || "var(--accent)"}">${initials(p.name)}</span>`;

function peopleMenu() {
  return html`<div class="popover-label">People</div>
    <div class="menu">${state.profiles.map((p) => html`
      <button class="menu-item ${p.id === state.profileId ? "active" : ""}" data-profile="${p.id}">
        ${avatarOf(p)}<span class="grow truncate">${p.name}</span><span class="badge" data-person-count="${p.id}" hidden></span>${p.access === "view" && !isSample(p) ? html`<span class="menu-note">View only</span>` : ""}${p.id === state.profileId ? icon("check") : ""}</button>`)}
      ${state.profiles.length > 1 ? html`<a class="menu-item" href="#/people">${icon("users")}<span>Your people</span></a>` : ""}
      <a class="menu-item" href="#/settings/people">${icon("user")}<span>People and sharing</span></a>
    </div>`;
}
const feedbackItem = () => html`<button class="menu-item" data-feedback>${icon("message")}<span>Send feedback</span></button>`;

/** More than one person signs in here: "Sign out" rather than "Lock", and whose session this is. */
function household() { return (state.status?.account?.members || 0) > 1; }

function onPersonChosen(e) {
  const feedback = e.target.closest("[data-feedback]");
  if (feedback) { import("./feedback.js").then((m) => m.openFeedback(feedback, closePopover)).catch((err) => toast(err.message, "bad")); return; }
  const b = e.target.closest("[data-profile]");
  if (b) { closePopover(); if (b.dataset.profile !== state.profileId) setProfile(b.dataset.profile); }
}

function openProfileMenu(button, placement = {}) {
  const menu = popover("profile", button, (el) => mount(el, html`${peopleMenu()}<div class="menu menu-sep">${feedbackItem()}</div>`), { align: "left", label: "Switch person", ...placement });
  menu?.addEventListener("click", onPersonChosen);
  if (menu && state.profiles.length > 1) {
    get("/api/profiles/at-a-glance").then(({ people }) => people.forEach((p) => {
      const badge = menu.querySelector(`[data-person-count="${p.id}"]`);
      const n = (p.new_records || 0) + p.flagged_labs;
      if (badge && n) { badge.textContent = n; badge.hidden = false; badge.title = p.new_records == null ? `${p.flagged_labs} out of range` : `${p.new_records} new, ${p.flagged_labs} out of range`; }
    })).catch(() => {});
  }
}

function openMore(button) {
  const current = sectionOf(parseHash().route);
  const { more } = phoneSections();
  const dark = document.documentElement.getAttribute("data-theme") === "dark";
  const el = popover("more", button, (el) => mount(el, html`
    ${state.profiles.length ? peopleMenu() : ""}
    ${more.length ? html`<div class="menu ${state.profiles.length ? "menu-sep" : ""}">${more.map((key) => html`<a class="menu-item ${key === current ? "active" : ""}" href="#/${key}">${icon(ROUTES[key].icon)}<span>${ROUTES[key].label}</span></a>`)}</div>` : ""}
    <div class="menu menu-sep">
      <button class="menu-item" data-more="sections">${icon("sliders")}<span>Customize sections</span></button>
      <button class="menu-item" data-more="theme">${icon(dark ? "sun" : "moon")}<span>${dark ? "Light" : "Dark"} appearance</span></button>
      ${feedbackItem()}
      ${state.status?.auth_required ? html`<button class="menu-item" data-more="lock">${icon("lock")}<span>${household() ? `Sign out ${state.status.account.name}` : "Lock"}</span></button>` : ""}
    </div>`), { sheet: true, label: "More" });
  el?.addEventListener("click", onPersonChosen);
  el?.addEventListener("click", async (e) => {
    const b = e.target.closest("[data-more]");
    if (!b) return;
    closePopover();
    if (b.dataset.more === "sections") customizeSections(button);
    if (b.dataset.more === "theme") toggleTheme();
    if (b.dataset.more === "lock") await signOut();
  });
}

function drawAlertBadge(reason) {
  const n = unreadCount();
  for (const b of document.querySelectorAll(".alerts-btn")) {
    const badge = b.querySelector(".count-badge");
    badge.textContent = n > 9 ? "9+" : String(n);
    badge.hidden = !n;
    b.setAttribute("aria-label", n ? `Alerts, ${n} new` : "Alerts");
  }
  if (nativeNav) appBridge({ type: "alerts", unread: n });
  // Opening the panel marks everything seen; keep showing which items were new until it's closed.
  if (openPopover?.name === "alerts" && reason !== "seen") renderPanel(openPopover.el);
  if (nativeNav && reason !== "seen" && parseHash().route === ALERTS) renderAlertsPage();
}
onAlertsChange(drawAlertBadge);
alertsFollow(() => state.profile?.id ?? null);

// ------------------------------------------------------------------ shell
function navLink(key, current) {
  const r = ROUTES[key];
  return html`<a href="#/${key}" data-key="${key}" class="${key === current ? "active" : ""}" ${key === current ? html`aria-current="page"` : ""}>${icon(r.icon)}<span>${r.label}</span></a>`;
}

// The sections as this person arranged them, on every device they use (sidebar.js).
let layout = arranged(NAV);
let guest = null;          // a hidden section that's open, from a link or the address: it has its place until they leave it
let customizing = null;    // the editor, while it's open
const listed = (key) => !layout.hidden.has(key) || key === guest;
/** What the bottom bar holds on a phone, and what's under More. */
function phoneSections() {
  const { bar, more } = phoneBar(NAV, layout, MOBILE, MORE);
  return { bar, more: guest && !bar.includes(guest) ? [...more, guest] : more };
}

/** The arrangement the server keeps for whoever's signed in. A child's phone has its own way: this one is the parent's. */
function readLayout() {
  layout = arranged(NAV, state.status?.account?.limited ? null : state.status?.preferences?.sidebar, MOVED);
}

function renderNav() {
  const current = sectionOf(parseHash().route);
  const { bar } = phoneSections();
  const short = (key) => html`<a href="#/${key}" class="${key === current ? "active" : ""}">${icon(ROUTES[key].icon)}<span>${ROUTES[key].short || ROUTES[key].label}</span></a>`;
  if (!customizing?.inSidebar) {
    mount($("#nav"), layout.groups.map(({ id, label, keys }) => [id, label, keys.filter(listed)]).filter(([, , keys]) => keys.length)
      .map(([id, label, keys]) => html`<div class="nav-group">
        ${label ? html`<div class="nav-label" data-key="#${id}">${label}</div>` : ""}<div class="nav-rows">${keys.map((k) => navLink(k, current))}</div></div>`));
    showOpenSection();
  }
  mount($("#mobile-nav"), html`${bar.map(short)}
    <button class="${SECTIONS.includes(current) && !bar.includes(current) ? "active" : ""}" data-action="more" aria-haspopup="true" aria-expanded="false">${icon("menu")}<span>More</span></button>`);
  if (embedded) {
    mount($("#section-bar"), layout.groups.flatMap((g) => g.keys).filter(listed).map(short));
    centerSection(false);
  }
}

/** In a window too short for the whole sidebar, the open section is scrolled to where it can be seen. */
function showOpenSection() {
  const nav = $("#nav"), open = nav && $("a.active", nav), room = 18;
  if (!open || nav.scrollHeight <= nav.clientHeight) return;
  const top = open.offsetTop - room, bottom = open.offsetTop + open.offsetHeight + room - nav.clientHeight;
  if (nav.scrollTop > top) nav.scrollTop = top; else if (nav.scrollTop < bottom) nav.scrollTop = bottom;
}

let saving = false, unsaved = false, edits = 0;
/** Keeps the arrangement with the account. Changes made while one is on its way go together in the next. */
async function saveLayout() {
  unsaved = true;
  if (saving) return;
  saving = true;
  try {
    while (unsaved) {
      unsaved = false;
      const { sidebar } = await api("/api/preferences", { method: "PUT", body: { sidebar: packed(NAV, layout) }, keepCache: true });
      if (state.status) state.status.preferences = { ...state.status.preferences, sidebar };
    }
  } catch (err) {
    toast(err.message, "bad");
    unsaved = false;
    readLayout();       // what's kept, rather than looking saved when it isn't
    customizing?.set(layout);
    if ($("#nav")) renderNav();
  } finally { saving = false; }
}

function changeLayout(to) {
  // A hidden section that's open keeps its place through other changes. Hiding the open one does hide it.
  if (!layout.hidden.has(guest) || !to.hidden.has(guest)) guest = null;
  layout = to;
  edits += 1;
  renderNav();
  saveLayout();
}

/** Arranged in another window or on another device since this page was opened. Also before a change here, which would undo that one. */
async function followLayout() {
  if (saving || nativeNav) return;
  const before = edits;
  let sidebar;
  try { ({ sidebar } = await get("/api/preferences", undefined, { fresh: true })); } catch { return; }
  if (edits !== before || saving || !state.status?.preferences || !$("#nav") || JSON.stringify(sidebar) === JSON.stringify(state.status.preferences.sidebar)) return;
  state.status.preferences.sidebar = sidebar;
  readLayout();
  customizing?.set(layout);
  renderNav();
}

/** Arranging the sections: in the sidebar itself, or in a sheet above the bottom bar where there's no sidebar. */
export function customizeSections(button) {
  followLayout();
  const options = { nav: NAV, layout, routes: ROUTES, changed: changeLayout };
  if (noSidebar()) {
    popover("sections", button, (el) => {
      mount(el, html`<h2 class="sections-title">Sections</h2><div class="nav"></div><div class="nav-foot"></div>`);
      customizing = editSections({ ...options, list: $(".nav", el), foot: $(".nav-foot", el), done: closePopover });
    }, { sheet: true, label: "Customize sections", closed: () => { customizing?.stop(); customizing = null; } });
    return;
  }
  if (customizing) return;
  const nav = $("#nav"), sidebar = $(".sidebar");
  sidebar.classList.add("customizing");
  glide(nav, () => { customizing = editSections({ ...options, list: nav, foot: $("#nav-foot"), done: () => stopCustomizing({ focus: true }) }); });
  customizing.inSidebar = true;
  $(".nav-grip", nav).focus({ preventScroll: true });
}

function stopCustomizing({ focus = false } = {}) {
  if (!customizing?.inSidebar) return;
  const nav = $("#nav");
  const finish = () => { customizing.stop(); customizing = null; nav?.classList.remove("nav-edit"); if (nav) renderNav(); };
  $(".sidebar")?.classList.remove("customizing");
  if (nav) glide(nav, finish); else finish();
  if (focus) $("#customize-btn")?.focus({ preventScroll: true });
}

// Escape finishes, unless it was for something on top (a menu, a dialog, a search).
document.addEventListener("keydown", (e) => {
  if (e.key !== "Escape" || !customizing?.inSidebar || document.querySelector(".overlay, .popover:not(.closing)") || e.target.matches?.("input, textarea")) return;
  stopCustomizing({ focus: true });
});
// The sidebar goes, or comes back, with the window's width: the editor doesn't follow it.
phoneWidth.addEventListener("change", () => {
  stopCustomizing();
  if (openPopover?.name === "sections") closePopover();
});

/** A right click on the sidebar. In a browser it's still the way to a new tab. */
function sidebarMenu(e) {
  if (customizing || !(e.target.closest("#nav") || e.target === e.currentTarget)) return;
  const link = e.target.closest("a[data-key]");
  const key = link?.dataset.key;
  e.preventDefault();
  const at = e.clientX || e.clientY ? { x: e.clientX, y: e.clientY } : null;
  dropdown(link || $("#customize-btn"), [
    ...(link && !shell ? [{ label: "Open in new tab", run: () => window.open(link.href, "_blank", "noopener") }, "-"] : []),
    ...(key && canHide(key) ? [{ label: `Hide ${ROUTES[key].label}`, run: () => hideSection(key) }] : []),
    { label: "Customize sidebar", run: () => customizeSections() },
  ], at);
}

async function hideSection(key) {
  await Promise.race([followLayout(), new Promise((r) => setTimeout(r, 1000))]);
  const nav = $("#nav");
  const at = $$("a", nav).findIndex((a) => a.dataset.key === key);
  glide(nav, () => changeLayout({ ...layout, hidden: new Set([...layout.hidden, key]) }));
  $$("a", nav)[Math.min(at, $$("a", nav).length - 1)]?.focus({ preventScroll: true });
  toast(`${ROUTES[key].label} is hidden. Customize the sidebar to bring it back.`);
}

// Android's web view measures every viewport unit as 0 when its app leaves its height unset (apps before 1.1), which would
// leave a page that fills the screen, like Ask, with no height at all: that page's height comes from the window instead.
// The iPhone app's spare screens load before they're shown, at a sliver of their height: measured again as they grow, and
// as each page opens, since a screen put in place doesn't always say it was resized.
if (nativeNav) {
  const probe = document.createElement("div");
  probe.style.cssText = "position:absolute;visibility:hidden;width:1px;height:100vh";
  const fill = () => {
    document.documentElement.append(probe);
    const unmeasured = !probe.getBoundingClientRect().height;
    probe.remove();
    if (unmeasured) document.documentElement.style.setProperty("--fill-height", `${window.innerHeight}px`);
    else document.documentElement.style.removeProperty("--fill-height");
  };
  fill();
  window.addEventListener("resize", fill);
  document.addEventListener("page-shown", fill, true);
  // Something pinned to the screen's edges changes size with it, whether or not a resize is announced.
  const edges = document.createElement("div");
  edges.style.cssText = "position:fixed;inset:0;visibility:hidden;pointer-events:none;z-index:-1";
  document.documentElement.append(edges);
  new ResizeObserver(fill).observe(edges);
}

function renderShell() {
  const root = document.getElementById("root");
  const { route: current } = parseHash();
  const dark = document.documentElement.getAttribute("data-theme") === "dark";
  const p = state.profile;
  if (!root.querySelector(".app")) {
    customizing?.stop();       // it belonged to the page before this one
    customizing = null;
    mount(root, html`
      <a class="skip-link" href="#view" data-skip>Skip to content</a>
      <div class="app">
        <aside class="sidebar">
          <a class="brand" href="#/overview">${wordmark()}</a>
          <nav class="nav" id="nav" aria-label="Sections"></nav>
          <div class="sidebar-foot">
            <button class="profile-btn" id="profile-btn" data-action="profile" aria-haspopup="true" aria-expanded="false"></button>
            <div class="sidebar-about"><div class="sidebar-footer" id="sidebar-footer"></div>
              <button class="nav-tool" id="customize-btn" data-action="customize" aria-label="Customize sidebar" title="Customize sidebar">${icon("sliders")}</button></div>
            <div class="nav-foot" id="nav-foot"></div>
          </div>
        </aside>
        <div class="main">
          <header class="topbar">
            <a class="brand top-brand" href="#/overview">${wordmark()}</a>
            <div class="spacer"></div>
            <form class="search top-search" id="top-search" role="search">${icon("search")}
              <input class="input" name="q" placeholder="Search records" aria-label="Search records"></form>
            <button class="btn btn-ghost btn-icon alerts-btn" data-action="alerts" aria-haspopup="true" aria-expanded="false" aria-label="Alerts">
              ${icon("bell")}<span class="count-badge" hidden></span></button>
            <button class="btn btn-ghost btn-icon hide-mobile" data-action="theme" id="theme-btn" aria-label="Toggle appearance"></button>
            <button class="btn btn-ghost btn-icon hide-mobile" data-action="logout" id="logout-btn" aria-label="Lock" title="Lock">${icon("lock")}</button>
            <nav class="section-bar" id="section-bar" aria-label="Sections"></nav>
          </header>
          <div class="head-tools" id="head-tools"></div>
          <div class="view-only-note" id="view-only" role="note"></div>
          <div id="sim-note"></div>
          <main class="content" id="view"></main>
        </div>
        <nav class="mobile-nav" id="mobile-nav" aria-label="Sections"></nav>
      </div>`);
    root.querySelector("[data-skip]").addEventListener("click", (e) => {
      e.preventDefault();     // the address holds the page, not a place on it
      focusPage();
    });
    onAction(root.querySelector(".topbar"), {
      theme: toggleTheme,
      logout: signOut,
      alerts: (_, btn) => openAlerts(btn),
    });
    onAction(root.querySelector(".sidebar"), { profile: (_, btn) => openProfileMenu(btn, { above: true }), customize: () => customizeSections() });
    root.querySelector(".sidebar").addEventListener("contextmenu", sidebarMenu);
    new ResizeObserver(showOpenSection).observe($("#nav"));
    onAction($("#head-tools"), {
      "head-alerts": (_, btn) => openAlerts(btn),
      "head-profile": (_, btn) => openProfileMenu(btn, { align: "right" }),
    });
    onAction($("#view-only"), {
      "remove-sample": (_, btn) => removeSample(btn, async () => {
        await refreshProfiles();
        // Their own record, from its start: what this page was showing may be gone. The app's screens each keep to their section.
        history.replaceState(null, "", `#/${nativeNav ? parseHash().route : "overview"}`);
        setProfile(state.profileId);
      }),
    });
    onAction(root.querySelector("#mobile-nav"), { more: (_, btn) => openMore(btn) });
    searchBox($("#top-search"), { profileId: () => state.profile.id, navigate });
  }
  renderNav();
  if (embedded) {
    // The app has no room for a top bar of its own, so the bell and the person sit beside each page's title.
    mount($("#head-tools"), html`
      <button class="btn btn-ghost btn-icon alerts-btn" data-action="head-alerts" aria-haspopup="true" aria-expanded="false" aria-label="Alerts">
        ${icon("bell")}<span class="count-badge" hidden></span></button>
      ${p ? html`<button class="head-person" data-action="head-profile" aria-haspopup="true" aria-expanded="false"
        aria-label="Viewing ${p.name}. Switch person" title="${p.name}">${avatarOf(p)}</button>` : ""}`);
  }
  if (nativeNav) {
    appBridge({ type: "profiles", current: state.profileId,
                profiles: state.profiles.map(({ id, name, color }) => ({ id, name, color: color || null })) });
  }
  mount($("#profile-btn"), p ? html`${avatarOf(p)}<span class="grow truncate">${p.name}</span>${icon("chevronDown")}` : "");
  $("#profile-btn").setAttribute("aria-label", `Viewing ${p?.name || ""}. Switch person`);
  mount($("#theme-btn"), icon(dark ? "sun" : "moon"));
  $("#logout-btn").hidden = !state.status?.auth_required;
  const out = household() ? `Sign out ${state.status.account.name}` : "Lock";
  $("#logout-btn").setAttribute("aria-label", out);
  $("#logout-btn").title = out;
  mount($("#sidebar-footer"), household()
    ? html`${icon("user")}<span>Signed in as ${state.status.account.name}<br><span class="faint">v${state.status?.version || ""}</span></span>`
    : html`${icon("shieldCheck")}<span>${state.status?.account?.owner === false ? "Stored on the computer that runs this" : "Stored on your computer"}<br><span class="faint">v${state.status?.version || ""}</span></span>`);
  // Someone shared with you to view: the page says so, and controls that would change their data are hidden.
  document.documentElement.toggleAttribute("data-view-only", p?.access === "view");
  $("#view-only").classList.toggle("sim-note", isSample(p));
  mount($("#view-only"), isSample(p)
    ? html`${icon("alert")}<span class="grow"><b>Sample data</b> about a made-up person.</span>
      <button class="btn btn-sm no-print" type="button" data-action="remove-sample">Remove sample data</button>`
    : p?.access === "view" ? html`${icon("eye")}<span>You can view ${p.name}'s data, not change it.</span>` : "");
  drawAlertBadge();
}

/** Scrolls the embedded section bar (not the page) so the current section sits in the middle. */
function centerSection(smooth) {
  const bar = $("#section-bar");
  const active = bar?.querySelector(".active");
  if (!active) return;
  bar.scrollTo({ left: active.offsetLeft - (bar.clientWidth - active.offsetWidth) / 2, behavior: smooth ? "smooth" : "auto" });
}

/** Moves the highlight to the current section without rebuilding the navigation, unless a hidden one comes or goes. */
function markActive(current) {
  const section = sectionOf(current);
  const visiting = current === shownRoute ? guest : layout.hidden.has(section) ? section : null;
  if (visiting !== guest) { guest = visiting; renderNav(); }
  for (const a of document.querySelectorAll("#nav a, #mobile-nav a, #section-bar a")) {
    const here = a.getAttribute("href") === `#/${section}`;
    a.classList.toggle("active", here);
    if (here) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current");
  }
  $("#mobile-nav [data-action=more]")?.classList.toggle("active", SECTIONS.includes(section) && !phoneSections().bar.includes(section));
  showOpenSection();
  if (embedded) centerSection(true);
}

// The next page is built off-screen and swapped in once its content is ready, so switching sections doesn't flash a
// blank page and then a loading placeholder. Meanwhile the current page stays put with a thin progress bar at the top;
// only a page that takes much longer swaps in its placeholder.
const PROGRESS_AFTER_MS = 300;
const PLACEHOLDER_AFTER_MS = 700;
const ENTERED_MS = 250;         // a page has come in, and its charts with it

function setLoading(on) {
  let bar = document.getElementById("route-progress");
  if (!bar) {
    bar = document.createElement("div");
    bar.id = "route-progress";
    bar.setAttribute("aria-hidden", "true");
    document.body.appendChild(bar);
  }
  bar.classList.toggle("on", on);
}

/** Moves focus to the page's heading, so a screen reader says where the person now is and Tab starts from there. */
function focusPage() {
  const view = $("#view");
  const target = view?.querySelector("h1") || view;
  if (!target) return;
  target.tabIndex = -1;
  target.focus({ preventScroll: true });
}

// How far down each address was, for coming Back to it. Not left to the browser: it would go to the next page's place before saying that
// it's on its way there, which was taken for where the last one had been. And on a reload it's there before the page is.
const scrollMemo = new Map();
const PLACES = "syntropy-places";
try { for (const [hash, y] of JSON.parse(sessionStorage.getItem(PLACES)) || []) scrollMemo.set(hash, y); } catch { /* storage is off */ }
window.addEventListener("pagehide", () => {
  scrollMemo.set(shownHash, pageScroller().scrollTop);
  try { sessionStorage.setItem(PLACES, JSON.stringify([...scrollMemo].slice(-60))); } catch { /* storage is off */ }
});
let shownHash = null;
let drawn = null;           // the page on screen, once it has all it shows
let drawnAt = 0;
let landing = null;         // the address was opened and isn't on screen yet: { restoreTo }, how far down to show it
let stopWaiting = null;     // asking whether the server is back, for a page it couldn't answer, or waiting for a moment to draw it again

/** Draws the current address. `keepScroll` redraws in place (fresh data) without going back to the top: the page that's there stays, and
 * can be used, until the new one is ready, and stays for good if that can't be had. `person`: it's someone else's now, and what's on
 * screen goes at once, since the name above it is no longer theirs. */
async function route(opts) {
  if (!$("#view")) return;      // setup, sign-in and first run have no pages yet: the address waits until they're done
  const keepScroll = opts?.keepScroll === true;
  const { route: name, parts, params } = parseHash();
  if (MOVED[name]) {
    // Activity & sleep used to hold the wearable charts; those are in Trends now.
    const metric = name === "activity" && params.get("metric");
    return redirect(metric ? `#/trends?metric=${encodeURIComponent(metric)}` : `#/${MOVED[name]}`);
  }
  // Workouts and the journal used to share a page, as its two tabs.
  if (name === "journal" && parts[0] === "workouts") return redirect("#/workouts");
  if (name === "journal" && parts[0] === "journal") return redirect("#/journal");
  // A screen the iPhone app keeps ready (booted, signed in) to show the next section instantly.
  if (nativeNav && name === IDLE) { mount($("#view"), ""); return; }
  // The first Android app (1.0) asks for its alerts sheet by this name, and got Overview in the sheet instead.
  if (nativeNav && name === "alerts") return redirect(`#/${ALERTS}`);
  // The app's alerts sheet: the list alone (the sheet has the title and the Done button).
  if (nativeNav && name === ALERTS) {
    ++renderSeq;
    renderAlertsPage();
    markAllSeen();
    appBridge({ type: "page", route: name, hash: location.hash, title: "Alerts", label: "Alerts" });
    return;
  }
  const def = ROUTES[name];
  if (!def) return redirect("#/overview");
  const there = keepScroll && drawn !== null && drawn === $("#view");
  if (there && cleanup?.first && await staysAsIs(def)) return;
  const standing = there && !cleanup?.first;
  // Another page is on its way: the one on screen is let go of below, so it can't stand in for that one if it doesn't come.
  if (!standing) drawn = null;
  // What the page on screen had set. Asked for again before the last drawing was there, it's what it had before that one.
  const before = (standing && onScreen) || { address: ownAddress, toolbar: toolbarItems, composer: composerHandlers };
  onScreen = standing ? before : null;
  // What the page on screen has been opened to, for the one that takes its place: a page says so with `off.place`.
  const was = (standing && cleanup?.place?.()) || null;
  ownAddress = null;
  stopWaiting?.();
  stopWaiting = null;
  if (!standing) closePopover();
  // A dialog left open (Back, a link inside it, the address changed) would cover the next page.
  if (!keepScroll) closeDialogs();
  markActive(name);
  const news = fromBefore(!keepScroll);
  const simulated = hasSimulated(name);
  if (shownHash && shownHash !== location.hash) scrollMemo.set(shownHash, pageScroller().scrollTop);
  const within = Boolean(shownHash) && shownHash !== location.hash;
  shownHash = location.hash;
  // A new entry in the browser's history has no state yet: one that does was reached with Back or Forward.
  // Fresh data asked for before it's there: it's still opened as it would have been.
  const restoreTo = keepScroll ? landing?.restoreTo : history.state?.seen ? scrollMemo.get(location.hash) : undefined;
  if (!keepScroll) landing = { restoreTo };
  history.scrollRestoration = "manual";      // for this address: Safari keeps it for each
  // `within`: the page before this one is the app's too, so a page's own back button can go to it.
  if (!history.state?.seen) history.replaceState({ ...history.state, seen: true, within }, "");
  const newSection = name !== shownRoute && shownRoute !== null;
  document.title = name === "overview" ? "Syntropy Health" : `${def.label} — Syntropy Health`;
  desktopBridge({ type: "title", title: document.title });
  const seq = ++renderSeq;
  if (!standing) letGo();
  // The app's toolbar and message field belong to the page that set them; a page drawn again in place sets its own.
  if (!keepScroll && toolbarItems.length) setToolbar([]);
  if (!keepScroll && composerHandlers) setComposer(null);
  document.documentElement.toggleAttribute("data-about-server", name === "settings" || name === ALERTS);
  const next = document.createElement("main");
  next.className = "content";
  // Being drawn: for screen readers, which wait until it's ready to read it out.
  next.setAttribute("aria-busy", "true");
  $("#view").setAttribute("aria-busy", "true");
  if (opts?.person) { $("#view").inert = true; $("#view").dataset.someoneElse = ""; }       // and out of sight (app.css)
  // Another section's content rises in; a tab or filter within the same page, and fresh data, swap in place. Only the
  // content moves: the sidebar and top bar stay put. (A View Transition cross-faded the whole window, which
  // double-exposed both pages, dimmed the Mac app's see-through sidebar and made the top bar jump.)
  const motion = !keepScroll && !nativeNav && !prefersStill() && name !== shownRoute;
  // Fresh data drawn in place (keepScroll) doesn't replay the charts' intro.
  document.documentElement.classList.toggle("no-intro", keepScroll);
  shownRoute = name;
  let shown = false, reached = 0, kept = false, failed = false;
  const began = performance.now();
  // `leaving`: what a page listens to outside itself ends with this, whether the page is left, replaced or never came to be.
  const over = new AbortController();
  for (const type of ["pointerdown", "beforeinput", "change"]) next.addEventListener(type, startedOn, true);
  let line;
  simulated.then((has) => { line = has; });
  const drawLine = () => { if (seq === renderSeq) drawSimulatedNote(line, standing); };
  const show = () => {
    if (shown || seq !== renderSeq) return;
    shown = true;
    drawn = onScreen = null;
    const current = $("#view"), arriving = Boolean(landing);
    landing = null;
    if (!next.firstChild) mount(next, loading(3));       // its code, or the first it asks for, is still on its way
    const focused = !arriving && current.contains(document.activeElement) ? focusIn(document.activeElement) : null;
    next.id = "view";
    if (motion && !document.hidden) {     // hidden, the animation may never run and leave it see-through
      next.classList.add("page-enter");
      next.addEventListener("animationend", () => next.classList.remove("page-enter"), { once: true });
    }
    const reopen = arriving ? null : opened(current);
    const swap = () => {
      current.replaceWith(next);
      // What needs a size to lay itself out (charts, the Overview's grid) does it now, before this page is ever painted half done.
      next.dispatchEvent(new Event("page-shown"));
      reopen?.(next);
    };
    if (arriving) swap(); else holdPlace(current.parentElement, swap);
    // Shown while it's still loading, the page has the line above it before its own content: after it, it would push that down. And before
    // it goes to its place, which is counted from the top.
    if (line === undefined) simulated.then(drawLine); else drawLine();
    if (arriving) scrollToTop();
    focused?.(next);
    if (restoreTo) { pageScroller().scrollTop = restoreTo; reached = pageScroller().scrollTop; }
  };
  const timer = standing ? null : setTimeout(show, opts?.person ? PROGRESS_AFTER_MS : PLACEHOLDER_AFTER_MS);
  const progress = setTimeout(() => { if (seq === renderSeq) setLoading(true); }, PROGRESS_AFTER_MS);
  try {
    const mod = await codeArrives(def.load());
    if (seq !== renderSeq) return;
    // `again`: drawn in the place of the same page, which stays until this one has all it shows. `was`: how far that one was opened.
    const off = await mod.render({ el: next, parts, params, state, navigate, leaving: over.signal, again: standing, was, whenFree });
    const done = Object.assign(() => { over.abort(); off?.(); }, { first: off?.first, place: off?.place });
    // Another section was opened meanwhile: this page is never shown, so release what it set up.
    if (seq !== renderSeq) { try { done?.(); } catch {} return; }
    // The line above the page comes with it: later, it would push the page down.
    await Promise.race([simulated, new Promise((r) => { setTimeout(r, 1000); })]);
    if (standing) await letUp();
    if (seq !== renderSeq) { try { done?.(); } catch {} return; }
    // What's typed or chosen on the page meanwhile isn't thrown away for fresh data, and what's open over it is finished with first.
    if (standing && (inUse() || usedAt > began)) {
      kept = true;
      putBack(before);
      try { done?.(); } catch {}
      drawAgain();
      return;
    }
    letGo();
    cleanup = done;
  } catch (err) {
    console.error(err);
    failed = true;
    over.abort();
    if (seq === renderSeq) {
      const gone = err?.status === 403 || err?.status === 404;
      kept = standing && !gone;
      if (kept) {
        putBack(before);
        toast(err?.message || String(err), "bad");
      } else {
        letGo();
        next.replaceChildren(pageError(err));
      }
      if (err?.status === 0) stopWaiting = whenBack(() => (err.code && !kept ? reload() : drawAgain()));
      // Its code didn't come, which a browser doesn't say more about. If that's because the server is away, it comes by itself too.
      else if (isCode(err)) {
        if (await reachable()) get("/api/status", undefined, { fresh: true }).catch(() => {});       // refused, if this browser isn't paired any more: see onUnauthorized
        else if (seq === renderSeq) stopWaiting = whenBack(kept ? drawAgain : reload);
      }
      if (gone) accessEnded();
    }
  } finally {
    clearTimeout(timer);
    clearTimeout(progress);
    if (seq === renderSeq) {
      setLoading(false);
      simulated.then(drawLine);
    }
    if (!kept) show();
    // Shown before it was ready (a slow server), it was too short to go back to its place. Not if it's been scrolled since.
    if (restoreTo && seq === renderSeq && pageScroller().scrollTop === reached) pageScroller().scrollTop = restoreTo;
    const page = kept ? $("#view") : next;
    if (seq === renderSeq) {
      page.removeAttribute("aria-busy");
      if (!next.querySelector(".page-error")) { drawn = page; if (!kept) drawnAt = Date.now(); }
      showWindow();
    }
    // Unless the page put focus somewhere itself, or a dialog is open over it.
    if (newSection && !nativeNav && seq === renderSeq && !next.contains(document.activeElement) && !document.querySelector(".overlay")) focusPage();
    if (seq === renderSeq) { sayPage(def, page); catchUp(seq, news, failed); }
  }
}

/** The app shows the page's heading as its title (the page hides its own; see [data-native-nav] in app.css). */
function sayPage(def, page) {
  if (!nativeNav) return;
  const head = page.querySelector(".page-head");
  let title = page.dataset.appTitle || head?.querySelector("h1")?.textContent.trim() || def.label;
  // A heading the app's title bar would cut short (a medication's full name) stays on the page, under the section's name.
  if (!def.tab && !page.dataset.appTitle && head && title.length > LONG_APP_TITLE) {
    head.dataset.longTitle = "";
    title = def.label;
  }
  appBridge({ type: "page", route: shownRoute, hash: location.hash || "#/overview", title, label: def.label });
}

/** Fresh data for a page there can only be one of (an open scan): it's drawn again only if there's something new to show, and stays when
 * the server can't be reached. */
async function staysAsIs(def) {
  const seq = renderSeq;
  let same = false, err = null;
  try { same = await cleanup.first(); } catch (e) { err = e; }
  if (seq !== renderSeq) return true;       // another page was opened meanwhile
  if (!same && err?.status !== 0) return false;
  stopWaiting?.();
  stopWaiting = null;
  if (err) { toast(err.message, "bad"); stopWaiting = whenBack(drawAgain); }
  sayPage(def, $("#view"));
  return true;
}

/** Where focus is, for giving it back in another drawing of the page: the same field, with the caret where it was. */
function focusIn(el) {
  const key = focusKey(el);
  if (!key) return null;
  let from = null, to = null;
  try { from = el.selectionStart; to = el.selectionEnd; } catch {}      // a field that has none
  return (page) => {
    const again = page.querySelector(key);
    if (!again) return;
    again.focus({ preventScroll: true });
    if (from !== null) try { again.setSelectionRange(from, to); } catch {}
  };
}

/** A page opened with what it had before is drawn again, in place, if the server has something else to say now. */
async function catchUp(seq, news, failed) {
  const [{ changed, err }] = await Promise.all([news(), new Promise((r) => { setTimeout(r, ENTERED_MS); })]);
  if (failed || seq !== renderSeq) return;
  if (err?.status === 0) {
    toast(err.message, "bad");
    stopWaiting = whenBack(drawAgain);
  } else if (changed || err) drawAgain();
}

/** The page on screen, from what the server says now, as soon as nothing on it would be cut off by that. */
function drawAgain() {
  stopWaiting?.();
  stopWaiting = whenFree(() => route({ keepScroll: true }));
}

// The fields of the page on screen that someone has started on, each with what it said before.
let fields = new Map();
const ticked = (f) => f.type === "checkbox" || f.type === "radio";
const chosen = (f) => ticked(f) || f.type === "range" || f.localName === "select";
const said = (f) => (ticked(f) ? f.checked : f.value ?? f.textContent);
function startedOn(e) {
  const f = e.target.closest?.("input, textarea, select, [contenteditable]");
  if (!f || fields.has(f)) return;
  fields = new Map([...fields].filter(([known]) => known.isConnected));
  fields.set(f, e.type !== "change" ? said(f) : ticked(f) ? !f.checked : null);      // changed already
}
/** Whether one is being written in, or says something that isn't kept anywhere yet. `data-carries-over`: the page drawn again
 * says the same, by its address or by what the one before handed on (`place`). */
const unfinished = () => [...fields].some(([f, was]) => f.isConnected && f.closest("#view")
  && ((f === document.activeElement && !chosen(f)) || (said(f) !== was && !f.closest("[data-carries-over]"))));
// Saved: a box ticked or a choice made is on the server now, and so is what was typed if it's in what was sent.
const written = (v) => (v && typeof v === "object" ? Object.values(v).flatMap(written) : [String(v ?? "").trim()]);
onDataChanged((sent) => {
  const saved = new Set(written(sent ?? {}));
  const kept = (f) => saved.has(said(f).trim()) || (f.type === "number" && saved.has(String(Number(said(f)))));
  fields = new Map([...fields].filter(([f]) => !chosen(f) && !kept(f)));
});

// When something was last pressed or chosen, on the page or over it: what that did isn't in a page asked for before it.
let usedAt = 0;
for (const type of ["click", "input", "change"]) document.addEventListener(type, (e) => { if (e.target.closest?.("#view, .overlay, .popover")) usedAt = performance.now(); }, true);

/** Whether something is under way that drawing the page again would cut off: a dialog, a menu of the page's, the page being arranged,
 * something being written, or text being picked out to copy. */
function inUse() {
  const picked = getSelection();
  return dialogOpen() || Boolean($("#view")?.hasAttribute("data-in-use")) || $$(".popover").some((p) => p !== openPopover?.el) || unfinished()
    || Boolean(picked && !picked.isCollapsed && $("#view")?.contains(picked.anchorNode));
}

/** Calls `fn` once it isn't, and nothing is being pressed. Returns what stops it. */
function whenFree(fn) {
  let timer = null;
  const look = () => {
    if (inUse() || pressed()) return false;
    clearInterval(timer);
    fn();
    return true;
  };
  if (!look()) timer = setInterval(look, 250);
  return () => clearInterval(timer);
}

/** What's been opened and moved inside `page` without its address saying so: lists scrolled in their own box, and what's folded
 * open. Returns what does the same to another drawing of it. */
function opened(page) {
  const name = (el) => (el.id ? `#${CSS.escape(el.id)}` : el.localName + [...el.classList].map((c) => `.${CSS.escape(c)}`).join(""));
  const words = (el) => el.querySelector("summary")?.textContent;
  const moved = $$("*", page).filter((el) => el.scrollTop || el.scrollLeft)
    .map((el) => ({ key: name(el), i: $$(name(el), page).indexOf(el), top: el.scrollTop, left: el.scrollLeft }));
  const folds = $$("details", page).map((el) => ({ key: name(el), says: words(el), open: el.open }));
  return (next) => {
    for (const { key, says, open } of folds) $$(key, next).filter((el) => words(el) === says).forEach((el) => { el.open = open; });
    for (const { key, i, top, left } of moved) $$(key, next)[i]?.scrollTo({ top, left, behavior: "instant" });
  };
}

// What's being pressed stays until it's let go of: replaced half way, it wouldn't answer.
let pressedAt = 0;
document.addEventListener("pointerdown", () => { pressedAt = Date.now(); }, true);
for (const type of ["pointerup", "pointercancel"]) document.addEventListener(type, () => { setTimeout(() => { pressedAt = 0; }, 50); }, true);
const pressed = () => Boolean(pressedAt) && Date.now() - pressedAt < 3000;
async function letUp() {
  while (pressed()) await new Promise((r) => { setTimeout(r, 50); });
}

/** The page on screen stays after all: what the one meant to replace it had set is its own again. */
function putBack({ address, toolbar, composer }) {
  onScreen = null;
  ownAddress = address;
  if (toolbarItems !== toolbar) setToolbar(toolbar);
  if (composerHandlers !== composer) setComposer(composer);
}

/** Lets go of what the page on screen set up (listeners, timers). */
function letGo() {
  const last = cleanup;
  cleanup = null;
  try { last?.(); } catch {}
}

/** Sharing may have ended while this person was on the page: back to their own record, saying why, rather than a dead end. */
async function accessEnded() {
  const was = state.profile;
  if (!was || was.is_self) return;
  let res;
  try { res = await get("/api/profiles", undefined, { fresh: true }); } catch { return; }
  if (res.profiles.some((p) => p.id === was.id)) return;
  state.profiles = res.profiles;
  toast(`You no longer have access to ${was.name}'s data.`);
  setProfile((state.profiles.find((p) => p.is_self) || state.profiles.find((p) => p.is_default) || state.profiles[0])?.id || null);
}

// Which people have simulated data, as far as this page knows, so it's never shown as if it were measured.
const SIMULATED_ON = new Set(["overview", "trends", "ask", "workouts"]);
async function hasSimulated(name) {
  const profile = state.profile;
  if (!SIMULATED_ON.has(name) || !profile || isSample(profile)) return false;     // sample data says so on every page
  try { return (await get("/api/simulated-data", { profile: profile.id })).simulated; } catch { return null; }     // can't be told, and the page itself says why
}

function drawSimulatedNote(has, standing) {
  const box = $("#sim-note");
  if (has === null && standing) return;        // the same page: what it says of it stays
  has = Boolean(has);
  if (box && has === Boolean(box.firstElementChild)) return;
  if (box) mount(box, has ? html`<div class="view-only-note sim-note" role="note">${icon("alert")}<span><b>Includes simulated data.</b> Remove it in <a class="sim-link" href="#/sources">Sources</a>.</span></div>` : "");
}

/** The page's code didn't load, or isn't of the same version as the rest (Chrome calls that a SyntaxError): the server was updated, and a
 * reload fetches the new version, or it can't be reached. */
const isCode = (err) => err?.code === true || ((err instanceof TypeError || err instanceof SyntaxError) && /module|import|export/i.test(err.message || ""));

/** A page that couldn't be drawn: what happened, in words, and a way to try again. */
function pageError(err) {
  const code = isCode(err);
  const message = code ? `${unreachableMessage().replace(/, then try again\.$/, ".")} If Syntropy Health was just updated, reload the page.`
    : (err?.message || String(err));
  // The iPhone app shows its own "can't reach your server" screen, like its other screens, over this one.
  if (nativeNav && (code || err?.status === 0)) appBridge({ type: "unreachable", message: unreachableMessage() });
  const box = mount(document.createElement("div"), html`<div class="empty page-error" role="alert">${icon("alert")}<h3>This page couldn't be shown</h3>
    <p>${message}</p><button class="btn" type="button">${icon("sync")}<span>${code ? "Reload" : "Try again"}</span></button></div>`);
  box.querySelector("button").addEventListener("click", () => (code ? reload() : route({ keepScroll: true })));
  return box.firstElementChild;
}

// ------------------------------------------------------------------ the iPhone app's companion mode
const IDLE = "_idle";
const ALERTS = "_alerts";

function renderAlertsPage() {
  const view = $("#view");
  if (!view) return;
  view.classList.add("alerts-page");
  renderPanel(view);
}

// Links to another section become new screens in the app. Links within this section (a tab, a filter) stay here,
// unless the link says it opens a screen of its own (data-screen: one scan out of the list of them).
if (nativeNav) {
  document.addEventListener("click", (e) => {
    const a = e.target.closest("a[href^='#/'], a[href='#']");
    if (!a || e.defaultPrevented || e.metaKey || e.ctrlKey) return;
    const hash = a.getAttribute("href") === "#" ? "#/overview" : a.getAttribute("href");
    if (routeOf(hash) === parseHash().route && !a.hasAttribute("data-screen")) return;
    e.preventDefault();
    closePopover();
    appBridge({ type: "visit", hash });
  });
  // Saved changes may show on the app's other screens (a new lab result on Overview); it refreshes them.
  onDataChanged(() => appBridge({ type: "changed" }));
  // iOS's swipe back starts anywhere on a screen. Something that drags sideways keeps the drag while it's held.
  const DRAGS_SIDEWAYS = ".chart svg, .dash-handle, .dash-corner, .scan-canvas, .scan-solid, .scan-movie, .scan-clipbar, .scan-slider, .scan-light";
  let holdingSwipe = false;
  document.addEventListener("touchstart", (e) => {
    if (!e.target.closest?.(DRAGS_SIDEWAYS)) return;
    holdingSwipe = true;
    appBridge({ type: "swipeBack", enabled: false });
  }, { capture: true, passive: true });
  const letSwipeGo = (e) => {
    if (!holdingSwipe || e.touches.length) return;
    holdingSwipe = false;
    appBridge({ type: "swipeBack", enabled: true });
  };
  document.addEventListener("touchend", letSwipeGo, { capture: true, passive: true });
  document.addEventListener("touchcancel", letSwipeGo, { capture: true, passive: true });
  document.addEventListener("click", (e) => {
    const b = e.target.closest(".alerts-page [data-dismiss]");
    if (b) { dismiss(b.dataset.dismiss); renderAlertsPage(); }
  });
}

/** What the app calls on the page (evaluateJavaScript). */
window.SyntropyShell = nativeNav ? {
  /** Shows a section in this page, which the app took from its ready screens. */
  visit(hash) { closePopover(); redirect(hash); },
  /** Another screen switched person, or the app's person menu did. */
  async setProfile(id) {
    if (id === state.profileId) { wanted = null; return; }
    if (!state.profiles.some((p) => p.id === id)) {
      // Added since this page was loaded. The app loads it again for that, but not one that's sending files: it went on with the last
      // person's records under the new name.
      wanted = id;
      const people = await get("/api/profiles", null, { fresh: true }).then((r) => r.profiles, () => []);
      if (wanted !== id || !people.some((p) => p.id === id)) return;
      state.profiles = people;
    }
    setProfile(id);
  },
  /** The phone's Back: closes what's open over the page, as Escape does. Says whether there was anything to close. */
  back() {
    const panel = window.matchMedia("(max-width: 1023px)").matches && document.querySelector(".ask-split[data-side='open']");
    const overScan = document.querySelector(".scan-room :is(.scan-sheet, .scan-light):not([hidden])");
    if (!document.querySelector(".overlay, .popover") && !panel && !overScan) return false;
    (document.activeElement || document.body).dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true, cancelable: true }));
    return true;
  },
  /** Something changed elsewhere: draw this section again from fresh data. */
  refresh() { clearCache(); if (wanted) this.setProfile(wanted); else if (state.status) { route({ keepScroll: true }); refreshAlerts(state.profile, state.status); } },
  openAlerts() { openAlerts(null); },
  /** The accent was chosen on another screen or in the app's own Settings. */
  setAccent(id) { if (id !== currentAccent()) themeTransition(() => applyAccent(id)); },
  /** A toolbar button or menu choice was tapped (see setToolbar). */
  action(id) { const run = toolbarActions.get(id); if (run) Promise.resolve().then(run).catch((err) => toast(err.message, "bad")); },
  /** A menu the page asked the app to show was answered (see dropdown in ui.js): the item's index, or -1. */
  menuChosen(id, index) { appMenuChosen(id, index); },
  /** The message field: { type: "send", text } or { type: "stop" } (see setComposer). */
  composer(event) {
    if (event?.type === "send") composerHandlers?.onSend?.(String(event.text || ""));
    else if (event?.type === "stop") composerHandlers?.onStop?.();
  },
} : undefined;

// The sections in the iPhone app's order: its tabs first (as they're laid out), then More's list.
const APP_SECTIONS = ["overview", "trends", "ask", "records", "scans", "workouts", "journal", "timeline", "report", "prepare", "sources", "settings"];

/** The sections, for the app's tabs and More: the server decides what there is. All of them, in the app's own order: the app
 * has its own choice of tabs, and one that went missing here would take its tab away. `hidden` says what's out of the sidebar. */
function sendSections() {
  if (!appCan("sections")) return;
  const keys = [...APP_SECTIONS, ...Object.keys(ROUTES).filter((k) => !k.startsWith("_") && !APP_SECTIONS.includes(k))];
  appBridge({ type: "sections", sections: keys.map((key) => ({ route: key, label: ROUTES[key].label, symbol: ROUTES[key].symbol,
                                                               tab: !!ROUTES[key].tab, hidden: layout.hidden.has(key) })) });
}

/** Settings the app follows on its own screens (the units for Apple Health data). */
export function sendPreferences() {
  if (nativeNav) appBridge({ type: "preferences", units: state.status?.preferences?.units || "auto", accent: currentAccent() });
}

// ------------------------------------------------------------------ auth screens
function authScreen(content) {
  document.title = "Syntropy Health";        // not the section that was open before signing in
  mount(document.getElementById("root"), html`
    <div class="auth-wrap" role="main"><div class="card auth-card">
      <div class="brand">${wordmark()}</div>${content}
    </div></div>`);
}

function renderLogin({ signedOut = false } = {}) {
  // The app signs its web view in with the device's own token; ask it to do that again rather than show the password.
  if (embedded && appBridge({ type: "signin" })) {
    authScreen(html`<p class="muted" style="margin-top:10px">Signing in…</p>`);
    return;
  }
  // Nearby (this computer, the home network) the server lists who signs in: tap your name. From farther away, or when
  // only one person signs in, it's a name field or just the password.
  const people = state.status?.accounts || [];
  let who = people.length === 1 ? people[0] : null;
  let saved = null;
  try { saved = localStorage.getItem("syntropy-account"); } catch {}
  if (!who && people.length > 1) who = people.find((a) => a.id === saved) || null;

  const draw = () => {
    if (people.length > 1 && !who) {
      authScreen(html`
        <h1 style="margin-bottom:${signedOut ? 6 : 18}px">Who's signing in?</h1>
        ${signedOut ? html`<p class="muted" style="margin-bottom:18px">${SIGNED_OUT}</p>` : ""}
        <div class="who-list">${people.map((a) => html`<button class="who" type="button" data-who="${a.id}">
          <span class="avatar" style="--c:${a.color || "var(--accent)"}">${initials(a.name)}</span><span class="grow truncate">${a.name}</span>${icon("chevronRight")}</button>`)}</div>
        <p class="small muted auth-alt"><button class="link-btn" type="button" data-join>I have an invitation</button></p>
        <p class="small muted auth-alt"><button class="link-btn" type="button" data-forgot>Forgot your password?</button></p>`);
      document.querySelector("[data-forgot]").addEventListener("click", () => openPasswordHelp(null));
      document.querySelector(".who-list").addEventListener("click", (e) => {
        const b = e.target.closest("[data-who]");
        if (b) { who = people.find((a) => a.id === b.dataset.who); draw(); }
      });
      document.querySelector("[data-join]").addEventListener("click", () => renderJoin());
      return;
    }
    const typed = !people.length;    // from farther away: type your name
    authScreen(html`
      ${who ? html`<div class="who-current"><span class="avatar" style="--c:${who.color || "var(--accent)"}">${initials(who.name)}</span>
        <div class="grow"><h1>${who.name}</h1></div>
        ${people.length > 1 ? html`<button class="btn btn-ghost btn-sm" type="button" data-switch>Not ${who.name}?</button>` : ""}</div>`
        : html`<h1 style="margin-bottom:6px">Unlock</h1>`}
      <p class="muted" style="margin-bottom:18px">${signedOut ? `${SIGNED_OUT} Enter your password to go back to where you were.` : "Enter your password to open your health record."}</p>
      <form id="login-form">
        ${typed ? html`<div class="field"><input class="input" id="l-name" autocomplete="username" placeholder="Your name" aria-label="Your name"></div>` : ""}
        <div class="field"><input class="input" id="l-pass" type="password" autocomplete="current-password" placeholder="Password" required aria-label="Password"></div>
        <button class="btn btn-primary" style="width:100%" type="submit">Unlock</button>
      </form>
      <p class="small muted auth-alt"><button class="link-btn" type="button" data-join>I have an invitation</button></p>
      <p class="small muted auth-alt"><button class="link-btn" type="button" data-forgot>Forgot your password?</button></p>`);
    (typed ? $("#l-name") : $("#l-pass")).focus();
    document.querySelector("[data-forgot]").addEventListener("click", () => openPasswordHelp(who?.name || $("#l-name")?.value.trim()));
    document.querySelector("[data-switch]")?.addEventListener("click", () => { who = null; draw(); });
    document.querySelector("[data-join]").addEventListener("click", () => renderJoin());
    $("#login-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      const account = who?.id || $("#l-name")?.value.trim() || undefined;
      await busy(e.submitter, async () => {
        try {
          await post("/api/auth/login", { password: $("#l-pass").value, account });
          try { if (who) localStorage.setItem("syntropy-account", who.id); } catch {}
          await boot();
        } catch (err) { toast(err.message, "bad"); $("#l-pass").select(); }
      });
    });
  };
  draw();
}

/** A forgotten password: nobody outside this household can reset it, and someone at the server's computer can. */
async function openPasswordHelp(name) {
  const m = modal({ title: "Forgot your password?", body: loading(2), footer: html`<button class="btn btn-primary" data-ok>OK</button>` });
  m.el.querySelector("[data-ok]").addEventListener("click", m.close);
  let command = 'syntropy-health accounts reset-password "NAME"', run_there = false;
  try { ({ command, run_there } = await get("/api/auth/recovery", undefined, { fresh: true })); } catch {}
  command = command.replace('"NAME"', `"${(name || "Your name").replaceAll('"', "")}"`);
  m.setBody(html`
    <p style="margin-bottom:10px">Your records are safe. Whoever runs this server can set a new password, on the computer it runs on. In Terminal (Command Prompt on Windows) there, run:</p>
    <div class="row" style="margin-bottom:10px"><code class="grow" style="overflow-wrap:anywhere">${command}</code>
      <button class="btn btn-sm" data-copy>${icon("copy")} Copy</button></div>
    ${run_there ? html`<p class="small muted">If the command isn't found there, open this page on that computer for the full command.</p>` : ""}`);
  m.body.addEventListener("click", (e) => { if (e.target.closest("[data-copy]")) copyText(command); });
}

/** What someone who just joined should look over: it was set up by whoever looked after them. */
function showJoinReview(review) {
  const list = (items) => html`<p style="margin-bottom:4px">${items.join(", ")}</p>`;
  const m = modal({ title: "Now that your record is yours", body: html`
    ${review.carers?.length ? html`<p style="margin-bottom:6px"><b>Who looked after it until now</b></p>
      <p class="small muted" style="margin-bottom:12px">${review.carers.join(", ")} can't see it any more, and their AI conversations about you were deleted.</p>` : ""}
    ${review.phones?.length ? html`<p style="margin-bottom:6px"><b>Phones that stopped</b></p>${list(review.phones)}
      <p class="small muted" style="margin-bottom:12px">Someone else paired these. If one is yours, pair it again in Sources.</p>` : ""}
    ${review.sources?.length ? html`<p style="margin-bottom:6px"><b>Sources still connected</b></p>${list(review.sources)}
      <p class="small muted">These keep syncing with sign-ins someone set up for you. Remove any you don't want in Sources.</p>` : ""}`,
    footer: html`<a class="btn" href="#/sources" data-seen>Open Sources</a><button class="btn btn-primary" data-seen>OK</button>` });
  m.el.querySelectorAll("[data-seen]").forEach((b) => b.addEventListener("click", () => {
    post("/api/accounts/me/join-review/seen").catch(() => {});
    delete state.status.join_review;
    m.close();
  }));
}

/** Joining with an invitation: whom it's for, then a password of their own. */
function renderJoin(code = "") {
  const ask = () => {
    authScreen(html`
      <h1 style="margin-bottom:6px">Join Syntropy Health</h1>
      <p class="muted" style="margin-bottom:18px">Enter your invitation code.</p>
      <form id="join-code">
        <div class="field"><input class="input mono" id="j-code" placeholder="ABCD-EFGH" autocomplete="one-time-code" autocapitalize="characters"
          spellcheck="false" required aria-label="Invitation code" value="${code}"></div>
        <button class="btn btn-primary" style="width:100%" type="submit">Continue</button>
      </form>
      <p class="small muted auth-alt"><button class="link-btn" type="button" data-back>Back to sign in</button></p>`);
    $("#j-code").focus();
    document.querySelector("[data-back]").addEventListener("click", () => { history.replaceState(null, "", "#/"); renderLogin(); });
    $("#join-code").addEventListener("submit", async (e) => {
      e.preventDefault();
      code = $("#j-code").value.trim();
      await busy(e.submitter, async () => {
        try { choose(await post("/api/invites/check", { code })); }
        catch (err) { toast(err.message, "bad"); $("#j-code").select(); }
      });
    });
  };
  const choose = (who) => {
    authScreen(html`
      <div class="who-current"><span class="avatar" style="--c:${who.color || "var(--accent)"}">${initials(who.name)}</span>
        <div class="grow"><h1>Welcome, ${who.name}</h1></div></div>
      <p class="muted" style="margin-bottom:18px">Choose your own password. Nobody here sees your health data unless you share it.</p>
      <form id="join-form">
        ${who.name_taken ? html`<div class="field"><label class="label" for="j-name">Your name</label>
          <input class="input" id="j-name" maxlength="80" autocomplete="name" required value="">
          <div class="hint">Someone here already signs in as ${who.name}.</div></div>` : ""}
        <div class="field"><label class="label" for="j-pass">Password</label>
          <input class="input" id="j-pass" type="password" minlength="8" autocomplete="new-password" placeholder="At least 8 characters" required>
          <div class="hint">Keep it in your password manager.</div></div>
        <div class="field"><label class="label" for="j-pass2">Confirm password</label>
          <input class="input" id="j-pass2" type="password" autocomplete="new-password" required></div>
        <div class="field">${termsCheckbox("j-terms")}</div>
        <button class="btn btn-primary" style="width:100%" type="submit">Join</button>
      </form>`);
    ($("#j-name") || $("#j-pass")).focus();
    $("#join-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      const pass = $("#j-pass").value;
      if (pass.length < 8) return toast("Choose a password of at least 8 characters.", "bad");
      if (pass !== $("#j-pass2").value) return toast("The passwords don't match.", "bad");
      await busy(e.submitter, async () => {
        try {
          const res = await post("/api/invites/accept", { code, password: pass, accept_terms: true, name: $("#j-name")?.value.trim() || undefined });
          try { localStorage.setItem("syntropy-account", res.account.id); localStorage.removeItem("syntropy-profile"); } catch {}
          history.replaceState(null, "", "#/");
          await boot();
        } catch (err) { toast(err.message, "bad"); }
      });
    });
  };
  // From an invitation link the code is already known: go straight to whom it's for.
  if (code) post("/api/invites/check", { code }).then(choose, (err) => { ask(); toast(err.message, "bad"); });
  else ask();
}

/** An invitation link opened while someone is signed in (it's meant for another person, on their own device). */
function renderJoinWhileSignedIn(code) {
  const name = state.status?.account?.name || "someone";
  authScreen(html`
    <h1 style="margin-bottom:6px">This invitation is for someone else</h1>
    <p class="muted" style="margin-bottom:18px">You're signed in as ${name}. To join here instead, sign out first.</p>
    <div class="row" style="gap:10px"><button class="btn" type="button" data-cancel>Stay signed in</button>
      <button class="btn btn-primary grow" type="button" data-out>Sign out and join</button></div>`);
  document.querySelector("[data-cancel]").addEventListener("click", () => { history.replaceState(null, "", "#/"); boot(); });
  document.querySelector("[data-out]").addEventListener("click", (e) => busy(e.currentTarget, async () => {
    try { await post("/api/auth/logout"); } catch (err) { toast(err.message, "bad"); return; }
    state.status = null;
    renderJoin(code);
  }));
}

// ------------------------------------------------------------------ boot
async function boot() {
  stopWaiting?.();
  stopWaiting = null;
  document.querySelectorAll("#toasts .bad").forEach((said) => said.remove());     // a wrong password's, once it was right
  try {
    state.status = await get("/api/status");
  } catch (err) {
    authScreen(html`<h1 style="margin:14px 0 6px">Can't open Syntropy Health</h1>
      <p class="muted" style="margin-bottom:18px">${err.status ? err.message : unreachableMessage()}</p>
      <button class="btn btn-primary" style="width:100%" type="button" data-retry>Try again</button>`);
    document.querySelector("[data-retry]").addEventListener("click", boot);
    // The laptop woke up, or the server came back: try again by itself.
    stopWaiting = whenBack(boot);
    // The phone apps show their own screen for this, over this one, until the next page has been drawn.
    if (nativeNav && !err.status) {
      const label = ROUTES[parseHash().route]?.label || "Syntropy Health";
      appBridge({ type: "unreachable", message: unreachableMessage() });
      appBridge({ type: "page", route: parseHash().route, hash: location.hash || "#/overview", title: label, label });
    }
    return;
  }
  if (!state.status.setup_complete) return renderSetup(state.status, () => { history.replaceState(null, "", "#/"); return boot(); });
  // An invitation link: #/join/ABCD-EFGH
  const { route: first, parts: joinParts } = parseHash();
  if (first === "join" && !embedded) {
    return state.status.authenticated && state.status.auth_required ? renderJoinWhileSignedIn(joinParts[0] || "") : renderJoin(joinParts[0] || "");
  }
  if (!state.status.authenticated) return renderLogin();
  // A step to finish before anything else (setting a password, accepting the terms): in the iPhone app the screen is
  // shown as is, rather than left behind the app's spinner waiting for a page.
  const gate = () => nativeNav && appBridge({ type: "page", route: "_gate", hash: location.hash || "#/", title: "Syntropy Health", label: "Syntropy Health" });
  if (state.status.password_missing) { renderPasswordGate(state.status, boot); gate(); return; }
  if (!state.status.terms_accepted) { renderTermsGate(boot); gate(); return; }
  // First run (other devices, bringing in data, AI) is for the browser: the iPhone app has its own, and in companion mode
  // each of its screens would show it. It stays waiting for the first visit from a browser.
  if (state.status.onboarding && !nativeNav) return renderOnboarding(state.status, boot);
  state.profiles = state.status.profiles || [];
  setUnitPreference(state.status.preferences?.units);
  if (state.status.preferences?.accent && state.status.preferences.accent !== currentAccent()) applyAccent(state.status.preferences.accent);
  let saved = null;
  try { saved = localStorage.getItem("syntropy-profile"); } catch {}
  state.profileId = state.profiles.some((p) => p.id === saved) ? saved : (state.profiles.find((p) => p.is_default) || state.profiles[0])?.id;
  document.getElementById("root").innerHTML = "";
  shownRoute = null;
  guest = null;
  readLayout();
  renderShell();
  // Back from a session that ran out: a dialog with something typed in it carries on, for the same person only.
  const resuming = heldFor !== null && heldFor === state.status.account?.id;
  if (heldFor !== null && !resuming) closeDialogs();
  heldFor = null;
  holdDialogs(false);
  route(resuming ? { keepScroll: true } : undefined);
  tellFiles();
  if (nativeNav) {
    sendSections();
    sendPreferences();
    appBridge({ type: "booted" });
  } else if (state.status.join_review) {
    showJoinReview(state.status.join_review);
  }
  // Overview reports its own alerts once loaded; every other page asks for them here.
  if (parseHash().route !== "overview") refreshAlerts(state.profile, state.status);
  // Signing in again (after locking, or a session that ran out) boots again: these are set up only once.
  if (started) return;
  started = true;
  setInterval(() => { if (!document.hidden && state.status?.authenticated) refreshAlerts(state.profile, state.status); }, 5 * 60 * 1000);
  // A result marked as wrong, typed in or deleted, and a source that's gone, are in the alerts or out of them at once.
  onDataChanged((sent, path) => { if (/^\/api\/(records|labs|connections)\b/.test(path)) refreshAlerts(state.profile, state.status); });
  // Alerts cleared on another device (the computer, or the iPhone app) disappear here when this page is looked at again.
  // So does another arrangement of the sections.
  document.addEventListener("visibilitychange", () => {
    if (document.hidden || !state.status?.authenticated) return;
    refreshAlerts(state.profile, state.status);
    followLayout();
    freshen();
  });
  // Fetch the other sections' code in the background so the first visit to each doesn't wait for it. In the phone apps each section
  // has a screen of its own, and all of them would fetch everything. One after the other: on a connection gone silent, all of them
  // together would hold every one the browser allows, with none left to find out that it's back.
  if (!nativeNav) setTimeout(async () => { for (const r of Object.values(ROUTES)) await r.load().catch(() => {}); }, 1500);
}
/** Overview, left open and come back to, is how things are now. (The phone apps ask for theirs by themselves.) */
async function freshen() {
  const page = drawn;
  const due = () => page && page === drawn && !inUse() && parseHash().route === "overview" && Date.now() - drawnAt > 60000;
  if (nativeNav || !due()) return;
  // A computer just woken isn't on its network yet, which is nothing to complain of.
  if (await reachable()) { if (due()) drawAgain(); }
  else if (due()) { stopWaiting?.(); stopWaiting = whenBack(drawAgain); }
}
let started = false;
let heldFor = null;       // whose dialogs are waiting behind the sign-in screen

// The session ran out (or was signed out elsewhere) while the app was open: the sign-in screen, as it shows on opening
// (who's signing in, with names to choose from nearby), drawn once however many requests were turned away.
let signingIn = false;
// A page with nothing to show yet isn't left without a word when the server takes its time.
let saidSlow = null;
window.addEventListener("hashchange", () => { saidSlow?.(); saidSlow = null; });
onSlow((slow) => {
  if (slow && saidSlow) return;
  saidSlow?.();
  const empty = [...document.querySelectorAll("#view .skeleton")].some((n) => n.offsetParent);
  saidSlow = slow && empty ? toast("The server is taking a while. Still waiting…", "", { stays: true }) : null;
});

/** Whether this tab hasn't been loaded again for that in the last minute. Something in between that keeps pages would send this one back. */
function firstReload() {
  try {
    const key = "syntropy-unpaired-at", last = Number(sessionStorage.getItem(key));
    sessionStorage.setItem(key, String(Date.now()));
    return Date.now() - last > 60000;
  } catch { return false; }
}
onUnauthorized(async () => {
  if (signingIn) return;
  signingIn = true;
  clearCache();
  const was = state.status?.account?.id ?? null;
  let unpaired = false;
  try { state.status = await get("/api/status", undefined, { fresh: true }); } catch (err) { state.status = null; unpaired = Boolean(err.body?.unpaired); }
  // This browser was removed from the paired ones: a password doesn't get it back in, and what the server sends it now is the page
  // that takes a code. The Mac, Windows and phone apps have their own.
  if (unpaired && !embedded && !document.documentElement.hasAttribute("data-shell") && firstReload()) { location.reload(); return undefined; }
  signingIn = false;
  if (state.status?.authenticated) return tellFiles();
  stopFiles();
  closePopover();
  // What's typed in an open dialog waits behind the sign-in screen rather than being lost.
  heldFor = was;
  if (was === null) closeDialogs(); else holdDialogs(true);
  renderLogin({ signedOut: true });
});
// Back from another site (a health system's sign-in page), the browser may show this page just as it was left, from
// its back-forward cache: a dialog still saying "Preparing secure sign-in…", data from before. Draw it afresh.
window.addEventListener("pageshow", (e) => {
  if (!e.persisted || !state.status?.authenticated) return;
  closePopover();
  closeDialogs();
  clearCache();
  route({ keepScroll: true });
  refreshAlerts(state.profile, state.status);
});
window.addEventListener("hashchange", () => {
  if (parseHash().route === "join" && !embedded) boot();     // an invitation link opened in this tab
  else if (state.status?.authenticated) {
    const { route: name, params } = parseHash();
    if (ownAddress?.(name, params)) shownHash = location.hash;
    else route();
  }
});
boot().then(() => { if (!$("#view")) showWindow(); });      // signing in, or a first step

export { api, esc };
