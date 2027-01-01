import { del, get, post } from "../api.js";
import {
  $, EASE_OUT, confirmDialog, debounce, dropdown, emptyState, fmtDate, fmtDateTime, fmtSince, html, icon, info, loading, modal, mount, remount,
  onAction, plural, prefersStill, raw, toast, whyNot, busy, hold,
} from "../ui.js";
import { embedded, setToolbar, state as appState, sayAddress } from "../app.js";
import { sourceMark } from "../brands.js";
import { filesFor, filesHeading, filesList } from "../incoming.js";
import { networkStatus, renderNetworkPanel } from "../network.js";
import { PHONE_ASKS, askPassword } from "../phone-password.js";
import { openDocumentEntry } from "./document-entry.js";
import { cannotPickFiles, openLabEntry } from "./lab-entry.js";
import { clearPrintedLetter, openRecordsRequest } from "./records-request.js";
import { leaveForSignIn } from "../sign-in.js";
import { packFiles } from "../zip-store.js";

const PLATFORM_LABELS = { epic: "Epic MyChart", cerner: "Oracle Health", athena: "athenahealth", healow: "healow", trubridge: "TruBridge", greenway: "Greenway", modmed: "ModMed", nextgen: "NextGen", practicefusion: "Practice Fusion", medhost: "MEDHOST", "smart-health-it": "SMART Health IT", custom: "FHIR server" };
const WEARABLES = [
  ["oura", "Oura", "Sleep, readiness and activity"],
  ["whoop", "WHOOP", "Recovery, strain and sleep"],
  ["google", "Google Health", "Fitbit and Pixel Watch"],
  ["garmin", "Garmin", "Sleep, Body Battery and activities"],
];
const WEARABLE_NAMES = Object.fromEntries(WEARABLES);
const GARMIN_KEYS = "https://connect.garmin.com/app/settings/personalApiToken";
const IPHONE_APP = "https://apps.apple.com/us/app/syntropy-health-export-sync/id6817550646";
// The Add menu's icons in the web app (the iPhone app shows its own symbols).
const ADD_ICONS = { "add:phone": "phone", "add:ehr": "building", "add:file": "upload" };

/** The Android app isn't on Google Play yet. Pairing one stays for whoever has it: a developer, or the app itself. */
const androidAppHere = () => appState.status?.developer_mode || /SyntropyAndroid\//.test(navigator.userAgent);

/** A source's name, without what its row says beside it: "(simulated)", "Imported", or the store a phone's data is from. */
const PHONE_STORE = /^(Apple Health|Health Connect) · /;
const shownName = (c) => (c.mode === "simulated" ? c.display_name.replace(/\s*\(simulated\)$/i, "")
  : c.provider === "manual" ? "Added by you"         // results typed in, documents and scans
  : c.kind === "import" ? c.display_name.replace(/^Imported · /, "")
  : c.kind === "device" ? c.display_name.replace(PHONE_STORE, "") : c.display_name.replace(" · ", ", "));

/** Its maker's mark, or what it is. A health system has its first letter: hospitals' logos aren't ours to show. */
function markOf(c) {
  const brand = c.kind === "wearable" ? c.provider
    : c.kind === "device" ? { android: "android", "healthkit-export": "" }[c.metadata?.platform] ?? "apple"
    : c.provider === "apple_health_export" ? "apple" : "";
  const iconName = { wearable: "watch", device: "phone" }[c.kind] || (c.kind === "import" ? (c.provider === "manual" ? "user" : "records") : "");
  return sourceMark({ brand, iconName, name: shownName(c) });
}

const signsIn = (c) => c.kind === "ehr" || (c.kind === "wearable" && c.mode === "live");

/** What needs doing before anything new can come in from a source: these go first on the page. */
const needsFixing = (c) => !c.access_ended && ["needs_reauth", "error"].includes(c.status);

/** When something will happen: a time if that's within the day, otherwise the date too. */
const soon = (at) => (at * 1000 - Date.now() < 86400000 ? `at ${new Date(at * 1000).toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" })}` : `on ${fmtDateTime(at)}`);

/**
 * How a source is, in words. `when` is the quiet line of one that's fine; `problem` is said plainly beside the way to fix it,
 * and `note` adds what's worth knowing without anything to do.
 */
function stateOf(c, devices) {
  const paired = devices.length > 0;
  const seen = c.kind === "device" ? (c.last_sync_at || devices.map((d) => d.last_seen_at).filter(Boolean).sort().pop()) : c.last_sync_at;
  const updated = seen ? `Updated ${fmtSince(seen)}` : "Nothing sent yet";
  if (c.syncing) return { busy: "Updating" };
  if (c.kind === "device") {
    const history = paired && c.metadata?.history && !c.metadata.history.complete && historyState(c);
    return history || (paired ? { when: updated } : { when: "Not paired", off: true });
  }
  // A one-time import (healow keeps no connection): nothing's wrong, signing in again brings in what's new. Unless its
  // access ran out partway through: then signing in again finishes the job. Access that ended early (needs_reauth) says nothing
  // about what had come in by then.
  if (c.access_ended && c.last_sync_status === "partial") return { problem: "Access ran out before everything came in. Sign in again to finish." };
  if (c.access_ended && c.last_sync_status === "error" && c.status !== "needs_reauth") return { problem: "The last import didn't work. Sign in again to try it again.", bad: true };
  if (c.access_ended) return { when: seen ? `Imported ${fmtSince(seen)}` : "Imported" };
  if (c.kind === "import") return { when: c.provider === "manual" ? "" : `Added ${fmtDate(c.created_at)}` };
  if (c.status === "needs_reauth") {
    return { problem: c.credentials_unreadable ? "Its saved sign-in can't be read, because the encryption key changed. Put the original key back, or sign in again."
      : c.last_error || "Sign in again to keep it up to date." };
  }
  if (c.status === "error") return { problem: c.last_error || "The last update didn't work.", bad: true };
  if (c.status === "disconnected") return { when: "Disconnected", off: true };
  // A blip: it's trying again by itself, so there's nothing to do about it.
  if (c.last_sync_status === "error" && c.next_retry_at) return { when: updated, note: `The last update didn't work. Trying again ${soon(c.next_retry_at)}.`, title: c.last_error || "" };
  if (c.last_sync_status === "partial") {
    const notes = c.last_run?.stats?.warnings || [];
    const going = notes.length && notes.every((n) => n.includes("still downloading"));
    const why = (c.last_warnings?.length ? c.last_warnings : notes).join(" ")
      || (c.kind === "wearable" ? "Some kinds of data were refused. They're tried again at each update." : "Some kinds of record couldn't be fetched.");
    return { when: going ? "Still downloading" : updated, note: why };
  }
  return { when: updated };
}

/** A phone still sending Health's history (the phone apps report it): moving right now, or waiting for the app. */
function historyState(c) {
  const android = c.metadata?.platform === "android";
  const h = c.metadata.history;
  const lastActive = Math.max(h.updated_at || 0, c.last_sync_at || 0);
  if (Date.now() / 1000 - lastActive < 180) {
    return { busy: `Sending its history${h.types_total ? `, ${h.types_done || 0} of ${h.types_total} kinds` : ""}` };
  }
  return { when: `Updated ${fmtSince(lastActive)}`, note: android ? "Some of its history hasn't come in. Open Syntropy Health on the phone and keep it open to finish."
    : "Some of its history hasn't come in. Open Syntropy Health on the iPhone and keep it open to finish: Health can only be read while it's unlocked." };
}

/** Whether a source has brought in all it has, as far as anyone can tell from here. */
const upToDate = (c, devices) => {
  const s = stateOf(c, devices);
  if (c.kind === "import" || (c.access_ended && !s.problem) || s.off) return true;
  return !s.problem && !s.note && !s.busy && c.last_sync_at && Date.now() / 1000 - c.last_sync_at < 2 * 86400;
};

/** Where a source's data comes from, where its name doesn't say. */
function origin(c) {
  if (c.kind === "ehr") return PLATFORM_LABELS[c.provider] || c.provider.toUpperCase();
  if (c.kind === "device") return c.metadata?.platform === "healthkit-export" ? "HealthKit export" : PHONE_STORE.exec(c.display_name)?.[1] || "";
  return "";
}

/** "1 procedure, 4 care plans": the kinds of records come named as a page's title would name them, in the plural. */
const NOT_BY_S = { allergies: ["allergy", "allergies"], care_team: ["care team member"], coverage: ["insurance plan"] };
const counted = ({ category, count, label }) => {
  const [one, many] = NOT_BY_S[category] || [label.toLowerCase().replace(/s$/, "")];
  return plural(count, one, many);
};

const MODE_TAGS = { simulated: "Simulated", sandbox: "Sandbox" };

/**
 * One source as a row: its name and what it brought in, how fresh that is, and the one everyday action. Everything else is
 * in its menu. A source with a problem says what's wrong, with the button that fixes it.
 */
function sourceRow(c, devices = []) {
  const s = stateOf(c, devices);
  const paired = devices.length > 0;
  const live = c.status !== "disconnected";
  const ended = c.kind === "ehr" && c.access_ended;
  const count = c.kind === "ehr" || (c.kind === "import" && c.record_count) ? plural(c.record_count || 0, "record") : plural(c.sample_count || 0, "reading");
  const kept = Object.values(c.last_run?.stats?.held || {}).reduce((a, b) => a + b, 0);
  // Only worth mentioning when access will run out.
  const until = c.kind === "ehr" && !ended && c.token_expires_at && live && !c.has_refresh_token
    && `Signed in until ${(c.token_expires_at * 1000 - Date.now() < 86400000 ? fmtDateTime : fmtDate)(c.token_expires_at)}`;
  const canSync = ["ehr", "wearable"].includes(c.kind) && live && !ended && !s.problem;
  const notes = [s.note && html`<span title="${s.title || ""}">${s.note}</span>`, until && html`<span>${until}</span>`,
    kept ? html`<span title="The last update didn't return these. They stay until it's clear the source really removed them.">${plural(kept, "record")} missing from the last update, kept</span>` : "",
    c.removed_count ? html`<button class="link-btn" data-action="removed" data-id="${c.id}">${c.removed_count.toLocaleString()} removed by the source</button>` : ""].filter(Boolean);
  const failing = signsIn(c) && !ended && s.bad;       // it can sign in, so trying again comes first; Reconnect is in the menu
  const action = failing ? html`<button class="btn btn-sm btn-primary" data-action="sync" data-id="${c.id}">Try again</button>`
    : signsIn(c) && !ended && (s.problem || !live) ? html`<button class="btn btn-sm ${s.problem ? "btn-primary" : ""}" data-action="reconnect" data-id="${c.id}">Reconnect</button>`
    : ended ? html`<button class="btn btn-sm ${s.problem ? "btn-primary" : ""}" data-action="reconnect" data-id="${c.id}" title="Sign in again to bring in new records">${s.bad ? "Sign in" : s.problem ? "Finish" : "Update"}</button>`
    : c.kind === "device" && !paired && c.metadata?.platform !== "healthkit-export" ? html`<button class="btn btn-sm" data-action="pair">Pair again</button>`
    : canSync ? html`<button class="btn btn-sm btn-ghost btn-icon src-sync" data-action="sync" data-id="${c.id}" ${c.syncing ? "disabled" : ""} aria-label="Update ${shownName(c)} now" title="Update now">${icon("sync")}</button>` : "";
  return html`<div class="src-row ${s.off ? "is-off" : ""}" id="conn-${c.id}">
    ${markOf(c)}
    <div class="src-main">
      <div class="src-title"><span class="src-name" title="${c.display_name}${c.patient_ref ? `, patient ${c.patient_ref}` : ""}">${shownName(c)}</span>
        ${MODE_TAGS[c.mode] ? html`<span class="tag">${MODE_TAGS[c.mode]}</span>` : ""}</div>
      <div class="src-line">${origin(c) ? html`<span class="src-from">${origin(c)}</span>` : ""}<span>${count}</span>${devices.length > 1 ? html`<span>${devices.length} devices</span>` : ""}</div>
      ${s.problem ? html`<p class="src-problem ${s.bad ? "bad" : ""}">${s.problem}</p>` : ""}
      ${notes.length ? html`<div class="src-notes">${notes}</div>` : ""}
    </div>
    <div class="src-when">${s.busy ? html`<span class="spinner"></span>${s.busy}` : s.problem ? (c.last_sync_at && !(ended && s.bad) ? `Updated ${fmtSince(c.last_sync_at)}` : "") : s.when}</div>
    <div class="src-actions">${action}
      <button class="btn btn-sm btn-ghost btn-icon" data-action="menu" data-id="${c.id}" aria-haspopup="menu" aria-expanded="false"
        aria-label="More for ${shownName(c)}" title="More">${icon("more")}</button></div>
  </div>`;
}

/** What the "⋯" menu offers for a source. `act` runs one of the page's actions. */
function sourceMenu(c, devices, act) {
  const paired = devices.length > 0;
  const live = c.status !== "disconnected";
  const items = [];
  if (["ehr", "wearable"].includes(c.kind) && live && !c.access_ended && c.status !== "error" && !c.syncing) {
    items.push({ label: "Update now", icon: "sync", run: () => act("sync", { id: c.id }) });
  }
  if (signsIn(c) && c.status === "error") items.push({ label: "Reconnect", icon: "key", run: () => act("reconnect", { id: c.id }) });
  if (c.kind === "ehr") {
    items.push({ label: "View records", icon: "records", href: `#/records?source=${encodeURIComponent(c.display_name)}` });
    items.push({ label: "What came in", icon: "list", run: () => act("details", { id: c.id }) });
    if (c.removed_count) items.push({ label: "Removed by the source", icon: "history", run: () => act("removed", { id: c.id }) });
  }
  if (c.kind === "wearable" && c.mode === "simulated") {
    items.push({ label: `Connect my ${WEARABLE_NAMES[c.provider] || c.provider}`, icon: "watch", run: () => act("wearable", { provider: c.provider, mode: "live" }) });
  }
  if (c.kind === "wearable" && c.mode === "live" && live) {
    items.push({ label: "Bring in older history", icon: "history", run: () => act("history", { id: c.id }) });
  }
  if (c.kind === "device" && paired) items.push({ label: "Unpair", icon: "phone", run: () => act("unpair", { id: c.id, name: shownName(c) }) });
  if (items.length) items.push("-");
  const off = !live && !paired;
  items.push({ label: c.kind === "device" || off || c.kind === "import" ? "Remove…" : "Disconnect or remove…", icon: "trash", danger: true,
               run: () => act("remove", { id: c.id, name: shownName(c), kind: c.kind, off: off ? "1" : "" }) });
  return items;
}

/** Something that could be added: a line in the list beside what's connected, with no mark or status of its own. */
function offer(title, text, { action, data = {}, extra = "" }) {
  const inside = html`<span class="grow"><b>${title}</b><span class="src-offer-text">${text}</span></span>`;
  return html`<li class="src-offer"><button type="button" data-action="${action}" ${data.provider ? html`data-provider="${data.provider}" data-mode="${data.mode}"` : ""}>${inside}${icon("plus")}</button>${extra}</li>`;
}

function offers(wear) {
  const connected = (provider) => wear.some((c) => c.provider === provider && c.status !== "disconnected");
  const wearables = WEARABLES.filter(([provider]) => !connected(provider));
  return html`<section class="src-add" id="src-add">
    <h2 tabindex="-1">Add a source</h2>
    <ul>${offer("Connect a health system", "MyChart and other patient portals", { action: "add-ehr" })}</ul>
    <h3>Phones & watches</h3>
    <ul>${offer("Pair iPhone", "Apple Health, through the iPhone app", { action: "pair",
      extra: embedded ? "" : html`<a class="link-btn src-offer-more" href="${IPHONE_APP}" target="_blank" rel="noopener">Get the iPhone app</a>` })}
      ${androidAppHere() ? offer("Pair Android phone", "Health Connect, through the Android app", { action: "pair" }) : ""}</ul>
    ${wearables.length ? html`<h3>Wearables${info("These update from their own cloud every few hours. Signing in to Oura or WHOOP passes through Syntropy Labs' sign-in relay, which keeps nothing; Garmin connects with a key of your own.", "wearables")}</h3>
    <ul>${wearables.map(([provider, label, blurb]) => offer(label, blurb, { action: "wearable", data: { provider, mode: "live" },
      extra: appState.status?.developer_mode && !wear.some((c) => c.provider === provider && c.mode === "simulated")
        ? html`<button type="button" class="link-btn src-offer-more" data-action="wearable" data-provider="${provider}" data-mode="simulated">Try simulated data</button>` : "" }))}</ul>` : ""}
  </section>`;
}

// ------------------------------------------------------------------ add health system
/** Where it is, and what sets it apart from another of the same name. */
const institutionPlace = (inst) => [inst.location, inst.hint].filter(Boolean).join(", ");
const institutionPortal = (inst) => (inst.portal && !/portal|sign-in/i.test(inst.portal) ? inst.portal : inst.platform_label);

function institutionButton(inst) {
  const problem = inst.sign_in_problem;
  const later = !inst.available ? (inst.needs_release_build ? "Not in this copy" : "Can't connect yet")
    : problem ? (problem.stale ? "Sign-in had trouble" : "Sign-in is down") : "";
  return html`<button class="inst ${inst.available ? "" : "unavailable"}" data-action="choose" data-id="${inst.id}">
    <span class="grow"><span class="inst-name">${inst.name}</span>
      ${institutionPlace(inst) ? html`<span class="inst-meta">${institutionPlace(inst)}</span>` : ""}
      ${inst.includes ? html`<span class="inst-meta">Includes ${inst.includes}</span>` : ""}</span>
    <span class="inst-side"><span class="inst-portal">${institutionPortal(inst)}</span>${later ? html`<span class="inst-later">${later}</span>` : ""}</span>${icon("chevronRight")}</button>`;
}

/** "October 3", with the year when it isn't this one. */
function checkDate(value) {
  const d = new Date(`${value}T12:00:00`);
  if (Number.isNaN(d.getTime())) return "";
  return d.toLocaleDateString(undefined, d.getFullYear() === new Date().getFullYear()
    ? { month: "long", day: "numeric" } : { year: "numeric", month: "long", day: "numeric" });
}

// Why a health system's sign-in failed the weekly check (scripts/check_sign_in.py), in the user's words.
function signInProblem(inst) {
  const p = inst.sign_in_problem;
  const name = inst.name;
  const portal = inst.portal || "patient portal";
  const date = checkDate(p.checked || p.since);
  const checked = date ? `when we checked on ${date}` : "when we last checked";
  const what = {
    client_unknown: html`<b>${name} ${p.stale ? "hadn't" : "hasn't"} finished setting up Syntropy Health${p.stale ? "" : " yet"}.</b> Its ${portal} didn't recognize it ${checked}. This usually sorts itself out within days.`,
    unreachable: html`<b>${name}'s connection server wasn't responding</b> ${checked}.`,
    rejected: html`<b>${name} was turning down connections</b> ${checked}.`,
  }[p.status] || html`<b>${name}'s sign-in page wasn't working</b> ${checked}.`;
  return html`<div class="banner ${p.stale ? "" : "warn"}">${icon("alert")}<div class="grow"><p>${what}${p.stale ? " It may have been fixed since, so it's worth trying." : ""}</p>
    ${p.instead.length ? html`<p>Try ${p.instead.map((alt, i) => html`${i ? " or " : ""}<button class="link-btn" data-action="choose" data-id="${alt.id}">${alt.name}</button>`)} instead: it's working.</p>` : ""}</div></div>`;
}

function modeExplainer(inst) {
  if (!inst.available && inst.needs_release_build) {
    return html`<div class="banner warn">${icon("alert")}<div class="grow"><p><b>Not available in this build.</b> It was made from the source code, so it can't use Syntropy Labs' registration with ${inst.platform_label}. Use the apps from
      <a href="https://health.syntropylabs.io/setup/" target="_blank" rel="noopener">health.syntropylabs.io</a>, or add your own client ID in Settings → Developer.</p></div></div>`;
  }
  if (!inst.available) {
    return html`<div class="banner warn">${icon("alert")}<div class="grow"><p><b>Not available yet.</b> Syntropy Health isn't registered with ${inst.platform_label} yet.
      You can still import a file downloaded from its ${inst.portal || "patient portal"}, or ask for your records by letter.</p></div></div>`;
  }
  if (inst.mode === "simulated") {
    return html`<div class="banner warn">${icon("alert")}<div class="grow"><p><b>Simulated sign-in.</b> This goes to the built-in simulator, not ${inst.name}'s real ${inst.portal || "portal"}.
      Sign in as a test patient with the password <code>syntropy</code>.</p></div></div>`;
  }
  if (inst.mode === "sandbox") {
    return html`<div class="banner info">${icon("shield")}<div class="grow"><p><b>${inst.platform_label} developer sandbox.</b> Test patients only.</p>
      ${inst.sandbox_hint ? html`<p>${inst.sandbox_hint}</p>` : ""}</div></div>`;
  }
  return html`<ul class="dir-facts">
    <li>${icon("lock")}<span>You sign in on their own ${inst.portal || "patient portal"} page. Syntropy Health never sees your password.</span></li>
    <li>${icon("shieldCheck")}<span>Read-only access to your records.${info("Demographics, conditions, medications, allergies, lab results, vitals, immunizations, visits, procedures, clinical notes, imaging reports, care team, care plans, devices and insurance.", "what gets shared")}</span></li>
    ${inst.one_time ? html`<li>${icon("sync")}<span>${inst.portal || inst.platform_label} doesn't let apps stay connected. To update later, sign in again from Sources.</span></li>` : ""}</ul>`;
}

const PAGE = 30;

/** "20,000+" for a long list: how many, without pretending to count them. */
const roughly = (n) => (n >= 1000 ? `${(Math.floor(n / 1000) * 1000).toLocaleString()}+` : n.toLocaleString());

const STATE_LABELS = { AL: "Alabama", AK: "Alaska", AZ: "Arizona", AR: "Arkansas", CA: "California", CO: "Colorado", CT: "Connecticut", DE: "Delaware", DC: "District of Columbia", FL: "Florida", GA: "Georgia", HI: "Hawaii", ID: "Idaho", IL: "Illinois", IN: "Indiana", IA: "Iowa", KS: "Kansas", KY: "Kentucky", LA: "Louisiana", ME: "Maine", MD: "Maryland", MA: "Massachusetts", MI: "Michigan", MN: "Minnesota", MS: "Mississippi", MO: "Missouri", MT: "Montana", NE: "Nebraska", NV: "Nevada", NH: "New Hampshire", NJ: "New Jersey", NM: "New Mexico", NY: "New York", NC: "North Carolina", ND: "North Dakota", OH: "Ohio", OK: "Oklahoma", OR: "Oregon", PA: "Pennsylvania", PR: "Puerto Rico", RI: "Rhode Island", SC: "South Carolina", SD: "South Dakota", TN: "Tennessee", TX: "Texas", UT: "Utah", VT: "Vermont", VA: "Virginia", WA: "Washington", WV: "West Virginia", WI: "Wisconsin", WY: "Wyoming" };

/**
 * One window, the same size from the moment it opens to the last step: the search is there at once, and only what's in the
 * list changes. A step (one health system, a letter, a server's address) takes the window over, and Back is the list as it was.
 */
async function openAddHealthSystem(profileId) {
  let featured = { results: [], total: 0, athena: null, problem: null };
  const byId = new Map();
  let shown = [], found = null;                // found: the last answer to a search, null for the popular ones
  let query = { q: "", state: "" };
  const list = (again = false) => html`<div class="dir ${again ? "dir-step" : ""}">
    <div class="search dir-search">${icon("search")}<input class="input" id="dir-q" maxlength="200" aria-label="Search by hospital, clinic, portal or town" placeholder="Hospital, clinic or town" value="${query.q}" autocomplete="off" spellcheck="false" autofocus></div>
    <div class="sr-only" id="dir-said" role="status"></div>
    <div class="dir-bar"><h3 class="inst-head" id="dir-count"></h3><div id="dir-narrow"></div></div>
    <div class="dir-list" id="dir-results"></div>
    <div class="dir-foot"><span>Not listed?</span><button class="link-btn" data-action="import">Import a file</button>
      <button class="link-btn" data-action="records">Request by letter</button><button class="link-btn" data-action="custom">FHIR address</button></div>
  </div>`;
  let open = true;                             // closed, or someone else chosen, while a sign-in was prepared: nobody is sent to it
  const m = modal({ title: "Connect a health system", body: list(), onClose: () => { open = false; clearPrintedLetter(); } });
  m.el.classList.add("dir-modal");

  const part = (id) => m.body.querySelector(`#${id}`);
  // The count over the list is drawn again with every answer, and someone whose screen reader is in the box or
  // on the list of states never comes across it. What it says is repeated in a status that stays where it is, so it's
  // read out without moving them.
  const say = (words) => { part("dir-said").textContent = words; };
  const showPopular = () => {
    found = null;
    shown = [...featured.results, ...(featured.athena?.available && !featured.results.some((i) => i.id === featured.athena.id) ? [featured.athena] : [])];
    say("");
    mount(part("dir-narrow"), "");
    part("dir-count").textContent = shown.length ? "Popular" : "";
    mount(part("dir-results"), html`${featured.problem ? html`<div class="banner warn">${icon("alert")}<div class="grow"><p>${featured.problem}</p></div></div>` : ""}
      ${shown.length ? html`<div class="inst-list">${shown.map(institutionButton)}</div>`
        : featured.total ? html`<p class="dir-prompt">${roughly(featured.total)} hospitals and clinics</p>` : ""}`);
  };
  const showResults = (res) => {
    res.results.forEach((i) => byId.set(i.id, i));
    found = res;
    shown = res.results;
    const label = [`${res.total.toLocaleString()} match${res.total === 1 ? "" : "es"}`, res.corrected ? ` for “${res.corrected}”` : "",
      res.no_state ? `, ${res.no_state.toLocaleString()} with no state listed` : ""].join("");
    const states = Object.keys(res.states || {}).filter((code) => STATE_LABELS[code]);
    part("dir-count").textContent = res.total ? label : "";
    mount(part("dir-narrow"), states.length > 1 ? html`<select class="input dir-state" id="dir-state" aria-label="Narrow by state"><option value="">All states</option>
        ${states.map((code) => html`<option value="${code}" ${code === query.state ? "selected" : ""}>${STATE_LABELS[code]} (${res.states[code].toLocaleString()})</option>`)}</select>` : "");
    mount(part("dir-results"), res.total ? html`<div class="inst-list" id="dir-grid">${shown.map(institutionButton)}</div>
      ${res.total > shown.length ? html`<div class="dir-more"><button class="btn" data-action="show-more" data-total="${res.total}">Show more</button></div>` : ""}`
      : emptyState(`No matches for “${query.q}”`, "Try the name on your bill, or your town."));
    say(res.total ? `${label}.` : `No matches for “${query.q}”.`);
  };
  const facility = () => query.q;
  let searchSeq = 0;
  const run = async () => {
    const q = part("dir-q")?.value.trim();
    if (q === undefined) return;       // a step has the window
    const seq = ++searchSeq;
    if (!q) { query = { q: "", state: "" }; return showPopular(); }
    if (q !== query.q) query = { q, state: "" };
    const { state } = query;
    let res;
    try { res = await get("/api/directory", { q, limit: PAGE, ...(state ? { state } : {}) }); }
    catch (err) { if (seq === searchSeq) toast(err.message, "bad"); return; }
    if (seq !== searchSeq || !part("dir-q")) return;     // the search changed while this one was answering
    showResults({ ...res, q, state });
    part("dir-results").scrollTop = 0;
  };
  const typed = debounce(run, 200);
  m.body.addEventListener("input", (ev) => { if (ev.target.id === "dir-q") typed(); });
  m.body.addEventListener("change", (ev) => {
    if (ev.target.id === "dir-state") { query.state = ev.target.value; run(); }
  });

  let wasAt = 0;
  /** The list as it is, for Back: how far down, and what's in the box even if its answer hasn't come. */
  const leaveList = () => {
    if (!part("dir-q")) return;       // already on a step
    wasAt = part("dir-results").scrollTop;
    searchSeq++;
    const q = part("dir-q").value.trim();
    if (q !== query.q) query = { q, state: "" };
    if (found && (found.q !== query.q || found.state !== query.state)) found = null;
  };
  onAction(m.el, {
    choose: async ({ id }) => {
      leaveList();
      if (!byId.has(id)) byId.set(id, await get(`/api/directory/${encodeURIComponent(id)}`));
      confirmInstitution(m, byId.get(id), profileId);
    },
    "show-more": async ({ total }, btn) => {
      const seq = searchSeq;
      const letGo = hold(btn);
      let res;
      try { res = await get("/api/directory", { q: query.q, limit: PAGE, offset: shown.length, ...(query.state ? { state: query.state } : {}) }); }
      catch (err) { letGo(); toast(err.message, "bad"); return; }
      if (seq !== searchSeq || !part("dir-grid")) return;
      res.results.forEach((i) => byId.set(i.id, i));
      shown = [...shown, ...res.results];
      found = { ...found, results: shown };
      part("dir-grid").insertAdjacentHTML("beforeend", res.results.map((i) => institutionButton(i).value).join(""));
      if (shown.length >= Number(total) || !res.results.length) btn.parentElement.remove();
      else letGo();
    },
    records: ({ name }) => (leaveList(), openRecordsRequest(m, { facility: name ?? facility(), profileId })),
    "print-letter": () => m.letter?.print(),
    "copy-letter": () => m.letter?.copy(),
    custom: () => { leaveList(); customServer(m, profileId); },
    import: () => { m.close(); location.hash = "#/sources?add=import"; },
    back: () => {
      m.setBody(list(true));
      if (found) showResults(found);
      else if (query.q) run();
      else showPopular();
      part("dir-results").scrollTop = wasAt;
      part("dir-q").focus({ preventScroll: true });
    },
    go: async ({ id }, btn) => {
      const letGo = hold(btn, html`<span class="spinner"></span> Preparing secure sign-in…`);
      try {
        const res = await post("/api/connections/ehr", { institution_id: id, profile_id: profileId });
        if (open) leaveForSignIn(res.auth_url, letGo);
      } catch (err) { letGo(); toast(err.message, "bad"); }
    },
    discover: async () => {
      const url = m.body.querySelector("#c-url").value.trim();
      const out = m.body.querySelector("#c-out");
      out.hidden = false;
      out.textContent = "Looking…";
      try { const cfg = await post("/api/connections/discover", { fhir_base_url: url }); out.textContent = JSON.stringify(cfg, null, 2); }
      catch (err) { out.textContent = err.message; }
    },
    "custom-go": async (_, btn) => {
      const url = m.body.querySelector("#c-url").value.trim();
      const cid = m.body.querySelector("#c-client").value.trim();
      const letGo = hold(btn);
      try {
        const res = await post("/api/connections/ehr", { fhir_base_url: url, client_id: cid, profile_id: profileId });
        if (open) leaveForSignIn(res.auth_url, letGo);
      } catch (err) { letGo(); toast(err.message, "bad"); }
    },
  });

  // The list not answering is no reason to hide what doesn't need it: searching again, importing a file, or a letter.
  try { featured = await get("/api/directory/featured"); }
  catch (err) { featured.problem = `The list of health systems couldn't be loaded: ${err.message}`; }
  featured.results.forEach((i) => byId.set(i.id, i));
  if (featured.athena) byId.set(featured.athena.id, featured.athena);
  if (part("dir-q") && !part("dir-q").value.trim()) showPopular();
}

function confirmInstitution(m, inst, profileId) {
  m.setBody(html`
    <div class="dir dir-step">
      <div class="dir-list">
        <h2>${inst.name}</h2>
        <p class="dir-where">${[institutionPortal(inst), institutionPlace(inst)].filter(Boolean).join(", ")}</p>
        ${inst.available && inst.sign_in_problem ? signInProblem(inst) : ""}${modeExplainer(inst)}
        ${inst.mode === "simulated" ? html`<p class="tiny faint">Change how ${inst.platform_label} connects in Settings → Developer.</p>` : ""}
      </div>
      <div class="dir-foot"><button class="btn" data-action="back">Back</button><span class="grow"></span>
        ${!inst.available ? html`<button class="btn" data-action="records" data-name="${inst.name}">Request by letter</button>
              <button class="btn btn-primary" data-action="import">Import a file</button>`
          : inst.sign_in_problem && !inst.sign_in_problem.stale ? html`<button class="btn" data-action="go" data-id="${inst.id}">Try anyway</button>
              <button class="btn" data-action="records" data-name="${inst.name}">Request by letter</button>
              <button class="btn btn-primary" data-action="import">Import a file</button>`
          : html`<button class="btn btn-primary" data-action="go" data-id="${inst.id}">Continue</button>`}</div>
    </div>`);
}

function customServer(m) {
  m.setBody(html`
    <div class="dir dir-step">
      <div class="dir-list stack">
        <div><label class="label" for="c-url">FHIR address (SMART on FHIR, R4)</label><input class="input" id="c-url" placeholder="https://fhir.example.org/r4" autocomplete="off" spellcheck="false"></div>
        <div><label class="label" for="c-client">Client ID</label><input class="input" id="c-client" autocomplete="off" spellcheck="false">
          <p class="hint">Register one there, with the redirect URI <code>${location.origin}/callback</code>.</p></div>
        <pre class="raw" id="c-out" hidden></pre>
      </div>
      <div class="dir-foot"><button class="btn" data-action="back">Back</button><span class="grow"></span>
        <button class="btn" data-action="discover">Test</button><button class="btn btn-primary" data-action="custom-go">Connect</button></div>
    </div>`);
}

/** Garmin has no sign-in page: the person's own Personal API key, for a first connection or when the last one ran out. */
function openGarminKey(profileId, done) {
  const m = modal({
    title: "Connect Garmin",
    body: html`<div class="stack">
      <div><label class="label" for="garmin-key">Personal API key ${info("Garmin Connect makes one under Settings, Personal API Key. It lasts up to a year; when it runs out, connect again with a new one.", "the Personal API key")}</label>
        <input class="input" id="garmin-key" type="password" autocomplete="off" spellcheck="false" maxlength="4096"></div>
      <a class="small" href="${GARMIN_KEYS}" target="_blank" rel="noopener">Make a key in Garmin Connect</a>
      <p class="small" style="color:var(--bad);margin:0" data-error role="alert" hidden></p>
    </div>`,
    footer: html`<button class="btn" type="button" data-no>Cancel</button><button class="btn btn-primary" type="button" data-yes>Connect</button>`,
  });
  const field = $("#garmin-key", m.body), go = $("[data-yes]", m.el), error = $("[data-error]", m.body);
  const send = async () => {
    const key = field.value.trim();
    if (!key) { field.focus(); return; }
    if (go.disabled) return;
    const letGo = hold(go);
    error.hidden = true;
    try {
      await post("/api/connections/garmin", { profile_id: profileId, api_key: key });
      m.close();
      toast("Garmin connected", "good");
      done();
    } catch (err) {
      error.textContent = err.message;
      error.hidden = false;
      letGo();
    }
  };
  field.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.isComposing) { e.preventDefault(); send(); } });
  $("[data-no]", m.el).addEventListener("click", () => m.close());
  go.addEventListener("click", send);
  field.focus();
}

// ------------------------------------------------------------------ pairing & imports
async function openPairing(profile, password) {
  password ??= await askPassword("Pair a phone", PHONE_ASKS);
  if (password === null) return;
  const m = modal({ title: "Pair a phone", body: loading(2) });
  let res, net;
  try {
    [res, net] = await Promise.all([
      post("/api/devices/pairing-code", { profile_id: profile.id, password }),
      networkStatus().catch(() => null),
    ]);
  } catch (err) { m.close(); throw err; }     // the page's handler says what went wrong
  // Phones reach this server only through its network door (HTTPS, for paired devices). Shut, there's no address to give.
  const blocked = net && !net.on_network;
  const away = net?.addresses.find((a) => a.kind === "tailscale");
  // The QR code is drawn by this server (app/services/qr.py): an SVG of the pairing link, which carries the server's key.
  const qr = typeof res.qr === "string" && res.qr.startsWith("<svg") ? raw(res.qr) : "";
  m.setBody(html`
    <div class="stack">
      ${blocked ? html`<div class="banner warn">${icon("phone")}<div class="grow"><p><b>Your phone can't reach this computer yet.</b></p>
          <div id="pair-net"></div></div></div>` : ""}
      <p class="small">Need the app? <a href="${IPHONE_APP}" target="_blank" rel="noopener">Get it for iPhone</a></p>
      ${blocked ? "" : html`
        <p class="small" style="margin:0">Scan with your phone's camera, or in the app: <b>Settings</b> → <b>Connect to my server</b> → <b>Scan code</b>.</p>
        ${qr ? html`<div class="pair-qr" aria-label="Pairing code to scan">${qr}</div>` : ""}
        <p class="small" style="margin:0">Or type the address and the code:</p>
        <div class="addr-row"><span class="addr-kind">Address</span><code class="grow">${res.server_url}</code></div>`}
      <div class="code-box">${res.code}</div>
      ${away && !blocked ? html`<p class="small muted">Away from home: in the app's <b>Settings</b> → <b>Addresses</b> → <b>Away from home</b>, enter <code>${away.url}</code> to send data over Tailscale.</p>` : ""}
      ${embedded || blocked || !window.matchMedia("(pointer: coarse)").matches ? "" : html`<a class="btn" href="${res.link}" style="align-self:center">${icon("phone")} Open in the app</a>`}
      <p class="small muted" style="text-align:center">Data is saved to <b>${profile.name}</b>. The code expires in 10 minutes and works once.</p>
    </div>`);
  const panel = m.body.querySelector("#pair-net");
  if (panel && net) renderNetworkPanel(panel, net, { askPassword: () => password, onChange: () => { m.close(); openPairing(profile, password); } });
}

/** A page someone photographed, scanned or was sent, as against a file of data. The endings are for files with no type of their own. */
const isPage = (file) => /^(image\/|application\/pdf)/.test(file.type) || /\.(pdf|heic|heif|tiff?|jpe?g|png|webp)$/i.test(file.name);
const isText = (file) => /\.(docx?|odt|pages|rtf|txt)$/i.test(file.name);

/** One place for any file. What's in it says where it goes; for a page, the person does. */
function fileArea() {
  // The Android app has nothing behind a file box yet, and one that does nothing when tapped looks broken.
  if (cannotPickFiles()) {
    return html`<section class="src-files" id="import-card"><h2>Add a file</h2>
      <p class="src-files-none">The Android app can't open files yet. To add one, open <b>${location.origin}</b> in a browser.</p></section>`;
  }
  const touch = matchMedia("(pointer: coarse)").matches;
  return html`<section class="src-files" id="import-card">
    <h2>Add a file</h2>
    <label class="src-drop" data-drop>${icon("upload")}
      <span class="src-drop-say">${touch ? "PDF, photo or export" : "Drop any file here"}</span>
      <span class="btn btn-sm">${touch ? "Choose a file" : "Choose a file…"}</span>
      <input type="file" id="imp-file" multiple aria-label="Choose files to add"></label>
    <ul class="src-takes">
      <li><b>Lab reports and documents</b><span>PDF or photo</span></li>
      <li><b>Patient portal downloads</b><span>C-CDA, XDM or FHIR</span></li>
      <li><b>CTs, MRIs and other scans</b><span>zip or DICOM</span></li>
      ${embedded ? "" : html`<li><b>Apple Health${info("On your iPhone, open the Health app, tap your photo, then Export All Health Data.", "the Apple Health export")}</b><span>export.zip</span></li>`}
    </ul>
  </section>`;
}

/** For pages: a lab report, whose results are read and checked, a document that's kept as it is, or a scan. Resolves to null if closed. */
function askWhat(files) {
  const many = files.length > 1;
  const pictures = files.every((f) => !/^application\/pdf/.test(f.type) && !/\.pdf$/i.test(f.name));
  return new Promise((resolve) => {
    let picked = null;
    const m = modal({ title: many ? `Add ${files.length} files` : "Add this file", onClose: () => resolve(picked), body: html`
      <p class="src-file-name">${many ? files.map((f) => f.name).join(", ") : files[0].name}</p>
      <div class="choices">
        <button type="button" class="choice" data-kind="lab" autofocus><span class="grow"><b>${many ? "Pages of one lab report" : "A lab report"}</b>
          <span>Its results are read, and you check each one before it's saved.</span></span>${icon("chevronRight")}</button>
        <button type="button" class="choice" data-kind="document"><span class="grow"><b>${many ? "Separate documents" : "Another document"}</b>
          <span>Kept as it is: a letter, a dentist's records.</span></span>${icon("chevronRight")}</button>
        ${pictures ? html`<button type="button" class="choice" data-kind="scan"><span class="grow"><b>${many ? "Pictures of a scan" : "A picture of a scan"}</b>
          <span>An X-ray or an ultrasound. It goes to Scans.</span></span>${icon("chevronRight")}</button>` : ""}
      </div>` });
    m.body.addEventListener("click", (e) => {
      const b = e.target.closest("[data-kind]");
      if (b) { picked = b.dataset.kind; m.close(); }
    });
  });
}

// ------------------------------------------------------------------ view
const group = (title, rows, cls = "") => (rows.length ? html`<section class="src-group ${cls}"><h2>${title}</h2><div class="src-rows">${rows}</div></section>` : "");

// What went wrong with the last sign-in, for a little while, in case this page is drawn afresh just after coming back.
let lastProblem = null;
const PROBLEM_STAYS_MS = 60000;

export async function render({ el, params, state, navigate, leaving, again }) {
  const profile = state.profile;
  mount(el, loading(4));
  let pollTimer = null;
  let gone = false;                       // the page was left: an answer still on its way draws nothing
  let shown = { all: [], devices: [] };   // what the page is showing, for the "⋯" menus
  let drawnOnce = false;
  const removing = new Map();             // sources on their way out, and what's being done, kept when the page is drawn again
  const lineWas = new Map();              // and what its row said before that, for when it couldn't be removed
  const showRemoving = () => {
    for (const [id, word] of removing) {
      const row = el.querySelector(`#conn-${CSS.escape(id)}`);
      if (!row) continue;
      row.classList.add("is-going");
      row.inert = true;
      const line = row.querySelector(".src-line");
      if (!line) continue;
      if (!lineWas.has(id)) lineWas.set(id, [...line.childNodes]);
      mount(line, html`<span class="spinner"></span><span>${word}…</span>`);
    }
  };
  const setRemoving = (id, word) => {
    if (word) removing.set(id, word);
    else if (removing.delete(id)) {
      const row = el.querySelector(`#conn-${CSS.escape(id)}`);
      if (row) { row.classList.remove("is-going"); row.inert = false; row.querySelector(".src-line")?.replaceChildren(...(lineWas.get(id) || [])); }
      lineWas.delete(id);
    }
    showRemoving();
  };
  /** A source that's really gone folds away before the list is drawn without it. */
  const slideAway = async (id, deleted) => {
    const row = el.querySelector(`#conn-${CSS.escape(id)}`);
    if (!deleted || !row || !row.animate || prefersStill()) return;
    const height = row.offsetHeight;
    row.style.overflow = "hidden";
    await row.animate([{ height: `${height}px`, opacity: 1 }, { height: "0px", opacity: 0, paddingTop: 0, paddingBottom: 0 }], { duration: 180, easing: EASE_OUT, fill: "forwards" }).finished.catch(() => {});
  };

  const refresh = async (fresh = false) => {
    const [conns, devs] = await Promise.all([
      get("/api/connections", { profile: profile.id, include_disconnected: true }, { fresh }),
      get("/api/devices", { profile: profile.id }, { fresh }),
    ]);
    if (gone) return;
    const all = conns.connections;
    const devicesFor = (c) => devs.devices.filter((d) => d.connection_id === c.id);
    shown = { all, devices: devs.devices };
    const row = (c) => sourceRow(c, devicesFor(c));
    // Sources removed with "keep data" stay listed (muted) so their data can still be found and deleted. One that can't bring
    // in anything new goes first, whatever it is.
    const broken = all.filter(needsFixing);
    const rest = (kind) => all.filter((c) => c.kind === kind && !needsFixing(c)).map(row);
    const connected = all.filter((c) => c.kind !== "import" && (c.status !== "disconnected" || devicesFor(c).length));
    const lastSync = connected.map((c) => c.last_sync_at).filter(Boolean).sort().pop();
    const summary = broken.length ? ""        // the first group says so
      : connected.some((c) => c.syncing) ? "Updating now."
      : connected.length && connected.every((c) => upToDate(c, devicesFor(c))) ? "Everything is up to date."
      : lastSync ? `Last updated ${fmtSince(lastSync)}.` : "";

    // In the iPhone app, Add is the title bar's + menu.
    const appAdd = setToolbar(appState.profile?.access === "view" ? [] : [{ id: "add", title: "Add a Source", symbol: "plus", menu: addMenu() }]);
    // Drawn again every moment while something updates, so only what's different changes.
    (drawnOnce ? remount : mount)(el, html`
      <div class="page-head src-head"><div><h1>Sources</h1>${summary ? html`<p id="src-summary" class="src-summary">${summary}</p>` : ""}</div>
        ${appAdd || !all.length ? "" : html`<button class="btn ${broken.length ? "" : "btn-primary"} src-head-add" data-action="add" aria-haspopup="menu" aria-expanded="false">${icon("plus")} Add a source</button>`}</div>
      <div id="src-banner" data-own></div>
      <div class="src-layout">
        <div class="src-connected">
          <div id="imp-status" data-own></div><p class="sr-only" id="imp-said" role="status" data-own></p>
          ${group("Needs attention", broken.map(row), "src-broken")}
          ${group("Medical records", rest("ehr"))}
          ${group("Phones & watches", rest("device"))}
          ${group("Wearables", rest("wearable"))}
          ${group("Files", rest("import"))}
          ${all.length ? "" : html`<div class="src-none"><h2>Nothing connected yet</h2>
            <p>Sign in to your patient portal once, and your labs, medications and visits come in and stay up to date.</p>
            <button class="btn btn-primary" data-action="add-ehr">Connect a health system</button></div>`}
        </div>
        <div class="src-side">${offers(all.filter((c) => c.kind === "wearable"))}${fileArea()}</div>
      </div>
    `);
    drawnOnce = true;
    showRemoving();
    drawFiles();
    renderBanner();
    showArrived(all);
    clearTimeout(pollTimer);
    // While a source syncs, look again shortly (a failed look tries again rather than stopping).
    if (all.some((c) => c.syncing)) lookAgain(1500);
  };
  const lookAgain = (ms) => { clearTimeout(pollTimer); pollTimer = setTimeout(() => refresh(true).catch(() => { if (!gone) lookAgain(5000); }), ms); };

  // Files on their way in. They're kept apart from the page, which is drawn again while they are and can be left meanwhile.
  const files = filesFor(profile);
  let said = "";           // to a screen reader: once each, not every time the page is drawn
  const drawFiles = () => {
    const box = $("#imp-status", el);
    if (!box) return;
    const rows = files.rows();
    const heading = rows.length ? filesHeading(rows) : "";
    if (heading !== said) $("#imp-said", el).textContent = said = heading;
    // How far one is changes every moment: only its words do, so the bar doesn't start over.
    const shape = JSON.stringify(rows.map((r) => [r.id, r.state, r.notes.length]));
    if (box.dataset.shape === shape) for (const r of rows) box.querySelector(`[data-file="${r.id}"] [data-say]`).textContent = r.say || "Waiting";
    else { box.dataset.shape = shape; mount(box, filesList(rows)); }
  };
  const letGo = files.show({ draw: drawFiles, refresh: () => refresh(true).catch(() => {}), visible: () => el.isConnected && !document.querySelector(".overlay:not(.closing)") });

  let arriving = null;
  /** When a new source has finished its first download: what came in, and where to go from here. */
  const showArrived = async (all) => {
    const c = arriving && (all.find((x) => x.id === arriving) || all.filter((x) => x.kind === "ehr").sort((a, b) => b.created_at - a.created_at)[0]);
    if (!c || c.syncing) return;
    arriving = null;
    const counts = (await get(`/api/connections/${encodeURIComponent(c.id)}`, undefined, { fresh: true }).catch(() => ({}))).record_counts || [];
    if (!counts.length || gone) return;
    bannerShown = html`<div class="banner info"><div class="grow"><b>${shownName(c)}</b>: ${counts.map(counted).join(", ")}.</div>
      <a class="btn btn-sm btn-primary" href="#/overview">See your Overview</a> <a class="btn btn-sm" href="#/sources?add=ehr">Add another source</a></div>`;
    const box = $("#src-banner", el);
    if (box) mount(box, bannerShown);
  };
  let bannerShown = false;
  const renderBanner = () => {
    const box = $("#src-banner", el);
    if (bannerShown) {
      // Drawn again (while syncing): keep the message about the connection that just came back.
      if (bannerShown !== true) mount(box, bannerShown);
      return;
    }
    // Only words this server signed: anyone can make a link to this page.
    if (params.get("problem") || params.get("failed") || params.get("error")) {
      const say = (text) => {
        bannerShown = html`<div class="banner bad">${icon("alert")}<div class="grow"><b>The connection didn't complete.</b><p>${text}</p></div></div>`;
        // The page can be drawn afresh in a moment (coming back to the window, the phone app's refresh): this has to survive it.
        lastProblem = { html: bannerShown, at: Date.now() };
        if (box.isConnected) mount(box, bannerShown);
      };
      say("Try connecting again.");
      if (params.get("problem")) {
        get("/api/sign-in-problem", { token: params.get("problem") }, { fresh: true }).then(({ message }) => { if (message) say(message); }, () => {});
      }
    } else if (params.get("connected")) {
      toast("Connected. Downloading records…", "good");
      bannerShown = true;
      arriving = params.get("connected");
    } else if (lastProblem && Date.now() - lastProblem.at < PROBLEM_STAYS_MS) {
      bannerShown = lastProblem.html;
      mount(box, bannerShown);
      return;
    } else return;
    // A reload shouldn't say it again. (Only while this page is still the one on screen.)
    if (location.hash.startsWith("#/sources")) history.replaceState(null, "", "#/sources");
  };

  /** Documents one after the other, each named by the person. Closing one goes on to the next, and what wasn't saved is said. */
  const openDocuments = async (pages) => {
    const saved = new Map();
    let all = true;
    for (const [i, file] of pages.entries()) {
      if (gone || !all) break;
      const res = await new Promise((resolve) => openDocumentEntry(profile, resolve, { file, place: pages.length > 1 ? [i + 1, pages.length] : null,
        // After what closed it has finished: it may have been saved, or the page left.
        onClose: (rest) => setTimeout(() => { if (rest) all = false; resolve(null); }) }));
      if (res) saved.set(file, res);
    }
    if (saved.size === pages.length && !gone) navigate(`#/records/notes?open=${encodeURIComponent(saved.get(pages.at(-1)).record_id)}`);
    else if (pages.length > 1 && (saved.size || gone)) {
      files.report(pages.map((f) => (saved.has(f) ? { name: f.name, state: "added", say: "Saved." } : { name: f.name, state: "skipped", say: "Closed before it was saved." })));
      if (!gone) { refresh(true).catch(() => {}); show("#imp-status"); }
    }
  };

  /** Whatever was dropped or chosen, each file to where it goes: data straight in, and pages once the person has said what they are. */
  const take = async (chosen) => {
    const pages = chosen.filter(isPage);
    const data = chosen.filter((f) => !isPage(f));
    if (data.length) { files.add(data, (f) => (isText(f) ? "Save it as a PDF, then add that." : "")); show("#imp-status"); }
    if (!pages.length) return;
    const what = await askWhat(pages);
    if (what === "lab") openLabEntry(profile, (address) => navigate(address), { files: pages });
    else if (what === "document") openDocuments(pages);
    else if (what === "scan") {
      // Several are one scan: they go in as one file.
      const scan = pages.length > 1 ? new File([await packFiles(pages.map((file) => ({ name: file.name, file })))], `${pages.length} pictures.zip`) : pages[0];
      files.add([scan], () => "", { scan: true });
      show("#imp-status");
    }
  };

  // The value is cleared each time, so choosing the same file again after a failure counts as a choice.
  el.addEventListener("change", (e) => {
    if (e.target.id !== "imp-file") return;
    const chosen = [...e.target.files];
    e.target.value = "";
    take(chosen);
  });

  // A file can be let go anywhere on the page: the box only says so. A dialog over the page has its own way with files.
  const takesDrops = () => $("#imp-file", el) && !document.querySelector(".overlay") && !document.documentElement.hasAttribute("data-view-only");
  // One let go where it can't be taken does nothing: left to itself the browser would open it, in place of this page.
  const strayFiles = (e) => e.dataTransfer?.types?.includes("Files") && !e.defaultPrevented;
  const over = (on) => $("[data-drop]", el)?.classList.toggle("over", on);
  const drops = {
    dragover: (e) => { if (!strayFiles(e)) return; e.preventDefault(); if (takesDrops()) over(true); else e.dataTransfer.dropEffect = "none"; },
    dragleave: (e) => { if (!e.relatedTarget) over(false); },
    drop: (e) => { if (!strayFiles(e)) return; e.preventDefault(); over(false); if (takesDrops()) take([...e.dataTransfer.files]); },
  };
  for (const [name, run] of Object.entries(drops)) document.addEventListener(name, run, { signal: leaving });

  // What Add offers: in a menu under the button, or the app's + menu.
  function addMenu() {
    return [
      { items: [
        { id: "add:ehr", title: "Health System", label: "Connect a health system", symbol: "building.2", run: () => openAddHealthSystem(profile.id) },
        { id: "add:phone", title: "Phone & Watch", label: "Pair a phone", symbol: "iphone", run: () => handlers.pair() },
      ] },
      { items: WEARABLES.map(([provider, label]) => ({ id: `add:${provider}`, title: label, symbol: "applewatch", run: () => handlers.wearable({ provider, mode: "live" }) })) },
      { items: [
        { id: "add:file", title: "Add a File", label: "Add a file", symbol: "square.and.arrow.down", run: () => show("#import-card", "#imp-file") },
      ] },
    ];
  }

  /** Brings a part of the page into view, and the keyboard with it. */
  const show = (selector, focus) => {
    $(selector, el)?.scrollIntoView({ behavior: prefersStill() ? "auto" : "smooth", block: "nearest" });
    $(focus, el)?.focus({ preventScroll: true });
  };
  // Once the page is on screen: it's drawn before, and starts at the top.
  const whenShown = (run) => {
    const soon = () => requestAnimationFrame(() => requestAnimationFrame(() => { if (!gone) run(); }));
    if (el.isConnected) soon(); else el.addEventListener("page-shown", soon, { once: true });
  };

  await refresh();
  files.resume();
  // What the link asked for, once: not again each time the page is drawn again in its place.
  const add = again ? null : params.get("add");
  if (params.get("add")) sayAddress("#/sources");       // nor on the way back here, or after a reload
  if (add === "ehr") openAddHealthSystem(profile.id);
  if (add === "iphone" || add === "phone") openPairing(profile).catch((err) => toast(err.message, "bad"));
  if (add === "import") whenShown(() => show("#import-card", "#imp-file"));
  if (add === "wearable") whenShown(() => show("#src-add", "#src-add h2"));

  const handlers = {
    "add-ehr": () => openAddHealthSystem(profile.id),
    "files-seen": () => files.clear(),
    add: (_, btn) => dropdown(btn, addMenu().flatMap(({ items }, i) => [...(i ? ["-"] : []), ...items.map((it) => ({
      label: it.label || it.title, icon: ADD_ICONS[it.id] || "watch", run: it.run }))])),
    menu: ({ id }, btn) => {
      const c = shown.all.find((x) => x.id === id);
      if (c) dropdown(btn, sourceMenu(c, shown.devices.filter((d) => d.connection_id === id), (name, data) => handlers[name](data, btn)));
    },
    history: ({ id }, btn) => busy(btn, async () => {
      await post(`/api/connections/${id}/fetch-history`);
      toast("Bringing in older history");
      await refresh(true);
    }),
    sync: async ({ id }, btn) => {
      const row = shown.all.find((c) => c.id === id);
      const letGo = btn.dataset.action === "sync" ? hold(btn, btn.matches(".btn-icon") ? html`<span class="spinner"></span>` : "") : () => {};
      const when = el.querySelector(`#conn-${CSS.escape(id)} .src-when`), before = [...(when?.childNodes || [])];
      if (when) mount(when, html`<span class="spinner"></span>Updating`);
      try {
        const res = await post(`/api/connections/${id}/sync`);
        if (res.status === "error") toast(res.error, "bad");
        else if (res.status === "skipped" || res.status === "running") toast(res.reason);
        else {
          const what = `${res.inserted ? plural(res.inserted, "new item") : "nothing new"}${res.removed ? `, ${res.removed.toLocaleString()} removed by the source` : ""}`;
          if (res.error) toast(res.error, "bad");
          else if (res.status === "partial") toast(`Updated ${shownName(row || { display_name: "it" })} in part: ${what}`);
          else toast(`Updated ${shownName(row || { display_name: "it" })}: ${what}`, "good");
        }
      } catch (err) {
        toast(err.message, "bad");
        if (err.status === 0) { when?.replaceChildren(...before); letGo(); lookAgain(5000); return; }        // out of reach: how it went is seen when it's back
      }
      try { if (!gone) await refresh(true); } finally { letGo(); }     // the row shows how it went
    },
    reconnect: async ({ id }) => {
      if (shown.all.find((x) => x.id === id)?.provider === "garmin") return openGarminKey(profile.id, () => refresh(true));
      const res = await post(`/api/connections/${id}/reconnect`);
      if (!gone) leaveForSignIn(res.auth_url);
    },
    details: async ({ id }) => {
      const c = await get(`/api/connections/${id}`, undefined, { fresh: true });
      const notes = c.last_run?.stats?.warnings || [];
      modal({
        title: `What came in from ${shownName(c)}`,
        body: html`<div class="stack">
          ${c.queries.length ? html`<table class="src-queries"><tbody>${c.queries.map((q) => html`<tr><th scope="row">${q.name}</th>
            <td class="${q.ok ? "muted" : "warn"}">${q.words}</td></tr>`)}</tbody></table>`
            : html`<p class="muted">It hasn't finished an update yet.</p>`}
          ${notes.length ? html`<ul class="small" style="margin:0;padding-left:18px">${notes.map((n) => html`<li>${n}</li>`)}</ul>` : ""}
        </div>`,
      });
    },
    removed: async ({ id }) => {
      const c = shown.all.find((x) => x.id === id);
      const { items, keep_days } = await get(`/api/connections/${id}/removed`, undefined, { fresh: true });
      const row = (r) => html`<div class="src-removed-row" data-row="${r.id}">
        <div class="grow"><div>${r.title}</div>
          <div class="small muted">${r.effective_at ? `From ${fmtDate(r.effective_at)}. ` : ""}${r.reason === "retracted" ? "Marked as wrong by the source" : "No longer sent by the source"} on ${fmtDate(r.removed_at)}.</div></div>
        <button class="btn btn-sm" data-put-back="${r.id}">Put back</button></div>`;
      const m = modal({
        title: `Removed by ${c ? shownName(c) : "this source"}`,
        wide: true,
        body: html`<div class="stack"><p class="muted">These are out of your record. They're kept here for ${Math.round(keep_days / 30)} months in case you want one back.</p>
          ${items.length ? items.map(row) : html`<p class="muted">Nothing here.</p>`}</div>`,
      });
      m.el.addEventListener("click", async (e) => {
        const btn = e.target.closest("[data-put-back]");
        if (!btn) return;
        const letGo = hold(btn);
        try {
          await post(`/api/connections/${id}/removed/${btn.dataset.putBack}/restore`);
          btn.closest("[data-row]").remove();
          toast("Put back in your record", "good");
          if (!gone) refresh(true);
        } catch (err) { letGo(); toast(err.message, "bad"); }
      });
    },
    remove: async ({ id, name, kind, off }) => {
      const phone = kind === "device";
      // Already disconnected, with its data kept: what's left is deleting that data.
      const m = modal({
        title: `Remove ${name}?`,
        body: off ? html`<p>It's already disconnected. Removing it deletes what it brought in.</p>`
          : html`<p>${phone ? "Unpairing" : "Disconnecting"} keeps what it already brought in. Removing also deletes its data.</p>`,
        footer: html`${off ? html`<button class="btn" data-cancel>Cancel</button>`
          : html`<button class="btn" data-keep>${phone ? "Unpair, keep data" : "Disconnect, keep data"}</button>`}<button class="btn btn-danger" data-wipe>Remove and delete data</button>`,
      });
      const run = async (query, done) => {
        m.close();
        // Deleting a phone's years of samples can take minutes. The row says so at once, rather than looking as if nothing happened.
        setRemoving(id, query ? "Removing" : "Disconnecting");
        try { await del(`/api/connections/${id}`, query); } catch (err) {
          setRemoving(id, null);
          whyNot("Not removed", err);
          if (!gone) refresh(true);       // the row can be used again
          return;
        }
        setRemoving(id, null);
        toast(done);
        await slideAway(id, query);
        if (!gone) refresh(true);
      };
      m.el.querySelector("[data-cancel]")?.addEventListener("click", () => m.close());
      m.el.querySelector("[data-keep]")?.addEventListener("click", () => run(undefined, phone ? "Unpaired. Its data is kept." : "Disconnected. Its data is kept."));
      m.el.querySelector("[data-wipe]").addEventListener("click", () => run({ delete_data: true }, "Removed with its data"));
    },
    wearable: async ({ provider, mode }) => {
      if (provider === "garmin" && mode !== "simulated") return openGarminKey(profile.id, () => refresh(true));
      if (mode === "simulated" && !(await confirmDialog("Add simulated data?", "This adds 90 days of made-up wearable readings, for testing. The record is marked as including simulated data until you remove this source.", { confirmLabel: "Add simulated data" }))) return;
      const res = await post("/api/connections/wearable", { provider, mode, profile_id: profile.id });
      if (res.auth_url) { if (!gone) leaveForSignIn(res.auth_url); }
      else { toast("Simulated wearable connected", "good"); refresh(); }
    },
    pair: async () => { await openPairing(profile); },
    unpair: async ({ id, name }) => {
      if (!(await confirmDialog(`Unpair ${name}?`, "It stops sending data. What it already sent is kept.", { confirmLabel: "Unpair", danger: true }))) return;
      setRemoving(id, "Unpairing");
      try {
        const devices = (await get("/api/devices", { profile: profile.id }, { fresh: true })).devices.filter((d) => d.connection_id === id);
        await Promise.all(devices.map((d) => del(`/api/devices/${d.id}`)));
        toast("Unpaired");
      } catch (err) { toast(err.message, "bad"); }
      setRemoving(id, null);
      if (!gone) refresh(true);
    },
  };
  const off = onAction(el, handlers);
  return () => {
    gone = true;
    letGo();
    off();
    clearTimeout(pollTimer);
  };
}
