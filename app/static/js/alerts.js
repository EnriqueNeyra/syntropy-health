// Alerts: things that need the person's attention (a source to reconnect, records from someone else, new out-of-range
// results), collected for the current profile and shown behind the bell in the top bar instead of across every page.

import { api, get } from "./api.js";
import { isSample } from "./sample.js";
import { fmtDate, html, icon, mount, plural, rangeSaid, signed, isoDay } from "./ui.js";

// Earlier versions kept what was seen and dismissed in each browser; the server keeps it now, so clearing alerts on
// the computer also clears them in the iPhone app. Anything still in this browser is handed over once.
const OLD_KEYS = { seen: "syntropy-alerts-seen", dismissed: "syntropy-alerts-dismissed" };

let alerts = [];
let answer = null;               // whether the server has said what they are: null until it has answered, false when it couldn't be asked
let profileId = null;            // whose alerts these are
let onScreen = () => profileId;  // whose the bell should show: the person the app has open (it says how to tell)
let asked = 0;                   // each refresh's turn: only the latest one's answer is shown
let listeners = [];
let seen = new Set();
let dismissed = new Set();

function takeOldIds(kind) {
  try {
    const ids = JSON.parse(localStorage.getItem(OLD_KEYS[kind]) || "[]");
    localStorage.removeItem(OLD_KEYS[kind]);
    return Array.isArray(ids) ? ids.filter((i) => typeof i === "string").slice(-400) : [];
  } catch { return []; }
}

async function loadState(id) {
  const old = { seen: takeOldIds("seen"), dismissed: takeOldIds("dismissed") };
  const res = old.seen.length || old.dismissed.length
    ? await api(`/api/profiles/${id}/alerts`, { method: "POST", body: old, keepCache: true })
    : await get(`/api/profiles/${id}/alerts`, {}, { fresh: true });
  return { seen: new Set(res.seen), dismissed: new Set(res.dismissed) };
}

function saveState(change) {
  if (profileId) api(`/api/profiles/${profileId}/alerts`, { method: "POST", body: change, keepCache: true }).catch(() => {});
}

const STALE_PHONE_DAYS = 3;
const UPDATE_REMINDER_DAYS = 30;
const STALE_DAYS = { ehr: 7, wearable: 3 };

/** A connected source that hasn't synced for longer than it should have. */
export const isStale = (c) => !c.access_ended && STALE_DAYS[c.kind] && c.last_sync_at
  && ["active", "error"].includes(c.status) && Date.now() / 1000 - c.last_sync_at > STALE_DAYS[c.kind] * 86400;
const ADULT_REMINDER_MONTHS = 6;

/** Someone looked after who is nearly an adult (or is one): their record could be theirs. A reminder for whoever manages
 *  them; nothing changes until they invite them. */
function growingUp(profile, status) {
  const age = status?.adult_age;
  if (!age || !profile?.birth_date || profile.signs_in || profile.access !== "manage" || profile.relationship !== "child") return null;
  const born = new Date(`${profile.birth_date}T00:00:00`);
  const turns = new Date(born.getFullYear() + age, born.getMonth(), born.getDate());
  const soon = new Date(turns);
  soon.setMonth(soon.getMonth() - ADULT_REMINDER_MONTHS);
  if (Number.isNaN(turns.getTime()) || Date.now() < soon.getTime()) return null;
  const when = fmtDate(turns.getTime() / 1000);
  return { id: `adult:${profile.id}:${age}`, level: "info", icon: "users",
           title: Date.now() < turns.getTime() ? `${profile.name} turns ${age} on ${when}` : `${profile.name} turned ${age} on ${when}`,
           text: "You can invite them to sign in and keep their own record.",
           href: "#/settings/people", action: "Open People" };
}

/** Builds the alert list from the profile's summary and connections. */
// A source that always refuses the same thing says so at every sync: dismissing that holds until it says something else.
function textKey(lines) {
  let key = 0;
  for (const ch of [...lines].sort().join("\n")) key = (Math.imul(31, key) + ch.codePointAt(0)) | 0;
  return (key >>> 0).toString(36);
}

function collect({ profile, summary, connections, status }) {
  const out = [];
  const grown = growingUp(profile, status);
  if (grown) out.push(grown);
  const conflict = summary?.identity_conflict || [];
  if (conflict.length) {
    out.push({
      id: `identity:${conflict.map((p) => p.full_name).join("|")}`, level: "warn", icon: "alert",
      title: "These records belong to different people",
      text: conflict.map((p) => `${p.full_name || "Unnamed patient"}${p.birth_date ? ` (born ${fmtDate(p.birth_date)})` : ""} from ${p.sources.join(", ")}`).join("; "),
      href: "#/sources", action: "Review sources",
    });
  }
  for (const c of isSample(profile) ? [] : connections || []) {      // its sources are made up: nothing to sign in to again
    const age = c.last_sync_at ? Math.floor((Date.now() / 1000 - c.last_sync_at) / 86400) : 0;
    if (c.access_ended) {
      // A one-time import (healow): a gentle nudge each month, never a warning. Dismissing it lasts until the next one.
      if (c.last_sync_status === "partial") {
        out.push({ id: `conn:${c.id}:unfinished:${Math.floor(c.last_sync_at)}`, level: "warn", icon: "sources", title: `${c.display_name} didn't finish importing`,
                   text: "Access ran out before everything came in. Sign in again to finish.", href: "#/sources", action: "Open Sources" });
      } else if (c.last_sync_status === "error" && c.status !== "needs_reauth") {
        out.push({ id: `conn:${c.id}:failed:${Math.floor(c.last_sync_at)}`, level: "warn", icon: "sources", title: `${c.display_name} couldn't be imported`,
                   text: "The last import didn't work. Sign in again to try it again.", href: "#/sources", action: "Open Sources" });
      } else if (age >= UPDATE_REMINDER_DAYS) {
        out.push({ id: `conn:${c.id}:update:${Math.floor(c.last_sync_at)}:${Math.floor(age / UPDATE_REMINDER_DAYS)}`, level: "info", icon: "sources",
                   title: `Update ${c.display_name}?`, text: `Its records here are from ${fmtDate(c.last_sync_at)}. Sign in again to bring in anything new.`,
                   href: "#/sources", action: "Open Sources" });
      }
    } else if (c.status === "needs_reauth") {
      out.push({ id: `conn:${c.id}:reauth`, level: "warn", icon: "sources", title: `Reconnect ${c.display_name}`,
                 text: c.credentials_unreadable ? "Its saved sign-in can't be read: the encryption key changed. Put the key back, or sign in again."
                   : "Access expired, so new records aren't coming in.", href: "#/sources", action: "Reconnect" });
    } else if (c.status === "error") {
      out.push({ id: `conn:${c.id}:error:${c.last_sync_at || ""}`, level: "bad", icon: "sync", title: `${c.display_name} couldn't sync`,
                 text: c.last_error || "The last sync failed.", href: "#/sources", action: "Open Sources" });
    } else if (c.kind === "device" && c.status === "active" && c.last_sync_at && Date.now() / 1000 - c.last_sync_at > STALE_PHONE_DAYS * 86400) {
      // A paired phone that has gone quiet: usually the app hasn't been opened, or the server was unreachable from it.
      const store = c.metadata?.platform === "android" ? "Health Connect" : "Apple Health";
      out.push({ id: `conn:${c.id}:stale:${Math.floor(c.last_sync_at / 86400)}`, level: "warn", icon: "phone",
                 title: `No ${store} data since ${fmtDate(c.last_sync_at)}`,
                 text: "Open the Syntropy Health app on that phone to catch up.",
                 href: "#/sources", action: "Open Sources" });
    } else if (isStale(c)) {
      out.push({ id: `conn:${c.id}:old:${Math.floor(c.last_sync_at / 86400)}`, level: "info", icon: "sources", title: `${c.display_name} last synced ${fmtDate(c.last_sync_at)}`,
                 text: `Nothing has come in from it for ${Math.floor((Date.now() / 1000 - c.last_sync_at) / 86400)} days.`, href: "#/sources", action: "Open Sources" });
    }
    if (!c.access_ended && c.last_sync_status === "partial" && c.status === "active" && c.last_warnings?.length) {
      out.push({ id: `conn:${c.id}:partial:${textKey(c.last_warnings)}`, level: "info", icon: "sources", title: `${c.display_name} synced in part`,
                 text: c.last_warnings.join(" "), href: "#/sources", action: "Open Sources" });
    }
  }
  for (const p of status?.problems || []) {
    // Dismissing one lasts the day: it's still true tomorrow, and matters more than anything else here.
    out.push({ id: `problem:${p.id}:${isoDay()}`, level: "bad", icon: "alert", title: p.title, text: p.text, href: "#/settings/general", action: "Open Settings" });
  }
  // About the whole server, not a person: with the owner's own alerts only, so dismissing it once is the end of it.
  if (status?.never_backed_up && profile.id === status.account?.profile_id) {
    out.push({ id: "backup:never", level: "info", icon: "download", title: "No backup yet",
               text: "If this computer is lost or fails, a backup brings your records back.", href: "#/settings/data/backup", action: "Set up backups" });
  }
  if (status?.update) {
    out.push({ id: `update:${status.update.version}`, level: "info", icon: "download", title: `Syntropy Health ${status.update.version} is available`,
               text: status.update.installs ? "Install it from Settings." : "Settings shows how to update this installation.",
               href: "#/settings/general/updates", action: "Update" });
  }
  // Old results stay on the Overview, marked as old, but a decade-old cholesterol isn't news. The list has critical ones first.
  for (const l of summary?.flagged_labs || []) {
    if (l.older) continue;
    const word = /low/.test(l.interpretation) ? "low" : /high/.test(l.interpretation) ? "high" : "out of range";
    const critical = /^critical/.test(l.interpretation) ? ". The lab marked this critical" : "";
    out.push({ id: `lab:${l.id}`, level: "lab", icon: "flask", title: `${l.title} is ${word}`,
               text: `${signed(l.value_text)}${l.ref_text ? ` (range ${rangeSaid(l.ref_text)})` : ""}, ${fmtDate(l.effective_at)}${["preliminary", "registered"].includes(String(l.status).toLowerCase()) ? ", preliminary, may change" : ""}${critical}`,
               href: `#/trends/labs?${l.code ? `code=${encodeURIComponent(l.code)}` : `title=${encodeURIComponent(l.title)}`}`, action: "See trend" });
  }
  return out;
}

/** How to tell which person the app has open: alerts worked out for anyone else are never shown. */
export function alertsFollow(currentProfileId) { onScreen = currentProfileId; }

/** Another person: their alerts start empty, at once, rather than showing the last person's until theirs have loaded. */
function switchTo(id) {
  if (id === profileId) return;
  profileId = id;
  alerts = [];
  answer = null;
  seen = new Set();
  dismissed = new Set();
  listeners.forEach((fn) => fn());
}

let again = null;           // asks for them once more, when they couldn't be had
/** Recomputes the alerts. `known`: the sources, from a page that has just asked for them. */
export async function refreshAlerts(profile, status, known = null) {
  // A page still loading for the person switched away from has nothing to say about the one on screen now.
  if (!profile || profile.id !== onScreen()) return;
  switchTo(profile.id);
  const turn = ++asked;
  again = () => { answer = null; listeners.forEach((fn) => fn()); refreshAlerts(profile, status); };
  let next = null;
  try {
    const [summary, connections, marks] = await Promise.all([
      get("/api/summary/alerts", { profile: profile.id }),
      known || get("/api/connections", { profile: profile.id }).then((r) => r.connections),
      loadState(profile.id),
    ]);
    next = { marks, list: collect({ profile, summary, connections, status }) };
  } catch { /* said below, unless there's an earlier answer */ }
  // Asked again since (or switched person while loading): that answer is the one to show.
  if (turn !== asked || profile.id !== profileId || profile.id !== onScreen()) return;
  // One moment without the server doesn't empty the bell: what it showed is still theirs, and it asks again in a while.
  if (!next && answer) return;
  ({ seen, dismissed } = next ? next.marks : { seen: new Set(), dismissed: new Set() });
  alerts = next ? next.list.filter((a) => !dismissed.has(a.id)) : [];
  answer = !!next;
  listeners.forEach((fn) => fn());
}

export function onAlertsChange(fn) { listeners.push(fn); return () => { listeners = listeners.filter((f) => f !== fn); }; }

/** The alerts to show: none while they're someone else's (another person was opened, or someone else signed in). */
const shown = () => (profileId === onScreen() ? alerts : []);

export function unreadCount() {
  return shown().filter((a) => !seen.has(a.id)).length;
}

export function markAllSeen() {
  const fresh = shown().filter((a) => !seen.has(a.id)).map((a) => a.id);
  if (!fresh.length) return;
  fresh.forEach((id) => seen.add(id));
  saveState({ seen: fresh });
  listeners.forEach((fn) => fn("seen"));
}

export function dismiss(id) {
  dismissed.add(id);
  saveState({ dismissed: [id] });
  alerts = alerts.filter((a) => a.id !== id);
  listeners.forEach((fn) => fn());
}

/** That there's nothing to see to is only said once the server has said so. */
function nothingToShow() {
  const said = profileId === onScreen() ? answer : null;
  if (said === null) return html`<div class="empty small" role="status">Loading…</div>`;
  if (!said) return html`<div class="empty small" role="status"><p>Your alerts couldn't be loaded.</p>
    <button class="btn btn-sm" type="button" data-alerts-again>Try again</button></div>`;
  return html`<div class="empty small"><span class="alert-icon good" style="margin:0 auto 8px">${icon("check")}</span>
    <b>You're all caught up.</b></div>`;
}

/** The panel's contents. Unread alerts are marked, so opening the panel shows what's new before it's cleared. */
export function renderPanel(el) {
  const alerts = shown();
  const labs = alerts.filter((a) => a.level === "lab");
  const other = alerts.filter((a) => a.level !== "lab");
  const item = (a) => html`<div class="alert-item ${seen.has(a.id) ? "" : "unread"}">
      <span class="alert-icon ${a.level}">${icon(a.icon)}</span>
      <a class="grow" href="${a.href}" data-close-alerts>
        <div class="alert-title">${a.title}</div><div class="alert-text">${a.text}</div></a>
      <button class="btn btn-ghost btn-icon btn-sm" data-dismiss="${a.id}" aria-label="Dismiss" title="Dismiss">${icon("x")}</button>
    </div>`;
  mount(el, html`
    <div class="popover-head"><b>Alerts</b><span class="small muted">${alerts.length ? plural(alerts.length, "item") : ""}</span></div>
    <div class="popover-body">
      ${alerts.length ? "" : nothingToShow()}
      ${other.map(item)}
      ${labs.length ? html`<div class="popover-label">Out-of-range results</div>${labs.map(item)}` : ""}
    </div>`);
  el.querySelector("[data-alerts-again]")?.addEventListener("click", () => again?.());
}
