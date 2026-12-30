import { api, del, get, put, whenBack } from "../api.js";
import { isStale, refreshAlerts } from "../alerts.js";
import { haptic } from "../app.js";
import { barChart, listLine, responsive, sparkline } from "../charts.js";
import { arrange, glider, masonry, MAX_ROWS, SIZES } from "../dash-grid.js";
import { moodLabel } from "./journal.js";
import { openRecord } from "./record-detail.js";
import { inWords } from "./records.js";
import { flagWord, isFlagged, splitUnit } from "./trend-tools.js";
import { duration, openWorkout } from "./workouts.js";
import {
  $, $$, ageText, askAgain, capitalize, confirmDialog, easeHeight, emptyState, facts, fmtDate, fmtDateTime, fmtNum, fmtSince, holdPlace, html, icon, loading, modal, mount, onAction,
  plural, prefersStill, rangeSaid, raw, recordDate, resultStatus, sourceName, toast, isoDay, hold,
} from "../ui.js";
import { displayUnit, fmtMeasure, recordValue, unitSystem } from "../units.js";

function greeting() {
  const h = new Date().getHours();
  return h >= 5 && h < 12 ? "Good morning" : h >= 12 && h < 18 ? "Good afternoon" : "Good evening";   // up late: still evening
}

/** Hours as "7h 5m" (rounded to the minute first, so 7.999 h is "8h 0m", not "7h 60m"). */
export function hoursText(value) {
  const total = Math.round(value * 60);
  return total < 60 ? `${total}m` : `${Math.floor(total / 60)}h ${total % 60}m`;
}

/** A wearable metric's value as text, in the chosen units (no unit symbol: see metricUnit). */
export function metricValue(m, value) {
  if (value === null || value === undefined) return "—";
  if (m.unit === "h") return hoursText(value);
  if (m.metric === "step_count" || m.unit === "kcal" || m.unit === "score") return fmtNum(value, 0);
  return fmtMeasure(value, m.unit, m.metric, { withUnit: false });
}

/** The unit symbol shown after a metric's value ("" for durations, scores and feet-and-inches heights). */
export function metricUnit(m) {
  if (m.unit === "h" || m.unit === "score") return "";
  if (m.metric === "height" && unitSystem() === "us") return "";
  return displayUnit(m.unit, m.metric);
}

/** One number: what it is, the latest value, and how the last month went. */
export function tile(m, extra = "", goal = null) {
  // The date is only worth the space when the latest value isn't from today.
  const when = m.latest.day !== isoDay() ? fmtDate(m.latest.day).replace(/,? \d{4}$/, "") : m.latest.partial ? "So far" : "";
  return html`<div class="card tile" ${extra}>
    <div class="k"><span class="truncate">${m.label}</span>${when ? html`<span class="faint">${when}</span>` : ""}</div>
    <div class="v">${metricValue(m, m.latest.value)}<small>${metricUnit(m)}</small></div>
    <div class="s">${when ? html`<span class="tile-when">${when}</span>` : ""}<span>7-day avg ${metricValue(m, m.avg_7d)}</span>${goal ? html`<span class="tile-goal">Goal met ${goal.met} of ${goal.days} days${goal.streak >= 3 ? `, ${goal.streak} in a row` : ""}</span>` : ""}</div>
    ${raw(sparkline(m.spark))}
  </div>`;
}

// ------------------------------------------------------------------ insights
// Earlier versions kept what was hidden in each browser. The server keeps it now, so hiding something here hides it on
// the phone too. Anything still in this browser is handed over once.
const HIDDEN_KEY = "syntropy-insights-hidden";
function takeOldHidden() {
  try {
    const ids = JSON.parse(localStorage.getItem(HIDDEN_KEY) || "[]");
    localStorage.removeItem(HIDDEN_KEY);
    return Array.isArray(ids) ? ids.filter((i) => typeof i === "string").slice(-200) : [];
  } catch { return []; }
}
function hideOnServer(profileId, ids) {
  return api("/api/insights/hidden", { method: "POST", query: { profile: profileId }, body: { ids } });
}
async function loadInsights(profileId) {
  const old = takeOldHidden();
  if (old.length) await hideOnServer(profileId, old).catch(() => {});
  return get("/api/insights", { profile: profileId }, old.length ? { fresh: true } : {});
}
export function hideInsight(profileId, id) { return hideOnServer(profileId, [id]).catch(() => {}); }

/** An insight's sentence. Ones about a measurement are written here, so the numbers are in the person's units. */
export function insightText(i) {
  const d = i.data || {};
  const m = { metric: d.metric, unit: d.unit };
  const v = (x) => `${metricValue(m, x)}${metricUnit(m) ? ` ${metricUnit(m)}` : ""}`;
  if (i.kind === "change") return `${i.title.split(" is ")[0]} was typically ${v(d.recent)} over the last ${d.days} days, ${d.recent > d.usual ? "up" : "down"} from your usual ${v(d.usual)}.`;
  if (i.kind === "sleep" && d.bedtime && d.spread_min != null) {
    // The usual bedtime in the reader's clock (8:57 PM, or 20:57), not the server's.
    const [h, min] = String(d.bedtime).split(":").map(Number);
    const at = Number.isFinite(h) && Number.isFinite(min)
      ? new Date(2000, 0, 1, h, min).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" }) : d.bedtime;
    return `Your bedtime varied by about ±${d.spread_min} minutes over the last two weeks (usually around ${at}).`;
  }
  if (i.kind === "goal" && d.unit) return `You met this goal (${d.direction === "min" ? "at least" : "at most"} ${v(d.target)}) on ${d.met} of the last ${d.days} days${d.streak >= 3 ? `, ${d.streak} in a row` : ""}.`;
  return i.text;
}

/** One thing that changed: what, in a sentence, and the line it's about. The row opens its chart. */
export function insightItem(i, { hide = true, line = "" } = {}) {
  return html`<div class="insight ${i.kind === "critical" ? "critical" : ""} ${i.link ? "clickable" : ""}">
    <div class="insight-say">${i.link ? html`<a class="insight-title" href="${i.link}">${i.title}</a>` : html`<div class="insight-title">${i.title}</div>`}
      <p>${insightText(i)}</p></div>
    ${line}
    ${hide ? html`<button class="btn btn-ghost btn-icon insight-hide" data-action="hide-insight" data-id="${i.id}" aria-label="Hide: ${i.title}" title="Hide">${icon("x")}</button>` : ""}
  </div>`;
}

/** What the latest lab results come to. "All" only when every one of them was checked against a range. */
export function labStatusText(s) {
  if (!s?.total) return "No lab results on record.";
  if (s.in_range === s.total) return `All ${s.total} latest results were in range.`;
  const unchecked = s.not_assessed ? ` ${s.not_assessed} had no range to compare with.` : "";
  return `${s.in_range} of ${s.total} latest results were in range${s.flagged ? `, ${s.flagged} out of range` : ""}.${unchecked}`;
}

/** How long ago, in the words of someone reading a result: "about 3 years ago". */
function ageWords(when) {
  const years = (Date.now() - new Date(when).getTime()) / (365.25 * 86400000);
  return years >= 2 ? `about ${Math.round(years)} years ago` : `about ${Math.round(years * 12)} months ago`;
}

const LIST_MAX = 5;
const DEFAULT_TILES = 4;   // numbers shown until the person arranges their own: one row, or two on a phone
// Which ones, when there are more: a person has a word for these. The rest are in Add.
const FIRST_TILES = ["sleep_duration", "resting_heart_rate", "step_count", "hrv_rmssd", "hrv_sdnn"];

// ------------------------------------------------------------------ what sections are made of
/** A section: its name over a flat panel, as in Sources and Settings, with the way to all of it beside the name. */
const section = (name, body, { href, more = "View all", beside = "" } = {}) => html`<section class="widget" aria-label="${name}">
    <header class="widget-head"><h2>${name}</h2>${beside}${href ? html`<a class="widget-more" href="${href}" aria-label="${more}, ${name}">${more}${icon("chevronRight")}</a>` : ""}</header>
    <div class="widget-panel">${body}</div>
  </section>`;

/** A section of rows, the first few of them. With no rows it's only there if `none` says something the record says. */
function listSection(name, items, row, { none = "", href, more = "View all" } = {}) {
  if (!items.length && !none) return "";
  return section(name, items.length ? html`<div class="list">${items.slice(0, LIST_MAX).map(row)}</div>` : html`<p class="widget-none">${none}</p>`,
    { href, more: items.length > LIST_MAX && more === "View all" ? `View all ${items.length}` : more });
}

/** The name of a drug with its strength and form lighter: "Lisinopril" and "10 MG Oral Tablet". */
export function drugName(title) {
  const m = String(title || "").match(/^(\S.*?)\s+(\d[\d.,/-]*\s*(?:mg|mcg|ug|µg|g|ml|meq|mmol|unt|units?|iu|%)\b.*)$/i);
  return m ? html`${m[1]} <span class="drug-form">${m[2]}</span>` : title;
}
/** Where a result's small line goes once the results have loaded (fillLines). */
const lineFor = (code, title) => html`<span class="row-line" data-line="${code || title}"></span>`;
/** The same line for a wearable number, whose last month is already here. */
function metricLine(m) {
  if (!m?.spark) return "";
  const day = (back) => isoDay(new Date(Date.now() - back * 86400000));
  return html`<span class="row-line">${raw(listLine(m.spark.map((v, i) => [day(m.spark.length - 1 - i), v])))}</span>`;
}

/** One of the figures in a panel of them (vitals). */
const figure = (name, value, flag, when, attrs) => html`<div class="figure clickable" ${attrs}><span>${name}</span><b>${value}</b>${flag ? html`<span class="out-of-range">${flag}</span>` : ""}${when ? html`<em>${when}</em>` : ""}</div>`;

// ------------------------------------------------------------------ cards
// Each card: what the Add dialog calls it, its size until the person changes it, whether it's shown until the person
// changes that, what data it needs, and how it draws ("" when there's nothing in it: it then takes no room). New cards appear
// (per their default) for everyone. Cards marked records draw from medical records. Single numbers (steps, sleep, HRV…)
// are items of their own, "m:<metric>".
export const WIDGETS = [
  { id: "insights", title: "What's changed", desc: "What's changed from your normal across sleep, heart, training and labs", size: "m", on: true,
    needs: ["insights"], first: true,
    render: (d) => {
      const items = d.insights?.insights || [];
      if (!items.length) return "";
      // What the lab marked critical is never folded away.
      const shown = d.allInsights ? items.length : Math.max(4, items.filter((i) => i.kind === "critical").length);
      return section("What's changed", html`<div class="insights">${items.slice(0, shown).map((i) => insightItem(i, {
        line: i.data?.code ? lineFor(i.data.code) : metricLine(d.metrics.get(i.data?.metric)) }))}</div>
        ${items.length > shown ? html`<button class="widget-rest" data-action="all-insights">Show ${items.length - shown} more</button>` : ""}`);
    } },
  { id: "start", title: "Add another source", desc: "What else you can connect, until two sources are", size: "m", on: true, needs: [],
    render: (d) => {
      if ((d.connections || []).length >= 2 || d.viewOnly) return "";
      const kinds = new Set((d.connections || []).map((c) => c.kind));
      const steps = [["ehr", "Connect a health system", "#/sources?add=ehr"], ["device", "Pair your phone", "#/sources?add=iphone"],
        ["wearable", "Link a wearable", "#/sources?add=wearable"], ["import", "Import a file", "#/sources?add=import"]].filter(([k]) => !kinds.has(k));
      return section("Add another source", html`<div class="list">${steps.map(([, label, href]) => html`<a class="list-item clickable" href="${href}"><span class="grow title">${label}</span>${icon("chevronRight")}</a>`)}</div>`,
        { beside: html`<button class="btn btn-ghost btn-icon btn-sm" data-action="remove" data-id="start" aria-label="Hide this" title="Hide">${icon("x")}</button>` });
    } },
  { id: "new", title: "New since you last looked", desc: "Visits, diagnoses, medications, notes and results that have arrived", size: "xl", on: true, needs: ["newRecords"], records: true, first: true,
    render: (d) => {
      const n = d.newRecords;
      if (!n || (!n.groups.length && !n.imported.length && !n.older)) return "";
      return section("New since you last looked", html`
          ${n.imported.map((i) => html`<p class="widget-line">Imported ${plural(i.count, "record")} from ${String(i.source).replace(/^Imported · /, "")}</p>`)}
          ${n.groups.length ? html`<div class="new-groups">${n.groups.map((g) => html`<div class="new-group"><h3>${g.label}${g.count > 1 ? html` <span>${g.count}</span>` : ""}</h3>
            ${g.items.map((r) => html`<div class="new-item clickable" data-action="record" data-id="${r.id}" role="link" tabindex="0">
              <span class="title">${r.title}</span>${r.value_text ? html`<span class="value">${splitUnit(r.value_text)}${isFlagged(r.interpretation) ? html` <span class="out-of-range">${flagWord(r.interpretation)}</span>` : ""}</span>` : ""}
              ${facts(r.effective_at && fmtDate(r.effective_at), sourceName(r.source_name))}</div>`)}
            ${g.count > g.items.length ? html`<p class="meta">and ${g.count - g.items.length} more</p>` : ""}</div>`)}</div>` : ""}
          ${n.older ? html`<p class="widget-line muted">${plural(n.older, "older record")} also arrived.</p>` : ""}`,
        { beside: html`<button class="btn btn-sm" data-action="seen-new">Mark as seen</button>` });
    } },
  { id: "goals", title: "Goals", desc: "The last 7 days against your daily goals. Set one from any chart in Trends", size: "m", on: true, needs: ["goals"],
    render: (d) => {
      const list = d.goals?.progress || [];
      const of = (g) => ({ metric: g.metric, unit: g.unit });
      return list.length ? section("Goals", html`<div class="list">${list.map((g) => html`<a class="list-item clickable goal-row" href="#/trends?metric=${g.metric}">
          <div class="grow"><div class="title">${g.label}</div>
            ${facts(`${g.direction === "min" ? "At least" : "At most"} ${metricValue(of(g), g.target)} ${metricUnit(of(g))}`, g.streak >= 3 ? `${g.streak} days in a row` : "")}</div>
          <span class="goal-days" aria-hidden="true">${g.history.slice(-7).map((h) => html`<i class="${h.met ? "met" : h.partial ? "open" : ""}" title="${fmtDate(h.day)}: ${metricValue(of(g), h.value)}"></i>`)}</span>
          <span class="value">${g.met} of ${g.days}<span class="sr-only"> days met</span></span></a>`)}</div>`, { beside: html`<span class="widget-note">Last 7 days</span>` }) : "";
    } },
  { id: "sleep", title: "Sleep", desc: "Hours asleep each night for the last two weeks", size: "m", on: true, needs: ["sleep"],
    render: (d) => {
      const nights = d.sleep.points;
      if (!nights.length) return "";
      const last = nights.at(-1);
      return section("Sleep", html`<div class="widget-lead"><b>${metricValue({ unit: "h" }, last.value)}</b><span>${fmtDate(last.day).replace(/,? \d{4}$/, "")}</span></div>
        <div class="widget-body"><div class="widget-chart" data-chart="sleep"></div></div>`, { href: "#/trends?metric=sleep_duration", more: "Sleep trends" });
    },
    draw: (el, d, item) => {
      const box = el.querySelector("[data-chart=sleep]");
      return box && responsive(box, () => barChart(box, d.sleep.points, { unit: "h", avg: d.sleep.stats.mean, label: "Sleep", digits: 1, noTable: true, tick: (v) => `${v}h`,
        height: item.rows ? Math.max(120, box.clientHeight) : 150, format: (v) => metricValue({ unit: "h" }, v) }), { tall: Boolean(item.rows) });
    } },
  { id: "journal", title: "How you've been feeling", desc: "Your latest check-ins, moods and symptoms from the Journal", size: "m", on: true, needs: ["events"],
    render: (d) => listSection("How you've been feeling", d.events.events, (e) => {
      const word = e.category === "stateOfMind" && e.value != null ? moodLabel(e.value) : e.value_label;
      const day = isoDay(new Date(e.start_date));
      return html`<a class="list-item clickable" href="#/journal?from=${day}&to=${day}"><div class="grow"><div class="title">${e.name === "State of Mind" ? "Mood" : e.name}</div>
          ${facts(fmtDateTime(e.start_date))}</div>${word ? html`<span class="row-word">${word}</span>` : ""}</a>`;
    }, { href: "#/journal", more: "Journal" }) },
  { id: "workouts", title: "Recent workouts", desc: "Your latest workouts from the phone apps and wearables", size: "m", on: true, needs: ["workouts"],
    render: (d) => listSection("Recent workouts", d.workouts.workouts, (w) => html`
      <div class="list-item clickable" data-action="workout" data-id="${w.id}">
        <div class="grow"><div class="title">${w.name}</div>${facts(fmtDateTime(w.start_date), sourceName(w.source_name))}</div>
        <span class="row-figure">${w.distance_m ? splitUnit(fmtMeasure(w.distance_m, "m", "distance_walking_running")) : ""}</span>
        <span class="row-figure">${duration(w.duration_s)}</span>
      </div>`, { href: "#/workouts", more: "All workouts" }) },
  { id: "labs", title: "Lab results", desc: "How your latest results compare with their ranges, and the ones that are high or low", size: "m", on: true, needs: ["summary"], records: true,
    render: (d) => {
      const s = d.summary.lab_status, out = d.summary.flagged_labs;
      if (!s?.total) return "";
      const rest = [s.flagged && s.in_range ? `${s.in_range} in range` : "", s.not_assessed && (s.flagged || s.in_range) ? `${s.not_assessed} with no range to compare with` : ""].filter(Boolean);
      const lead = s.flagged ? [s.flagged, `of ${s.total} latest results out of range`] : s.in_range ? [s.in_range, `of ${s.total} latest results in range`] : [s.total, `latest ${s.total === 1 ? "result" : "results"}, with no range to compare with`];
      return section("Lab results", html`<div class="widget-lead"><b>${lead[0]}</b><span>${lead[1]}</span>${rest.length ? html`<em>${rest.join(", ")}</em>` : ""}</div>
        ${out.length ? html`<div class="list">${out.slice(0, LIST_MAX).map((l) => html`
          <div class="list-item clickable ${l.older ? "older" : ""}" data-action="lab" data-code="${l.code || ""}" data-title="${l.title}">
            <div class="grow"><div class="title">${l.title}</div>${facts(l.older ? `${fmtDate(l.effective_at)}, ${ageWords(l.effective_at)}` : fmtDate(l.effective_at), l.ref_text ? `Range ${rangeSaid(l.ref_text)}` : "")}
              ${inWords(l.value_text || "") ? html`<div class="meta row-words">${l.value_text}</div>` : ""}${l.override ? html`<div class="meta">You said: ${l.override.text}</div>` : ""}</div>
            ${inWords(l.value_text || "") ? "" : lineFor(l.code, l.title)}
            <div class="value">${inWords(l.value_text || "") ? "" : splitUnit(l.value_text)}<span class="out-of-range">${flagWord(l.interpretation)}</span>${resultStatus(l.status)}</div>
          </div>`)}</div>` : ""}
        ${out.length > LIST_MAX ? html`<p class="widget-rest">${out.length - LIST_MAX} more out of range in <a href="#/trends/labs">Trends</a>.</p>` : ""}`,
        { href: "#/trends/labs", more: "Lab trends" });
    } },
  { id: "medications", title: "Medications", desc: "Medications your records list as current, and any that may be out of date", size: "m", on: true, needs: ["summary"], records: true,
    render: (d) => listSection("Medications", [...d.summary.active_medications, ...(d.summary.medications_to_check || [])], (m) => html`
      <div class="list-item clickable" data-action="record" data-id="${m.id}">
        <div class="grow"><div class="title">${drugName(m.title)}</div>${facts(m.med_reason || m.value_text, m.group_note, m.med_tier === "check" && m.details?.as_needed ? "As needed" : "")}</div>
        ${m.med_tier === "check" ? html`<span class="row-word warn-text">May be out of date</span>` : m.details?.as_needed ? html`<span class="row-word">As needed</span>` : ""}
      </div>`, { href: "#/records/medications" }) },
  { id: "conditions", title: "Active conditions", desc: "Diagnoses from your health records", size: "m", on: true, needs: ["summary"], records: true,
    render: (d) => {
      const unsure = d.summary.unconfirmed_conditions || [], unstated = d.summary.conditions_status_unknown || [];
      return listSection("Active conditions", [...d.summary.active_conditions, ...unsure, ...unstated], (c) => html`
        <div class="list-item clickable" data-action="record" data-id="${c.id}">
          <div class="grow"><div class="title">${c.title}${unsure.includes(c) ? html` <span class="tag">Unconfirmed</span>` : unstated.includes(c) ? html` <span class="tag">Status not stated</span>` : ""}</div>
            ${c.status_note ? facts(c.status_note) : ""}</div>
          ${c.details?.onset_text || c.effective_at ? html`<span class="row-when">Since ${c.details?.onset_text || fmtDate(c.effective_at)}</span>` : ""}
        </div>`, { href: "#/records/conditions", none: d.summary.visit_diagnoses?.length ? `No active conditions listed. ${d.summary.visit_diagnoses.length} recorded at visits, under Records.` : "" });
    } },
  { id: "allergies", title: "Allergies", desc: "Allergies and intolerances", size: "m", on: true, needs: ["summary"], records: true,
    render: (d) => listSection("Allergies", d.summary.allergies, (a) => html`
      <div class="list-item clickable" data-action="record" data-id="${a.id}">
        <div class="grow"><div class="title">${a.title}</div>${facts(a.status_note || a.narrative)}</div>
        ${a.details?.criticality === "high" ? html`<span class="row-word out-of-range">Marked high risk</span>` : html`<span class="row-word">${capitalize(a.details?.category || "allergy")}</span>`}
      </div>`, { href: "#/records/allergies", none: d.summary.allergy_note || "" }) },
  { id: "vitals", title: "Latest vitals", desc: "Blood pressure, weight and other measurements from your visits", size: "m", on: true, needs: ["summary"], records: true,
    render: (d) => {
      // The newest six. One out of range is never among those left out.
      const all = d.summary.latest_vitals;
      let room = 6 - all.filter((v) => isFlagged(v.interpretation)).length;
      const list = all.filter((v) => isFlagged(v.interpretation) || room-- > 0);
      const more = all.length + (d.summary.vitals_more || 0) - list.length;
      if (!list.length) return "";
      // One date over all of them when they were all taken then; otherwise each says its own.
      const day = fmtDate(list[0].effective_at), same = list.every((v) => fmtDate(v.effective_at) === day);
      return section("Latest vitals", html`<div class="figures">${list.map((v) => figure(v.title, splitUnit(recordValue(v)), flagWord(v.interpretation), same ? "" : fmtDate(v.effective_at),
        html`data-action="vital" data-code="${v.code || ""}" data-title="${v.title}"`))}</div>
        ${more > 0 ? html`<p class="widget-rest">${more} more in <a href="#/records/vitals">Records</a>.</p>` : ""}`,
        { beside: same ? html`<span class="widget-note">${day}</span>` : "", href: "#/trends/vitals", more: "Vital trends" });
    } },
  { id: "visits", title: "Visits", desc: "Appointments and hospital stays, planned and past", size: "m", on: true, needs: ["summary"], records: true,
    render: (d) => {
      const soon = d.summary.upcoming_encounters || [];
      return listSection("Visits", [...soon, ...d.summary.recent_encounters], (e) => html`
        <div class="list-item clickable" data-action="record" data-id="${e.id}">
          <span class="row-date">${fmtDate(e.effective_at)}</span>
          <div class="grow"><div class="title">${e.title}</div>${facts((e.details?.clinicians || [])[0], sourceName(e.source_name))}</div>
          ${soon.includes(e) ? html`<span class="row-word">Upcoming</span>` : ""}
        </div>`, { href: "#/timeline", more: "Timeline" });
    } },
  { id: "immunizations", title: "Immunizations", desc: "Vaccines on record, newest first", size: "m", on: false, needs: ["summary"], records: true,
    render: (d) => listSection("Immunizations", d.summary.immunizations || [], (i) => html`
      <div class="list-item clickable" data-action="record" data-id="${i.id}">
        <div class="grow title">${i.title}</div><span class="row-when">${recordDate(i)}</span></div>`, { href: "#/records/immunizations" }) },
  { id: "sources", title: "Sources", desc: "Each connected source and when it was last updated", size: "m", on: false, needs: ["conns"],
    render: (d) => listSection("Sources", d.connections, (c) => html`
      <a class="list-item clickable" href="#/sources"><div class="grow title">${sourceName(c.display_name)}</div>
        ${c.access_ended ? html`<span class="row-when">Imported ${fmtSince(c.last_sync_at)}</span>` : c.status === "needs_reauth" ? html`<span class="row-when warn-text">Reconnect needed</span>`
          : c.status === "error" ? html`<span class="row-when bad-text">Update failed</span>` : html`<span class="row-when">Updated ${fmtSince(c.last_sync_at)}</span>`}</a>`,
      { href: "#/sources", more: "Manage sources" }) },
];
const BY_ID = new Map(WIDGETS.map((w) => [w.id, w]));
// How wide an item is on the Overview's grid: a quarter, half, three quarters or all of it (half or all on a phone). Its height
// is what its content needs, until the person drags a corner to give it a number of rows.
const isMetric = (id) => id.startsWith("m:");
const NOTHING_NEW = { groups: [], imported: [], older: 0 };
// How long the page waits for a section after all the others are in.
const PART_MS = 1200;
const rowsOf = (v) => (Number.isInteger(v) && v >= 1 && v <= MAX_ROWS ? v : undefined);
const MAX_ITEMS = 60;
// What a new Overview shows, in order: what's new, the day's numbers, what's changed, what's on the medical record, and
// then the rest. Whatever has nothing in it takes no room, so without a wearable the medical record comes first.
const RECORD_CARDS = ["insights", "labs", "medications", "conditions", "visits", "allergies", "vitals"];
/** The numbers a new Overview starts with, out of the ones there are. */
export function firstTiles(headline, without = []) {
  const rank = (m) => (FIRST_TILES.indexOf(m) + 1 || FIRST_TILES.length + 1);
  return headline.map((h) => h.metric).filter((m) => !without.includes(m)).sort((a, b) => rank(a) - rank(b)).slice(0, DEFAULT_TILES);
}

/** The saved layout, with cards added since it was saved placed at the end (shown if they're on by default). Layouts
 * saved before numbers could be placed one by one kept them in a "today" row; its numbers take its place. */
export function resolveLayout(saved, defaultMetrics, { sleepFirst = false, alertFirst = false } = {}) {
  const out = [];
  const seen = new Set();
  const push = (item) => { if (!seen.has(item.id) && out.length < MAX_ITEMS) { seen.add(item.id); out.push(item); } };
  const tiles = (metrics) => metrics.forEach((m) => push({ id: `m:${m}`, visible: true, size: "s" }));
  if (!saved) tiles(defaultMetrics);
  for (const s of saved || []) {
    if (s.id === "today") { if (s.visible !== false) tiles(s.options?.metrics?.length ? s.options.metrics : defaultMetrics); continue; }
    if (isMetric(s.id)) { push({ id: s.id, visible: s.visible !== false, size: SIZES.includes(s.size) ? s.size : "s", rows: rowsOf(s.rows) }); continue; }
    const def = BY_ID.get(s.id);
    if (def) push({ id: s.id, visible: s.visible !== false, size: SIZES.includes(s.size) ? s.size : def.size, rows: rowsOf(s.rows) });
  }
  // New cards marked first (What's changed) go to the top, the rest after what's there.
  const front = [];
  for (const w of WIDGETS) {
    if (seen.has(w.id)) continue;
    if (w.first && saved) { seen.add(w.id); front.push({ id: w.id, visible: w.on, size: w.size }); } else push({ id: w.id, visible: w.on, size: w.size });
  }
  if (!saved) {
    const pick = (id) => out.find((i) => i.id === id);
    const early = [pick("new"), ...(alertFirst ? [pick("insights")] : []), ...(sleepFirst ? [Object.assign(pick("sleep"), { rows: 2 })] : []), ...out.filter((i) => isMetric(i.id)), ...RECORD_CARDS.filter((id) => !alertFirst || id !== "insights").map(pick)];
    return [...early, ...out.filter((i) => !early.includes(i))];
  }
  return [...front, ...out].slice(0, MAX_ITEMS);
}

/** The layout after `id` was moved on the page, whose sections are now in the order `ids`. It moves alone: what isn't on the page
 * (nothing in it today, or removed) keeps its place, for when it is. */
export function reordered(layout, ids, id) {
  const shown = new Set(ids);
  const from = layout.filter((w) => shown.has(w.id)).findIndex((w) => w.id === id), to = ids.indexOf(id);
  if (from < 0 || to < 0 || from === to) return layout;
  const rest = layout.filter((w) => w.id !== id);
  // Just past the last one it went by.
  const at = to < from ? rest.findIndex((w) => w.id === ids[to + 1]) : rest.findIndex((w) => w.id === ids[to - 1]) + 1;
  return [...rest.slice(0, at), layout.find((w) => w.id === id), ...rest.slice(at)];
}

// ------------------------------------------------------------------ page
export async function render({ el, state, navigate, again, was, whenFree }) {
  mount(el, loading(4));
  const profile = state.profile;
  // The summary, sources, goals and the default numbers are needed whatever the layout, so they load alongside it.
  // So do the insights, the slowest to work out: most layouts show them, and waiting for the layout first held up the page.
  const early = { summary: get("/api/summary", { profile: profile.id }), conns: get("/api/connections", { profile: profile.id }),
    bio: get("/api/biometrics/overview", { profile: profile.id, brief: true }) };
  for (const p of Object.values(early)) p.catch(() => {});      // said by the page, when it comes to it
  // The rest belongs to one section each, asked for once however often it's needed. One that can't be had says so in its own
  // place, and one that's slow comes into it when it's ready: neither holds up the page.
  const PARTS = {
    goals: () => get("/api/goals", { profile: profile.id }),
    insights: () => loadInsights(profile.id),
    sleep: () => get("/api/biometrics/daily", { profile: profile.id, metric: "sleep_duration", days: 14 }),
    workouts: () => get("/api/biometrics/workouts", { profile: profile.id, days: 30, limit: LIST_MAX }),
    events: () => get("/api/biometrics/events", { profile: profile.id, view: "journal", days: 30, limit: 20 }),
    newRecords: () => get("/api/new-records", { profile: profile.id }),
  };
  const parts = new Map();        // name: { state: "coming", "here" or "failed", done }
  const part = (name) => {
    if (!parts.has(name) || parts.get(name).state === "failed") {
      const it = { state: "coming" };
      it.done = PARTS[name]().then((got) => { data[name] = got; it.state = "here"; }, (err) => { it.state = "failed"; it.err = err; });
      parts.set(name, it);
    }
    return parts.get(name);
  };
  const data = { allInsights: was?.allInsights };
  part("goals");        // on the number tiles too
  part("insights");
  // Without it there's no page: how it starts out, in its place, would be saved over the person's own with the next change.
  const asked = get(`/api/profiles/${profile.id}/overview`);
  // Which sections there are is known before what's in the numbers.
  asked.then(({ widgets }) => (widgets ? widgets.filter((w) => w.visible && BY_ID.has(w.id)) : WIDGETS.filter((w) => w.on))
    .flatMap((w) => BY_ID.get(w.id).needs).filter((n) => PARTS[n]).forEach(part)).catch(() => {});
  const [saved, defaults, summary] = await Promise.all([asked, early.bio, early.summary]);
  const hasRecords = Object.values(summary.counts || {}).some((n) => n > 0);
  // Without medical records, last night and the two weeks before it lead, with the other numbers beside them.
  const lastSleep = defaults.headline.find((h) => h.metric === "sleep_duration")?.latest?.day;
  const sleepFirst = !hasRecords && Boolean(lastSleep) && lastSleep >= isoDay(new Date(Date.now() - 12 * 86400000));
  const startLayout = () => resolveLayout(null, firstTiles(defaults.headline, sleepFirst ? ["sleep_duration"] : []),
    { sleepFirst, alertFirst: (data.insights?.insights || []).some((i) => i.kind === "critical") });
  let layout = saved.widgets ? resolveLayout(saved.widgets, firstTiles(defaults.headline)) : startLayout();
  let stopCharts = [];
  let editing = false;

  const metricIds = () => layout.filter((w) => w.visible && isMetric(w.id)).map((w) => w.id.slice(2));
  const load = async () => {
    const needs = layout.filter((w) => w.visible && !isMetric(w.id)).flatMap((w) => BY_ID.get(w.id).needs).filter((n) => PARTS[n]);
    const wanted = metricIds();
    const have = new Set(defaults.headline.map((h) => h.metric));
    const coming = needs.map(part);
    // Always loaded: the empty state and the line on how current it is depend on them.
    [data.summary, data.conns, data.bio] = await Promise.all([early.summary, early.conns, wanted.every((m) => have.has(m)) ? defaults
      : get("/api/biometrics/overview", { profile: profile.id, brief: true, tiles: wanted.join(",") })]);
    // Usually all are in by now, or nearly. Then the page comes whole. In the place of one that has them it always does.
    const goals = part("goals").done, all = Promise.all([...coming.map((p) => p.done), goals]), after = (ms) => new Promise((r) => { setTimeout(r, ms); });
    await (again ? all : Promise.race([all, after(PART_MS)]));
    // A goal is a line on its number's tile, which makes every row taller: quick to answer, so it's worth a little longer.
    if (!again) await Promise.race([goals, after(2 * PART_MS)]);
    const lost = again && was?.parts.find((n) => parts.get(n)?.state === "failed");
    if (lost) throw parts.get(lost).err;
    data.connections = data.conns.connections;
    data.viewOnly = profile.access === "view";
    data.metrics = new Map([...defaults.headline, ...data.bio.headline].map((h) => [h.metric, h]));
  };

  /** What an item shows, or null when it has nothing to show (records not connected, a number with no data). */
  const content = (w) => {
    if (isMetric(w.id)) {
      const m = data.metrics.get(w.id.slice(2));
      const goal = (data.goals?.progress || []).find((g) => g.metric === m?.metric && g.days);
      return m ? tile(m, html`data-action="metric" data-metric="${m.metric}" role="link" tabindex="0"`, goal) : null;      // (quietCards while editing)
    }
    const def = BY_ID.get(w.id);
    if (def.records && !hasRecords) return null;
    const lacking = def.needs.filter((n) => PARTS[n] && !data[n]);
    if (lacking.length) {
      const failed = lacking.some((n) => parts.get(n)?.state === "failed");
      // Room is only kept for what's sure to fill it: a box that turns out empty is gone again, and all below it moves up.
      if (!failed && !editing && !(w.id === "insights" || (w.id === "sleep" && data.metrics.has("sleep_duration")))) return null;
      return section(def.title, failed
        ? html`<div class="widget-none" role="status">This couldn't be loaded. <button class="btn btn-sm" data-action="again" data-id="${w.id}">Try again</button></div>`
        : html`<div class="widget-none" role="status" aria-label="Loading"><div class="skeleton" style="height:64px"></div></div>`);
    }
    const out = def.render(data);
    return out && out.value ? out : null;
  };
  const title = (w) => (isMetric(w.id) ? data.metrics.get(w.id.slice(2))?.label || w.id.slice(2) : BY_ID.get(w.id).title);

  // Always there, shown while editing, so starting and finishing an edit changes nothing else on the page.
  const itemControls = (w) => html`<div class="dash-controls">
      <button class="dash-handle" data-handle aria-label="Move ${title(w)}. Use the arrow keys to move it.">${icon("grip")}</button>
      <button class="dash-remove" data-action="remove" data-id="${w.id}" aria-label="Remove ${title(w)}" title="Remove">${icon("x")}</button>
    </div>
    ${["tl", "tr", "bl"].map((c) => html`<span class="dash-corner ${c}" data-corner="${c}" aria-hidden="true"></span>`)}
    <button class="dash-corner br" data-corner="br" aria-label="Resize ${title(w)}. Use the arrow keys to resize it."></button>`;

  /** How current this is. Something to act on is said in place of the time. */
  const syncNote = () => {
    const connections = data.connections;
    if (!connections.length) return "";
    const issues = connections.filter((c) => !c.access_ended && (c.status === "needs_reauth" || c.status === "error"));
    const syncing = connections.some((c) => c.syncing);
    const lastSync = connections.map((c) => c.last_sync_at).filter(Boolean).sort().pop();
    const oldest = connections.filter(isStale).sort((a, b) => a.last_sync_at - b.last_sync_at)[0];
    const partly = connections.filter((c) => !c.access_ended && c.last_sync_status === "partial" && c.status === "active");
    const act = !syncing && (issues.length ? `${plural(issues.length, "source")} need${issues.length === 1 ? "s" : ""} attention`
      : oldest ? `${sourceName(oldest.display_name)} last updated ${fmtSince(oldest.last_sync_at)}` : partly.length ? `${sourceName(partly[0].display_name)} updated in part` : "");
    return html`<a class="sync-note ${act ? "act" : ""}" href="#/sources">${syncing ? html`<span class="spinner"></span>` : act ? icon("alert") : ""}
      <span>${syncing ? "Updating…" : act || `${plural(connections.length, "source")}${lastSync ? `, updated ${fmtSince(lastSync)}` : ""}`}</span></a>`;
  };
  const headActions = () => (editing ? html`<button class="btn btn-sm btn-ghost" data-action="reset">Reset</button>
      <button class="btn btn-sm" data-action="add">${icon("plus")} Add</button>
      <button class="btn btn-sm btn-primary" data-action="done">${icon("check")} Done</button>`
    : html`${syncNote()}<button class="btn btn-sm" data-action="edit">${icon("sliders")} Edit</button>`);
  const EDIT_HINT = html`<div class="banner">${icon("grip")}<div class="grow">Drag anything to move it, or a corner to resize it.</div></div>`;

  const draw = () => {
    const { summary, bio, connections } = data;
    const conflict = summary.identity_conflict || [];
    const identity = conflict.length ? null : summary.identities[0];   // don't guess age/sex from someone else's chart
    const years = ageText(profile.birth_date || identity?.birth_date);
    const first = profile.name.split(" ")[0];
    // Someone else's Overview (a child, a parent you look after, someone who shares with you) is headed with their name:
    // the greeting is for whoever is signed in.
    const self = !state.status?.account || state.status.account.profile_id === profile.id;
    const heading = self ? `${greeting()}, ${first}` : profile.name;

    if (!connections.length && !bio.has_samples) {
      mount(el, html`<div class="page-head"><div><h1>${heading}</h1></div></div>
        ${data.viewOnly ? html`<div class="card">${emptyState("Nothing here yet", `${profile.name}'s records and numbers show here once there are some.`)}</div>` : html`<div class="start">
          <section class="card start-main"><h2>Start with your medical records</h2>
            <p>Labs, medications, conditions and visits from your patient portals.</p>
            <a class="btn btn-primary" href="#/sources?add=ehr">Find my health system</a></section>
          <div class="widget-panel">${[
            ["Connect a device", "Apple Health, Oura, WHOOP, Garmin or Google Health", "#/sources"],
            ["Import a file", "A lab report, a scan, a portal download or an Apple Health export", "#/sources?add=import"],
          ].map(([t, text, href]) => html`<a class="list-item clickable" href="${href}"><span class="grow"><span class="title">${t}</span><span class="meta">${text}</span></span>${icon("chevronRight")}</a>`)}</div>
          <p class="onboard-note">${icon("shieldCheck")}<span>Everything stays on the computer that runs Syntropy Health.</span></p></div>`}`);
      return;
    }

    const items = layout.filter((w) => w.visible).map((w) => ({ w, out: content(w) })).filter((x) => x.out);
    const about = [years, identity?.gender ? capitalize(identity.gender) : null].filter(Boolean);
    mount(el, html`
      <div class="page-head overview-head">
        <div><h1>${heading}</h1>${about.length ? html`<p class="facts">${about.map((a) => html`<span>${a}</span>`)}</p>` : ""}</div>
        <div class="dash-actions" id="dash-actions">${headActions()}</div>
      </div>
      ${conflict.length ? html`<div class="banner warn">${icon("alert")}<div class="grow"><b>These records name different people:</b>
        ${conflict.map((p) => `${p.full_name || "unnamed patient"}${p.birth_date ? ` (born ${fmtDate(p.birth_date)})` : ""}`).join(", ")}.
        <a href="#/sources">Review sources</a></div></div>` : ""}
      <div class="dash-hint" id="dash-hint">${editing ? EDIT_HINT : ""}</div>
      ${items.length ? html`<div class="dash ${editing ? "editing" : ""}" id="dash">${items.map(({ w, out }) => html`
          <div class="dash-item size-${w.size} ${isMetric(w.id) ? "is-tile" : ""}" data-id="${w.id}" ${raw(w.rows ? `data-rows="${w.rows}" style="--rows:${w.rows}"` : "")}>
            <div class="dash-inner">${out}${itemControls(w)}</div></div>`)}</div>`
        : html`<div class="card">${!customized || (!hasRecords && !defaults.headline.length)
          ? emptyState("Nothing here yet", "Lab results, medications and a wearable's numbers show here once there are some.", data.viewOnly ? "" : html`<a class="btn btn-primary" href="#/sources">${icon("plus")} Add a source</a>`)
          : emptyState("Nothing to show", "Some sections are hidden.", html`<button class="btn btn-primary" data-action="add">${icon("plus")} Add sections</button>`)}</div>`}`);
    fillLines();
    stopCharts.forEach((stop) => stop());
    stopCharts = items.map(({ w }) => (!isMetric(w.id) && BY_ID.get(w.id).draw?.(el, data, w))).filter(Boolean);
    const grid = $("#dash", el);
    dash = null;
    if (grid) {
      dash = masonry(grid);
      stopCharts.push(dash.stop);
      if (editing) quietCards(grid, true);
    }
  };
  let dash = null;
  /** The small line beside a result: how it has gone. Read once the page is up, into room kept for it. */
  let results = null;
  const fillLines = async () => {
    const spots = $$("[data-line]", el);
    if (!spots.length) return;
    results ??= get("/api/observations", { profile: profile.id, category: "labs", spark: true }).then((r) => r.items, () => { results = null; return []; });      // asked for again the next time
    const found = await results;
    for (const spot of spots) {
      const it = found.find((o) => o.codes?.includes(spot.dataset.line) || o.key === spot.dataset.line || o.title === spot.dataset.line);
      if (it) mount(spot, raw(listLine(it.spark || [])));
    }
  };
  // While editing, a card is something to pick up: its own links and buttons wait.
  // Its chart has been drawn: moving the card to another place in the page would have it draw itself in again.
  const quietCards = (grid, on) => {
    $$(".dash-inner > :first-child", grid).forEach((c) => { c.inert = on; });
    if (on) $$(".intro, .intro-fade", grid).forEach((c) => c.classList.remove("intro", "intro-fade"));
  };

  const glide = glider(el, () => dash);

  let saveTimer = null;
  let customized = Boolean(saved.widgets);
  const sendLayout = () => {
    saveTimer = null;
    return put(`/api/profiles/${profile.id}/overview`, { widgets: layout.map(({ id, visible, size, rows }) => ({ id, visible, size, rows: rows || null })) })
      .catch((err) => toast(`Couldn't save the layout: ${err.message}`, "bad"));
  };
  const save = () => {
    customized = true;
    clearTimeout(saveTimer);
    saveTimer = setTimeout(sendLayout, 400);
  };
  const apply = async (next, { reload = false } = {}) => {
    layout = next;
    save();
    if (reload) await load();
    redraw();
    follow();
  };
  // The same page drawn again in place: nothing moves that hasn't changed, and the charts don't draw themselves in again.
  const redraw = () => {
    document.documentElement.classList.add("no-intro");
    glide(() => holdPlace(el, draw));
  };
  /** `id` was moved: the page's sections are in the order `ids` now. */
  const reorder = (ids, id) => {
    layout = reordered(layout, ids, id);
    save();
  };

  await load();
  if (!saved.widgets) layout = startLayout();      // now that what's changed is known: a critical result comes before the numbers
  draw();
  let left = false;
  /** Draws the page again as each part still on its way arrives, when nothing on it is being used. */
  const follow = () => {
    for (const it of parts.values()) {
      if (it.state !== "coming" || it.followed) continue;
      it.followed = true;
      it.done.then(() => whenFree(() => {
        if (left) return;
        if (!customized) layout = startLayout();
        redraw();
        askWhenBack();
      }));
    }
  };
  /** What couldn't be had because the server was away is asked for again once it's back, and drawn when it's all there. */
  let stopAsking = null;
  const askWhenBack = () => {
    const lost = [...parts].filter(([, it]) => it.state === "failed" && it.err?.status === 0).map(([name]) => name);
    if (left || stopAsking || !lost.length) return;
    stopAsking = whenBack(async () => {
      await Promise.all(lost.map((name) => { const it = part(name); it.followed = true; return it.done; }));
      stopAsking = null;
      whenFree(() => { if (!left) { redraw(); askWhenBack(); } });
    });
  };
  follow();
  askWhenBack();
  // The bell's sources are this page's. Not when another person was chosen while it loaded: they'd be this person's, shown for the next.
  if (profile.id === state.profile?.id) refreshAlerts(profile, state.status, data.connections);

  const off = onAction(el, {
    record: ({ id }) => openRecord(id),
    lab: ({ code, title }) => navigate(`#/trends/labs?${code ? `code=${encodeURIComponent(code)}` : `title=${encodeURIComponent(title)}`}`),
    vital: ({ code, title }) => navigate(`#/trends/vitals?${code ? `code=${encodeURIComponent(code)}` : `title=${encodeURIComponent(title)}`}`),
    metric: ({ metric }) => navigate(`#/trends?metric=${encodeURIComponent(metric)}`),
    workout: ({ id }) => openWorkout(profile, id),
    "hide-insight": async ({ id }) => {
      await hideInsight(profile.id, id);
      if (data.insights?.insights) data.insights.insights = data.insights.insights.filter((i) => i.id !== id);
      redraw();
    },
    "all-insights": () => {
      const from = $$(".insight", el).length;
      data.allInsights = true;
      redraw();
      // The button is gone: the keyboard goes on from the first one it brought.
      $$(".insight", el)[from]?.querySelector("a, button")?.focus();
    },
    "seen-new": async () => {
      await api(`/api/new-records/seen?profile=${encodeURIComponent(profile.id)}`, { method: "POST" });
      data.newRecords = NOTHING_NEW;
      redraw();
    },
    again: async ({ id }, button) => {
      const letGo = hold(button);
      await Promise.all(BY_ID.get(id).needs.filter((n) => PARTS[n]).map((n) => part(n).done)).finally(letGo);
      if (left) return;
      redraw();
      // The keyboard goes on from what the button brought.
      const item = $(`.dash-item[data-id="${CSS.escape(id)}"]`, el);
      (item && $(".dash-inner > :first-child :is(a, button, [tabindex])", item))?.focus({ preventScroll: true });
    },
    edit: () => setEditing(true),
    done: async () => {
      setEditing(false);
      // Done means saved, even if the window closes straight after.
      if (saveTimer) { clearTimeout(saveTimer); await sendLayout(); }
    },
    remove: async ({ id }, btn) => {
      const inner = btn.closest(".dash-inner");
      if (!prefersStill()) await inner.animate([{ opacity: 1, transform: "none" }, { opacity: 0, transform: "scale(.94)" }], { duration: 130, easing: "ease-in", fill: "forwards" }).finished;
      return apply(isMetric(id) ? layout.filter((w) => w.id !== id) : layout.map((w) => (w.id === id ? { ...w, visible: false } : w)));
    },
    add: () => openAdd({ profile, getLayout: () => layout, hasRecords, isEmpty: (w) => !content(w),
      onAdd: (id) => {
        const next = isMetric(id) ? [...layout, { id, visible: true, size: "s" }]
          : layout.map((w) => (w.id === id ? { ...w, visible: true } : w));
        // New items go at the end of what's shown, not after hidden cards.
        const item = next.find((w) => w.id === id);
        const rest = next.filter((w) => w !== item);
        const lastShown = rest.map((w) => w.visible).lastIndexOf(true);
        rest.splice(lastShown + 1, 0, item);
        return apply(rest, { reload: true });
      } }),
    reset: async () => {
      if (!(await confirmDialog("Reset the Overview?", "Sections, numbers and sizes go back to how they started.", { confirmLabel: "Reset" }))) return;
      clearTimeout(saveTimer);
      saveTimer = null;
      if (customized) await del(`/api/profiles/${profile.id}/overview`);
      customized = false;
      layout = startLayout();
      await load();
      redraw();
      follow();
    },
  });

  const setEditing = (on) => {
    editing = on;
    el.toggleAttribute("data-in-use", on);      // fresh data waits until it's arranged
    mount($("#dash-actions", el), headActions());
    const grid = $("#dash", el);
    grid?.classList.toggle("editing", on);
    grid?.classList.toggle("edited", !on);
    if (!on) setTimeout(() => grid?.classList.remove("edited"), 250);
    if (grid) quietCards(grid, on);
    const hint = $("#dash-hint", el);
    easeHeight(hint, () => mount(hint, on ? EDIT_HINT : ""));
  };
  const stopArranging = arrange(el, {
    isEditing: () => editing, glide, haptic,
    item: (id) => layout.find((w) => w.id === id),
    moved: reorder,
    resized: (w, node, { size, rows }) => {
      node.classList.remove(`size-${w.size}`);
      node.classList.add(`size-${size}`);
      w.size = size;
      w.rows = rows || undefined;
      if (rows) { node.dataset.rows = rows; node.style.setProperty("--rows", rows); }
      else { delete node.dataset.rows; node.style.removeProperty("--rows"); }
    },
    saved: save,
  });
  // Leaving straight after a change still saves it.
  const leave = () => { left = true; off(); stopArranging(); stopAsking?.(); if (saveTimer) { clearTimeout(saveTimer); sendLayout(); } stopCharts.forEach((stop) => stop()); };
  const place = () => ({ allInsights: data.allInsights, parts: [...parts].filter(([, it]) => it.state === "here").map(([name]) => name) });
  return Object.assign(leave, { place });
}

// ------------------------------------------------------------------ adding cards and numbers
function openAdd({ profile, getLayout, hasRecords, isEmpty, onAdd }) {
  const m = modal({ title: "Add to Overview", body: loading(3), footer: html`<button class="btn btn-primary" data-done>Done</button>` });
  m.el.querySelector("[data-done]").addEventListener("click", m.close);
  let metrics = null;
  const draw = () => {
    const layout = getLayout();
    const shown = new Set(layout.filter((w) => w.visible).map((w) => w.id));
    const cards = WIDGETS.filter((w) => !shown.has(w.id) && !(w.records && !hasRecords));
    // On the Overview already, with nothing in them to show yet.
    const waiting = WIDGETS.filter((w) => shown.has(w.id) && !(w.records && !hasRecords) && w.id !== "start" && w.id !== "new" && isEmpty(w));
    const numbers = metrics.filter((x) => !shown.has(`m:${x.metric}`));
    const groups = new Map();
    for (const x of numbers) {
      const g = GROUP_LABELS[x.group] || "Other";
      if (!groups.has(g)) groups.set(g, []);
      groups.get(g).push(x);
    }
    const row = (id, name, text) => html`<button class="list-item clickable dash-add" data-add="${id}"><span class="grow"><span class="title">${name}</span>${text ? html`<span class="meta">${text}</span>` : ""}</span>${icon("plus")}</button>`;
    m.setBody(html`
      <h3 class="dash-add-section">Sections</h3>
      ${cards.length ? html`<div class="widget-panel">${cards.map((w) => row(w.id, w.title, w.desc))}</div>`
        : html`<p class="small muted">Every section is on your Overview.</p>`}
      ${waiting.length ? html`<h4 class="dash-add-group">On your Overview once there's something in them</h4>
        <div class="widget-panel">${waiting.map((w) => html`<div class="list-item"><span class="grow"><span class="title">${w.title}</span><span class="meta">${w.desc}</span></span></div>`)}</div>` : ""}
      <h3 class="dash-add-section">Numbers</h3>
      ${numbers.length ? [...groups.entries()].map(([g, list]) => html`<h4 class="dash-add-group">${g}</h4>
          <div class="widget-panel dash-add-numbers">${list.map((x) => row(`m:${x.metric}`, x.label))}</div>`)
        : html`<p class="small muted">${metrics.length ? "Every number you have is on your Overview." : "Numbers appear once a wearable or a phone app sends data."}</p>`}`);
  };
  const load = () => get("/api/biometrics/metrics", { profile: profile.id }).then((r) => { metrics = r.metrics; draw(); })
    .catch((err) => askAgain(m.body, err, load, "small muted"));
  load();
  m.body.addEventListener("click", async (e) => {
    const b = e.target.closest("[data-add]");
    if (!b) return;
    const letGo = hold(b);
    try { await onAdd(b.dataset.add); }
    catch (err) { letGo(); toast(err.message, "bad"); return; }
    draw();
  });
}
const GROUP_LABELS = { activity: "Activity", mobility: "Activity", heart: "Heart", readiness: "Recovery", sleep: "Sleep",
  vitals: "Vitals", body: "Body", hearing: "Hearing", nutrition: "Nutrition" };
