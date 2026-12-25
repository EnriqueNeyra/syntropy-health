import { api, del, get, post } from "../api.js";
import {
  $, EASE_OUT, confirmDialog, debounce, dropdown, emptyState, fmtDate, fmtDateTime, fmtSince, html, icon, info, loading, modal, mount,
  onAction, plural, prefersStill, raw, toast,
} from "../ui.js";
import { embedded, setToolbar, state as appState } from "../app.js";
import { sourceMark } from "../brands.js";
import { networkStatus, renderNetworkPanel } from "../network.js";
import { PHONE_ASKS, askPassword } from "../phone-password.js";
import { openDocumentEntry } from "./document-entry.js";
import { cannotPickFiles, openLabEntry } from "./lab-entry.js";
import { clearPrintedLetter, openRecordsRequest } from "./records-request.js";
import { leaveForSignIn } from "../sign-in.js";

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

/** A source's name, without "(simulated)" or "Imported" where the row says so. */
const shownName = (c) => (c.mode === "simulated" ? c.display_name.replace(/\s*\(simulated\)$/i, "")
  : c.kind === "import" ? c.display_name.replace(/^Imported · /, "") : c.display_name);

/** Its maker's mark, or what it is. A health system has its first letter: hospitals' logos aren't ours to show. */
function markOf(c) {
  const brand = c.kind === "wearable" ? c.provider
    : c.kind === "device" ? { android: "android", "healthkit-export": "" }[c.metadata?.platform] ?? "apple"
    : c.provider === "apple_health_export" ? "apple" : "";
  const iconName = { wearable: "watch", device: "phone" }[c.kind] || (c.kind === "import" ? (c.provider === "manual" ? "flask" : "records") : "");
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
  // access ran out partway through: then signing in again finishes the job.
  if (c.access_ended && c.last_sync_status === "partial") return { problem: "Access ran out before everything came in. Sign in again to finish." };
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
  if (c.kind === "device" && c.metadata?.platform === "healthkit-export") return "HealthKit export";
  return "";
}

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
    : ended ? html`<button class="btn btn-sm ${s.problem ? "btn-primary" : ""}" data-action="reconnect" data-id="${c.id}" title="Sign in again to bring in new records">${s.problem ? "Finish" : "Update"}</button>`
    : c.kind === "device" && !paired && c.metadata?.platform !== "healthkit-export" ? html`<button class="btn btn-sm" data-action="pair">Pair again</button>`
    : canSync ? html`<button class="btn btn-sm btn-ghost btn-icon src-sync" data-action="sync" data-id="${c.id}" ${c.syncing ? "disabled" : ""} aria-label="Update ${c.display_name} now" title="Update now">${icon("sync")}</button>` : "";
  return html`<div class="src-row ${s.off ? "is-off" : ""}" id="conn-${c.id}">
    ${markOf(c)}
    <div class="src-main">
      <div class="src-title"><span class="src-name" title="${c.display_name}${c.patient_ref ? `, patient ${c.patient_ref}` : ""}">${shownName(c)}</span>
        ${MODE_TAGS[c.mode] ? html`<span class="tag">${MODE_TAGS[c.mode]}</span>` : ""}</div>
      <div class="src-line">${origin(c) ? html`<span class="src-from">${origin(c)}</span>` : ""}<span>${count}</span>${devices.length > 1 ? html`<span>${devices.length} devices</span>` : ""}</div>
      ${s.problem ? html`<p class="src-problem ${s.bad ? "bad" : ""}">${s.problem}</p>` : ""}
      ${notes.length ? html`<div class="src-notes">${notes}</div>` : ""}
    </div>
    <div class="src-when">${s.busy ? html`<span class="spinner"></span>${s.busy}` : s.problem ? (c.last_sync_at ? `Updated ${fmtSince(c.last_sync_at)}` : "") : s.when}</div>
    <div class="src-actions">${action}
      <button class="btn btn-sm btn-ghost btn-icon" data-action="menu" data-id="${c.id}" aria-haspopup="menu" aria-expanded="false"
        aria-label="More for ${c.display_name}" title="More">${icon("more")}</button></div>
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
  if (c.kind === "device" && paired) items.push({ label: "Unpair", icon: "phone", run: () => act("unpair", { id: c.id, name: c.display_name }) });
  if (items.length) items.push("-");
  const off = !live && !paired;
  items.push({ label: c.kind === "device" || off || c.kind === "import" ? "Remove…" : "Disconnect or remove…", icon: "trash", danger: true,
               run: () => act("remove", { id: c.id, name: shownName(c), kind: c.kind, off: off ? "1" : "" }) });
  return items;
}

/** Something that could be added: a line in the list beside what's connected, with no mark or status of its own. */
function offer(title, text, { action = "", data = {}, tag = "", extra = "" } = {}) {
  const inside = html`<span class="grow"><b>${title}</b>${tag ? html`<span class="tag">${tag}</span>` : ""}<span class="src-offer-text">${text}</span></span>`;
  return html`<li class="src-offer">${action ? html`<button type="button" data-action="${action}" ${data.provider ? html`data-provider="${data.provider}" data-mode="${data.mode}"` : ""}>${inside}${icon("plus")}</button>`
    : html`<div class="src-offer-later">${inside}</div>`}${extra}</li>`;
}

function offers(wear) {
  const connected = (provider) => wear.some((c) => c.provider === provider && c.status !== "disconnected");
  const wearables = WEARABLES.filter(([provider]) => !connected(provider));
  return html`<section class="src-add" id="src-add">
    <h2 tabindex="-1">Add a source</h2>
    <ul>${offer("Connect a health system", "MyChart and other patient portals", { action: "add-ehr" })}</ul>
    <h3>Phones & watches</h3>
    <ul>${offer("Pair iPhone", "Apple Health, through the iPhone app", { action: "pair" })}
      ${androidAppHere() ? offer("Pair Android phone", "Health Connect, through the Android app", { action: "pair" })
        : offer("Pair Android phone", "Health Connect, through the Android app", { tag: "Coming soon" })}</ul>
    ${wearables.length ? html`<h3>Wearables${info("These sync from their own cloud every few hours. Signing in to Oura or WHOOP passes through Syntropy Labs' sign-in relay, which keeps nothing; Garmin connects with a key of your own.", "wearables")}</h3>
    <ul>${wearables.map(([provider, label, blurb]) => offer(label, blurb, { action: "wearable", data: { provider, mode: "live" },
      extra: appState.status?.developer_mode && !wear.some((c) => c.provider === provider && c.mode === "simulated")
        ? html`<button type="button" class="link-btn src-simulate" data-action="wearable" data-provider="${provider}" data-mode="simulated">Try simulated data</button>` : "" }))}</ul>` : ""}
  </section>`;
}

// ------------------------------------------------------------------ add health system
/** Where it is, and what sets it apart from another of the same name. */
const institutionPlace = (inst) => [inst.location, inst.hint].filter(Boolean).join(", ");
const institutionPortal = (inst) => (inst.portal && !/portal|sign-in/i.test(inst.portal) ? inst.portal : inst.platform_label);

function institutionButton(inst) {
  const problem = inst.sign_in_problem;
  const later = !inst.available ? (inst.needs_release_build ? "Not available in this copy" : "Not available yet")
    : problem ? (problem.stale ? "Sign-in had trouble when last checked" : "Sign-in not working right now") : "";
  return html`<button class="inst ${inst.available ? "" : "unavailable"}" data-action="choose" data-id="${inst.id}">
    <span class="grow"><span class="inst-name">${inst.name}</span>
      ${institutionPlace(inst) ? html`<span class="inst-meta">${institutionPlace(inst)}</span>` : ""}
      ${inst.includes ? html`<span class="inst-meta">Includes ${inst.includes}</span>` : ""}
      ${later ? html`<span class="inst-later">${later}</span>` : ""}</span>
    <span class="inst-portal">${institutionPortal(inst)}</span>${icon("chevronRight")}</button>`;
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
  return html`<div class="banner">${icon("shieldCheck")}<div class="grow"><p>You'll sign in at <b>${inst.name}</b>'s ${inst.portal || "patient portal"} and approve sharing. Syntropy Health never sees your password.</p>
    ${inst.one_time ? html`<p><b>A one-time import.</b> ${inst.portal || inst.platform_label} doesn't let apps stay connected. To update later, choose Update in Sources and sign in again.</p>` : ""}</div></div>`;
}

const PAGE = 30;

/** "20,000+" for a long list: how many, without pretending to count them. */
const roughly = (n) => (n >= 1000 ? `${(Math.floor(n / 1000) * 1000).toLocaleString()}+` : n.toLocaleString());

function directorySize(featured) {
  const { total, connectable } = featured;
  if (!total) return "";
  if (connectable >= total) return `${roughly(total)} hospitals and clinics.`;
  if (!connectable) return `${roughly(total)} hospitals and clinics are listed.`;
  return `${roughly(connectable)} hospitals and clinics you can connect today, of ${roughly(total)} listed.`;
}

const STATE_LABELS = { AL: "Alabama", AK: "Alaska", AZ: "Arizona", AR: "Arkansas", CA: "California", CO: "Colorado", CT: "Connecticut", DE: "Delaware", DC: "District of Columbia", FL: "Florida", GA: "Georgia", HI: "Hawaii", ID: "Idaho", IL: "Illinois", IN: "Indiana", IA: "Iowa", KS: "Kansas", KY: "Kentucky", LA: "Louisiana", ME: "Maine", MD: "Maryland", MA: "Massachusetts", MI: "Michigan", MN: "Minnesota", MS: "Mississippi", MO: "Missouri", MT: "Montana", NE: "Nebraska", NV: "Nevada", NH: "New Hampshire", NJ: "New Jersey", NM: "New Mexico", NY: "New York", NC: "North Carolina", ND: "North Dakota", OH: "Ohio", OK: "Oklahoma", OR: "Oregon", PA: "Pennsylvania", PR: "Puerto Rico", RI: "Rhode Island", SC: "South Carolina", SD: "South Dakota", TN: "Tennessee", TX: "Texas", UT: "Utah", VT: "Vermont", VA: "Virginia", WA: "Washington", WV: "West Virginia", WI: "Wisconsin", WY: "Wyoming" };

async function openAddHealthSystem(profileId) {
  const m = modal({ title: "Connect a health system", wide: true, body: loading(3), onClose: clearPrintedLetter });
  let featured = { results: [], total: 0, connectable: 0, athena: null, problem: null };
  // The list not answering is no reason to hide what doesn't need it: importing a file, or asking for records by letter.
  try { featured = await get("/api/directory/featured"); }
  catch (err) { featured.problem = `The list of health systems couldn't be loaded: ${err.message}`; }
  const byId = new Map(featured.results.map((i) => [i.id, i]));
  if (featured.athena) byId.set(featured.athena.id, featured.athena);
  let shown = [];
  let query = { q: "", state: "" };

  const resultsEl = () => m.body.querySelector("#dir-results");
  // The count under the search box is drawn again with every answer, and someone whose screen reader is in the box or
  // on the list of states never comes across it. What it says is repeated in a status that stays where it is, so it's
  // read out without moving them.
  const say = (words) => { m.body.querySelector("#dir-said").textContent = words; };
  const showPopular = () => {
    shown = featured.results;
    say("");
    mount(m.body.querySelector("#dir-narrow"), "");
    mount(resultsEl(), shown.length ? html`<h3 class="inst-head">Popular</h3>
      <div class="inst-list">${shown.map(institutionButton)}</div>`
      : featured.total ? html`<p class="muted dir-prompt">Type the name of your hospital or clinic, the portal you log in to, or your town.</p>` : "");
  };
  const showResults = (res) => {
    res.results.forEach((i) => byId.set(i.id, i));
    shown = res.results;
    const count = `${res.total.toLocaleString()} match${res.total === 1 ? "" : "es"}.`;
    const similar = res.total - res.as_typed;
    const typedFirst = res.as_typed === undefined ? count
      : `${res.as_typed ? `${res.as_typed.toLocaleString()} spelled as you typed, then ` : ""}${similar.toLocaleString()} with a similar spelling.`;
    const label = [res.corrected ? `Showing results for "${res.corrected}".` : "", typedFirst,
      res.no_state ? `${res.no_state.toLocaleString()} ${res.no_state === 1 ? "has" : "have"} no location listed, so ${res.no_state === 1 ? "it stays" : "they stay"} in the list.` : "",
      res.total > shown.length && !query.state ? "Add a city or state to narrow this." : ""].filter(Boolean).join(" ");
    const states = Object.keys(res.states || {}).filter((code) => STATE_LABELS[code]);
    mount(m.body.querySelector("#dir-narrow"), states.length > 1 ? html`<select class="input dir-state" id="dir-state" aria-label="Narrow by state"><option value="">All states</option>
        ${states.map((code) => html`<option value="${code}" ${code === query.state ? "selected" : ""}>${STATE_LABELS[code]} (${res.states[code].toLocaleString()})</option>`)}</select>` : "");
    mount(resultsEl(), res.total ? html`<p class="inst-head">${label}</p>
      <div class="inst-list" id="dir-grid">${shown.map(institutionButton)}</div>
      ${res.total > shown.length ? html`<div class="row" style="justify-content:center;margin-top:12px"><button class="btn" data-action="show-more" data-total="${res.total}">Show more</button></div>` : ""}`
      : emptyState(`No matches for "${query.q}"`, "Try the name on your bill, the portal you log in to, or your town."));
    say(res.total ? label : `No matches for "${query.q}".`);
  };
  const facility = () => query.q;
  m.setBody(html`
    ${featured.problem ? html`<div class="banner warn">${icon("alert")}<div class="grow"><p>${featured.problem}</p></div></div>` : ""}
    <div class="search" style="margin-bottom:6px">${icon("search")}<input class="input" id="dir-q" maxlength="200" aria-label="Search by hospital, clinic, portal or town" placeholder="Search by hospital, clinic, portal or town, e.g. Kaiser, Mayo, Cedars…" autofocus></div>
    <div class="sr-only" id="dir-said" role="status"></div>
    <p class="tiny faint" style="margin:0 0 12px">${directorySize(featured)}</p>
    <div id="dir-narrow"></div>
    <div id="dir-results"></div>
    ${featured.athena?.available ? html`<p class="small muted" style="margin-top:14px">Clinic uses athenahealth? <button class="link-btn" data-action="choose" data-id="athenahealth">Sign in through athenahealth</button></p>` : ""}
    <div class="divider"></div>
    <p class="small"><b>Not listed, or can't connect?</b></p>
    <div class="row wrap"><button class="btn" data-action="records">Write a records request</button>
      <button class="btn" data-action="import">Import a file you downloaded</button></div>
    <p class="tiny faint" style="margin-top:12px">For developers: <button class="link-btn" data-action="custom">connect a server by its address</button> with your own client ID.</p>`);
  showPopular();
  const input = m.body.querySelector("#dir-q");
  input.focus();
  let searchSeq = 0;
  const run = async () => {
    const q = input.value.trim();
    const seq = ++searchSeq;
    if (!q) { query = { q: "", state: "" }; return showPopular(); }
    if (q !== query.q) query = { q, state: "" };
    let res;
    try { res = await get("/api/directory", { q, limit: PAGE, ...(query.state ? { state: query.state } : {}) }); }
    catch (err) { if (seq === searchSeq) toast(err.message, "bad"); return; }
    if (seq !== searchSeq) return;     // the search changed while this one was answering
    showResults(res);
  };
  input.addEventListener("input", debounce(run, 200));
  m.body.addEventListener("change", (ev) => {
    if (ev.target.id === "dir-state") { query.state = ev.target.value; run(); }
  });

  onAction(m.el, {
    choose: async ({ id }) => {
      if (!byId.has(id)) byId.set(id, await get(`/api/directory/${encodeURIComponent(id)}`));
      confirmInstitution(m, byId.get(id), profileId);
    },
    "show-more": async ({ total }, btn) => {
      const seq = searchSeq;
      btn.disabled = true;
      let res;
      try { res = await get("/api/directory", { q: query.q, limit: PAGE, offset: shown.length, ...(query.state ? { state: query.state } : {}) }); }
      catch (err) { toast(err.message, "bad"); btn.disabled = false; return; }
      if (seq !== searchSeq) return;
      res.results.forEach((i) => byId.set(i.id, i));
      shown = [...shown, ...res.results];
      m.body.querySelector("#dir-grid").insertAdjacentHTML("beforeend", res.results.map((i) => institutionButton(i).value).join(""));
      if (shown.length >= Number(total) || !res.results.length) btn.parentElement.remove();
      else btn.disabled = false;
    },
    records: ({ name }) => openRecordsRequest(m, { facility: name ?? facility(), profileId }),
    "print-letter": () => m.letter?.print(),
    "copy-letter": () => m.letter?.copy(),
    custom: () => customServer(m, profileId),
    import: () => { m.close(); location.hash = "#/sources?add=import"; },
    back: () => { m.close(); openAddHealthSystem(profileId); },
    go: async ({ id }, btn) => {
      const label = btn.textContent;
      btn.disabled = true;
      btn.innerHTML = '<span class="spinner"></span> Preparing secure sign-in…';
      try {
        const res = await post("/api/connections/ehr", { institution_id: id, profile_id: profileId });
        leaveForSignIn(res.auth_url, () => { btn.disabled = false; btn.textContent = label; });
      } catch (err) { toast(err.message, "bad"); btn.disabled = false; btn.textContent = label; }
    },
    discover: async () => {
      const url = m.body.querySelector("#c-url").value.trim();
      const out = m.body.querySelector("#c-out");
      out.textContent = "Discovering…";
      try { const cfg = await post("/api/connections/discover", { fhir_base_url: url }); out.textContent = JSON.stringify(cfg, null, 2); }
      catch (err) { out.textContent = err.message; }
    },
    "custom-go": async (_, btn) => {
      const url = m.body.querySelector("#c-url").value.trim();
      const cid = m.body.querySelector("#c-client").value.trim();
      btn.disabled = true;
      try {
        const res = await post("/api/connections/ehr", { fhir_base_url: url, client_id: cid, profile_id: profileId });
        leaveForSignIn(res.auth_url, () => { btn.disabled = false; });
      } catch (err) { toast(err.message, "bad"); btn.disabled = false; }
    },
  });
}

function confirmInstitution(m, inst, profileId) {
  m.setBody(html`
    <div class="stack">
      <div><h2>${inst.name}</h2>
        <div class="small muted">${[institutionPortal(inst), institutionPlace(inst)].filter(Boolean).join(", ")}</div></div>
      ${inst.available && inst.sign_in_problem ? signInProblem(inst) : modeExplainer(inst)}
      ${inst.available ? html`<div class="small muted">Read-only access to your records.${info("Demographics, conditions, medications, allergies, lab results, vitals, immunizations, visits, procedures, clinical notes, imaging reports, care team, care plans, devices and insurance.", "what gets shared")}</div>` : ""}
      <div class="row between wrap"><button class="btn" data-action="back">Back</button>
        ${!inst.available ? html`<div class="row wrap"><button class="btn" data-action="records" data-name="${inst.name}">Write a records request</button>
              <button class="btn btn-primary" data-action="import">Import a record file</button></div>`
          : inst.sign_in_problem && !inst.sign_in_problem.stale ? html`<div class="row wrap"><button class="btn" data-action="go" data-id="${inst.id}">Try anyway</button>
              <button class="btn" data-action="records" data-name="${inst.name}">Write a records request</button>
              <button class="btn btn-primary" data-action="import">Import a record file</button></div>`
          : html`<button class="btn btn-primary" data-action="go" data-id="${inst.id}">Continue</button>`}</div>
      ${inst.mode === "simulated" ? html`<p class="tiny faint">Change how ${inst.platform_label} connects in Settings → Developer.</p>` : ""}
    </div>`);
}

function customServer(m) {
  m.setBody(html`
    <div class="stack">
      <p class="muted">Any SMART on FHIR (R4) patient-access endpoint. Register a client ID there with the redirect URI <code>${location.origin}/callback</code>.</p>
      <div><label class="label" for="c-url">FHIR base URL</label><input class="input" id="c-url" placeholder="https://fhir.example.org/r4"></div>
      <div><label class="label" for="c-client">Client ID</label><input class="input" id="c-client"></div>
      <div class="row"><button class="btn" data-action="discover">Test discovery</button><span class="grow"></span>
        <button class="btn" data-action="back">Back</button><button class="btn btn-primary" data-action="custom-go">Connect</button></div>
      <pre class="raw" id="c-out" style="min-height:40px"></pre>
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
    go.disabled = true;
    error.hidden = true;
    try {
      await post("/api/connections/garmin", { profile_id: profileId, api_key: key });
      m.close();
      toast("Garmin connected", "good");
      done();
    } catch (err) {
      error.textContent = err.message;
      error.hidden = false;
      go.disabled = false;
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
      ${away && !blocked ? html`<p class="small muted">Away from home: in the app's <b>Settings</b> → <b>Addresses</b> → <b>Away from home</b>, enter <code>${away.url}</code> to sync over Tailscale.</p>` : ""}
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
      <p class="src-files-none">The Android app can't open files yet. To add one, open <b>${location.origin}</b> in a browser.</p><div id="imp-status" role="status"></div></section>`;
  }
  const touch = matchMedia("(pointer: coarse)").matches;
  return html`<section class="src-files" id="import-card">
    <h2>Add a file</h2>
    <label class="src-drop" data-drop>${icon("upload")}
      <span class="src-drop-say">${touch ? "PDF, photo or export" : "Drop any file here"}</span>
      <span class="btn btn-sm">${touch ? "Choose a file" : "Choose a file…"}</span>
      <input type="file" id="imp-file" multiple aria-label="Choose files to add"></label>
    <div id="imp-status" role="status"></div>
    <ul class="src-takes">
      <li><b>Lab reports and documents</b><span>PDF, photo or scan</span></li>
      <li><b>Patient portal downloads</b><span>C-CDA, XDM or FHIR</span></li>
      ${embedded ? "" : html`<li><b>Apple Health${info("On your iPhone, open the Health app, tap your photo, then Export All Health Data.", "the Apple Health export")}</b><span>export.zip</span></li>`}
    </ul>
  </section>`;
}

/** For pages: a lab report, whose results are read and checked, or a document that's kept as it is. Resolves to null if closed. */
function askWhat(files) {
  const many = files.length > 1;
  return new Promise((resolve) => {
    let picked = null;
    const m = modal({ title: many ? `Add ${files.length} files` : "Add this file", onClose: () => resolve(picked), body: html`
      <p class="src-file-name">${many ? files.map((f) => f.name).join(", ") : files[0].name}</p>
      <div class="choices">
        <button type="button" class="choice" data-kind="lab" autofocus><span class="grow"><b>${many ? "Pages of one lab report" : "A lab report"}</b>
          <span>Its results are read, and you check each one before it's saved.</span></span>${icon("chevronRight")}</button>
        <button type="button" class="choice" data-kind="document"><span class="grow"><b>${many ? "Separate documents" : "Another document"}</b>
          <span>Kept as it is: a letter, a dentist's records, an X-ray.</span></span>${icon("chevronRight")}</button>
      </div>` });
    m.body.addEventListener("click", (e) => {
      const b = e.target.closest("[data-kind]");
      if (b) { picked = b.dataset.kind; m.close(); }
    });
  });
}

/**
 * What became of an import: progress while it runs, then how it went. Also picks one up again after leaving the page.
 * `show` puts it in the page's import box, whichever box that is by then: the list is drawn again while an import runs.
 */
async function watchImport(job_id, show, refresh, left) {
  let misses = 0;
  for (;;) {
    await new Promise((r) => setTimeout(r, 800));
    // The import carries on on the server; once the page is left there's nothing here to update.
    if (left()) return;
    let job;
    try { job = await get(`/api/imports/${job_id}`, undefined, { fresh: true }); misses = 0; }
    catch (err) {
      // A moment without an answer (the server busy with a big import) isn't a failure; a lasting one is.
      if (err.status || ++misses > 10) throw err;
      continue;
    }
    if (job.status === "error" || job.status === "interrupted") { show(html`<div class="banner bad">${job.error}</div>`); return; }
    if (job.status === "completed") {
      const r = job.result || {};
      const leftAside = Object.values(r.types?.skipped || {}).reduce((a, b) => a + b, 0);
      const notes = [r.flagged ? `Kept but out of your charts, because they can't be right: ${plural(r.flagged, "reading")}.` : "",
        r.rejected ? `Couldn't be read: ${plural(r.rejected, "row")}.` : "",
        r.clinical?.not_read ? `Couldn't be read: ${plural(r.clinical.not_read, "health record")}.` : "",
        r.unread ? `Couldn't be read: ${r.unread}.` : "",
        leftAside ? `Skipped, as Syntropy Health doesn't use these kinds of record: ${plural(leftAside, "record")}.` : ""].filter(Boolean).join(" ");
      const missing = r.warning || r.rejected || r.clinical?.not_read || r.unread || r.skipped_files?.length;
      show(html`<div class="banner ${missing ? "warn" : "info"}">${icon(missing ? "alert" : "check")}<div class="grow">Imported ${plural(r.inserted || 0, "new sample")} (${plural(r.samples || 0, "sample")} read)${r.clinical ? ` and ${plural(r.clinical.records, "clinical record")}` : ""}.
        ${r.warning ? html`<div>${r.warning}</div>` : ""}${notes ? html`<div class="small muted">${notes}</div>` : ""}
        ${r.skipped_files?.length ? html`<p class="small">Left out because they're far larger than an export's files should be: ${r.skipped_files.join(", ")}.</p>` : ""}</div></div>`);
      refresh();
      return;
    }
    show(html`<p>Importing… ${plural(job.processed, "sample")} processed</p><div class="progress working"><div></div></div>`);
  }
}

// ------------------------------------------------------------------ view
const group = (title, rows, cls = "") => (rows.length ? html`<section class="src-group ${cls}"><h2>${title}</h2><div class="src-rows">${rows}</div></section>` : "");

// What went wrong with the last sign-in, for a little while, in case this page is drawn afresh just after coming back.
let lastProblem = null;
const PROBLEM_STAYS_MS = 60000;

export async function render({ el, params, state, navigate }) {
  const profile = state.profile;
  mount(el, loading(4));
  let pollTimer = null;
  let gone = false;                       // the page was left: an answer still on its way draws nothing
  let shown = { all: [], devices: [] };   // what the page is showing, for the "⋯" menus
  const removing = new Map();             // sources on their way out, and what's being done, kept when the page is drawn again
  const showRemoving = () => {
    for (const [id, word] of removing) {
      const row = el.querySelector(`#conn-${CSS.escape(id)}`);
      if (!row) continue;
      row.classList.add("is-going");
      row.inert = true;
      const line = row.querySelector(".src-line");
      if (line) mount(line, html`<span class="spinner"></span><span>${word}…</span>`);
    }
  };
  const setRemoving = (id, word) => {
    if (word) removing.set(id, word); else removing.delete(id);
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
    const [conns, devs, dir] = await Promise.all([
      get("/api/connections", { profile: profile.id, include_disconnected: true }, { fresh }),
      get("/api/devices", { profile: profile.id }, { fresh }),
      get("/api/directory/featured").catch(() => null),   // only for the directory's size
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
    const appAdd = setToolbar([{ id: "add", title: "Add a Source", symbol: "plus", menu: addMenu() }]);
    // The keyboard stays where it was: this is drawn again while something updates.
    const had = el.contains(document.activeElement) ? document.activeElement : null;
    const place = had && (had.id ? `#${had.id}` : had.dataset.action ? `[data-action="${had.dataset.action}"]${had.dataset.id ? `[data-id="${CSS.escape(had.dataset.id)}"]` : ""}` : "");
    mount(el, html`
      <div class="page-head src-head"><div><h1>Sources</h1>${summary ? html`<p id="src-summary" class="src-summary">${summary}</p>` : ""}</div>
        ${appAdd || !all.length ? "" : html`<button class="btn ${broken.length ? "" : "btn-primary"} src-head-add" data-action="add" aria-haspopup="menu" aria-expanded="false">${icon("plus")} Add a source</button>`}</div>
      <div id="src-banner"></div>
      <div class="src-layout">
        <div class="src-connected">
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
    if (place) $(place, el)?.focus({ preventScroll: true });
    showRemoving();
    wireUploads();
    resumeImport();
    renderBanner();
    showArrived(all);
    clearTimeout(pollTimer);
    // While a source syncs, look again shortly (a failed look tries again rather than stopping).
    if (all.some((c) => c.syncing)) pollTimer = setTimeout(() => refresh(true).catch(() => { if (!gone) pollTimer = setTimeout(() => refresh(true), 5000); }), 1500);
  };

  // What the import box says: progress, then how the last import went. The list is drawn again while an import runs
  // (a source syncing) and once it's done, so it's kept here and put back in the box each time, never in one now gone.
  let importNote = "";
  const showImport = (content) => {
    importNote = content || "";
    mount($("#imp-status", el), importNote);
  };

  // An import in progress, or one a restart cut off in the last day, is found again rather than forgotten with the page.
  let importLookedFor = false;
  const resumeImport = async () => {
    if (importLookedFor) return;
    importLookedFor = true;
    const { imports = [] } = await get("/api/imports", { profile: profile.id }, { fresh: true }).catch(() => ({}));
    const job = imports[0];
    if (!job || !$("#imp-status", el) || gone) return;
    if (["queued", "running"].includes(job.status)) watchImport(job.id, showImport, () => refresh(true), () => gone).catch(() => {});
    else if (job.status === "interrupted" && job.finished_at > Date.now() / 1000 - 86400) showImport(html`<div class="banner warn">${icon("alert")}<div class="grow">${job.filename}: ${job.error}</div></div>`);
  };

  let arriving = null;
  /** When a new source has finished its first download: what came in, and where to go from here. */
  const showArrived = async (all) => {
    const c = arriving && (all.find((x) => x.id === arriving) || all.filter((x) => x.kind === "ehr").sort((a, b) => b.created_at - a.created_at)[0]);
    if (!c || c.syncing) return;
    arriving = null;
    const counts = (await get(`/api/connections/${encodeURIComponent(c.id)}`, undefined, { fresh: true }).catch(() => ({}))).record_counts || [];
    if (!counts.length || gone) return;
    bannerShown = html`<div class="banner info"><div class="grow"><b>${c.display_name}</b>: ${counts.map((x) => `${x.count.toLocaleString()} ${x.label.toLowerCase()}`).join(", ")}.</div>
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

  /** A file of data: the server says what's in it. An Apple Health export then takes a while, and reports on itself. */
  const importData = async (file) => {
    const form = new FormData();
    form.append("file", file);
    form.append("profile_id", profile.id);
    showImport(html`<p>Adding ${file.name}…</p><div class="progress working"><div></div></div>`);
    try {
      const r = await api("/api/imports/file", { method: "POST", form });
      if (r.job_id) { await watchImport(r.job_id, showImport, refresh, () => gone); return true; }
      const kept = r.kept_both ? ` ${plural(r.kept_both, "record")} differed from what's here, so both were kept.` : "";
      const again = r.unchanged ? ` ${plural(r.unchanged, "record")} already here.` : "";
      if (r.already_imported) toast("This file has already been imported, so nothing changed.");
      else if (r.matched_earlier) toast(`Updated the earlier import from this source: ${plural(r.inserted, "new record")}, ${plural(r.updated, "change")}${r.removed ? `, ${r.removed} taken back` : ""}`, "good");
      else toast(`Imported ${plural(r.inserted, "new record")}.${again}${kept}`, "good");
      // Kept for the list drawn again with the new file in it.
      showImport(r.warnings?.length ? html`<div class="banner warn"><div class="grow"><b>Imported ${plural(r.records, "record")}, with something to check.</b>
        ${r.warnings.map((w) => html`<p>${w}</p>`)}</div></div>` : "");
      await refresh();
      return true;
    } catch (err) { showImport(html`<div class="banner bad"><div class="grow"><b>${file.name} wasn't added.</b><p>${err.message}</p></div></div>`); return false; }
  };

  const openDocuments = ([file, ...more]) => openDocumentEntry(profile, (res) => {
    if (more.length) openDocuments(more);
    else navigate(`#/records/notes?open=${encodeURIComponent(res.record_id)}`);
  }, { file });

  /** Whatever was dropped or chosen, each file to where it goes. One at a time, stopping at one that can't be read. */
  let taking = false;
  const take = async (files) => {
    if (!files.length || taking) return;
    taking = true;
    try {
      const words = files.find(isText);
      const rest = files.filter((f) => !isText(f));
      if (words && rest.length) toast(`${words.name} wasn't added. Save it as a PDF, then add that.`, "warn");
      else if (words) { showImport(html`<div class="banner bad"><div class="grow"><b>${words.name} wasn't added.</b><p>Save it as a PDF, then add that.</p></div></div>`); return; }
      for (const file of rest.filter((f) => !isPage(f))) if (!(await importData(file)) || gone) return;
      const pages = rest.filter(isPage);
      if (!pages.length) return;
      const what = await askWhat(pages);
      if (what === "lab") openLabEntry(profile, (address) => navigate(address), { files: pages });
      else if (what === "document") openDocuments(pages);
    } finally { taking = false; }
  };

  const wireUploads = () => {
    if (importNote) mount($("#imp-status", el), importNote);
    // The value is cleared each time, so choosing the same file again after a failure counts as a choice.
    $("#imp-file", el)?.addEventListener("change", (e) => { const files = [...e.target.files]; e.target.value = ""; take(files); });
  };

  // A file can be let go anywhere on the page: the box only says so. A dialog over the page has its own way with files.
  const takesDrops = (e) => e.dataTransfer?.types?.includes("Files") && $("#imp-file", el) && !document.querySelector(".overlay")
    && !document.documentElement.hasAttribute("data-view-only");
  const over = (on) => $("[data-drop]", el)?.classList.toggle("over", on);
  const drops = {
    dragover: (e) => { if (takesDrops(e)) { e.preventDefault(); over(true); } },
    dragleave: (e) => { if (!e.relatedTarget) over(false); },
    drop: (e) => { if (!takesDrops(e)) return; e.preventDefault(); over(false); take([...e.dataTransfer.files]); },
  };
  for (const [name, run] of Object.entries(drops)) document.addEventListener(name, run);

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
  if (params.get("add") === "ehr") openAddHealthSystem(profile.id);
  if (params.get("add") === "iphone" || params.get("add") === "phone") openPairing(profile).catch((err) => toast(err.message, "bad"));
  if (params.get("add") === "import") whenShown(() => show("#import-card", "#imp-file"));
  if (params.get("add") === "wearable") whenShown(() => show("#src-add", "#src-add h2"));

  const handlers = {
    "add-ehr": () => openAddHealthSystem(profile.id),
    add: (_, btn) => dropdown(btn, addMenu().flatMap(({ items }, i) => [...(i ? ["-"] : []), ...items.map((it) => ({
      label: it.label || it.title, icon: ADD_ICONS[it.id] || "watch", run: it.run }))])),
    menu: ({ id }, btn) => {
      const c = shown.all.find((x) => x.id === id);
      if (c) dropdown(btn, sourceMenu(c, shown.devices.filter((d) => d.connection_id === id), (name, data) => handlers[name](data, btn)));
    },
    history: async ({ id }) => {
      try {
        await post(`/api/connections/${id}/fetch-history`);
        toast("Bringing in older history");
        await refresh(true);
      } catch (err) { toast(err.message, "bad"); }
    },
    sync: async ({ id }, btn) => {
      const row = shown.all.find((c) => c.id === id);
      if (btn.dataset.action === "sync") { btn.disabled = true; if (btn.matches(".btn-icon")) mount(btn, html`<span class="spinner"></span>`); }
      const when = el.querySelector(`#conn-${CSS.escape(id)} .src-when`);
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
      } catch (err) { toast(err.message, "bad"); }
      if (!gone) await refresh(true);     // the row shows how it went (and the button comes back)
    },
    reconnect: async ({ id }) => {
      if (shown.all.find((x) => x.id === id)?.provider === "garmin") return openGarminKey(profile.id, () => refresh(true));
      const res = await post(`/api/connections/${id}/reconnect`);
      leaveForSignIn(res.auth_url);
    },
    details: async ({ id }) => {
      const c = await get(`/api/connections/${id}`, undefined, { fresh: true });
      const notes = c.last_run?.stats?.warnings || [];
      modal({
        title: `What came in from ${c.display_name}`,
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
        title: `Removed by ${c?.display_name || "this source"}`,
        wide: true,
        body: html`<div class="stack"><p class="muted">These are out of your record. They're kept here for ${Math.round(keep_days / 30)} months in case you want one back.</p>
          ${items.length ? items.map(row) : html`<p class="muted">Nothing here.</p>`}</div>`,
      });
      m.el.addEventListener("click", async (e) => {
        const btn = e.target.closest("[data-put-back]");
        if (!btn) return;
        btn.disabled = true;
        try {
          await post(`/api/connections/${id}/removed/${btn.dataset.putBack}/restore`);
          btn.closest("[data-row]").remove();
          toast("Put back in your record", "good");
          if (!gone) refresh(true);
        } catch (err) { btn.disabled = false; toast(err.message, "bad"); }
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
        try { await del(`/api/connections/${id}`, query); } catch (err) { setRemoving(id, null); toast(err.message, "bad"); return; }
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
      if (res.auth_url) leaveForSignIn(res.auth_url);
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
    off();
    clearTimeout(pollTimer);
    for (const [name, run] of Object.entries(drops)) document.removeEventListener(name, run);
  };
}
