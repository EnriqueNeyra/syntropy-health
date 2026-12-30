// Pieces the Trends charts share: long ranges folded into weeks or months, goals, events from health records
// (medications started, diagnoses) marked on charts, and comparing one measure with another day by day.

import { api, get } from "../api.js";
import { barChart, lineChart, responsive, scatterChart } from "../charts.js";
import { hoursText, metricUnit, metricValue } from "./overview.js";
import { convert, displayUnit, feet, fmtMeasure } from "../units.js";
import { fmtDate, fmtNum, fromTo, html, icon, minus, modal, mount, plural, powers, signed, toast, isoDay, askAgain, breakable, busy } from "../ui.js";

// Periods, the same words as Workouts and the Journal. "All" asks for ten years; the chart starts at the first day.
export const ALL_DAYS = 3650;
export const RANGES = [[7, "7 days"], [30, "30 days"], [90, "90 days"], [365, "1 year"], [ALL_DAYS, "All"]];
const DAYS_KEY = "syntropy-trends-days";
export function savedDays() {
  try { const d = Number(localStorage.getItem(DAYS_KEY)); return RANGES.some(([k]) => k === d) ? d : 30; } catch { return 30; }
}
export function saveDays(d) { try { localStorage.setItem(DAYS_KEY, String(d)); } catch {} }

export const rangeButtons = (days, ranges = RANGES, action = "range") => html`<div class="seg" role="group" aria-label="Period">${ranges.map(([d, label]) =>
  html`<button class="${d === days ? "active" : ""}" data-action="${action}" data-days="${d}" aria-pressed="${d === days}">${label}</button>`)}</div>`;

/** The dates to draw for a period that ends today: all of it, unless the readings only start partway through, and never under a month then. */
export function periodShown(days, start, end, first) {
  if (days <= 30 || !first || first <= start) return days === ALL_DAYS ? undefined : [start, end];
  const month = new Date(`${end}T12:00:00`);
  month.setDate(month.getDate() - 29);
  return [[first, isoDay(month)].sort()[0], end];
}

// ------------------------------------------------------------------ the top of a chart's card
/**
 * What the chart is of, a value with its date, and the period. The value is the latest one until something on the chart is
 * pointed at, then that one (`follow`). shown: { value, words?, flag?, when: [parts], more?: [parts] }: one line under it, or two.
 */
export const trendHead = (title, shown, period) => html`<div class="trend-head"><h2>${title}</h2><div>
  <div class="trend-value ${shown?.words ? "words" : ""}" data-read="value">${shown ? valueParts(shown) : ""}</div>
  <div data-read="when">${shown ? whenParts(shown) : ""}</div></div>${period || ""}</div>`;
const valueParts = (s) => html`<span>${s.value}</span>${s.flag ? html`<span class="out-of-range">${s.flag}</span>` : ""}`;
const whenParts = (s) => [s.when, s.more].filter(Boolean).map((line, n) => html`<div class="trend-when">${line.filter(Boolean).map((w, i) => (n || i ? html`<span>${w}</span>` : html`<b>${w}</b>`))}</div>`);

/** Keeps a card's heading on what its chart is being asked about. `of(found)` says what to show for it; nothing found is the latest. */
export function follow(card, latest, of) {
  const value = card.querySelector("[data-read=value]"), when = card.querySelector("[data-read=when]");
  return (found) => {
    const shown = (found && !found.event && of(found)) || latest;
    mount(value, valueParts(shown));
    mount(when, whenParts(shown));
  };
}

/** A part of the page under the chart: its name, what goes beside that, and a panel, as on the Overview. */
export const trendSection = (title, body, { beside = "", padded = false } = {}) => html`<section class="widget">
  <div class="widget-head"><h2>${title}</h2>${beside}</div><div class="widget-panel ${padded ? "card-pad" : ""}">${body}</div></section>`;

/** A value with its unit beside it, lighter. */
export const amount = (value, unit) => (unit ? html`${value}${unit.startsWith("/") ? "" : " "}<small>${breakable(powers(unit))}</small>` : value);
/** How many of something, written the same way: "3 nights". */
export const count = (n, word) => amount(fmtNum(n, 0), plural(n, word).replace(/^\S+\s/, ""));
/** The same from text: "6.1 %", "14/min". A length in feet and inches, or hours and minutes, stays as it is. */
export function splitUnit(text) {
  // A unit starts as units do, so "1.1", "1:80" and "2+" aren't cut into a number and the rest of it.
  const m = powers(text).match(/^([<>≤≥]?\s*[-−+]?[\d.,]*\d(?:\s*\/\s*[\d.,]*\d)?)\s*((?!.*\s\d|[eE][-+]?\d|\/\s*\d|(?:st|nd|rd|th)\b)[\p{L}×℃‰%/°#([{].*)$/u);
  return m && !/^\d+m$/.test(text) ? amount(signed(m[1]), m[2]) : signed(text);
}

/** The words for a result outside its range. */
const FLAG_WORDS = { high: "High", critical_high: "Critical high", low: "Low", critical_low: "Critical low", abnormal: "Abnormal" };
export const isFlagged = (interp) => Boolean(interp && interp !== "normal");
export const flagWord = (interp) => (isFlagged(interp) ? FLAG_WORDS[interp] || interp[0].toUpperCase() + interp.slice(1).replace(/_/g, " ") : "");

// ------------------------------------------------------------------ results of one test
/** Decimal places a value was given with (6 → 0, 5.9 → 1, 0.0025 → 4). More than three, or than four digits of a number under one, come from a conversion. */
export function decimals(v) {
  const n = Math.abs(Number(v));
  if (!n || !Number.isFinite(n)) return 0;
  const most = Math.min(n < 1 ? 3 - Math.floor(Math.log10(n)) : 3, 12);
  return n.toFixed(most).replace(/\.?0+$/, "").split(".")[1]?.length || 0;
}

/** A number with exactly `places` decimals, in the reader's locale. */
function fmtFixed(v, places) {
  if (v === null || v === undefined || isNaN(v)) return "—";
  return minus(Number(v).toLocaleString(undefined, { minimumFractionDigits: places, maximumFractionDigits: places }), Number(v).toFixed(places));
}

// Body measurements from health records (weight, height, temperature) follow the chosen units; lab results don't.
const BODY_UNITS = new Set(["kg", "lb", "[lb_av]", "cm", "in", "[in_i]", "°C", "Cel", "°F", "[degF]"]);

export const pressureName = (name) => name.replace(/ blood pressure$/i, "");
/** Systolic first. */
export const orderedParts = (components) => [...components].sort((a, b) => /systolic/i.test(b.name) - /systolic/i.test(a.name));

/**
 * How one test's results in one unit are written, wherever they're shown. `s` is a series from /api/observations/series:
 * { title, unit, ref_low, ref_high, points }. Its points and range come back in the unit they're shown in.
 */
export function resultFormat(s, category) {
  // Weight, height and temperature in the chosen units; everything else as recorded.
  const body = category === "vitals" && BODY_UNITS.has(s.unit);
  const hint = /height|length/i.test(s.title) ? "height" : "";
  const cv = (v) => (body && v != null ? convert(v, s.unit, hint).value : v);
  const unit = body ? displayUnit(s.unit, hint) : s.unit || "";
  // Results of one test are shown to the same precision (6.0 next to 5.9, not 6), up to what the lab reported. Across a wide span
  // that's only noise (1,000.00 for a limit of 200.5), so there each number is as it was given.
  const [least, most] = [Math.min, Math.max].map((f) => f(...[...s.points.flatMap((p) => [p.v, p.ref_low, p.ref_high]), s.ref_low, s.ref_high].filter((v) => v != null)));
  const finest = Math.max(0, ...s.points.map((p) => decimals(p.v))), wide = most - least >= 20;
  const places = body ? undefined : wide ? 0 : finest;
  const mixed = body && hint && unit === "in";     // a height in feet and inches is words, not a number and a unit
  const bodyPlaces = body ? convert(1, s.unit, hint).digits : undefined;
  const num = (v) => (mixed ? feet(v) : body ? fmtNum(v, bodyPlaces) : fmtFixed(v, wide ? decimals(v) : places));
  const text = (v) => (body ? fmtMeasure(v, s.unit, hint) : `${num(v)}${/^\//.test(s.unit || "") ? "" : " "}${s.unit || ""}`.trim());
  const ranged = (p) => p.ref_low != null || p.ref_high != null;
  const pts = s.points.map((p) => ({ ...p, raw: p.v, v: cv(p.v), ref: ranged(p) ? { low: cv(p.ref_low), high: cv(p.ref_high) } : null }));
  const bound = (p) => (p.comparator ? p.comparator.replace("<=", "≤").replace(">=", "≥") : "");
  const shownValue = (p) => amount(`${bound(p)}${num(p.v)}`, mixed ? "" : unit);
  const refNum = (v) => (body ? num(v) : fmtFixed(v, Math.max(places, decimals(v))));
  const chart = { num: refNum, unit: mixed ? "" : unit, ...(mixed ? { tick: (v) => `${fmtNum(v, 1)}″` } : {}) };     // how its chart says a value
  // How far apart two values are, with its sign, or nothing where they're shown as the same.
  const far = (v) => (mixed ? fmtNum(v, 0) : num(v));
  const apart = (d) => (far(Math.abs(d)) === far(0) ? "" : amount(`${d > 0 ? "+" : "−"}${far(Math.abs(d))}`, unit));
  const rangeWords = ({ low, high }) => (low != null && high != null ? fromTo(refNum(low), refNum(high)) : high != null ? `≤ ${refNum(high)}` : `≥ ${refNum(low)}`);
  return { body, chart, apart, unit, places, finest, wide, num, text, refNum, rangeWords, bound, shownValue, pts, ref_low: cv(s.ref_low), ref_high: cv(s.ref_high) };
}

/** A figure under a chart: its name, its value, and a line more when there's something to add. */
export const fact = (name, value, more) => html`<div><span>${name}</span><b>${value}</b>${more ? html`<em>${more}</em>` : ""}</div>`;

// ------------------------------------------------------------------ weeks and months
/** A day some days after another, as "2026-11-03". */
function dayAfter(day, n) {
  const d = new Date(`${day}T12:00:00`);
  d.setDate(d.getDate() + n);
  return isoDay(d);
}
function weekStart(day) {
  const d = new Date(`${day}T12:00:00`);
  d.setDate(d.getDate() - ((d.getDay() + 6) % 7));
  return isoDay(d);
}

/**
 * Daily points folded into weekly or monthly averages when there are too many days to tell apart (more than about four
 * months of them), each with the lowest and highest day behind it. Returns { points, size: "day" | "week" | "month" }. Parts
 * (sleep stages) are averaged the same way.
 */
export function bucket(points) {
  const complete = points.filter((p) => !p.partial);
  if (points.length <= 120) return { points, size: "day" };
  const size = (new Date(points.at(-1).day) - new Date(points[0].day)) / 86400000 <= 800 ? "week" : "month";
  const groups = new Map();
  for (const p of complete) {
    const k = size === "week" ? weekStart(p.day) : `${p.day.slice(0, 7)}-01`;
    if (!groups.has(k)) groups.set(k, []);
    groups.get(k).push(p);
  }
  const out = [...groups.entries()].map(([k, list]) => {
    const avg = (f) => list.reduce((a, p) => a + f(p), 0) / list.length;
    const d = new Date(`${k}T12:00:00`);
    const pt = {
      day: k, value: avg((p) => p.value), low: Math.min(...list.map((p) => p.value)), high: Math.max(...list.map((p) => p.value)), count: list.length,
      tipLabel: size === "week" ? `Week of ${d.toLocaleDateString(undefined, { month: "short", day: "numeric", year: "numeric" })}`
        : d.toLocaleDateString(undefined, { month: "long", year: "numeric" }),
    };
    if (list[0].parts) pt.parts = Object.fromEntries(Object.keys(list[0].parts).map((key) => [key, avg((p) => p.parts[key] || 0)]));
    return pt;
  });
  return { points: out, size };
}

export const bucketWord = (size) => (size === "week" ? "Weekly average" : size === "month" ? "Monthly average" : null);

// ------------------------------------------------------------------ units for any measure
/**
 * How to show one measure: `conv` turns a stored value into the number drawn, `text` into words with the unit, and
 * `unit` is the axis unit. Works for wearable metrics, the Journal's check-in scales and workout totals.
 */
export function measureFormat(meta) {
  const key = meta.key || meta.metric;
  if (key?.startsWith("logged:")) return { conv: (v) => v, text: (v) => (v ? "Logged" : "Not logged"), unit: "" };
  if (key === "journal:mood") return { conv: (v) => (v + 1) * 2 + 1, text: (v) => `${fmtNum((v + 1) * 2 + 1, 1)} of 5`, unit: "of 5" };
  if (key?.startsWith("journal:")) return { conv: (v) => v, text: (v) => `${fmtNum(v, 1)} of 5`, unit: "of 5" };
  if (key === "workouts:minutes") return { conv: (v) => v, text: (v) => `${fmtNum(v, 0)} min`, unit: "min" };
  if (key === "workouts:load") return { conv: (v) => v, text: (v) => fmtNum(v, 0), unit: "load" };
  const m = { metric: key, unit: meta.unit };
  const raw = meta.unit === "h" || meta.unit === "score";
  const unit = raw ? meta.unit : displayUnit(meta.unit, key);
  return {
    conv: (v) => (raw || v == null ? v : convert(v, meta.unit, key).value),
    text: (v) => `${metricValue(m, v)}${metricUnit(m) ? ` ${metricUnit(m)}` : ""}`,
    unit,
  };
}

// ------------------------------------------------------------------ goals
// These lookups go through api.js's short-lived cache (emptied by any change) rather than being kept for good, so a
// goal set on another device, or records from a new sync, show up without reloading the app.
export function loadGoals(profileId, fresh = false) {
  return get("/api/goals", { profile: profileId }, { fresh });
}

/** "at least 7h 30m", "at most 60 bpm". */
export function goalText(goal, meta) {
  return `${goal.direction === "min" ? "at least" : "at most"} ${measureFormat(meta).text(goal.target)}`;
}

/** Whether a value meets a goal. */
export const meets = (goal, v) => (goal.direction === "min" ? v >= goal.target : v <= goal.target);

/** The dialog to set, change or remove the goal for one metric. Calls `onSaved()` after a change. */
export function openGoal(profile, meta, current, suggested, onSaved) {
  const f = measureFormat(meta);
  const linear = (v) => f.conv(v);
  const back = (shown) => { const a = linear(0) ?? 0, b = linear(1) - a; return (shown - a) / (b || 1); };
  const start = current?.target ?? suggested?.target ?? meta.suggest ?? null;
  const hours = meta.unit === "h";
  const shown = start == null ? "" : hours ? start : Number(linear(start).toFixed(2));
  const dir = current?.direction || suggested?.direction || "min";
  const m = modal({
    title: `${current ? "Change" : "Set"} a goal: ${meta.label}`,
    dirty: true,
    body: html`<form id="goal-form" class="stack">
      <div class="field"><span class="label">Each day</span>
        <div class="seg" role="radiogroup" aria-label="Direction">
          <label><input type="radio" name="dir" value="min" ${dir === "min" ? "checked" : ""}><span>At least</span></label>
          <label><input type="radio" name="dir" value="max" ${dir === "max" ? "checked" : ""}><span>At most</span></label></div></div>
      <label class="field"><span class="label">${hours ? "Hours" : `Target${f.unit ? ` (${f.unit})` : ""}`}</span>
        <input class="input" name="target" type="number" inputmode="decimal" step="${hours ? 0.25 : "any"}" min="0" required value="${shown}"
          style="max-width:200px"></label>
      <p class="small muted" style="margin:0">Shown on the chart and on your Overview.</p>
    </form>`,
    footer: html`${current ? html`<button class="btn btn-ghost" data-remove style="margin-right:auto">Remove goal</button>` : ""}
      <button class="btn" data-cancel>Cancel</button><button class="btn btn-primary" data-save>Save goal</button>`,
  });
  const save = (target, button) => busy(button, async () => {
    const form = m.el.querySelector("#goal-form");
    try {
      await api("/api/goals", { method: "PUT", query: { profile: profile.id },
        body: { metric: meta.key || meta.metric, target, direction: new FormData(form).get("dir") || "min" } });
      await loadGoals(profile.id, true);
      m.close();
      toast(target == null ? "Goal removed" : "Goal saved");
      onSaved?.();
    } catch (err) { toast(err.message, "bad"); }
  });
  m.el.querySelector("[data-cancel]").addEventListener("click", () => m.close());
  m.el.querySelector("[data-remove]")?.addEventListener("click", (e) => save(null, e.currentTarget));
  m.el.querySelector("[data-save]").addEventListener("click", (e) => {
    const v = Number(m.el.querySelector("[name=target]").value);
    if (!(v > 0)) { toast("Enter a number above zero.", "bad"); return; }
    save(hours ? v : back(v), e.currentTarget);
  });
  m.el.querySelector("#goal-form").addEventListener("submit", (e) => { e.preventDefault(); m.el.querySelector("[data-save]").click(); });
}

// ------------------------------------------------------------------ events from health records
export async function loadMarkers(profileId) {
  return (await get("/api/insights/markers", { profile: profileId }).catch(() => ({ markers: [] }))).markers;
}
// Off until the person turns it on. The key is new, so it's off for everyone who had the earlier default.
const MARKERS_KEY = "syntropy-trends-show-events";
export function markersOn() { try { return localStorage.getItem(MARKERS_KEY) === "1"; } catch { return false; } }
export function setMarkersOn(on) { try { localStorage.setItem(MARKERS_KEY, on ? "1" : "0"); } catch {} }
export const markerToggle = (count, on) => (count ? html`<label class="check" title="Mark each medication's first order and when conditions were diagnosed">
  <input type="checkbox" data-markers ${on ? "checked" : ""}> <span>Medications & diagnoses <span class="faint">(${count})</span></span></label>` : "");
/** What the marks above a chart are, for anyone who can't or doesn't want to point at each one. */
export const markerList = (list) => (list.length ? html`<details class="marker-details"><summary>What each mark is</summary>
  <ul class="marker-list">${list.map((m) => html`<li><span class="muted">${fmtDate(m.t)}</span> ${m.label}</li>`)}</ul></details>` : "");
/** What changes how a chart should be read (a different device) is said outright, not folded away. */
export const trendNotes = (list) => (list.some(Boolean) ? html`<div class="trend-notes">${list}</div>` : "");
export const chartNotes = (list) => list.map((m) => html`<p>${fmtDate(m.t)}: ${m.label}.</p>`);

// ------------------------------------------------------------------ compare
export async function comparable(profileId) {
  return (await get("/api/insights/comparable", { profile: profileId })).measures;
}
const GROUP_NAMES = { logged: "Logged in the Journal", journal: "How you felt (Journal)", workouts: "Workouts", sleep: "Sleep", readiness: "Recovery", heart: "Heart",
  activity: "Activity", vitals: "Vitals", body: "Body", mobility: "Mobility", nutrition: "Nutrition", hearing: "Hearing" };

/** A label inside a sentence: "Steps" → "steps", but "HRV (RMSSD)", "VO₂ max" and "SpO2" stay as they are. */
const soft = (label) => (/^[A-Z][a-z]+(\s|$)/.test(label) ? label[0].toLowerCase() + label.slice(1) : label);
const lagWords = (lag) => (lag === 1 ? "the next day" : lag === -1 ? "the day before" : lag > 1 ? `${lag} days later` : lag < -1 ? `${-lag} days before` : "on the same day");

/** A measure on days with something logged, and on days without. */
function withWithout(res) {
  const w = res.with_without;
  const measure = res.a.label === w.item ? res.b : res.a;
  const f = measureFormat(measure);
  if (!w.days_with || !w.days_without) return `There aren't days both with and without ${w.item} to compare yet.`;
  return `${measure.label} averaged ${f.text(w.avg_with)} on ${plural(w.days_with, "day")} with ${w.item}${res.lag ? ` ${lagWords(res.lag)}` : ""}, and ${f.text(w.avg_without)} on ${plural(w.days_without, "day")} without.`;
}

function describe(res) {
  if (res.with_without) return withWithout(res);
  if (!res.n) return "No days have both yet, so there's nothing to compare.";
  const fa = measureFormat(res.a), fb = measureFormat(res.b);
  const a = soft(res.a.label), b = soft(res.b.label);
  const split = res.split ? ` On days with ${a} above ${fa.text(res.split.cut)}, ${b} ${res.lag ? lagWords(res.lag) : ""} averaged ${fb.text(res.split.above)}, against ${fb.text(res.split.below)} otherwise.` : "";
  return `${plural(res.n, "day has", "days have")} both.${split}`.replace(/\s+/g, " ");
}

/**
 * The Compare card under a chart: pick another measure, see it over the same days, the two against each other, and
 * what the numbers were. What to make of them is the person's. `state` = { b, lag }; `onChange(state)` keeps it in the address.
 * A day pointed at on one of its charts is marked on the other. Returns { stop(), show(day) }, for a day pointed at above it.
 */
export async function compareCard(host, profile, a, days, state, onChange) {
  let list;
  try { list = await comparable(profile.id); }
  catch (err) {
    // The chart above is there whatever comes of this.
    let card = { stop() {}, show() {} }, over = false;
    mount(host, html`<section class="widget compare-card"><div class="widget-head"><h2>Compare</h2></div><div class="widget-panel card-pad"></div></section>`);
    askAgain(host.querySelector(".widget-panel"), err, async () => {
      const next = await compareCard(host, profile, a, days, state, onChange);
      if (over) next.stop(); else card = next;
    });
    return { stop() { over = true; card.stop(); }, show(day) { card.show(day); } };
  }
  const options = list.filter((m) => m.key !== a.key);
  if (!options.length) { mount(host, ""); return { stop() {}, show() {} }; }
  const groups = new Map();
  for (const m of options) {
    const g = GROUP_NAMES[m.group] || "Other";
    if (!groups.has(g)) groups.set(g, []);
    groups.get(g).push(m);
  }
  let stops = [];
  let charts = {};
  let gen = 0;     // bumped by each redraw and by stop(), so a late answer never draws over a newer one
  const stop = () => { gen++; stops.forEach((f) => f()); stops = []; charts = {}; };
  const draw = async () => {
    stop();
    const mine = gen;
    mount(host, html`<section class="widget compare-card">
      <div class="widget-head"><h2>Compare</h2></div>
      <div class="widget-panel card-pad">
        <div class="compare-with">
          <select class="input input-sm" data-compare aria-label="Compare with">
            <option value="">Compare with…</option>
            ${[...groups.entries()].map(([g, ms]) => html`<optgroup label="${g}">${ms.map((m) =>
              html`<option value="${m.key}" ${m.key === state.b ? "selected" : ""}>${m.label}</option>`)}</optgroup>`)}
          </select>
          ${state.b ? html`<select class="input input-sm" data-lag aria-label="Which day">
            <option value="0" ${!state.lag ? "selected" : ""}>Same day</option>
            <option value="-1" ${state.lag === -1 ? "selected" : ""}>The day before</option>
            <option value="1" ${state.lag === 1 ? "selected" : ""}>The next day</option></select>
            <button class="btn btn-ghost btn-sm btn-icon" data-clear aria-label="Stop comparing">${icon("x")}</button>` : ""}
        </div>
        <div data-compare-body></div></div></section>`);
    // The menu lets go first: on a phone, one drawn away while it's still open stays on screen.
    host.querySelector("[data-compare]").addEventListener("change", (e) => { e.target.blur(); state.b = e.target.value || null; onChange(state); draw(); });
    host.querySelector("[data-lag]")?.addEventListener("change", (e) => { state.lag = Number(e.target.value); onChange(state); draw(); });
    host.querySelector("[data-clear]")?.addEventListener("click", () => { state.b = null; state.lag = 0; onChange(state); draw(); host.querySelector("[data-compare]")?.focus(); });
    if (!state.b) return;
    const body = host.querySelector("[data-compare-body]");
    mount(body, html`<div class="empty small">Comparing…</div>`);
    let res;
    try {
      res = await get("/api/insights/compare", { profile: profile.id, a: a.key, b: state.b, days: Math.max(7, Math.min(days, 3650)), lag: state.lag || 0 });
    } catch (err) { if (mine === gen) askAgain(body, err, draw, "small muted"); return; }
    if (mine !== gen) return;
    const fa = measureFormat(res.a), fb = measureFormat(res.b);
    mount(body, html`<p class="compare-summary">${describe(res)}</p>
      ${res.pairs.length ? html`<div class="compare-grid">
        <div><div class="compare-label">${res.b.label}</div><div data-chart-b></div></div>
        <div><div class="compare-label">Each day, ${soft(res.a.label)} against ${soft(res.b.label)}${res.lag ? ` ${lagWords(res.lag)}` : ""}</div><div data-chart-xy></div></div>
      </div>` : ""}`);
    if (!res.pairs.length) return;
    const bEl = body.querySelector("[data-chart-b]"), xyEl = body.querySelector("[data-chart-xy]");
    // A pair goes by the first measure's day. The second's own is that one, or the one before or after it.
    const lag = res.lag || 0, own = (day) => (day && lag ? dayAfter(day, lag) : day), pairOf = (day) => (day && lag ? dayAfter(day, -lag) : day);
    const readB = (f) => charts.xy?.show(pairOf(f?.day)), readXY = (f) => charts.b?.show(own(f?.day));
    const bars = res.b.key.startsWith("workouts:");
    const num = res.b.unit === "h" ? fb.text : undefined, unit = num ? "" : fb.unit;
    stops.push(responsive(bEl, () => { charts.b = bars
      ? barChart(bEl, res.pairs.map((p) => ({ day: own(p.day), value: fb.conv(p.y) })), { unit, label: res.b.label, height: 220, format: fb.text, tick: hoursTick(res.b), onScrub: readB })
      : lineChart(bEl, [{ name: res.b.label, points: res.pairs.map((p) => ({ t: own(p.day), v: fb.conv(p.y) })) }], { unit, num, label: res.b.label, height: 220, every: "day", tick: hoursTick(res.b), onScrub: readB }); }));
    stops.push(responsive(xyEl, () => { charts.xy = scatterChart(xyEl, res.pairs.map((p) => ({ x: fa.conv(p.x), y: fb.conv(p.y), day: p.day, when: lag ? `${fmtDate(p.day)} and ${fmtDate(own(p.day))}` : "" })),
      { xLabel: res.a.label, yLabel: res.b.label, fx: fa.text, fy: fb.text, tickX: hoursTick(res.a), tickY: hoursTick(res.b), height: 220, onScrub: readXY }); }));
  };
  await draw();
  return { stop, show: (day) => { charts.b?.show(day && state.lag ? dayAfter(day, state.lag) : day); charts.xy?.show(day); } };
}

// ------------------------------------------------------------------ small shared bits
/** A main chart's height: less on a phone, where what's under it should show too. */
export const chartHeight = (box) => (box.clientWidth < 480 ? 252 : 300);
/** An axis in hours says so ("7.5h", and "30m" under one); any other is plain numbers. */
export const hoursTick = (m) => (m.unit === "h" ? (v) => (!v ? "0" : Math.abs(v) < 1 ? `${Math.round(v * 60)}m` : `${fmtNum(v, 1)}h`) : undefined);
export const clock = (minutesAfterNoon) => {
  if (minutesAfterNoon == null) return "—";
  const m = Math.round(minutesAfterNoon + 720) % 1440;
  const d = new Date(2000, 0, 1, Math.floor(m / 60), m % 60);
  return d.toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" });
};
export const clockFromText = (hhmm) => {
  if (!hhmm) return null;
  const [h, m] = hhmm.split(":").map(Number);
  return ((h * 60 + m - 720) % 1440 + 1440) % 1440;
};
export { hoursText };
