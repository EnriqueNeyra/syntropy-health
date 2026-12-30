import { api, del, get, patch, post, put } from "../api.js";
import {
  ACCENTS, appBridge, applyAccent, currentAccent, customizeSections, embedded, nativeNav, noSidebar, refreshProfiles, sendPreferences,
  setAccent, setProfile, setTheme, state as appState, themePreference, redrawPage,
} from "../app.js";
import { regionSystem, setUnitPreference, unitPreference } from "../units.js";
import { renderAiTab } from "./settings-ai.js";
import { addressList, networkStatus, renderNetworkPanel } from "../network.js";
import { renderUpdates } from "../updates.js";
import { PHONE_ASKS, askPassword, confirmRemoval, confirmsWithPassword, phonePasswordField } from "../phone-password.js";
import { followArchive, importArchive, openBackupDialog, openRestoreDialog, openScheduleDialog, scheduleText, tellLeftOut } from "../backup.js";
import { PRIVACY_URL, SOURCE_URL, TERMS_URL } from "../consent.js";
import { browserName, openFeedback } from "../feedback.js";
import { reload, startAgain } from "../incoming.js";
import { isSample, removeSample } from "../sample.js";
import { sortable } from "../sortable.js";
import {
  $, busy, capitalize, confirmDialog, debounce, dropdown, fmtDate, fmtDateTime, fmtSince, html, icon, info, initials, loading, modal, mount, onAction, plural, raw, toast, whyNot, withInfo, copyText, askAgain, atOnce, hold,
} from "../ui.js";

// Settings' pages, as the side navigation (or, on a phone, the list Settings opens as) groups them. Those marked owner
// change the server for everyone.
const ALL_SECTIONS = [
  [["general", "General", "settings"], ["people", "People", "users"], ["wearables", "Wearables", "watch", "owner"], ["ai", "AI", "sparkles"]],
  [["security", "Security", "shield"], ["data", "Your data", "download"], ["log", "Access log", "list"]],
  [["developer", "Developer", "code", "owner"]],
];
/** The server's owner (or, with no accounts while developing, whoever opens it). */
const isOwner = () => appState.status?.account?.owner !== false;
const sectionsFor = () => ALL_SECTIONS.map((tabs) => tabs.filter((t) => !t[3] || isOwner())).filter((tabs) => tabs.length);
// Earlier names of these sections (links, bookmarks).
const RENAMED = { profiles: "people", platforms: "developer", sync: "general", activity: "log" };
const MODE_TEXT = {
  simulated: "Built-in simulator. No registration needed.",
  sandbox: "Vendor sandbox with test patients. Needs a sandbox client ID.",
  production: "Real patient portals. Needs an approved production client ID.",
};
// Up to here (the app's phone layout, see app.css), and in the phone apps, Settings is a list whose pages open by themselves.
const narrow = matchMedia("(max-width: 820px)");
const compact = () => nativeNav || narrow.matches;

/** The screens of a phone paired for someone else (a child's): the account's own choices aren't theirs to change. */
const limited = () => Boolean(appState.status?.account?.limited);

/** A settings row: what it is on the left, the control on the right. `tip` is what's worth knowing once, kept behind an "i"
 * beside the title. */
function row(title, hint, control = "", tip = "") {
  return html`<div class="set-row"><div class="set-label"><div class="set-title">${tip ? withInfo(title, tip) : title}</div>${hint ? html`<div class="set-hint">${hint}</div>` : ""}</div>
    ${control ? html`<div class="set-control">${control}</div>` : ""}</div>`;
}
/** Rows that belong together, under one heading. `action` is what can be added to them, `foot` a note about them all. */
function section(title, rows, { action = "", foot = "", tip = "", cls = "" } = {}) {
  return html`<section class="set-group ${cls}">${title ? html`<header><h3>${tip ? withInfo(title, tip) : title}</h3>${action}</header>` : ""}
    <div class="set-list">${rows}</div>${foot ? html`<p class="set-foot">${foot}</p>` : ""}</section>`;
}
/** A switch with what it does: the whole row turns it. */
const switchRow = (id, title, hint, on) => html`<label class="set-row"><div class="set-label"><div class="set-title">${title}</div>${hint ? html`<div class="set-hint">${hint}</div>` : ""}</div>
  <div class="set-control"><span class="switch"><input type="checkbox" id="${id}" ${on ? "checked" : ""}><span></span></span></div></label>`;
const moreButton = (action, id, name) => html`<button class="btn btn-sm btn-ghost btn-icon" data-action="${action}" data-id="${id}" aria-haspopup="menu" aria-expanded="false" aria-label="More for ${name}" title="More">${icon("more")}</button>`;
const options = (values, chosen, label = (v) => v) => values.map((v) => html`<option value="${v}" ${v === chosen ? "selected" : ""}>${label(v)}</option>`);
const zoneName = (tz) => tz.replaceAll("_", " ");

/** Whether what's stored is encrypted, with what and where the key is: rows of Security's first group. */
function encryptionRows(state) {
  const recovery = state.password_recovery;
  const limits = html`<p>This protects a copy of the files, such as a stolen disk or a backup drive. It can't protect them from someone using this computer as you, so turn on FileVault or BitLocker as well.</p>
    ${household() ? html`<p>Everyone here shares one database, and whoever runs this computer can read all of it.</p>` : ""}`;
  const lost = recovery.yours ? "If the key is lost, an owner's password or a backup made with a passphrase brings your records back. Nothing else can."
    : recovery.applies ? "If the key is lost, a backup made with a passphrase brings your records back. So can your password, from the next time you sign in."
    : "If the key is lost, only a backup made with a passphrase brings your records back.";
  const status = state.encrypted ? row("Encryption", state.cipher, html`<span class="set-value">On</span>`, limits)
    : state.chosen ? row("Encryption", "Starts the next time Syntropy Health does: about a minute for every few gigabytes.",
      html`<button class="btn btn-sm" data-action="encrypt-choice" data-on="">Not yet</button>`, limits)
    : row("Encryption", html`<span class="warn-text">Off.</span> ${state.why_not || "It can start the next time Syntropy Health does."}`,
      state.can_choose ? html`<a class="btn btn-sm" href="#/settings/data">Back up first</a><button class="btn btn-sm btn-primary" data-action="encrypt-choice" data-on="1">Encrypt</button>` : "", limits);
  return html`${status}
    ${row("Encryption key", html`In ${state.key_where}.${state.key_file ? html` <code>${state.key_file}</code>` : ""}
      ${state.key_beside_data ? html`<span class="warn-text">A copy of this data folder includes the key. Turn on full-disk encryption, or keep the key elsewhere with SYNTROPY_KEY_FILE.</span>` : ""}`,
      isOwner() ? html`<a class="btn btn-sm" href="#/settings/data">Back up…</a>` : "", isOwner() ? lost : "")}
    ${state.plain_copies?.length ? row("Still unencrypted", html`${plural(state.plain_copies.length, "copy", "copies")} from before, encrypted or removed shortly: ${state.plain_copies.join(", ")}`) : ""}`;
}

/** From an alert: once the page is shown (and scrolled to the top), brings the section it's about into view. */
function reveal(node, frames = 120) {
  if (node.isConnected) requestAnimationFrame(() => node.scrollIntoView({ block: "start" }));
  else if (frames) requestAnimationFrame(() => reveal(node, frames - 1));
}

const LOG_LENGTH = 200;
// What a section always needs, asked for along with the settings instead of after them. Each is asked for again where it's used, and
// answered by this.
const ALONG = { general: [["/api/settings/timezones"]], security: [["/api/auth/sessions"], ["/api/settings/encryption"], ["/api/screens"]], log: [["/api/audit", { limit: LOG_LENGTH }]] };

let opening = false;        // a page is being opened from Settings' list: its way back is then Back

export async function render({ el, parts, state, navigate, leaving }) {
  if (RENAMED[parts[0]]) return navigate(`#/settings/${RENAMED[parts[0]]}`);
  const SECTIONS = sectionsFor();
  const TABS = SECTIONS.flat();
  const chosen = TABS.some(([k]) => k === parts[0]) ? parts[0] : "";
  const tab = chosen || "general";
  const label = TABS.find(([k]) => k === tab)[1];
  if (nativeNav && chosen) el.dataset.appTitle = label;
  mount(el, html`
    <div class="settings ${compact() ? "compact" : ""} ${chosen ? "is-open" : ""}">
      <div class="settings-side">
        <div class="page-head"><div><h1>Settings</h1></div></div>
        <nav class="settings-nav" aria-label="Settings">${SECTIONS.map((tabs) => html`<div class="settings-nav-group">
          ${tabs.map(([k, name, ic]) => html`<a class="${k === tab ? "active" : ""}" href="#/settings/${k}" ${k === tab && (chosen || !compact()) ? html`aria-current="page"` : ""}>${icon(ic)}<span>${name}</span>${icon("chevronRight", "settings-go")}</a>`)}
        </div>`)}</nav>
      </div>
      <div class="settings-body">
        <a class="settings-back" href="#/settings">${icon("chevronLeft")} Settings</a>
        <div class="settings-title" role="heading" tabindex="-1" aria-level="${compact() ? 1 : 2}">${label}</div>
        <div id="set-body">${loading(3)}</div>
      </div>
    </div>`);
  if (opening) {
    opening = false;
    history.replaceState({ ...history.state, fromSettings: true }, "");
    el.addEventListener("page-shown", () => $(".settings-title", el).focus({ preventScroll: true }), { once: true });
  }
  // In the phone apps each page is a screen of its own, with the phone's back button. (A link within a section stays on its
  // screen unless the page asks for a new one.) In a browser, the way back from a page the list opened is Back.
  el.addEventListener("click", (e) => {
    const a = e.target.closest("a[href^='#/settings']");
    if (!a || e.metaKey || e.ctrlKey || e.shiftKey) return;
    const to = a.getAttribute("href");
    if (nativeNav) { if (to !== location.hash && appBridge({ type: "visit", hash: to })) e.preventDefault(); return; }
    if (a.matches(".settings-back") && history.state?.fromSettings) { e.preventDefault(); history.back(); return; }
    opening = compact() && !chosen;
  });
  const body = $("#set-body", el);
  const redraw = () => {
    const now = location.hash.split(/[/?]/);
    if (now[1] !== "settings" || (now[2] && now[2] !== tab)) return;       // gone from here since: a dialog that closes with the page, say
    if (parts[1]) history.replaceState(history.state, "", `#/settings/${tab}`);      // what the address pointed out has been seen
    redrawPage();
  };
  // A window made narrower or wider goes between the two layouts, keeping the page (and what's typed in it) as it is. The
  // list by itself has no page behind it: that's fetched once there's room.
  const alone = compact() && !chosen;
  const fit = () => {
    if (alone) return navigate("#/settings");
    $(".settings", el).classList.toggle("compact", compact());
    $(".settings-title", el).setAttribute("aria-level", compact() ? 1 : 2);
  };
  narrow.addEventListener("change", fit, { signal: leaving });
  if (alone) { mount(body, ""); return; }
  for (const asked of ALONG[tab] || []) get(...asked).catch(() => {});
  const settings = await get("/api/settings");
  const draw = { general: renderGeneral, people: renderPeople, wearables: renderWearables, ai: renderAiTab, security: renderSecurity, data: renderData, log: renderLog, developer: renderDeveloper }[tab];
  return draw(body, { settings, state, redraw, at: parts[1] });
}

// ------------------------------------------------------------------ General
/** A field that saves as it's changed, and what's saved of it: what couldn't be saved isn't left standing there as if it were. */
function keeping(field) {
  const menu = field.localName === "select";
  const was = field.dataset.kept ?? (menu ? [...field.options].find((o) => o.defaultSelected)?.value : field.defaultValue) ?? field.value;
  const tried = field.value;
  return { keep(value) { field.dataset.kept = value; }, restore() { if (field.value === tried) field.value = was; } };
}

/** A panel that's asked for by itself, still saying what it did while the page is drawn again around it. */
function asBefore(id, body) {
  const now = $(`#${id}`, body), was = $(`#view #${id}`);
  if (now && was && was !== now && was.childElementCount) now.replaceChildren(...was.cloneNode(true).childNodes);
  return now;
}

async function renderGeneral(body, { settings, redraw, at }) {
  const { timezones } = await get("/api/settings/timezones");
  const pref = themePreference();
  const unitPref = unitPreference() || "";
  const folder = settings.data_dir;
  mount(body, html`
    ${embedded && limited() ? "" : section("Appearance", html`
      ${embedded ? "" : row("Theme", "",
        html`<div class="segmented" role="group" aria-label="Theme">${[["system", "System"], ["light", "Light"], ["dark", "Dark"]].map(([k, name]) =>
          html`<button class="${k === pref ? "active" : ""}" data-action="theme" data-theme="${k}" aria-pressed="${k === pref}">${name}</button>`)}</div>`)}
      ${limited() ? "" : row("Accent color", "",
        html`<div class="swatches" role="radiogroup" aria-label="Accent color">${ACCENTS.map(([k, name, light, dark]) => html`
          <button class="swatch ${k === currentAccent() ? "active" : ""}" role="radio" aria-checked="${k === currentAccent()}" data-action="accent"
            data-accent="${k}" title="${name}" aria-label="${name}" style="--sw:${light};--sw-dark:${dark}"></button>`)}</div>`)}
      ${nativeNav || limited() ? "" : row(noSidebar() ? "Sections" : "Sidebar", "", html`<button class="btn btn-sm" data-action="sections">Customize…</button>`)}`)}
    ${section("Region", html`
      ${limited() ? "" : row("Units", "",
        html`<div class="segmented" role="group" aria-label="Units">${[["", `Automatic (${regionSystem() === "us" ? "US" : "metric"})`], ["metric", "Metric"], ["us", "US"]].map(([k, name]) =>
          html`<button class="${k === unitPref ? "active" : ""}" data-action="units" data-units="${k}" aria-pressed="${k === unitPref}">${name}</button>`)}</div>`,
        "Lab results keep the units the lab reported.")}
      ${row("Time zone", "",
        isOwner() ? html`<select class="input" id="g-tz" data-save="timezone" aria-label="Time zone">${options(timezones, settings.timezone, zoneName)}</select>`
          : html`<span class="set-value">${zoneName(settings.timezone)}</span>`, "Wearable data is grouped into days in this time zone.")}`)}
    ${isOwner() ? section("Checking for new data", html`
      ${row("Check health records every", "",
        html`<div class="input-unit"><input class="input" id="g-ehr" aria-label="Hours between health record checks" data-save="ehr_interval_hours" type="number" min="1" value="${settings.sync.ehr_interval_hours}"><span>hours</span></div>`)}
      ${row("Check wearables every", "",
        html`<div class="input-unit"><input class="input" id="g-wear" aria-label="Hours between wearable checks" data-save="wearable_interval_hours" type="number" min="0.5" step="0.5" value="${settings.sync.wearable_interval_hours}"><span>hours</span></div>`,
        "Oura, WHOOP, Google Health and Garmin (at most every 8 hours). Phones send their data on their own.")}`,
      { foot: settings.sync.scheduler_enabled ? "" : html`<span class="warn-text">Off where Syntropy Health was started (SYNTROPY_SCHEDULER=false). Update each source by hand in Sources.</span>` }) : ""}
    ${isOwner() ? section("Updates", html`<div id="upd-panel" class="upd-panel"><div class="skeleton" style="height:64px"></div></div>`, { cls: "upd-card" }) : ""}
    ${section("About", html`
      ${limited() || nativeNav ? "" : row("Getting started", "",
        html`<button class="btn btn-sm" data-action="onboarding">Show the setup steps</button>`)}
      ${row("Version", "", html`<span class="set-value">${settings.version}</span>`)}
      ${row("Feedback", "", html`<button class="btn btn-sm" data-action="feedback">Send feedback…</button>`)}
      ${row("Source code", "Open source, AGPL-3.0.", html`<a class="btn btn-sm" href="${SOURCE_URL}" target="_blank" rel="noopener">View on GitHub</a>`)}
      ${folder ? row("Data folder", html`<code>${folder}</code>`, html`<button class="btn btn-sm btn-ghost btn-icon" data-action="copy-folder" aria-label="Copy the data folder's path" title="Copy">${icon("copy")}</button>`,
        "Back up from Your data rather than copying this folder: a copy made while Syntropy Health runs may be incomplete.") : ""}`,
      { foot: html`${isOwner()
        ? "Your records stay on this computer and in your backups. Keeping them secure and backed up is up to you. Syntropy Health doesn't give medical advice."
        : "Your records stay on the computer that runs Syntropy Health, kept by whoever runs it. Syntropy Health doesn't give medical advice."}
        <a href="${TERMS_URL}" target="_blank" rel="noopener">Terms</a> <a href="${PRIVACY_URL}" target="_blank" rel="noopener">Privacy</a>` })}`);
  const updPanel = asBefore("upd-panel", body);
  let updates = null;
  if (updPanel) {
    updates = renderUpdates(updPanel, { askPassword: () => askPassword("Install the update?", "Syntropy Health restarts to install it.", { confirmLabel: "Install and restart" }) }).then(() => { if (at === "updates") reveal(updPanel.closest("section")); });
  }
  const save = async (e) => {
    const input = e.target.closest("[data-save]");
    if (!input) return;
    const key = input.dataset.save;
    const value = input.type === "number" ? Number(input.value) : input.value;
    const saved = keeping(input);
    if (input.type === "number" && !(value >= Number(input.min))) { toast(`Use at least ${input.min} hours.`, "bad"); saved.restore(); return; }
    try { await put("/api/settings/general", { [key]: value }); saved.keep(value); toast("Saved"); }
    catch (err) { toast(err.message, "bad"); saved.restore(); }
  };
  body.addEventListener("change", save);
  const off = onAction(body, {
    theme: ({ theme }) => {
      for (const b of body.querySelectorAll("[data-action=theme]")) {
        b.classList.toggle("active", b.dataset.theme === theme);
        b.setAttribute("aria-pressed", String(b.dataset.theme === theme));
      }
      setTheme(theme);
    },
    accent: async ({ accent }) => {
      const mark = (id) => body.querySelectorAll("[data-action=accent]").forEach((b) => {
        b.classList.toggle("active", b.dataset.accent === id);
        b.setAttribute("aria-checked", String(b.dataset.accent === id));
      });
      const before = currentAccent();
      mark(accent);
      try { await setAccent(accent); } catch (err) { toast(err.message, "bad"); applyAccent(before); mark(before); }
    },
    "copy-folder": () => copyText(folder),
    sections: (_, btn) => customizeSections(btn),
    feedback: (_, button) => openFeedback(button),
    onboarding: async () => { await post("/api/onboarding/restart"); location.hash = "#/"; reload(); },
    units: async ({ units }) => {
      await put("/api/preferences", { units });
      setUnitPreference(units);
      if (appState.status) appState.status.preferences = { ...(appState.status.preferences || {}), units: units || null };
      sendPreferences();          // the iPhone app shows its Apple Health data in the same units
      toast(units ? `Showing ${units === "us" ? "US" : "metric"} units` : "Units follow your region");
      redraw();
    },
  });
  await atOnce(updates);
  return () => { off(); body.removeEventListener("change", save); };
}

// ------------------------------------------------------------------ Wearables
// What the server calls a kind of device lists examples: a short name goes first.
const KIND_NAMES = { watch: "Watch", ring: "Ring or band" };
const GROUP_NAMES = { activity: "Activity" };
let shownGroup = "";

function renderWearables(body, { settings, redraw }) {
  const so = settings.source_order;
  const groups = Object.keys(so.groups);
  if (!groups.includes(shownGroup)) shownGroup = groups[0];
  const relay = settings.relay;
  const list = () => html`<ol class="order-list" data-group="${shownGroup}">${so.orders[shownGroup].map((kind) => html`<li data-key="${kind}">
    <button type="button" class="order-grip" data-grip aria-label="Move ${KIND_NAMES[kind] || so.kinds[kind]}" aria-describedby="order-how">${icon("grip")}</button>
    <span class="grow"><b>${KIND_NAMES[kind] || so.kinds[kind]}</b>${KIND_NAMES[kind] ? html`<span>${so.kinds[kind]}</span>` : ""}</span></li>`)}</ol>`;
  mount(body, html`
    <section class="set-group">
      <header><h3>Device priority${info("For sleep, a device that recorded the whole night is used over one that caught part of it. Simulated data is used only when nothing real was recorded.", "device priority")}</h3></header>
      <p class="set-lead">When devices measure the same thing on the same day, the highest one here is used.</p>
      <div class="seg order-groups" role="group" aria-label="What was measured">${groups.map((g) => html`<button type="button" class="${g === shownGroup ? "active" : ""}" data-action="group" data-group="${g}" aria-pressed="${g === shownGroup}">${GROUP_NAMES[g] || so.groups[g].label}</button>`)}</div>
      <div class="set-list" id="order-box">${list()}</div>
      <p class="set-foot" id="order-hint">${so.groups[shownGroup].hint}</p>
      <p class="sr-only" id="order-how">Drag, or use the up and down arrow keys.</p><p class="sr-only" id="order-said" role="status"></p>
    </section>
    ${section("Your own Oura, WHOOP or Google app", Object.entries(settings.wearables).map(([key, w]) => {
      const own = w.client_id || w.client_secret_set;
      return row(w.label, "", html`${own || (relay.release_build && key !== "google") ? html`<span class="set-value">${own ? "Your app" : "Syntropy's app"}</span>` : ""}
        <button class="btn btn-sm" data-action="own-app" data-key="${key}" aria-label="${own ? "Edit" : "Set up"} your own app for ${w.label}">${own ? "Edit…" : "Set up…"}</button>`);
    }), { foot: relay.release_build ? "Optional for Oura and WHOOP. Required for Google Health."
      : "Required in this build: it was made from the source code, so it can't use Syntropy Labs' apps or sign-in relay." })}`);

  // The keys can move a row several places in a moment: what they come to is saved once.
  let unsaved = null;
  let gone = false;       // saved on the way out: this page isn't drawn again over the next
  const save = async () => {
    const change = unsaved;
    unsaved = null;
    if (!change) return;
    try { await put("/api/settings/source-order", change); toast("Saved"); }
    catch (err) { toast(gone ? `Your device priority wasn't saved. ${err.message}` : err.message, "bad"); if (!gone) redraw(); }
    if (!unsaved) body.closest("main")?.removeAttribute("data-in-use");      // until then a page drawn afresh would have the old order
  };
  const soon = debounce(save, 500);
  const wire = () => sortable($(".order-list", body), {
    say: (text) => { $("#order-said", body).textContent = text; },
    onChange: (keys) => { so.orders[shownGroup] = keys; unsaved = { ...unsaved, [shownGroup]: keys }; body.closest("main")?.setAttribute("data-in-use", ""); soon(); },
  });
  wire();
  const off = onAction(body, {
    group: ({ group }, button) => {
      shownGroup = group;
      for (const b of body.querySelectorAll("[data-action=group]")) { b.classList.toggle("active", b === button); b.setAttribute("aria-pressed", String(b === button)); }
      mount($("#order-box", body), list());
      $("#order-hint", body).textContent = so.groups[group].hint;
      wire();
    },
    "own-app": ({ key }) => openOwnApp(key, settings, redraw),
  });
  return () => { gone = true; off(); save(); };
}

/** Someone's own registration with a wearable's maker: for the few who made one, and for builds from the source. */
function openOwnApp(key, settings, redraw) {
  const w = settings.wearables[key];
  const relay = settings.relay;
  const m = modal({ title: `Your own app for ${w.label}`, body: html`
    <p class="muted" style="margin-bottom:14px">Register an app with <code>${location.origin}/callback</code> as its redirect URI${relay.release_build
      ? html`, or <code>${relay.default_redirect_uri}</code> if the provider only accepts https` : ""}, then enter its client ID and secret.</p>
    <div class="field"><label class="label" for="w-id-${key}">Client ID</label><input class="input" id="w-id-${key}" value="${w.client_id}" autocomplete="off"></div>
    <div class="field"><label class="label" for="w-secret-${key}">Client secret</label>
      <input class="input" id="w-secret-${key}" type="password" autocomplete="off" placeholder="${w.client_secret_set ? "Saved. Type a new one to change it" : ""}"></div>
    <div class="field"><label class="label" for="w-redirect-${key}">Redirect URI</label>
      <input class="input" id="w-redirect-${key}" value="${w.redirect_uri}" inputmode="url" placeholder="${location.origin}/callback"></div>
    ${"relay_url" in w ? html`<div class="field"><label class="label" for="w-relay-${key}">Your own relay (optional)</label>
      <input class="input" id="w-relay-${key}" value="${w.relay_url}" inputmode="url" placeholder="https://my-relay.example.workers.dev" aria-describedby="w-relay-hint-${key}">
      <div class="hint" id="w-relay-hint-${key}">Only if you run your own sign-in relay. Your refresh token goes there each time access is renewed.</div></div>` : ""}`,
    footer: html`<button class="btn" data-action="cancel">Cancel</button><button class="btn btn-primary" data-action="save-wearable" data-key="${key}">Save</button>` });
  onAction(m.el, {
    cancel: () => m.close(),
    "save-wearable": async (_, button) => {
      const secret = $(`#w-secret-${key}`, m.el).value;
      const own = $(`#w-relay-${key}`, m.el);
      const change = { client_id: $(`#w-id-${key}`, m.el).value.trim(), redirect_uri: $(`#w-redirect-${key}`, m.el).value.trim(),
        ...(own ? { relay_url: own.value.trim() } : {}), ...(secret ? { client_secret: secret } : {}) };
      const password = await askPassword(w.label, PHONE_ASKS);
      if (password === null) return;
      await busy(button, async () => {
        try { await put(`/api/settings/wearables/${key}`, { ...change, password }); } catch (err) { toast(err.message, "bad"); return; }
        m.close(); toast("Saved"); redraw();
      });
    },
  });
}

// ------------------------------------------------------------------ Security
const SESSIONS_SHOWN = 4;

async function renderSecurity(body, { settings, redraw }) {
  const [{ sessions }, encryption, paired] = await Promise.all([get("/api/auth/sessions"), get("/api/settings/encryption"),
    get("/api/screens").catch((err) => ({ screens: [], err }))]);
  const on = settings.auth_required;
  const others = sessions.filter((s) => !s.device_name && !s.current);
  const ordered = [...sessions].sort((a, b) => Number(b.current || 0) - Number(a.current || 0));
  const session = (s) => row(s.device_name ? `The ${s.device_platform === "android" ? "Android" : "iPhone"} app on ${s.device_name}` : browserName(s.user_agent),
    `${s.current ? "This browser" : `Last active ${fmtSince(s.last_seen_at)}`}, from ${s.ip}`,
    s.device_name || s.current ? "" : html`<button class="btn btn-sm btn-ghost" data-action="end-session" data-id="${s.id}">Sign out</button>`);
  mount(body, html`
    ${section("Protection", html`${encryptionRows(encryption)}
      ${row(household() ? "Your password" : "Password", on ? "" : html`<span class="warn-text">None: anyone on this computer or a paired device can open your records.</span>`,
        html`<button class="btn btn-sm ${on ? "" : "btn-primary"}" data-action="password">${on ? "Change…" : "Set a password…"}</button>`,
        on ? "Changing it signs out your other browsers." : "")}`)}
    ${section("Other devices", html`<div id="net-panel"><div class="skeleton" style="height:64px"></div></div>`)}
    ${section("Computers and browsers", html`
      ${paired.screens.map((sc) => row(sc.name, `Paired ${fmtDate(sc.created_at)}${sc.last_seen_at ? `, last seen ${fmtSince(sc.last_seen_at)}` : ""}`,
        html`<button class="btn btn-sm btn-ghost" data-action="unpair-screen" data-id="${sc.id}" data-name="${sc.name}">Remove</button>`))}
      ${paired.err ? html`<div id="paired-screens"></div>` : paired.screens.length ? "" : html`<p class="set-none">None yet.</p>`}
      ${isOwner() && !paired.err ? switchRow("browsers-on", "Let browsers on other devices pair", "Less secure than the apps: a browser can't verify this server.", paired.browsers) : ""}`,
      { action: html`<button class="btn btn-sm" data-action="pair-screen">Pair a computer</button>`,
        tip: "Another computer opens Syntropy Health with the Mac or Windows app, paired once with a code. Whoever uses it still signs in." })}
    ${section(household() ? "Where you're signed in" : "Signed-in browsers", html`${ordered.slice(0, SESSIONS_SHOWN).map(session)}
      ${ordered.length > SESSIONS_SHOWN ? html`<button type="button" class="set-more" data-action="all-sessions">Show ${ordered.length - SESSIONS_SHOWN} more</button>` : ""}
      ${sessions.length ? "" : html`<p class="set-none">No browser sessions.</p>`}`,
      { action: others.length ? html`<button class="btn btn-sm" data-action="end-others">Sign out everywhere else</button>` : "",
        tip: "Browsers sign in again after six months. Phones and AI apps have their own access, in Sources and Settings → AI." })}
    <section class="set-group"><header><h3>How your data is protected</h3></header>
      <ul class="set-facts">
        <li>${settings.data_dir ? "It's stored on this computer, in the data folder that General shows." : "It's stored on the computer this server runs on."}</li>
        ${isOwner() ? "" : html`<li>${ownerName()} runs this server and can reach its files and backups.</li>`}
        <li>Saved sign-ins are encrypted a second time inside the database.</li>
        <li>Each phone and AI app has its own access, which you can revoke.</li>
        <li>Every sign-in, update and export is in the <a href="#/settings/log">access log</a>.</li></ul></section>`);
  if (paired.err) askAgain($("#paired-screens", body), paired.err, () => redraw());
  const netPanel = asBefore("net-panel", body);
  const askNet = () => networkStatus().then((net) => {
    if (isOwner()) renderNetworkPanel(netPanel, net, { onChange: () => redraw() });
    else mount(netPanel, net.on_network ? addressList(net)
      : html`<p class="set-none">Only the server's own computer can open it for now. ${ownerName()} can change that.</p>`);
  }).catch((err) => askAgain(netPanel, err, askNet));
  const network = askNet();
  $("#browsers-on", body)?.addEventListener("change", async (e) => {
    try { await put("/api/screens/browsers", { enabled: e.target.checked }); toast(e.target.checked ? "Browsers can pair now" : "Browsers can't pair now", "good"); }
    catch (err) { e.target.checked = !e.target.checked; toast(err.message, "bad"); }
  });
  const off = onAction(body, {
    "encrypt-choice": async ({ on }) => { await put("/api/settings/encryption/at-next-start", { on: Boolean(on) }); redraw(); },
    password: () => openPassword(on, redraw),
    "all-sessions": (_, button) => {
      const rows = document.createElement("div");
      mount(rows, html`${ordered.slice(SESSIONS_SHOWN).map(session)}`);
      const first = rows.firstElementChild;
      button.replaceWith(...rows.children);
      first.querySelector("button")?.focus({ preventScroll: true });
    },
    "pair-screen": () => openScreenPairing(),
    "unpair-screen": async ({ id, name }) => {
      if (!(await confirmDialog(`Remove ${name}?`, "It stops reaching this server until it's paired again.", { confirmLabel: "Remove", danger: true }))) return;
      try { await del(`/api/screens/${id}`); toast("Removed"); redraw(); } catch (err) { toast(err.message, "bad"); }
    },
    "end-session": async ({ id }) => {
      try { await del(`/api/auth/sessions/${id}`); toast("Signed out"); redraw(); } catch (err) { toast(err.message, "bad"); }
    },
    "end-others": async () => {
      if (!(await confirmDialog("Sign out everywhere else?", "Your other browsers will need your password again. Phones and AI apps keep working.", { confirmLabel: "Sign out" }))) return;
      try { await post("/api/auth/sessions/end-others"); toast("Signed out everywhere else"); redraw(); } catch (err) { toast(err.message, "bad"); }
    },
  });
  await atOnce(network);
  return off;
}

/** Changes the password, or sets the first one. `on` is whether there is one now. */
function openPassword(on, redraw) {
  const m = modal({ title: on ? "Change your password" : "Set a password", dirty: true, body: html`<form id="pw-form" novalidate>
      ${on ? html`<div class="field"><label class="label" for="pw-cur">Current password</label><input class="input" type="password" id="pw-cur" autocomplete="current-password"></div>` : ""}
      <div class="field"><label class="label" for="pw-new">${on ? "New password" : "Password"}</label><input class="input" type="password" id="pw-new" minlength="8" autocomplete="new-password" aria-describedby="pw-hint">
        <div class="hint" id="pw-hint">At least 8 characters.</div></div>
      <div class="field"><label class="label" for="pw-new2">${on ? "New password again" : "Password again"}</label><input class="input" type="password" id="pw-new2" autocomplete="new-password"></div>
      <button type="submit" hidden></button></form>`,
    footer: html`${on && appState.status?.password_optional ? html`<button class="btn btn-ghost btn-danger" type="button" data-remove>Remove password (development)</button><span class="grow"></span>` : ""}
      <button class="btn" data-cancel>Cancel</button><button class="btn btn-primary" data-save>${on ? "Change password" : "Set password"}</button>` });
  const save = $("[data-save]", m.el);
  $("input", m.el).focus();
  $("[data-cancel]", m.el).addEventListener("click", m.close);
  const go = async () => {
    const next = $("#pw-new", m.el).value;
    if (next.length < 8) return toast("Choose a password of at least 8 characters.", "bad");
    // A typo here would lock you out until someone resets it on the server's computer.
    if (next !== $("#pw-new2", m.el).value) return toast("The passwords don't match.", "bad");
    await busy(save, async () => {
      try {
        await post("/api/auth/password", { current: $("#pw-cur", m.el)?.value, new: next });
        m.close(); toast(on ? "Password changed" : "Password set", "good"); redraw();
      } catch (err) { toast(err.message, "bad"); }
    });
  };
  save.addEventListener("click", go);
  $("#pw-form", m.el).addEventListener("submit", (e) => { e.preventDefault(); go(); });
  $("[data-remove]", m.el)?.addEventListener("click", async (e) => {
    const button = e.currentTarget, current = $("#pw-cur", m.el).value;
    if (!current) return toast("Enter your current password first.", "bad");
    if (!(await confirmDialog("Remove password?", "Anyone on this computer or a paired device will be able to open your records.", { confirmLabel: "Remove", danger: true }))) return;
    try { await busy(button, () => post("/api/auth/password", { current, new: null })); m.close(); toast("Password removed"); redraw(); }
    catch (err) { toast(err.message, "bad"); }
  });
}

// ------------------------------------------------------------------ Your data
const SHEETS = [["records", "Records"], ["daily", "Daily wearable data"], ["workouts", "Workouts"], ["events", "Health journal"]];

async function renderData(body, { state, redraw, at }) {
  const p = state.profile;
  const owner = isOwner();
  const manages = p.access === "manage";
  const dl = (href, what) => html`<a class="btn btn-sm" href="${href}" download aria-label="Download ${what}">Download</a>`;
  const sheet = (kind) => `/api/export/csv?kind=${kind}&profile=${p.id}`;
  const backup = owner ? await get("/api/backups", undefined, { fresh: true }) : null;
  const last = backup?.last;
  const { last_error: failing, left_out: leftOut } = backup?.schedule.state || {};
  mount(body, html`
    ${owner ? section("Backup", html`
      ${row("Download a backup", last ? `Last backup ${fmtDateTime(last.created_at)}${last.encrypted ? "" : ", not encrypted"}` : html`<span class="warn-text">No backup yet</span>`,
        html`<button class="btn btn-sm ${last ? "" : "btn-primary"}" data-action="backup">Back up…</button>`,
        html`<p>Everyone's data and the encryption key, in one file protected by a passphrase. It restores on any computer.</p>${household() ? html`<p>Everyone here sees each backup in their access log.</p>` : ""}`)}
      ${row("Scheduled backups", html`${scheduleText(backup.schedule)}
        ${failing ? html`<span class="bad-text">The last one failed. ${failing}</span>` : ""}
        ${leftOut ? html`<span class="warn-text">${leftOut}</span>` : ""}
        ${backup.schedule.same_disk ? html`<span class="warn-text">Same disk as your data: a failed disk would take both.</span>` : ""}
        ${backup.schedule.scheduler_off ? html`<span class="warn-text">Can't run: the scheduler is off (SYNTROPY_SCHEDULER).</span>` : ""}`,
        html`${backup.schedule.enabled ? html`<button class="btn btn-sm btn-ghost" data-action="run-backup">Back up now</button>` : ""}
          <button class="btn btn-sm" data-action="schedule">${backup.schedule.enabled ? "Change…" : "Set up…"}</button>`)}
      ${row("Restore from a backup", "Replaces everything here.",
        html`<button class="btn btn-sm" data-action="restore">Restore…</button>`, "The backup is checked first, and what's here now is kept in a folder beside the data.")}`,
      { foot: uninstallHint() }) : ""}
    ${section(`${p.name}'s data`, html`
      ${row("Visit summary", "To print or save for an appointment.", html`<a class="btn btn-sm" href="#/report">Open</a>`)}
      ${manages ? row("Everything, in one file", "Another Syntropy Health can import it.", dl(`/api/export/archive?profile=${p.id}`, "everything in one file")) : ""}
      ${row("Patient summary (FHIR)", "Current conditions, medications, allergies and results.", dl(`/api/export/ips?profile=${p.id}`, "the patient summary"))}
      ${row("Every clinical record (FHIR)", "", dl(`/api/export/fhir?profile=${p.id}`, "every clinical record"))}
      ${row("Spreadsheet (CSV)", "", html`<select class="input" id="csv-kind" aria-label="What to put in the spreadsheet">${options(SHEETS.map(([k]) => k), SHEETS[0][0], (k) => SHEETS.find(([x]) => x === k)[1])}</select>${dl(sheet(SHEETS[0][0]), "the spreadsheet")}`)}
      ${manages ? html`${row("Import an archive", "An “Everything” file from another Syntropy Health. What's newer here stays.",
        html`<label class="btn btn-sm">Choose file…<input type="file" id="ar-file" accept=".zip"></label>`)}<div id="ar-status" class="set-status"></div>` : ""}`,
      { foot: "Exports aren't encrypted." })}
    ${!manages || (p.signs_in && !p.is_self) || limited() ? "" : section("Delete", row(`Delete all of ${p.name}'s data`, "Permanent. Backups already made still contain it.",
      html`<button class="btn btn-sm btn-danger" data-action="wipe">Delete…</button>`))}`);
  if (backup && at === "backup") reveal($("[data-action=backup]", body).closest("section"));
  $("#csv-kind", body).addEventListener("change", (e) => { e.target.parentElement.querySelector("a[download]").href = sheet(SHEETS[e.target.selectedIndex][0]); });
  if (manages) tellLeftOut($('a[href*="/export/archive"]', body));
  if (manages) followArchive(p.id, $("#ar-status", body));
  $("#ar-file", body)?.addEventListener("change", (e) => {
    if (e.target.files[0]) importArchive(e.target.files[0], p.id, $("#ar-status", body), null);
  });
  return onAction(body, {
    backup: () => openBackupDialog(backup, redraw),
    schedule: () => openScheduleDialog(backup, redraw),
    "run-backup": async (_, button) => {
      const password = await askPassword("Back up now?", "A backup holds everyone's records.", { confirmLabel: "Back up now" });
      if (password === null) return;
      const letGo = hold(button);
      let after;
      try { after = await post("/api/backups/schedule/run", password ? { password } : {}); }
      catch (err) { letGo(); return toast(err.message, "bad"); }
      const { last_error: failed, left_out: missing } = after.schedule.state;
      toast(failed ? `The backup failed: ${failed}` : missing ? `Backed up. ${missing}` : "Backed up", failed || missing ? "bad" : "good");
      redraw();
    },
    restore: () => openRestoreDialog({ needsPassword: backup.needs_password }),
    wipe: () => openWipe(p, redraw),
  });
}

/** Everything about one person, deleted: typed out, and on a phone with the password. */
function openWipe(p, redraw) {
  const m = modal({ title: `Delete all of ${p.name}'s data?`,
    body: html`<p style="margin-bottom:10px">This permanently deletes their sources, records, scans, wearable data, journal, goals, paired devices and
        <b>everyone's AI conversations about them</b>. ${p.name} stays listed, with an empty record.</p>
      <p class="small muted" style="margin-bottom:12px">Backups already made still contain it. To keep a copy,
        <a href="/api/export/archive?profile=${p.id}" download>download everything for ${p.name}</a> first.</p>
      <div class="field"><label class="label" for="wipe-confirm">Type DELETE to go ahead</label><input class="input" id="wipe-confirm" autocomplete="off"></div>
      ${confirmsWithPassword() ? phonePasswordField("wipe-pass") : ""}`,
    footer: html`<button class="btn" data-cancel>Cancel</button><button class="btn btn-danger" data-yes>Delete permanently</button>` });
  tellLeftOut($('a[href*="/export/archive"]', m.el));
  m.el.querySelector("[data-cancel]").addEventListener("click", m.close);
  m.el.querySelector("[data-yes]").addEventListener("click", async (e) => {
    if ($("#wipe-confirm", m.el).value.trim() !== "DELETE") return toast("Type DELETE to go ahead.", "bad");
    const password = $("#wipe-pass", m.el)?.value;
    if (confirmsWithPassword() && !password) return toast("Enter your password.", "bad");
    const button = e.currentTarget;
    const letGo = hold(button, "Deleting…");
    try { await api(`/api/profiles/${p.id}/data`, { method: "DELETE", body: password ? { password } : undefined }); m.close(); toast("Deleted"); redraw(); }
    catch (err) {
      // A wrong password can be typed again; anything else closes the dialog.
      if (password && err.status === 403) { letGo(); return toast(err.message, "bad"); }
      m.close(); whyNot("Not deleted", err);
    }
  });
}

// ------------------------------------------------------------------ Access log

async function renderLog(body) {
  const { events } = await get("/api/audit", { limit: LOG_LENGTH });
  const when = (e) => new Date(typeof e.at === "number" ? e.at * 1000 : e.at);
  const today = new Date();
  const names = new Map([[fmtDate(today), "Today"], [fmtDate(new Date(today.getFullYear(), today.getMonth(), today.getDate() - 1)), "Yesterday"]]);
  const days = new Map();
  for (const e of events) {
    const day = fmtDate(when(e));
    if (!days.has(day)) days.set(day, []);
    days.get(day).push(e);
  }
  mount(body, html`${[...days].map(([day, list]) => section(names.get(day) || day, list.map((e) => html`<div class="log-row">
      <span class="log-what" title="${e.action}">${auditAction(e.action, e.actor)}</span>
      <span class="log-detail" title="${e.detail || ""}">${auditDetail(e.detail, e.action)}</span>
      <span class="log-who">${whoDid(e)}</span>
      <time>${when(e).toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" })}</time></div>`)))}
    ${events.length ? "" : html`<div class="set-list"><p class="set-none">Nothing yet. Sign-ins, updates and exports show here.</p></div>`}
    ${events.length === LOG_LENGTH ? html`<p class="set-foot">These are the latest ${LOG_LENGTH}.</p>` : ""}`);
  return null;
}

// ------------------------------------------------------------------ Developer
const openPlatforms = new Set();        // stay open when the page is drawn again with what was saved

async function renderDeveloper(body, { settings, redraw }) {
  const dev = settings.developer_mode;
  const cidField = (p, slot) => {
    const c = p.client_ids[slot];
    const using = c.source === "env" ? `Using ${c.client_id} from the environment (.env).`
      : c.source === "default" ? "Using Syntropy Health's registered client ID." : "";
    return html`<div class="cid-field"><label class="label" for="cid-${slot}-${p.platform}">${capitalize(slot)} client ID</label>
      <div class="cid-line"><input class="input" id="cid-${slot}-${p.platform}" placeholder="${c.source && c.source !== "settings" ? c.client_id : ""}"
        value="${c.source === "settings" ? c.client_id : ""}" autocomplete="off" spellcheck="false">
        <button class="btn" data-action="save-cid" data-platform="${p.platform}" data-slot="${slot}">Save</button>
        <button class="btn btn-ghost" data-action="verify" data-platform="${p.platform}" data-slot="${slot}" ${c.client_id ? "" : "disabled"}>Verify</button></div>
      ${using ? html`<div class="hint">${using}</div>` : ""}<div class="small" id="verify-${slot}-${p.platform}" role="status"></div></div>`;
  };
  const status = (p) => (dev ? capitalize(p.mode) : p.developer_only ? "Developer mode only" : p.available ? "Ready" : "Needs a client ID");
  mount(body, html`
    ${section("Developer mode", switchRow("dev-mode", "Test with sandboxes and the simulator", "Choose the simulator, a sandbox or production for each platform.", dev))}
    ${section("Health record platforms", settings.platforms.map((p) => html`<details class="set-fold" data-fold="${p.platform}" ${openPlatforms.has(p.platform) ? "open" : ""}>
      <summary class="set-row"><span class="set-label"><span class="set-title">${p.label}</span></span><span class="set-value">${status(p)}</span>${icon("chevronDown")}</summary>
      <div class="set-inside">
        ${dev ? html`<div><div class="segmented" role="group" aria-label="${p.label} mode">${["simulated", "sandbox", "production"].map((mode) => html`
          <button class="${p.mode === mode ? "active" : ""}" data-action="mode" data-platform="${p.platform}" data-mode="${mode}" aria-pressed="${p.mode === mode}">${capitalize(mode)}</button>`)}</div>
          <p class="hint">${MODE_TEXT[p.mode]}</p></div>` : ""}
        ${p.platform === "smart-health-it" ? html`<p class="hint">A public test server, for developer mode. No registration needed.${dev && p.sandbox_hint ? ` ${p.sandbox_hint}.` : ""}</p>`
          : html`${cidField(p, "production")}${dev ? cidField(p, "sandbox") : ""}
            ${dev ? html`<p class="hint">${p.sandbox_base ? html`Sandbox: <code>${p.sandbox_base}</code>` : `${p.sandbox_hint}.`}</p>` : ""}`}</div></details>`))}
    ${section("Redirect URI", html`<div class="set-row set-field"><div class="set-label"><label class="set-title" for="g-redirect">Health records</label>
        <div class="set-hint"><code>${settings.relay.default_redirect_uri}</code> forwards the sign-in code here. Use <code>${location.origin}/callback</code> if you registered it directly.</div></div>
      <div class="cid-line"><input class="input" id="g-redirect" value="${settings.relay.redirect_uri}" inputmode="url" autocomplete="off" spellcheck="false">
        <button class="btn" data-action="save-relay">Save</button></div></div>`)}
    <div id="dev-upkeep"></div>`);
  const upkeep = get("/api/health", undefined, { fresh: true }).then((health) => {
    const box = $("#dev-upkeep", body);
    if (!box) return;
    const fixes = health.data_fixes || [];
    const failed = fixes.filter((f) => f.state === "failed");
    const waiting = fixes.filter((f) => f.state === "pending" || f.state === "running").length;
    const copies = health.database?.pre_upgrade_copies || [];
    const counts = [[fixes.length - waiting - failed.length, "finished"], [waiting, "waiting"], [failed.length, "failed"]].filter(([n]) => n).map(([n, word]) => `${n} ${word}`).join(", ");
    mount(box, section("Database upkeep", html`
      ${row("Data corrections", failed.length ? html`Couldn't finish: ${failed.map((f) => f.name).join(", ")}. Tried again at the next restart.` : "", html`<span class="set-value">${counts || "None"}</span>`)}
      ${row("Copies from before upgrades", "", html`<span class="set-value">${copies.length}</span>`)}`));
  }, () => {});
  await atOnce(upkeep);
  body.addEventListener("toggle", (e) => {
    const key = e.target.dataset?.fold;
    if (key) { if (e.target.open) openPlatforms.add(key); else if (e.target.isConnected) openPlatforms.delete(key); }
  }, true);
  $("#dev-mode", body).addEventListener("change", async (ev) => {
    const password = await askPassword("Developer mode", PHONE_ASKS);
    if (password === null) { ev.target.checked = !ev.target.checked; return; }
    try { await put("/api/settings/developer", { enabled: ev.target.checked, password }); }
    catch (err) { toast(err.message, "bad"); ev.target.checked = !ev.target.checked; return; }
    appState.status.developer_mode = ev.target.checked;
    toast(`Developer mode ${ev.target.checked ? "on" : "off"}`); redraw();
  });
  const savePlatform = async (platform, change, done) => {
    const password = await askPassword(settings.platforms.find((p) => p.platform === platform).label, PHONE_ASKS);
    if (password === null) return;
    await put(`/api/settings/platforms/${platform}`, { ...change, password });
    toast(done); redraw();
  };
  return onAction(body, {
    mode: ({ platform, mode }) => savePlatform(platform, { mode }, `${capitalize(mode)} mode`),
    "save-cid": ({ platform, slot }) => savePlatform(platform, { [`${slot}_client_id`]: $(`#cid-${slot}-${platform}`, body).value.trim() }, "Saved"),
    verify: async ({ platform, slot }) => {
      const out = $(`#verify-${slot}-${platform}`, body);
      mount(out, html`<span class="spinner"></span>`);
      let r;
      try { r = await post(`/api/settings/platforms/${platform}/verify?mode=${slot}`); }
      catch (err) { mount(out, html`<span class="bad-text">${err.message}</span>`); return; }
      mount(out, html`<span class="${r.ok === false ? "bad-text" : ""}"><b>${capitalize(r.status.replace("_", " "))}.</b></span> <span class="muted">${r.detail}</span>`);
    },
    "save-relay": async () => {
      const password = await askPassword("Redirect URI", PHONE_ASKS);
      if (password === null) return;
      await put("/api/settings/general", { redirect_uri: $("#g-redirect", body).value.trim(), password });
      toast("Saved"); redraw();
    },
  });
}

/** More than one person signs in here. */
function household() { return (appState.status?.account?.members || 0) > 1; }
function ownerName() { return appState.status?.account?.owner_name || "the server's owner"; }

// ------------------------------------------------------------------ People and sharing
const LEVEL_TEXT = { view: "Can view", manage: "Can view and change" };

function personTags(p) {
  const words = [p.is_self && "You", p.owner && "Owner", isSample(p) ? "Sample data" : p.access === "view" && "View only", p.invited_until && "Invited"];
  return words.filter(Boolean).map((word) => html`<span class="tag">${word}</span>`);
}

const personFace = (p) => html`<span class="avatar" style="--c:${p.color || "var(--accent)"}" aria-hidden="true">${initials(p.name)}</span>`;

/** Someone in a list: who, a line of facts, and what can be done. */
const personRow = (p, tags, facts, control) => html`<div class="set-row person-row">${personFace(p)}
  <div class="set-label"><div class="set-title"><span class="person-name" title="${p.name}">${p.name}</span>${tags}</div>
    <div class="set-hint facts">${facts.filter(Boolean).map((f) => html`<span>${f}</span>`)}</div></div>
  ${control ? html`<div class="set-control">${control}</div>` : ""}</div>`;

// How removing this install treats its data. The desktop apps ask; elsewhere the data folder stays until it's deleted.
function uninstallHint() {
  const shell = document.documentElement.dataset.shell;
  if (shell === "mac") return "To uninstall: Syntropy Health → Uninstall Syntropy Health… in the menu bar. It asks whether to delete the data too.";
  if (shell === "windows") return "To uninstall: Windows Settings → Apps. It asks whether to delete the data too.";
  return html`Uninstalling leaves the data folder until you delete it.<a href="https://health.syntropylabs.io/server/#uninstall" target="_blank" rel="noopener">How to uninstall</a>`;
}

// What each access-log entry was, in words (the log keeps a short code for each: "sync.completed").
const AUDIT_ACTIONS = {
  "setup.completed": "Finished setting up", "account.created": "Account created", "account.role": "Role changed",
  "auth.login": "Signed in", "auth.login_failed": "Sign-in refused", "auth.password_changed": "Password changed",
  "auth.password_reset": "Password reset", "auth.session_ended": "Signed a browser out", "auth.sessions_ended": "Signed out everywhere else",
  "terms.accepted": "Agreed to the terms", "profile.removed": "Removed someone",
  "access.granted": "Shared access", "access.revoked": "Stopped sharing", "invite.created": "Invitation made",
  "invite.accepted": "Joined by invitation", "connection.created": "Source added", "connection.disconnected": "Source disconnected",
  "connection.removed": "Source removed with its data", "sync.completed": "Source updated", "device.paired": "Phone paired",
  "device.revoked": "Phone unpaired", "labs.entered": "Lab results entered", "labs.report_read": "Lab report read",
  "export.fhir": "Exported a FHIR file", "export.ips": "Exported a patient summary", "export.archive": "Exported everything for one person",
  "export.chat": "Exported a conversation",
  "export.backup": "Made a backup", "backup.restored": "Restored from a backup", "backup.schedule_set": "Scheduled backups changed",
  "backup.schedule_off": "Scheduled backups turned off", "profile.data_deleted": "Deleted all data",
  "network.enabled": "Other devices allowed", "network.disabled": "This computer only", "updates.settings": "Update settings changed",
  "updates.install": "Update installed", "ai.chat": "Asked the AI", "ai.provider_data_acknowledged": "Agreed to an online AI",
  "record.corrected": "Record corrected", "record.correction_removed": "Correction taken back", "record.restored": "Record put back",
  "record.self_reported": "Record added by hand", "records.renormalized": "Records tidied after an update", "document.added": "Document added",
  "screen.paired": "Computer or browser paired", "screen.revoked": "Computer or browser removed", "ai.provider_data_withdrawn": "Took back agreement to an online AI",
  "scans.imported": "Scans added", "scan.moved": "Scan moved to someone else", "scan.marked": "Bookmarked in a scan", "scan.deleted": "Scan deleted",
  "scan.exported": "Downloaded a scan", "scan.ai": "Changed whether AI may see scans",
  "agent.token_created": "AI app access created", "agent.token_revoked": "AI app access revoked",
};
// Who did it, for what has no name of its own here, or no longer has one.
const BY = { user: "", ai: "AI", cli: "Command line", scheduler: "Automatic", system: "Automatic" };
const GONE_BY = { user: "Removed account", device: "Removed device", screen: "Removed device", mcp: "Removed AI app", agent: "AI app" };
function whoDid({ who, actor = "" }) {
  const [kind, ref] = [actor?.split(":")[0] || "", actor?.slice(actor.indexOf(":") + 1) || ""];
  if (who && who !== actor && !(who === ref && /^[0-9a-f-]{12,}$/.test(ref))) return who;
  return BY[actor || ""] ?? GONE_BY[kind] ?? who ?? "";
}

function auditAction(action, actor) {
  if (AUDIT_ACTIONS[action]) return AUDIT_ACTIONS[action];
  if (action?.startsWith("export.csv.")) return "Exported a CSV file";
  if (action?.startsWith("mcp.")) {
    const what = action.slice(4).replace(/^(get|list)_/, "").replaceAll("_", " ");
    return /^ask(:|$)/.test(actor || "") ? `Looked up ${what} to answer a question` : `AI app looked up ${what}`;
  }
  return action;
}

// What an entry's details say, for those whose own names and values are for programs. "" leaves one out.
const AUDIT_DETAILS = {
  ip: (v) => `from ${v}`, role: capitalize, level: (v) => LEVEL_TEXT[v] || v, status: (v) => (v === "partial" ? "in part" : v === "success" ? "" : v),
  version: (v, action) => (action === "updates.install" ? `version ${v}` : ""), encrypted: (v) => (v ? "" : "not encrypted"),
  results: (v) => plural(v, "result"), browsers: (v) => plural(v, "browser"), changed: (v) => plural(v, "record"), removed: (v) => `${plural(v, "record")} removed`,
  held: (v) => `${plural(v, "record")} kept that the source no longer sends`, every_hours: (v) => ({ 24: "every day", 168: "every week" }[v] || `every ${plural(v, "hour")}`),
  keep: (v) => `keeping the last ${v}`, expires_after_days: (v) => `for ${plural(v, "day")}`, enabled: (v) => (v ? "" : "password removed"),
  check: (v) => (v ? "looks for updates" : "doesn't look for updates"), auto: (v) => (v ? "installs them by itself" : "doesn't install them by itself"),
  method: (v) => (v === "ai" ? "by your AI" : "on this computer"), kind: (v) => ({ app: "the app", browser: "a browser" }[v] || v), vendor: (v) => String(v).replace(/^host:/, ""),
  provider: (v) => String(v).replace(/^agent:/, ""), scan: () => "about a scan's picture", studies: (v) => plural(v, "scan"), files: (v) => plural(v, "file"),
  date: (v) => fmtDate(v), on: (v) => (v ? "allowed" : "not allowed"), made: (v) => `made ${fmtDate(v)}`, seconds: (v) => plural(Math.round(v), "second"), tools: (v) => (v.length ? plural(v.length, "lookup") : ""), outcome: (v) => (v === "ok" ? "" : "didn't work"),
  ...Object.fromEntries(["lab", "folder", "file", "model"].map((k) => [k, String])),
  ...Object.fromEntries(["id", "connection", "account", "profile", "record", "trigger", "password", "summary", "type", "text_read", "read_as", "engine", "key", "mode", "to",
    "original_kept", "ms", "chars"].map((k) => [k, () => ""])),
};

/** An access-log entry's details in words, without what goes without saying (that it worked, a count of none). The row's
 * tooltip has them as they were written. */
function auditDetail(detail, action = "") {
  if (!detail) return "";
  let value;
  try { value = JSON.parse(detail); } catch { return detail; }
  if (value === null || typeof value !== "object") return String(value);
  const { name, source, title, person, ...rest } = value;
  const main = String(name || source || title || person || "").replace(/^Imported · /, "");
  const text = (v) => (v === true ? "yes" : v === false ? "no" : typeof v === "object" ? JSON.stringify(v) : String(v));
  // What an AI app asked for has names of its own, and is said as it is.
  const words = ([k, v]) => (v === null || v === "" || v === 0 || (k === "provider" && (main || rest.model)) ? ""
    : (!action.startsWith("mcp.") || ["outcome", "ms", "chars"].includes(k)) && AUDIT_DETAILS[k] ? AUDIT_DETAILS[k](v, action) : `${k.replace(/_/g, " ")}: ${text(v)}`);
  return [main, ...Object.entries(rest).map(words)].filter(Boolean).join(", ");
}

async function renderPeople(body, { redraw }) {
  const owner = isOwner();
  const [{ profiles }, signsIn, adult, { timezones }] = await Promise.all([
    get("/api/profiles", undefined, { fresh: true }),
    owner && appState.status?.account ? get("/api/accounts", undefined, { fresh: true }).then((r) => r.accounts) : [],
    owner ? get("/api/settings", undefined, { fresh: true }).then((r) => r.adult_age) : null,
    get("/api/settings/timezones"),
  ]);
  const me = profiles.find((p) => p.is_self);
  // Someone who signs in is removed from "Who signs in" below, which an owner sees whether or not they've shared anything.
  // The screens of a phone paired for someone else open that person's record, not the account's say over who's here.
  const theirs = (p) => p.access === "manage" && !p.signs_in && !limited();
  const owners = signsIn.filter((a) => a.role === "owner");
  const removable = (a) => !a.is_self || owners.length > 1;
  mount(body, html`
    ${appState.status && !appState.status.auth_required ? html`<div class="banner warn">${icon("shield")}<div class="grow"><p><b>No password is set</b>, so invitations are off. <a href="#/settings/security">Set a password</a></p></div></div>` : ""}
    ${section("Everyone here", profiles.map((p) => personRow(p, personTags(p),
      [isSample(p) ? "Made up" : p.is_self ? "" : capitalize(p.relationship), plural(p.connection_count, "source"), plural(p.record_count, "record")],
      html`${p.access === "manage" ? html`<button class="btn btn-sm" data-action="edit-profile" data-id="${p.id}" aria-label="Edit ${p.name}">Edit</button>` : ""}
        ${isSample(p) ? html`<button class="btn btn-sm" data-action="remove-sample">Remove</button>` : ""}
        ${theirs(p) ? moreButton("person-menu", p.id, p.name) : ""}`)),
      { action: limited() ? "" : html`<button class="btn btn-sm" data-action="add-profile">Add a person</button>`,
        tip: "Each person has their own sources, records and devices. Someone who signs in sees only their own data and what's shared with them. Someone who doesn't, like a child, is looked after by whoever added them." })}
    ${signsIn.length > 1 ? section("Who signs in", signsIn.map((a) => personRow(a, [a.is_self && "You", a.role === "owner" && "Owner"].filter(Boolean).map((word) => html`<span class="tag">${word}</span>`),
      [a.last_login_at ? `Last signed in ${fmtSince(a.last_login_at)}` : "Hasn't signed in since joining"],
      removable(a) ? moreButton("account-menu", a.id, a.name) : "")),
      { tip: "Only owners see this list. It shows names and last sign-ins, never health data. Owners run the server: its settings and backups." }) : ""}
    ${signsIn.length ? section("Children", row("Suggest their own sign-in at age", "",
      html`<select class="input" id="adult-age" aria-label="Age to suggest their own sign-in">${options([16, 17, 18, 19, 20, 21], adult)}</select>`,
      "You're reminded six months before a child you look after turns this age. Nothing changes until you invite them.")) : ""}
    ${me ? section("Your account", html`
      ${row("Who can see your data", owner ? "Nobody, unless you share it." : `Nobody, unless you share it. ${ownerName()} runs this server and can reach its files and backups.`,
        html`<button class="btn btn-sm" data-action="share" data-id="${me.id}">Share…</button>`)}
      ${row("Delete your account and data", html`Permanent. <a href="#/settings/data">Download your data</a> first to keep it.`,
        html`<button class="btn btn-sm btn-danger" data-action="delete-me">Delete…</button>`)}`) : ""}`);
  $("#adult-age", body)?.addEventListener("change", async (e) => {
    const age = Number(e.target.value), saved = keeping(e.target);
    try {
      await put("/api/settings/general", { adult_age: age });
      saved.keep(age);
      if (appState.status) appState.status.adult_age = age;
      toast("Saved");
    } catch (err) { toast(err.message, "bad"); saved.restore(); }
  });

  const profileForm = (p) => {
    p = p || { relationship: profiles.some((x) => x.relationship === "self") ? "other" : "self" };
    return html`
    <div class="field"><label class="label" for="p-name">Name</label><input class="input" id="p-name" value="${p.name || ""}" maxlength="80"></div>
    <div class="field"><label class="label" for="p-rel">Relationship</label><select class="input" id="p-rel">
      ${["self", "partner", "child", "parent", "sibling", "other"].map((r) => html`<option value="${r}" ${p.relationship === r ? "selected" : ""}>${capitalize(r)}</option>`)}</select></div>
    <div class="field"><label class="label" for="p-dob">Date of birth</label><input class="input" id="p-dob" type="date" value="${p.birth_date || ""}"></div>
    ${p.id ? html`<div class="field"><label class="label" for="p-tz">Home time zone${info("Decides which day a reading counts toward when the device doesn't say where it was.", "home time zone")}</label><select class="input" id="p-tz">
      <option value="">Same as this server</option>
      ${options(timezones, p.timezone, zoneName)}</select></div>` : ""}`;
  };
  const openForm = (p) => {
    const m = modal({ title: p ? `Edit ${p.name}` : "Add a person", dirty: true, body: profileForm(p),
      footer: html`<button class="btn" data-cancel>Cancel</button><button class="btn btn-primary" data-save>Save</button>` });
    m.el.querySelector("[data-cancel]").addEventListener("click", m.close);
    m.el.querySelector("[data-save]").addEventListener("click", (e) => busy(e.currentTarget, async () => {
      const data = { name: $("#p-name", m.el).value.trim(), relationship: $("#p-rel", m.el).value, birth_date: $("#p-dob", m.el).value || null };
      const zone = $("#p-tz", m.el);
      if (zone) data.timezone = zone.value || null;
      if (!data.name) return toast("Enter a name", "bad");
      try {
        if (p) await patch(`/api/profiles/${p.id}`, data);
        else { const created = await post("/api/profiles", data); m.close(); await refreshProfiles(); setProfile(created.id); toast(`Added ${created.name}`); return; }
        m.close(); await refreshProfiles(); toast("Saved"); redraw();
      } catch (err) { toast(err.message, "bad"); }
    }));
  };

  const removePerson = async (profileId, name, text) => {
    const go = await confirmRemoval(`Remove ${name}?`, text, { confirmLabel: "Remove and delete their data", danger: true });
    if (!go) return;
    // Years of records can take minutes to delete. Their row says so meanwhile.
    const row = body.querySelector(`.person-row:has([data-id="${CSS.escape(profileId)}"])`), hint = row?.querySelector(".set-hint"), said = hint && [...hint.childNodes];
    if (row) { row.inert = true; mount(hint, html`<span class="row" style="gap:7px"><span class="spinner"></span>Removing…</span>`); }
    try { await api(`/api/profiles/${profileId}`, { method: "DELETE", body: go.password ? go : undefined }); await refreshProfiles(); toast(`Removed ${name}`); redraw(); }
    catch (err) { if (row) { row.inert = false; hint.replaceChildren(...said); } whyNot("Not removed", err); }
  };

  return onAction(body, {
    "add-profile": () => openForm(null),
    "edit-profile": ({ id }) => openForm(profiles.find((p) => p.id === id)),
    share: ({ id }) => openSharing(profiles.find((p) => p.id === id), redraw),
    "remove-sample": (_, button) => removeSample(button, async () => { await refreshProfiles(); redraw(); }),
    "person-menu": ({ id }, button) => {
      const p = profiles.find((x) => x.id === id);
      dropdown(button, [
        { label: p.invited_until ? "Invitation…" : "Invite…", icon: "ticket", run: () => openInvite(p, redraw) },
        ...(p.is_self ? [] : [{ label: "Who can see their data…", icon: "users", run: () => openSharing(p, redraw) }]),
        "-",
        { label: "Remove…", icon: "trash", danger: true, run: () => removePerson(p.id, p.name,
          "Their sources, records, wearable data, journal and devices are permanently deleted. Backups already made still contain them.") },
      ]);
    },
    "account-menu": ({ id }, button) => {
      const a = signsIn.find((x) => x.id === id);
      dropdown(button, [
        a.role !== "owner" && { label: "Make owner…", icon: "key", run: () => openRoleChange(a, "owner", redraw) },
        a.role === "owner" && owners.length > 1 && { label: a.is_self ? "Stop being an owner…" : "Remove as owner…", icon: "key", run: () => openRoleChange(a, "member", redraw) },
        !a.is_self && a.role !== "owner" && "-",
        !a.is_self && { label: "Remove…", icon: "trash", danger: true, run: () => removePerson(a.profile_id, a.name,
          `${a.name} is signed out everywhere, and their sources, records, wearable data and devices are permanently deleted. Backups already made still contain them.`) },
      ].filter(Boolean));
    },
    "delete-me": () => openDeleteAccount(me),
  });
}

function passwordField(id) {
  return appState.status?.auth_required ? html`<div class="field" style="margin-top:12px"><label class="label" for="${id}">Your password</label>
    <input class="input" id="${id}" type="password" autocomplete="current-password" required></div>` : "";
}

/** Who runs the server: everything an owner can do, handed over with the owner's own password. */
function openRoleChange(a, role, redraw) {
  const promoting = role === "owner";
  const m = modal({ title: promoting ? `Make ${a.name} an owner` : a.is_self ? "Stop being an owner" : `Remove ${a.name} as owner`, body: html`
    <p>${promoting ? html`${a.name} will be able to change every server setting, download a backup holding everyone's records, and see who signs in.`
      : a.is_self ? "You'll keep your own data and what's shared with you, but stop running the server's settings and backups."
      : `${a.name} keeps their own data and what's shared with them, but stops running the server's settings and backups.`}</p>
    ${promoting ? html`<label class="checkbox small" style="margin-top:12px"><input type="checkbox" id="role-step-down">
      <span>I'm handing the server over: stop being an owner myself.</span></label>` : ""}
    ${passwordField("role-pass")}`,
    footer: html`<button class="btn" data-cancel>Cancel</button><button class="btn btn-primary" data-save>${promoting ? "Make owner" : "Confirm"}</button>` });
  m.el.querySelector("[data-cancel]").addEventListener("click", m.close);
  m.el.querySelector("[data-save]").addEventListener("click", (e) => busy(e.currentTarget, async () => {
    const stepDown = !!$("#role-step-down", m.el)?.checked;
    try {
      await put(`/api/accounts/${a.id}/role`, { role, step_down: stepDown, password: $("#role-pass", m.el)?.value });
      m.close();
      if (a.is_self || stepDown) startAgain();     // what this person may see and change has just changed
      else { toast("Saved"); redraw(); }
    } catch (err) { toast(err.message, "bad"); }
  }));
}

/** Leaving: only with their own password, and not by accident. */
function openDeleteAccount(me) {
  const m = modal({ title: "Delete your account and data?", body: html`
    <p>Your sources, records, wearable data, conversations and devices are permanently deleted, and you're signed out everywhere. People only you look after pass to the server's owner.</p>
    <p class="small muted" style="margin-top:8px"><a href="#/settings/data">Download your data</a> first to keep it. Backups already made still contain it.</p>
    ${passwordField("del-pass")}`,
    footer: html`<button class="btn" data-cancel>Cancel</button><button class="btn btn-danger" data-save>Delete ${me.name}'s account and data</button>` });
  m.el.querySelector("[data-cancel]").addEventListener("click", m.close);
  m.el.querySelector("[data-save]").addEventListener("click", (e) => busy(e.currentTarget, async () => {
    try {
      await post("/api/accounts/me/delete", { password: $("#del-pass", m.el)?.value });
      try { localStorage.removeItem("syntropy-account"); localStorage.removeItem("syntropy-profile"); } catch {}
      history.replaceState(null, "", "#/");
      startAgain();
    } catch (err) {
      if (err.status === 409) m.close();      // not for now, whatever's typed here
      whyNot("Not deleted", err);
    }
  }, "Deleting…"));
}

/** Who else can see a person, and how much: none, view, or view and change. */
async function openSharing(p, redraw) {
  const m = modal({ title: p.is_self ? "Share your data" : `Who can see ${p.name}`, body: loading(2),
    footer: html`<button class="btn btn-primary" data-done>Done</button>`, onClose: () => { if (changed) redraw(); } });
  m.el.querySelector("[data-done]").addEventListener("click", m.close);
  let sharing, changed = false;
  const draw = () => {
    const level = (id) => sharing.access.find((a) => a.account_id === id)?.level || "";
    const whose = p.is_self ? "your" : `${p.name}'s`;
    m.setBody(sharing.accounts.length ? html`
      <p class="small muted" style="margin-bottom:14px"><b>View</b>: read ${whose} data and ask about it. <b>Change</b>: also add sources, pair a phone and edit records${p.is_self ? "" : ", share it and delete it"}.${info(`Lowering or ending someone's access stops any phone they paired for ${p.is_self ? "you" : p.name}, and ends their AI conversations about ${p.is_self ? "you" : p.name}.`, "changing access")}</p>
      <div class="set-list share-list">${sharing.accounts.map((a) => html`<div class="set-row person-row">${personFace(a)}<b class="set-label truncate">${a.name}</b>
        <div class="segmented" role="group" aria-label="${a.name}'s access">${[["", "None"], ["view", "View"], ["manage", "Change"]].map(([k, label]) => html`
          <button class="${level(a.account_id) === k ? "active" : ""}" data-account="${a.account_id}" data-level="${k}" aria-pressed="${level(a.account_id) === k}">${label}</button>`)}</div></div>`)}</div>`
      : html`<p class="muted">No one else signs in here yet. Invite someone from People first.</p>`);
  };
  try { sharing = await get(`/api/profiles/${p.id}/access`, undefined, { fresh: true }); draw(); }
  catch (err) { m.setBody(html`<p class="muted">${err.message}</p>`); return; }
  m.body.addEventListener("click", async (e) => {
    const b = e.target.closest("[data-account]");
    if (!b) return;
    const had = sharing.access.find((a) => a.account_id === b.dataset.account)?.level || "";
    const order = ["", "view", "manage"];
    const password = order.indexOf(b.dataset.level) > order.indexOf(had)
      ? await askPassword(p.is_self ? "Share your data" : `Who can see ${p.name}`, PHONE_ASKS) : undefined;
    if (password === null) return;
    const row = b.closest(".person-row");
    row.inert = true;
    row.classList.add("refreshing");
    try {
      sharing = await put(`/api/profiles/${p.id}/access`, { account_id: b.dataset.account, level: b.dataset.level || null, password });
      changed = true;
      draw();
      const who = sharing.accounts.find((a) => a.account_id === b.dataset.account)?.name;
      toast(b.dataset.level ? `${who}: ${LEVEL_TEXT[b.dataset.level].toLowerCase()}` : `${who} can no longer see ${p.is_self ? "your" : `${p.name}'s`} data`);
    } catch (err) { row.inert = false; row.classList.remove("refreshing"); toast(err.message, "bad"); }
  });
}

/** A one-time code (and link) for someone to choose their own password and sign in as themselves. */
async function openScreenPairing() {
  const password = await askPassword("Pair a computer", PHONE_ASKS);
  if (password === null) return;
  const m = modal({ title: "Pair a computer", body: loading(2) });
  let made;
  try { made = await post("/api/screens/pairing-code", { password }); } catch (err) { m.close(); toast(err.message, "bad"); return; }
  const local = !made.on_network;      // the network door is shut: no address another computer can use
  m.setBody(html`<div class="stack">
    ${local ? html`<div class="banner warn"><div class="grow">Other computers can't reach this one yet. Turn on <b>Let your phone and other
      devices connect</b> above first.</div></div>` : ""}
    <ol class="small" style="margin:0;padding-left:18px;line-height:1.8">
      <li>On the other computer, open the Syntropy Health app and choose <b>Join your household's Syntropy Health</b>.</li>
      <li>Address: <code>${made.server_url}</code></li>
      <li>Code:</li></ol>
    <div class="code-box">${made.code}</div>
    ${made.browsers && !local ? html`<p class="small muted">Or in a browser there: open <code>${made.server_url}</code>, accept the security warning, and type the code.</p>` : ""}
    <p class="small muted" style="text-align:center">Expires in 10 minutes and works once.</p></div>`);
}

async function openInvite(p, redraw) {
  const m = modal({ title: `Invite ${p.name}`, body: "", footer: html`<button class="btn" data-close-invite>Close</button>`, onClose: () => { if (changed) redraw(); } });
  let changed = false;       // the person's row says they're invited, however this is closed
  m.el.querySelector("[data-close-invite]").addEventListener("click", m.close);
  const intro = () => html`
    <p style="margin-bottom:10px">${p.name} chooses their own password and signs in as themselves.</p>
    <div class="banner info">${icon("users")}<div class="grow"><p><b>Once ${p.name} joins, their data is theirs.</b> You'll see it only if they
      share it. Phones you paired for them need pairing again, and your AI conversations about them are deleted.
      ${p.relationship === "child" ? html`For a young child, you may prefer to keep looking after them without an invitation.` : ""}</p></div></div>`;
  const show = (inv) => {
    // Other devices come in through the app, which checks the server's key (carried by the link and the QR code). A browser
    // here can join with the code at this computer's own address.
    const local = /^https?:\/\/(localhost|127\.0\.0\.1)(:|\/|$)/;
    const reachable = Boolean(inv.on_network);
    const here = local.test(location.origin) ? `${location.origin}/#/join/${inv.code}` : "";
    const qr = reachable && typeof inv.qr === "string" && inv.qr.startsWith("<svg") ? raw(inv.qr) : "";
    m.setBody(html`${intro()}
      <div class="code-box">${inv.code}</div>
      ${reachable ? html`<div class="field"><div class="label">On ${p.name}'s phone</div>
        ${qr ? html`<div class="pair-qr">${qr}</div>` : ""}
        <div class="hint">Scan with the camera, or in the app: <b>Settings</b> → <b>Connect to my server</b> → <b>Scan code</b>.
          Or type <code>${inv.server_url}</code> and the code.</div></div>
      <div class="field"><div class="label">Or send them the app's link</div>
        <div class="row"><code class="grow truncate">${inv.link}</code><button class="btn btn-sm" data-copy="${inv.link}">Copy</button></div></div>`
      : html`<div class="banner info small"><div class="grow">To join from a phone, first turn on <b>Let your phone and other devices connect</b>
          in Settings → Security, then make a new code.</div></div>`}
      ${here ? html`<div class="field"><div class="label">Or on this computer</div>
        <div class="row"><code class="grow truncate">${here}</code><button class="btn btn-sm" data-copy="${here}">Copy</button></div></div>` : ""}
      <div class="hint">Works once, until ${fmtDateTime(inv.expires_at)}. Give it only to ${p.name}.</div>
      <div class="row" style="margin-top:14px;gap:8px"><button class="btn btn-sm" data-new>New code</button>
        <button class="btn btn-sm btn-ghost btn-danger" data-cancel-invite>Cancel invitation</button></div>`);
  };
  const make = async (button) => {
    const password = await askPassword(`Invite ${p.name}`, PHONE_ASKS);
    if (password === null) return;
    try { show(await busy(button, () => post(`/api/profiles/${p.id}/invite`, { password }))); changed = true; } catch (err) { toast(err.message, "bad"); }
  };
  if (p.invited_until) {
    m.setBody(html`${intro()}<p class="muted" style="margin:14px 0">An invitation is waiting until ${fmtDateTime(p.invited_until)}. A new code replaces it.</p>
      <div class="row" style="gap:8px"><button class="btn btn-primary btn-sm" data-new>New code</button>
        <button class="btn btn-sm btn-ghost btn-danger" data-cancel-invite>Cancel invitation</button></div>`);
  } else {
    m.setBody(html`${intro()}<div class="row" style="margin-top:14px"><button class="btn btn-primary" data-new>Create invitation</button></div>`);
  }
  m.body.addEventListener("click", async (e) => {
    const wanted = e.target.closest("[data-new]");
    if (wanted) return make(wanted);
    const copy = e.target.closest("[data-copy]");
    if (copy) return copyText(copy.dataset.copy);
    const cancel = e.target.closest("[data-cancel-invite]");
    if (cancel) {
      try { await busy(cancel, () => del(`/api/profiles/${p.id}/invite`)); } catch (err) { toast(err.message, "bad"); return; }
      toast("Invitation cancelled"); changed = true; m.close();
    }
  });
}
