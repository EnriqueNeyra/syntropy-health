// Trends: everything measured over time in one place — lab results and vitals from health systems, and daily data
// from wearables and the iPhone — organized by topic, so weight from a clinic visit and weight from a smart scale sit
// side by side instead of on two different pages.

import { del, get } from "../api.js";
import { appBridge, nativeNav, redrawPage, sayAddress, openAddress } from "../app.js";
import { barChart, lineChart, listLine, rangeStrip, responsive } from "../charts.js";
import { metricUnit, metricValue } from "./overview.js";
import { drawSleep } from "./sleep-view.js";
import {
  amount, bucket, bucketWord, chartHeight, chartNotes, compareCard, count, fact, flagWord, follow, goalText, hoursTick, isFlagged, loadGoals, loadMarkers, markerList, markerToggle, markersOn,
  comparable, meets, openGoal, orderedParts as ordered, periodShown, pressureName, resultFormat, ALL_DAYS, rangeButtons, saveDays, savedDays, setMarkersOn, splitUnit, trendHead, trendNotes, trendSection,
} from "./trend-tools.js";
import { convert, displayUnit, feet, recordValue } from "../units.js";
import { openRecord } from "./record-detail.js";
import { cannotPickFiles, openLabEntry } from "./lab-entry.js";
import {
  breakable, powers, scrollToTop,
  $, $$, askAgain, atOnce, busy, confirmDialog, emptyState, facts, fmtDate, fmtNum, fromTo, html, icon, info, loading, modal, mount, onAction, plural, prefersStill, raw, resultStatus, signed, sourceName, toast, hasWords, loadInto, markPressed, onDate, searchField,
} from "../ui.js";

const LEFT_OUT_REASON = { range: "Outside what's possible", unit: "In a unit Syntropy Health doesn't know", date: "The date can't be right" };

const READINGS_SHOWN = 500;
const CLINICAL_PERIODS = [[180, "6 months"], [365, "1 year"], [1825, "5 years"], [0, "All"]];
const BP_PANEL_CODE = "85354-9";
const HOME_PRESSURE = [["blood_pressure_systolic", "Home systolic"], ["blood_pressure_diastolic", "Home diastolic"]];
const readingText = (s) => {
  const m = { metric: s.metric_type, unit: s.shown_unit };
  return `${metricValue(m, s.shown_value)} ${metricUnit(m)}`.trim();
};

/** Stored readings with a way to remove a wrong one for good: those kept but not counted (one measure's, or with no measure
    everyone's), or one measure's newest, reaching older ones by date. `onChange` runs when the list closes, if one went. */
async function openReadings(profile, { metric, label, leftOut = false }, onChange) {
  let removed = false;
  const m = modal({
    title: leftOut ? (label ? `${label}: readings left out` : "Readings left out") : `${label}: readings`,
    body: html`<p class="small muted">${leftOut
      ? "These can't be right, so they're left out of your charts and averages."
      : "Newest first. Remove any that are wrong, such as someone else on your scale."}</p>
      <label class="row small muted" style="gap:8px;margin-bottom:10px" ${leftOut ? "hidden" : ""}>Up to
        <input class="input input-sm" type="date" data-until style="width:auto"></label>
      <div data-rows>${loading(2)}</div>`,
    onClose: () => { if (removed) onChange(); },
  });
  const rows = $("[data-rows]", m.el);
  const until = $("[data-until]", m.el);
  let turn = 0;
  const draw = () => loadInto(rows, async () => {
    const mine = ++turn;
    const { samples } = await get("/api/biometrics/samples", { profile: profile.id, metric, left_out: leftOut || undefined, until: until.value,
                                                                limit: READINGS_SHOWN }, { fresh: true });
    if (mine !== turn) return;        // another date was chosen meanwhile
    if (samples.length >= READINGS_SHOWN) until.closest("label").hidden = false;
    mount(rows, samples.length ? html`
      <div class="list flush">${samples.map((s) => html`<div class="list-item">
        <div class="grow" style="min-width:0"><div class="title">${metric ? "" : `${s.label}: `}${readingText(s)}</div>
          ${facts(new Date(s.start_date).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" }), sourceName(s.source_name))}
          ${leftOut ? html`<div class="meta">${LEFT_OUT_REASON[s.flag] || ""}</div>` : ""}</div>
        <button class="btn btn-sm btn-ghost btn-danger" data-delete data-remove="${encodeURIComponent(s.id)}">Remove</button></div>`)}</div>
      ${samples.length >= READINGS_SHOWN ? html`<p class="small muted" style="margin-top:8px">Showing the newest ${READINGS_SHOWN}. Choose an earlier date to see older ones.</p>` : ""}`
      : html`<div class="empty small">${until.value ? "No readings up to that date." : leftOut ? "Nothing is left out now." : "No readings are stored for this."}</div>`);
    rows.querySelectorAll("[data-remove]").forEach((b) => b.addEventListener("click", async () => {
      if (!await confirmDialog("Remove this reading?", "It comes out of your charts and averages, and a later sync won't bring it back. This can't be undone.",
        { confirmLabel: "Remove", danger: true })) return;
      try {
        await busy(b, () => del(`/api/biometrics/samples/${b.dataset.remove}?profile=${encodeURIComponent(profile.id)}`));
        removed = true;
        const row = b.closest(".list-item");
        if (row.parentElement.children.length > 1) row.remove(); else await draw();
      } catch (err) { toast(err.message, "bad"); }
    }));
  }, { lines: 2 });
  onDate(m.el, "[data-until]", draw);
  await draw();
}

/** Readings left out of every measure, including ones with nothing else to chart. */
function leftOutNote(list) {
  const n = list.reduce((sum, x) => sum + x.count, 0);
  if (!n) return "";
  return html`<p class="small muted" id="tr-left-out" style="margin:-8px 0 14px">${plural(n, "reading")} from your devices ${n === 1 ? "isn't" : "aren't"} counted because ${n === 1 ? "it can't" : "they can't"} be right.
    <button class="link-btn" data-action="left-out-all">See ${n === 1 ? "it" : "them"}</button></p>`;
}

const TOPICS = [
  ["labs", "Labs"], ["vitals", "Vitals"], ["heart", "Heart"], ["sleep", "Sleep"],
  ["activity", "Activity"], ["body", "Body"], ["more", "More"],
];
// Wearable metric groups (see app/store/biometrics.py) → topic.
const GROUP_TOPIC = { activity: "activity", mobility: "activity", heart: "heart", readiness: "sleep", sleep: "sleep",
                      vitals: "vitals", body: "body" };
const GROUP_LABEL = { hearing: "Hearing", nutrition: "Nutrition" };
// Clinic-measured vitals that belong with body measurements or heart data (LOINC).
const BODY_CODES = new Set(["29463-7", "3141-9", "39156-5", "8302-2", "8306-3", "8287-5", "9843-4", "8280-0"]);
const HEART_CODES = new Set(["8867-4", "8889-8"]);
// What devices recorded or warned about (ECGs, watch notifications), shown with the measurements they relate to.
const SIGNAL_TOPIC = { sleep_apnea_event: "sleep", walking_steadiness_event: "activity", environmental_audio_exposure_event: "more",
                       headphone_audio_exposure_event: "more" };
const SIGNAL_SECTION = { heart: "ECGs & notifications", sleep: "Notifications", activity: "Mobility", more: "Hearing" };

function clinicalTopic(item, category) {
  if (category === "labs") return "labs";
  if (BODY_CODES.has(item.code) || /\b(weight|height|bmi|body mass|circumference)\b/i.test(item.title)) return "body";
  if (HEART_CODES.has(item.code) || /heart rate|pulse/i.test(item.title)) return "heart";
  return "vitals";
}

/** Sub-heading for a wearable metric within its topic. Topics that mix clinic and device data say where each came from. */
function wearableSection(m, topic) {
  if (m.group === "sleep") return "Sleep";
  if (m.group === "readiness") return "Recovery";
  if (m.group === "mobility") return "Mobility";
  if (topic === "activity") return "Daily activity";
  if (topic === "more") return GROUP_LABEL[m.group] || "Other";
  return "From your devices";
}

function deviceName(source) { return source === "Combined" ? "your devices together" : source; }

/** A row per result of a panel (blood pressure), by the record each number came from, so a result with one number
 *  can't shift the rest of the history. Systolic first, and a dash where a number is missing. */
export function componentRows(components) {
  const parts = ordered(components);
  const byResult = new Map();
  parts.forEach((c, i) => c.points.forEach((p) => {
    const key = p.record_id || p.t;
    if (!byResult.has(key)) byResult.set(key, { t: p.t, record_id: p.record_id, source: sourceName(p.source_name), values: [] });
    byResult.get(key).values[i] = p.v;
  }));
  const unit = parts[0]?.unit || "";
  return [...byResult.values()].sort((a, b) => String(a.t).localeCompare(String(b.t))).map((r) => ({
    t: r.t, record_id: r.record_id, source: r.source,
    text: `${parts.map((_, i) => (r.values[i] != null ? fmtNum(r.values[i]) : "—")).join("/")} ${unit}`.trim(),
  }));
}

/** What a list's small line shows, in words. */
const TREND_WORDS = { up: "rising", down: "falling" };

/** One list of everything that can be charted, each item tagged with its topic and sub-heading. */
function buildItems(labs, vitals, metrics, signals) {
  const items = [];
  for (const [category, list] of [["labs", labs], ["vitals", vitals]]) {
    for (const it of list) {
      const topic = clinicalTopic(it, category);
      items.push({
        key: it.code ? `c:${it.code}` : `t:${it.title}`, kind: "clinical", category, code: it.code, codes: it.codes || [], codeSystem: it.code_system, topic, title: it.title,
        section: topic === "labs" ? (it.panel || "Single tests") : "From health records",
        value: category === "vitals" ? recordValue(it.latest) : it.latest.value_text || "", interpretation: it.latest.interpretation, status: it.latest.status, trend: it.trend,
        meta: fmtDate(it.latest.effective_at), spark: it.spark || [],
      });
    }
  }
  for (const m of metrics) {
    const topic = GROUP_TOPIC[m.group] || "more";
    const unit = metricUnit(m) ? ` ${metricUnit(m)}` : "";
    items.push({
      key: `m:${m.metric}`, kind: "wearable", metric: m.metric, topic, title: m.label, latest_day: m.latest_day,
      section: wearableSection(m, topic),
      latest_value: m.latest_value, value: m.latest_value != null ? `${metricValue(m, m.latest_value)}${unit}` : "",
      meta: fmtDate(m.latest_day), spark: m.spark || [],
    });
  }
  const byType = new Map();
  for (const r of signals) {
    const cur = byType.get(r.event_type);
    if (cur) { cur.count += r.count; if (r.latest > cur.latest) cur.latest = r.latest; } else byType.set(r.event_type, { ...r });
  }
  for (const r of byType.values()) {
    const topic = SIGNAL_TOPIC[r.event_type] || "heart";
    items.push({
      key: `e:${r.event_type}`, kind: "signal", eventType: r.event_type, topic, title: r.name.replace(/ Notification$/, " notifications"),
      section: SIGNAL_SECTION[topic], value: fmtNum(r.count, 0), meta: `Latest ${fmtDate(r.latest)}`,
    });
  }
  return items;
}

/** A result that's words, like "Reactive", has nothing to chart and isn't in the list, but its flag on the Overview and in the bell still links to it. */
async function resultWithoutNumber(profileId, code, title, category) {
  const s = await get("/api/observations/series", { profile: profileId, code: code || undefined, title: code ? undefined : title, category }).catch(() => null);
  const last = s?.text_results?.[s.text_results.length - 1];
  if (!last) return null;
  const item = { code: s.code, title: s.title };
  return {
    key: item.code ? `c:${item.code}` : `t:${item.title}`, kind: "clinical", category, code: item.code, codes: s.codes || [], codeSystem: s.code_system,
    topic: clinicalTopic(item, category), title: item.title, section: category === "labs" ? "Single tests" : "From health records",
    value: last.text, interpretation: last.interpretation, status: last.status, trend: null,
    meta: fmtDate(last.t),
  };
}

export async function render({ el, parts, params, state, navigate, was }) {
  const profile = state.profile, asked = location.hash;
  mount(el, loading(3));
  // A measure's own numbers, and for a night's sleep its nights.
  const readsOf = (metric, days, source) => {
    const one = { profile: profile.id, metric, source: source || undefined };
    return metric === "sleep_duration"
      ? [get("/api/biometrics/daily", { ...one, days: 7 }), get("/api/biometrics/sleep", { profile: one.profile, days, source: one.source })]
      : [get("/api/biometrics/daily", { ...one, days }), get("/api/insights/baseline", { ...one, days: Math.max(7, Math.min(days, 3650)) }).catch(() => null)];
  };
  // Everything is asked for together: far from home, each time one waits for another is a wait to see.
  let goalsNow = null, markers = [];
  const extras = Promise.all([loadGoals(profile.id).then((goals) => { goalsNow = goals; }, () => {}), loadMarkers(profile.id).then((found) => { markers = found; })]).then(() => true);
  if (params.get("metric")) readsOf(params.get("metric"), savedDays(), was?.key === `m:${params.get("metric")}` ? was.source : "").concat(comparable(profile.id)).forEach((read) => read.catch(() => {}));
  const [labs, vitals, { metrics, left_out: leftOut }, signals] = await Promise.all([
    get("/api/observations", { profile: profile.id, category: "labs", spark: true }).then((r) => r.items),
    get("/api/observations", { profile: profile.id, category: "vitals", spark: true }).then((r) => r.items),
    get("/api/biometrics/metrics", { profile: profile.id, latest: true, spark: true }),
    get("/api/biometrics/events", { profile: profile.id, view: "signals", days: 0, limit: 1 }).then((r) => r.summary),
  ]);
  const items = buildItems(labs, vitals, metrics, signals);
  const wanted = params.get("metric") ? `m:${params.get("metric")}` : params.get("code") ? `c:${params.get("code")}`
    : params.get("title") ? `t:${params.get("title")}` : params.get("event") ? `e:${params.get("event")}` : null;
  // A link can name any code of a test, or a test by its name; the list has one entry for all of them.
  const linked = () => items.find((i) => i.key === wanted)
    || (params.get("code") ? items.find((i) => i.codes?.includes(params.get("code"))) : null)
    || (params.get("title") ? items.find((i) => i.kind === "clinical" && i.title === params.get("title")) : null) || null;
  if (wanted && !linked() && (params.get("code") || params.get("title"))) {
    const item = await resultWithoutNumber(profile.id, params.get("code"), params.get("title"), parts[0] === "vitals" ? "vitals" : "labs");
    if (item) items.push(item);
  }
  const METRIC_UNITS = new Map(metrics.map((m) => [m.metric, m.unit]));
  const topics = TOPICS.filter(([k]) => items.some((i) => i.topic === k));
  const addReport = () => openLabEntry(profile, (address) => navigate(address), { report: true });
  // The page again, from what's stored now: a removed reading can change a day, its measure's latest value, or whether it's listed.
  const redraw = redrawPage;
  const seeLeftOut = () => openReadings(profile, { leftOut: true }, redraw);

  if (!items.length) {
    mount(el, html`
      <div class="page-head trends-head"><div><h1>Trends</h1></div></div>
      ${leftOutNote(leftOut)}
      <div class="card">${emptyState("Nothing to chart yet",
        "Lab results, vitals and wearable data show up here once a source is connected.",
        html`<a class="btn btn-primary" href="#/sources">${icon("plus")} Add a source</a>
          ${cannotPickFiles() ? "" : html`<button class="btn" data-action="add-report">${icon("upload")} Upload a lab report</button>`}`)}</div>`);
    return onAction(el, { "left-out-all": seeLeftOut, "add-report": addReport });
  }

  // What to show: an explicit test or metric wins (and picks its topic), then the topic in the address, then the
  // first out-of-range lab, then the first topic with data.
  let selected = linked();
  // On a phone the list and the chart take turns; a link to one test goes straight to it. A link to something that's no longer
  // here stays on the list, rather than opening whichever chart would be chosen by default.
  let showDetail = Boolean(selected);
  let topic = selected?.topic || (topics.some(([k]) => k === parts[0]) ? parts[0] : topics[0][0]);
  if (!selected) {
    const inTopic = items.filter((i) => i.topic === topic);
    selected = inTopic.find((i) => isFlagged(i.interpretation)) || inTopic[0];
  }
  let filter = was?.filter || history.state?.filter || "";       // back from a chart on a phone, to the list as it was
  let days = savedDays();
  const shown = was?.key === selected?.key ? was : null;       // how its chart was set, before the page was drawn again
  let source = shown?.source || "";
  let unitChoice = shown?.unitChoice || 0;
  let clinicalDays = was?.clinicalDays || 0;
  let showMarkers = markersOn();
  // Comparing the chosen measure with another (kept in the address, so a link from an insight opens it).
  const cmp = { b: params.get("compare") || null, lag: Number(params.get("lag")) || 0 };
  const complete = await atOnce(extras);

  // The phone apps have the page's title themselves, so there it stands under the tabs: above them, they moved as it came and went.
  const addButton = html`<button class="btn" data-action="add-report" id="tr-add-report" hidden>${icon("upload")} Upload a lab report</button>`;
  mount(el, html`
    <div class="page-head trends-head"><div><h1>Trends</h1></div>${nativeNav ? "" : addButton}</div>
    ${leftOutNote(leftOut)}
    <div class="topics" id="tr-tabs" role="tablist" aria-label="Topic"><span class="topics-thumb"></span>${topics.map(([k, label]) => html`
      <a class="topic" href="#/trends/${k}" data-action="topic" data-topic="${k}" role="tab">${label}</a>`)}</div>
    ${nativeNav ? addButton : ""}
    <div class="split" id="tr-layout">
      <div class="card split-list">
        <div class="split-filter" id="tr-filter-wrap">${searchField({ id: "tr-filter", says: "Filter this list", value: filter, more: "data-carries-over" })}</div>
        <div id="tr-list"></div>
      </div>
      <div class="split-detail stack" id="tr-detail"></div>
    </div>`);

  const hashFor = (it) => {
    const q = !it ? "" : it.kind === "wearable" ? `?metric=${encodeURIComponent(it.metric)}`
      + (it === selected && cmp.b ? `&compare=${encodeURIComponent(cmp.b)}${cmp.lag ? `&lag=${cmp.lag}` : ""}` : "")
      : it.kind === "signal" ? `?event=${encodeURIComponent(it.eventType)}`
      : it.code ? `?code=${encodeURIComponent(it.code)}` : `?title=${encodeURIComponent(it.title)}`;
    return `#/trends/${it?.topic || topic}${q}`;
  };
  // In the iPhone app a chart is a screen of its own, with the app's back button: the page shows only that chart.
  const detailScreen = nativeNav && showDetail;
  // The list's own screen in the app keeps only its topic in the address. With a chart in it, drawing the page again
  // (pull to refresh, a change on another screen, another person) would show that chart in the list's place, with no
  // way back to the list.
  let chartPushed = false;
  const address = () => sayAddress((nativeNav ? !detailScreen : narrow() && !showDetail) ? `#/trends/${topic}` : hashFor(selected));
  if (detailScreen) {
    $("#tr-tabs", el).hidden = true;
    el.dataset.appTitle = selected.title;     // the screen's title in the app, instead of "Trends"
  }

  const tabs = $("#tr-tabs", el);
  const drawTabs = ({ still = false } = {}) => {
    $("#tr-add-report", el).hidden = topic !== "labs" || profile.access === "view" || cannotPickFiles() || Boolean(detailScreen);
    let chosen = null;
    for (const t of $$(".topic", tabs)) {
      const on = t.dataset.topic === topic;
      t.classList.toggle("active", on);
      t.setAttribute("aria-selected", String(on));
      if (on) chosen = t;
    }
    if (!chosen?.offsetWidth) return;
    const thumb = $(".topics-thumb", tabs);
    thumb.style.transition = still ? "none" : "";
    thumb.style.width = `${chosen.offsetWidth}px`;
    thumb.style.transform = `translateX(${chosen.offsetLeft}px)`;
    // On a phone the chosen one comes to the middle, so what's on either side of it can be seen.
    tabs.scrollTo({ left: chosen.offsetLeft - (tabs.clientWidth - chosen.offsetWidth) / 2, behavior: still || prefersStill() ? "instant" : "smooth" });
  };
  // Its first size comes when the page is shown, and another when the font arrives or the window changes: with their padding,
  // which is all that differs between a phone upright and on its side.
  const tabSizes = new ResizeObserver(() => drawTabs({ still: true }));
  $$(".topic", tabs).forEach((t) => tabSizes.observe(t, { box: "border-box" }));
  tabs.addEventListener("keydown", (e) => {
    const all = $$(".topic", tabs);
    const at = all.indexOf(e.target.closest(".topic"));
    const to = { ArrowLeft: at - 1, ArrowRight: at + 1, Home: 0, End: all.length - 1 }[e.key];
    if (at < 0 || to === undefined) return;
    e.preventDefault();
    const next = all[(to + all.length) % all.length];
    next.focus({ preventScroll: true });
    next.click();
  });

  const drawList = () => {
    const inTopic = items.filter((i) => i.topic === topic);
    $("#tr-filter-wrap", el).hidden = inTopic.length < 10;
    const shown = filter ? inTopic.filter((i) => hasWords(i.title, filter)) : inTopic;
    const sections = new Map();
    for (const it of shown) {
      if (!sections.has(it.section)) sections.set(it.section, []);
      sections.get(it.section).push(it);
    }
    // A date that everything under a heading shares is said once, there.
    const shared = (list) => (new Set(list.map((it) => it.meta)).size === 1 ? list[0].meta : "");
    const small = (it, date) => { const parts = [date ? "" : it.meta, resultStatus(it.status)].filter(Boolean); return parts.length ? html`<div class="meta">${parts}</div>` : ""; };
    mount($("#tr-list", el), shown.length ? [...sections.entries()].map(([name, list, date = shared(list)]) => html`
      <div class="split-section"><span>${name}</span>${date ? html`<span>${date}</span>` : ""}</div>
      <div class="list">${list.map((it) => html`
        <div class="list-item clickable ${it.key === selected?.key ? "selected" : ""}" data-action="pick" data-key="${it.key}" tabindex="0" role="button"
          aria-current="${it.key === selected?.key}">
          <div class="grow" style="min-width:0"><div class="title">${breakable(it.title)}</div>${small(it, date)}</div>
          ${raw(listLine(it.spark || []))}
          <div class="value">${splitUnit(it.value)}${isFlagged(it.interpretation) ? html`<span class="out-of-range">${flagWord(it.interpretation)}</span>` : ""}${
            TREND_WORDS[it.trend] ? html`<span class="sr-only">, ${TREND_WORDS[it.trend]}</span>` : ""}</div>
          <span class="split-chevron">${icon("chevronRight")}</span>
        </div>`)}</div>`) : html`<div class="empty small">Nothing matches “${filter}”.</div>`);
  };

  // A window with the menu beside the page needs more room for the list and a chart next to each other.
  const turns = window.matchMedia(`(max-width: ${nativeNav ? 820 : 1080}px)`), narrow = () => turns.matches;
  const layout = () => { const box = $("#tr-layout", el); box.classList.toggle("turns", narrow()); box.classList.toggle("show-detail", showDetail); };
  turns.addEventListener("change", layout);

  let stopResize = null;
  let drawSeq = 0;
  const backBar = () => html`<button class="btn btn-ghost btn-sm split-back" data-action="back">${icon("chevronLeft")} ${TOPICS.find(([k]) => k === topic)[1]}</button>`;

  // What identifies a test, by what its code really is: an institution's own code isn't a LOINC.
  const codeLabel = (it, codes) => {
    if (!it.code) return null;
    if (it.codeSystem !== "http://loinc.org") return `Code ${it.code}`;
    return (codes?.length || 0) > 1 ? `LOINC ${codes.join(", ")}` : `LOINC ${it.code}`;
  };

  const drawClinical = async (detail, it, seq) => {
    const all = await get("/api/observations/series", { profile: profile.id, code: it.code || undefined, title: it.code ? undefined : it.title, category: it.category });
    if (seq !== drawSeq) return;
    // One chart is one unit. Results in another unit, with no known conversion, have a chart of their own to switch to.
    const unitSets = [{ unit: all.unit, ref_low: all.ref_low, ref_high: all.ref_high, points: all.points }, ...(all.other_units || [])].filter((u) => u.points.length);
    const shownSet = unitSets[Math.min(unitChoice, Math.max(0, unitSets.length - 1))] || unitSets[0] || { unit: all.unit, ref_low: null, ref_high: null, points: [] };
    const s = { ...all, ...shownSet };
    const hasComponents = s.components.length > 0 && !s.points.length;
    const { body, chart, apart, unit, places, finest, wide, num, text, refNum, rangeWords, bound, shownValue, pts, ref_low, ref_high } = resultFormat(s, it.category);
    Object.assign(s, { ref_low, ref_high });
    const latest = pts[pts.length - 1];
    const inPeriod = (p) => !clinicalDays || new Date(p.t).getTime() >= Date.now() - clinicalDays * 86400000;
    const shownPts = pts.filter(inPeriod);
    const shownComponents = ordered(s.components).map((c) => ({ ...c, points: c.points.filter(inPeriod) }));
    const span = [...shownPts, ...shownComponents.flatMap((c) => c.points)].map((p) => String(p.t).slice(0, 10)).sort();
    const clinicalMarks = () => (span.length > 1 ? markers.filter((m) => m.t >= span[0] && m.t <= span[span.length - 1]) : []);
    // A limit like "<5" isn't a level, so the change is between actual measurements.
    const measured = shownPts.filter((p) => !p.comparator);
    const change = measured.length > 1 ? Number((measured[measured.length - 1].v - measured[0].v).toFixed(body ? 6 : finest)) : null;
    const rows = hasComponents ? componentRows(s.components)
      : [...pts.map((p) => ({ t: p.t, record_id: p.record_id, text: body ? `${bound(p)}${text(p.raw)}` : p.text || `${bound(p)}${text(p.raw)}`,
            standard: p.converted ? `${bound(p)}${text(p.raw)}` : null, status: p.status, interpretation: p.interpretation, source: sourceName(p.source_name) })),
         ...(all.text_results || []).map((p) => ({ t: p.t, record_id: p.record_id, text: p.text, status: p.status, interpretation: p.interpretation, source: sourceName(p.source_name) }))]
        .sort((a, b) => String(a.t).localeCompare(String(b.t)));
    const wordsOnly = !hasComponents && !pts.length && rows.length > 0;
    const lastRow = wordsOnly ? rows[rows.length - 1] : latest && rows.find((r) => r.record_id === latest.record_id);
    const ref = s.ref_low != null || s.ref_high != null ? amount(rangeWords({ low: s.ref_low, high: s.ref_high }), unit) : null;
    // The ranges results came with, oldest first, each until the day it was last used. Labs change them, and don't all have the same ones.
    const ranges = [];
    for (const p of pts) { if (!p.ref) continue; const words = rangeWords(p.ref); if (ranges.at(-1)?.words === words) ranges.at(-1).until = p.t; else ranges.push({ words, until: p.t }); }
    const earlier = ref && !pts.at(-1)?.ref ? `With the result of ${fmtDate(ranges.at(-1)?.until)}` : ranges.length === 2 ? `${ranges[0].words} until ${fmtDate(ranges[0].until)}` : ranges.length > 2 ? "Earlier results came with others" : "";
    // The value at the top: the latest, until another is pointed at.
    const lastOfAll = rows[rows.length - 1];
    const headed = hasComponents ? { value: splitUnit(lastOfAll?.text), when: [fmtDate(lastOfAll?.t), lastOfAll?.source] }
      : wordsOnly ? { value: lastRow.text, words: true, flag: flagWord(lastRow.interpretation), when: [fmtDate(lastRow.t), lastRow.source, resultStatus(lastRow.status)] }
      : latest ? { value: shownValue(latest), flag: flagWord(latest.interpretation), when: [fmtDate(latest.t), sourceName(latest.source_name), resultStatus(latest.status)] } : null;
    const lowest = measured.reduce((a, p) => (!a || p.v < a.v ? p : a), null), highest = measured.reduce((a, p) => (!a || p.v > a.v ? p : a), null);
    const facts = hasComponents
      ? shownComponents.slice(0, 2).filter((c) => c.points.length).map((c) => { const v = c.points.map((p) => p.v).sort((a, b) => a - b);
          return fact(`${pressureName(c.name)}, lowest to highest`, amount(fromTo(fmtNum(v[0]), fmtNum(v[v.length - 1])), c.unit)); })
      : [
        // The lab's words when they aren't numbers a chart can draw, and plain words when no range came at all.
        it.category !== "labs" ? "" : ref ? fact("Reference range", ref, earlier)
          : s.ref_text ? fact(s.ref_text.startsWith("Several ranges") ? "Reference range" : "Range as the lab wrote it", s.ref_text,
            s.ref_text_at && s.ref_text_at !== pts.at(-1)?.t ? `With the result of ${fmtDate(s.ref_text_at)}` : "") : fact("Reference range", "None given"),
        change !== null ? fact(`Since ${fmtDate(measured[0].t)}`, apart(change) || "No change") : "",
        measured.length > 2 ? fact("Lowest", shownValue(lowest)) : "",
        measured.length > 2 ? fact("Highest", shownValue(highest)) : ""];
    const strip = pts.length === 1 && it.category === "labs" && ref;
    const marksHere = clinicalMarks();
    // One result with no range to place it in is said in full by the heading: a dot alone on two axes adds nothing.
    const drawn = !wordsOnly && (hasComponents || pts.length > 1 || Boolean(strip));
    const notes = [wordsOnly ? html`<p>These results are words rather than numbers, so there's no chart.</p>` : "",
      pts.some((p) => p.converted) ? html`<p>Some results were reported in another unit and are converted here to ${unit}.</p>` : ""];
    const code = codeLabel(it, all.codes);
    mount(detail, html`
      ${backBar()}
      <div class="card card-pad">
        ${trendHead(s.title, headed, pts.length > 1 || hasComponents ? rangeButtons(clinicalDays, CLINICAL_PERIODS, "clinical-period") : "")}
        ${unitSets.length > 1 ? html`<div class="trend-actions" style="margin:0 0 14px"><div class="seg" role="group" aria-label="Unit">${unitSets.map((u, i) => html`<button
          class="${u === shownSet ? "active" : ""}" data-action="unit" data-index="${i}" aria-pressed="${u === shownSet}">${powers(u.unit) || "No unit"} (${u.points.length})</button>`)}</div>
          <span class="small muted">Units that can't be converted get their own chart.</span></div>` : ""}
        ${drawn ? html`<div id="tr-chart" class="${strip ? "strip" : ""}"></div>` : ""}
        <div id="tr-home"></div>
        ${facts.some(Boolean) && !wordsOnly ? html`<div class="stat-row">${facts}</div>` : ""}
        ${trendNotes(notes)}
        ${marksHere.length || code ? html`<div class="trend-actions">${markerToggle(marksHere.length, showMarkers)}${code ? html`<span class="trend-code">${code}</span>` : ""}</div>` : ""}
        ${markerList(showMarkers ? marksHere : [])}
      </div>
      ${trendSection("All results", html`<div class="table-wrap"><table class="table results-table"><thead><tr><th>Date</th><th style="text-align:right">Value</th><th><span class="sr-only">Flag</span></th><th>Source</th></tr></thead>
        <tbody>${rows.slice().reverse().map((r) => html`<tr class="clickable" data-action="open" data-id="${r.record_id}">
          <td>${fmtDate(r.t)}</td><td class="num ${/^[<>≤≥]?\s*[-−+]?[\d.]/.test(r.text) ? "" : "words"}">${signed(r.text)}${r.standard ? html`<div class="small muted">${r.standard}</div>` : ""}</td><td>${isFlagged(r.interpretation) ? html`<span class="out-of-range">${flagWord(r.interpretation)}</span>` : ""} ${resultStatus(r.status)}</td><td class="muted">${r.source || ""}</td></tr>`)}</tbody></table></div>`, { beside: html`<span class="widget-note">${rows.length}</span>` })}`);
    wireDetail(detail);
    if (!drawn) return;
    const chartEl = $("#tr-chart", detail);
    // Home readings beside the clinic's, on the same axis: the same measurement, taken elsewhere.
    let homeFailed = null;
    const home = hasComponents && it.code === BP_PANEL_CODE ? (await Promise.all(HOME_PRESSURE.map(([metric, name], i) =>
      get("/api/biometrics/daily", { profile: profile.id, metric, days: clinicalDays || 3650 }).then((d) => ({ name, alt: i === 1, faint: true, key: i ? null : "Home readings", points: d.points.map((p) => ({ t: p.day, v: p.value, label: "At home" })) })).catch((err) => { homeFailed = err; return null; }))))
      .filter((line) => line?.points.length) : [];
    if (seq !== drawSeq) return;
    if (homeFailed) askAgain($("#tr-home", detail), { message: "Your home readings couldn't be loaded." }, drawDetail, "small muted");
    const now = new Date(), period = clinicalDays ? [new Date(now - clinicalDays * 86400000).toISOString(), now.toISOString()] : undefined;
    const events = showMarkers ? marksHere : [];
    const onEvent = (m) => m.record_id && openRecord(m.record_id);
    const reading = hasComponents
      ? ({ day, when, points }) => {
        const at = (list) => [0, 1].map((i) => points.find((h) => list(h) === i)?.p);
        const clinic = at((h) => h.series), [sys, dia] = clinic.some(Boolean) ? clinic : at((h) => h.series - shownComponents.slice(0, 2).length);
        const from = rows.find((r) => r.t === day)?.source;
        return { value: amount([sys, dia].map((p) => (p ? fmtNum(p.v) : "—")).join("/"), s.components[0].unit), when: [when, clinic.some(Boolean) ? from : "At home"] };
      }
      : ({ when, points: [{ p }] }) => ({ value: shownValue(p.of), flag: flagWord(p.of.interpretation), when: [when, sourceName(p.of.source_name), resultStatus(p.of.status)] });
    const read = follow(detail, headed, reading);
    const draw = () => {
      if (hasComponents) {
        lineChart(chartEl, [...shownComponents.slice(0, 2).map((c, i) => ({ name: c.name, key: pressureName(c.name), alt: i === 1, points: c.points })), ...home],
          { unit: s.components[0].unit, label: s.title, height: chartHeight(chartEl), markers: events, range: period, read, onEvent });
      } else if (strip) {
        rangeStrip(chartEl, { t: latest.t, v: latest.v, flag: isFlagged(latest.interpretation), bound: Boolean(latest.comparator), prefix: bound(latest) },
          { label: s.title, ...chart, band: { low: s.ref_low, high: s.ref_high } });
      } else {
        lineChart(chartEl, [{ name: s.title, points: shownPts.map((p) => ({ t: p.t, v: p.v, flag: isFlagged(p.interpretation), bound: Boolean(p.comparator),
            prefix: bound(p), ref: p.ref, notes: p.ref ? (ranges.length > 1 ? [`Range ${rangeWords(p.ref)}`] : []) : ref ? ["Came without a range"] : [], label: sourceName(p.source_name), of: p })) }],
          { ...chart, label: s.title, height: chartHeight(chartEl), markers: events, range: period,
            read, onEvent, onPointClick: (p) => openRecord(p.of.record_id) });
      }
    };
    stopResize = responsive(chartEl, draw);
  };

  /** What can be done with a chart, under it: whose readings, a goal, the readings themselves, and events from health records. */
  const actions = (sources, goal, events) => html`<div class="trend-actions">
      ${sources.length > 1 || source ? html`<select class="input input-sm" id="tr-source" aria-label="Source" title="One device is used for each day, by your device priority">
        <option value="">Best source</option>${sources.map((src) => html`<option value="${src}" ${src === source ? "selected" : ""}>${src}</option>`)}</select>` : ""}
      <button class="btn btn-sm" data-action="goal">${goal ? "Change goal" : goalsNow ? "Set a goal" : "Goal"}</button>
      <button class="btn btn-sm" data-action="readings">Readings</button>
      ${markerToggle(events, showMarkers)}
    </div>`;

  const wireDetail = (detail) => {
    $("#tr-source", detail)?.addEventListener("change", (e) => { source = e.target.value; drawDetail(); });
    detail.querySelector("[data-markers]")?.addEventListener("change", (e) => { showMarkers = e.target.checked; setMarkersOn(showMarkers); drawDetail(); });
  };

  let compared = null;     // the Compare card, which marks the day pointed at in the chart above it
  const drawCompare = async (detail, it, seq) => {
    const host = document.createElement("div");
    detail.appendChild(host);
    const card = await compareCard(host, profile, { key: it.metric, label: it.title }, days, cmp, () => address());
    if (seq !== drawSeq) { card.stop(); return; }
    const prev = stopResize;
    stopResize = () => { prev?.(); card.stop(); compared = null; };
    compared = card;
  };

  const drawWearable = async (detail, it, seq) => {
    const goal = goalsNow?.goals?.[it.metric] || null;
    if (it.metric === "sleep_duration") {
      const reads = readsOf(it.metric, days, source);
      reads[1].catch(() => {});       // asked along with the first, and read by what draws it
      const s = await reads[0];
      if (seq !== drawSeq) return;
      stopResize = await drawSleep(detail, {
        profile, days, source, goal, markers, markersOn: showMarkers, back: backBar(), period: rangeButtons(days), actions: (events) => actions(s.sources, goal, events),
        onScrub: (day) => compared?.show(day), onEvent: (m) => m.record_id && openRecord(m.record_id),
      }, seq, () => drawSeq);
      if (seq !== drawSeq) return;
      wireDetail(detail);
      await drawCompare(detail, it, seq);
      return;
    }
    const [s, usual] = await Promise.all(readsOf(it.metric, days, source));
    if (seq !== drawSeq) return;
    const m = { metric: it.metric, unit: s.unit };
    const unit = metricUnit(m);
    // Charts plot values in the chosen units (miles, pounds, °F…).
    const chartUnit = s.unit === "h" || s.unit === "score" ? s.unit : displayUnit(s.unit, it.metric);
    const cv = (v) => (s.unit === "h" || s.unit === "score" || v == null ? v : convert(v, s.unit, it.metric).value);
    const shown = s.points.map((p) => ({ ...p, value: cv(p.value) }));
    const { points, size } = bucket(shown);
    const last = s.points[s.points.length - 1];
    const firstDay = s.points[0]?.day || s.start;
    const marks = showMarkers ? markers.filter((mk) => mk.t >= firstDay && mk.t <= s.end) : [];
    const inRange = markers.filter((mk) => mk.t >= firstDay && mk.t <= s.end).length;
    const complete = s.points.filter((p) => !p.partial);
    const met = goal ? complete.filter((p) => meets(goal, p.value)).length : null;
    const word = bucketWord(size);
    // Nothing in this period isn't nothing at all: a device that stopped sending still has its history.
    const latestElsewhere = !last && !source ? it.latest_day : null;
    // The usual range is about single days, so it isn't drawn behind averages of weeks or months.
    const usualBand = usual?.enough && size === "day" ? { low: cv(usual.low), high: cv(usual.high) } : null;
    // Outside as it's shown: 52 isn't said to be outside 52 to 58 for a fraction nobody sees.
    const shownAs = (v) => metricValue(m, v);
    const outside = usual?.enough && last && !last.partial && (last.value < usual.low || last.value > usual.high)
      && ![usual.low, usual.high].some((v) => shownAs(v) === shownAs(last.value));
    const switches = (usual?.device_changes || []).filter((c) => c.day >= firstDay && c.day <= s.end)
      .map((c) => ({ t: c.day, label: `Device changed from ${deviceName(c.from)} to ${deviceName(c.to)}: earlier numbers aren't comparable` }));
    const value = (v) => amount(metricValue(m, v), unit);
    // Under "Steps", what the numbers count goes without saying.
    const factUnit = unit.toLowerCase() === s.label.toLowerCase() ? "" : unit, figure = (v) => amount(shownAs(v), factUnit);
    const headed = last ? { value: value(last.value), when: [`${fmtDate(last.day)}${last.partial ? ", so far" : ""}`, last.source] }
      : latestElsewhere ? { value: value(it.latest_value), when: [fmtDate(latestElsewhere)] } : null;
    mount(detail, html`
      ${backBar()}
      <div class="card card-pad">
        ${trendHead(s.label, headed, rangeButtons(days))}
        ${latestElsewhere ? html`<div class="empty small" id="tr-nothing"><p>Nothing in this period. The latest reading is from ${fmtDate(latestElsewhere)}.</p>
          <button class="btn btn-sm" data-action="range" data-days="${ALL_DAYS}">Show all</button></div>` : html`<div id="tr-chart"></div>`}
        ${latestElsewhere || !last ? "" : html`<div class="stat-row">
          ${fact(`Average of ${plural(s.stats.count, "day")}`, figure(s.stats.mean))}${fact("Lowest day", figure(s.stats.min))}${fact("Highest day", figure(s.stats.max))}
          ${usual?.enough ? fact(html`Your usual range${info(`From the ${usual.window_days} days before the last week${usual.source ? `, by ${deviceName(usual.source)}` : ""}.`, "your usual range")}`,
              amount(fromTo(shownAs(usual.low), shownAs(usual.high)), factUnit), outside ? "The latest day is outside it" : "")
            : usual && s.points.length ? fact(html`Your usual range${info("Shown after two weeks of readings from one device.", "your usual range")}`, "Not yet") : ""}
          ${goal ? fact("Goal met", amount(fmtNum(met, 0), `of ${plural(complete.length, "day")}`), goalText(goal, { key: it.metric, unit: s.unit })) : ""}
        </div>`}
        ${trendNotes([...chartNotes(switches),
          s.left_out ? html`<p>${plural(s.left_out, "reading")} left out because ${s.left_out === 1 ? "it can't" : "they can't"} be right.
            <button class="link-btn" data-action="left-out">See ${s.left_out === 1 ? "it" : "them"}</button></p>` : "",
          !source && s.sources.length > 1 ? html`<p>One device is used for each day, by your <a href="#/settings/wearables">device priority</a>.</p>` : ""])}
        ${actions(s.sources, goal, inRange)}
        ${markerList(marks)}
      </div>`);
    wireDetail(detail);
    const chartEl = $("#tr-chart", detail);
    if (!chartEl) return;
    const target = goal ? cv(goal.target) : null;
    // Written on the chart as they are everywhere else (metricValue), from values already in the chosen units.
    const hours = s.unit === "h", tick = hoursTick(s), tall = convert(1, s.unit, it.metric).height;
    const digits = it.metric === "step_count" || s.unit === "kcal" || s.unit === "score" ? 0 : convert(1, s.unit, it.metric).digits;
    const chartNum = hours ? (v) => metricValue(m, v) : tall ? feet : (v) => fmtNum(v, digits);
    const labelUnit = hours || tall || s.unit === "score" ? "" : chartUnit;
    const readAt = (day, when, v, p) => ({ value: amount(chartNum(v), unit), when: [when, p.count ? `Average of ${plural(p.count, "day")}` : p.source] });
    const heading = headed && follow(detail, headed, (f) => { const p = f.point || f.points[0].p.of; return readAt(f.day, f.when, p.value, p); });
    const read = (f) => { heading?.(f); if (size === "day") compared?.show(f?.day); };
    const range = size === "day" ? periodShown(days, s.start, s.end, firstDay) : undefined;
    const shared = { label: s.label, goal: target, goalText: goal ? chartNum(target) : "", markers: [...switches.map((c) => ({ ...c, kind: "device" })), ...marks], range, read, tick,
      onEvent: (mk) => mk.record_id && openRecord(mk.record_id) };
    const draw = () => {
      if (s.aggregation === "sum") {
        barChart(chartEl, points, { ...shared, height: chartHeight(chartEl), unit: labelUnit, avg: cv(s.stats.mean), digits, every: size, format: hours ? chartNum : undefined,
          keys: word ? [["bar", word]] : [] });
      } else {
        lineChart(chartEl, [{ name: s.label, points: points.map((p) => ({ t: p.day, v: p.value, when: p.tipLabel, low: p.low, high: p.high,
            label: p.count ? `Average of ${plural(p.count, "day")}` : p.source, of: p })) }],
          { ...shared, height: chartHeight(chartEl), unit: labelUnit, most: s.unit === "score" ? 100 : undefined, num: chartNum, digits, band: usualBand && { ...usualBand, name: "Your usual range", usual: true }, every: size,
            keys: word ? [["line", word], ["spread", "Lowest to highest day"]] : [] });
      }
    };
    stopResize = responsive(chartEl, draw);
    await drawCompare(detail, it, seq);
  };

  // An ECG or a notification: every time it happened, newest first, with what the device reported.
  const drawSignal = async (detail, it, seq) => {
    const { events } = await get("/api/biometrics/events", { profile: profile.id, view: "signals", type: it.eventType, days: 0, limit: 500 });
    if (seq !== drawSeq) return;
    const detailText = (e) => {
      const meta = e.metadata || {};
      const parts = [e.value_label, e.value != null && e.event_type === "ecg" ? `${fmtNum(e.value, 0)} bpm average` : null,
        meta.symptomsStatus === "present" ? "Symptoms noted" : null];
      return parts.filter((x) => x && x !== "Occurred").join(", ");
    };
    mount(detail, html`
      ${backBar()}
      <div class="card card-pad">${trendHead(it.title, { value: plural(events.length, it.eventType === "ecg" ? "recording" : "time"), words: true, when: [`Latest ${fmtDate(events[0]?.start_date)}`] })}
        <p class="small muted" style="margin:0">${it.eventType === "ecg"
          ? "Taken on your watch. The classification is the watch's own, not a diagnosis."
          : "Sent by your watch or iPhone. Not a diagnosis."}</p></div>
      ${trendSection("History", html`<div class="table-wrap"><table class="table results-table"><thead><tr><th>When</th><th>Details</th><th>Source</th></tr></thead>
        <tbody>${events.map((e) => html`<tr><td>${new Date(e.start_date).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" })}</td>
          <td>${detailText(e) || "—"}</td><td class="small muted">${sourceName(e.source_name)}</td></tr>`)}</tbody></table></div>`)}`);
  };

  const drawDetail = async () => {
    const detail = $("#tr-detail", el);
    const seq = ++drawSeq;
    if (stopResize) { stopResize(); stopResize = null; }
    if (!selected) { mount(detail, ""); return; }
    // What's on screen stays, dimmed, until the next chart is ready to take its place.
    if (detail.childElementCount) detail.classList.add("refreshing");
    else mount(detail, html`${backBar()}${loading(2)}`);
    // One chart that can't be read costs its own pane, not the whole page.
    try {
      if (selected.kind === "wearable") await drawWearable(detail, selected, seq);
      else if (selected.kind === "signal") await drawSignal(detail, selected, seq);
      else await drawClinical(detail, selected, seq);
    } catch (err) {
      if (seq === drawSeq) mount(detail, html`${backBar()}<div class="card card-pad" role="alert"><p class="muted">${selected.title} couldn't be shown: ${err.message}</p>
        <button class="btn" style="margin-top:10px" data-action="retry-detail">${icon("sync")} Try again</button></div>`);
    }
    if (seq === drawSeq) detail.classList.remove("refreshing");
  };

  drawTabs();
  drawList();
  layout();
  await drawDetail();
  let left = false;
  if (!complete) extras.then(() => { if (!left) drawDetail(); });
  // Its place in the list is only known once the page is on screen.
  const toChosen = () => $(".list-item.selected", el)?.scrollIntoView({ block: "nearest" });
  if (wanted) { if (el.isConnected) toChosen(); else el.addEventListener("page-shown", toChosen, { once: true }); }

  $("#tr-filter", el).addEventListener("input", (e) => { filter = e.target.value.trim(); drawList(); });

  const off = onAction(el, {
    "retry-detail": () => drawDetail(),
    "left-out": () => openReadings(profile, { metric: selected.metric, label: selected.title, leftOut: true }, redraw),
    "left-out-all": seeLeftOut,
    "add-report": addReport,
    readings: () => openReadings(profile, { metric: selected.metric, label: selected.title }, redraw),
    topic: ({ topic: t }) => {
      if (t === topic) { showDetail = false; layout(); return; }
      topic = t; filter = $("#tr-filter", el).value = ""; $("[data-clear-search]", el).hidden = true; source = ""; unitChoice = 0; cmp.b = null; cmp.lag = 0;
      const inTopic = items.filter((i) => i.topic === topic);
      selected = inTopic.find((i) => isFlagged(i.interpretation)) || inTopic[0];
      showDetail = false;
      address(); drawTabs(); drawList(); layout();
      return drawDetail();
    },
    pick: ({ key }) => {
      const next = items.find((i) => i.key === key);
      if (!next) return;
      // The iPhone app opens the chart as a new screen.
      if (nativeNav && narrow() && !showDetail && appBridge({ type: "visit", hash: hashFor(next) })) return;
      if (next.key !== selected?.key) { source = ""; unitChoice = 0; cmp.b = null; cmp.lag = 0; }
      selected = next;
      // On a phone the chart takes over from the list, so Back has to come back to the list.
      if (narrow() && !nativeNav && !showDetail) {
        sayAddress(`#/trends/${topic}`, { filter });
        openAddress(hashFor(next));
        chartPushed = true;
      } else address();
      showDetail = true;
      drawList(); layout();
      if (narrow()) scrollToTop();
      return drawDetail();
    },
    back: () => {
      if (chartPushed) { chartPushed = false; history.back(); return; }
      showDetail = false; layout(); address(); scrollToTop();
    },
    range: ({ days: d }, btn) => { days = Number(d); saveDays(days); markPressed(btn); return drawDetail(); },
    unit: ({ index }, btn) => { unitChoice = Number(index) || 0; markPressed(btn); return drawDetail(); },
    "clinical-period": ({ days: d }, btn) => { clinicalDays = Number(d) || 0; markPressed(btn); return drawDetail(); },
    goal: async (_, btn) => {
      if (selected?.kind !== "wearable") return;
      // Not known when the page opened: whether there's one already has to be, before one is set.
      if (!goalsNow) {
        const it = selected;
        try { goalsNow = await busy(btn, () => loadGoals(profile.id)); } catch (err) { toast(err.message, "bad"); return; }
        if (it !== selected || !goalsNow) return;
        await drawDetail();
      }
      const g = goalsNow?.goals?.[selected.metric];
      const unit = METRIC_UNITS.get(selected.metric);
      openGoal(profile, { key: selected.metric, metric: selected.metric, label: selected.title, unit }, g,
        goalsNow?.suggested?.[selected.metric], async () => { goalsNow = await loadGoals(profile.id); drawDetail(); });
    },
    open: ({ id }) => id && openRecord(id),
  });
  if (location.hash === asked) address();        // not if a link asked for another chart while this one was being drawn
  return Object.assign(() => { left = true; off(); turns.removeEventListener("change", layout); if (stopResize) stopResize(); },
    { place: () => ({ filter, key: selected?.key, source, unitChoice, clinicalDays }) });
}
