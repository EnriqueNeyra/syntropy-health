// Sleep in Trends: each night split into stages, when you went to bed and got up and how much that varied, and the latest
// night's stages beside your average. Figures come from the source the daily sleep numbers
// use, so they match the Overview and everywhere else.

import { get } from "../api.js";
import { barChart, hypnogram, rangeChart, responsive } from "../charts.js";
import { bucket, bucketWord, chartHeight, clock, clockFromText, fact, follow, goalText, hoursText, markerList, meets, periodShown, trendHead } from "./trend-tools.js";
import { fmtDate, fmtNum, html, info, mount, plural } from "../ui.js";

// Bottom to top in each bar: deep, core, REM, then sleep a device didn't break into stages, then time awake.
export const STAGES = [
  { key: "deep", name: "Deep", color: "var(--stage-deep)" },
  { key: "core", name: "Core / light", color: "var(--stage-core)" },
  { key: "rem", name: "REM", color: "var(--stage-rem)" },
  { key: "unstaged", name: "Asleep (no stages)", color: "var(--stage-unstaged)" },
];
const AWAKE = { key: "awake", name: "Awake", color: "var(--stage-awake)" };
// Hypnogram lanes, top to bottom.
const LANES = [AWAKE, STAGES[2], STAGES[1], STAGES[0], { key: "asleep", name: "Asleep", color: "var(--stage-unstaged)" }];
// Typical shares of a night for adults, for context beside the person's own.
const TYPICAL = { deep: "13–23%", rem: "20–25%", core: "about half" };

const share = (part, whole) => (whole ? `${Math.round((part / whole) * 100)}%` : "");
const swatch = (s) => html`<span class="key-swatch"><i style="background:${s.color}"></i>${s.name}</span>`;

/**
 * Draws the sleep view into `detail`. ctx: { profile, days, source, goal, markers, markersOn, back, period, actions(events), onScrub(day), onEvent(marker) }.
 * Returns a function that stops its charts.
 */
export async function drawSleep(detail, ctx, seq, current) {
  const res = await get("/api/biometrics/sleep", { profile: ctx.profile.id, days: ctx.days, source: ctx.source || undefined });
  if (seq !== current()) return () => {};
  const nights = res.nights;
  const st = res.stats;
  const last = nights[nights.length - 1];
  const staged = nights.some((n) => n.stages.deep + n.stages.core + n.stages.rem > 0);
  const stages = staged ? STAGES.filter((s) => s.key !== "unstaged" || nights.some((n) => n.stages.unstaged > 0.05)) : [];
  const daily = nights.map((n) => ({ day: n.day, value: n.asleep_h, source: n.source, night: n,
    parts: staged ? Object.fromEntries(stages.map((s) => [s.key, n.stages[s.key] || 0])) : undefined }));
  const { points, size } = bucket(daily);
  const word = bucketWord(size);
  const met = ctx.goal ? nights.filter((n) => meets(ctx.goal, n.asleep_h)).length : null;
  const firstDay = nights[0]?.day || res.start;
  const inRange = ctx.markers.filter((m) => m.t >= firstDay && m.t <= res.end);
  const marks = ctx.markersOn ? inRange : [];
  const isStaged = (n) => n.stages.deep + n.stages.core + n.stages.rem > 0;
  const ofNight = (n) => ({ value: hoursText(n.asleep_h), when: [fmtDate(n.day), n.source], more: [`${clock(n.bed_min)} – ${clock(n.wake_min)}`, `${hoursText(n.in_bed_h)} in bed`] });
  const headed = last ? ofNight(last) : null;
  const stagesOf = (parts) => stages.map((s) => html`<div>${swatch(s)}<b>${parts?.[s.key] ? hoursText(parts[s.key]) : "—"}</b></div>`);
  const usual = { from: clockFromText(st.bedtime), to: clockFromText(st.wake_time) };
  const varies = (min) => (min != null ? `Varies by ${min} min` : "");

  mount(detail, html`
    ${ctx.back}
    <div class="card card-pad">
      ${trendHead("Sleep", headed, ctx.period)}
      ${staged ? html`<div class="stage-now" data-stages>${stagesOf(last.stages)}</div>` : ""}
      <div data-chart="nights"></div>
      ${nights.length ? html`<div class="stat-row">
        ${fact("Average asleep", st.asleep_h != null ? hoursText(st.asleep_h) : "—")}
        ${fact("Average in bed", st.in_bed_h != null ? hoursText(st.in_bed_h) : "—")}
        ${fact(html`Efficiency${info("The share of time in bed spent asleep.", "efficiency")}`, st.efficiency != null ? `${Math.round(st.efficiency * 100)}%` : "—")}
        ${ctx.goal ? fact("Goal met", `${fmtNum(met, 0)} of ${plural(nights.length, "night")}`, goalText(ctx.goal, { key: "sleep_duration", unit: "h" }))
          : fact("Under 6 hours", plural(st.short_nights, "night"))}
      </div>` : ""}
      ${ctx.actions(inRange.length)}
      ${markerList(marks)}
    </div>

    ${nights.length ? html`<div class="card card-pad">
      <div class="card-head flush"><h3>Bedtime and wake time</h3></div>
      <div data-chart="schedule"></div>
      <div class="stat-row">
        ${fact("Usual bedtime", clock(usual.from), varies(st.bedtime_spread_min))}
        ${fact("Usual wake time", clock(usual.to), varies(st.wake_spread_min))}
      </div>
    </div>` : ""}

    ${staged && st.stages.deep != null ? html`<div class="card card-pad">
      <div class="card-head flush"><h3>Stages${info("Stages are your wearable's estimate. Typical shares are for adults.", "sleep stages")}</h3></div>
      ${last.segments?.length ? html`<div data-chart="hypnogram" style="margin-bottom:10px"></div>` : ""}
      ${stageTable(last, st, nights.filter(isStaged).length)}
    </div>` : ""}`);

  const stops = [];
  const nightsEl = detail.querySelector("[data-chart=nights]"), stagesEl = detail.querySelector("[data-stages]");
  const heading = headed && follow(detail, headed, ({ point: p, when }) => (p.night ? ofNight(p.night) : { value: hoursText(p.value), when: [when, `Average of ${plural(p.count, "night")}`], more: ["\u00a0"] }));
  const read = (f) => {
    heading?.(f);
    if (stagesEl) mount(stagesEl, stagesOf(f?.point ? f.point.parts : last.stages));
    if (size === "day") ctx.onScrub(f?.day);
  };
  stops.push(responsive(nightsEl, () => barChart(nightsEl, points, {
    unit: "", label: "Sleep each night", stack: staged ? stages : null, stackNamed: true, format: hoursText, tick: (v) => (v ? `${fmtNum(v)}h` : "0"), every: size,
    range: size === "day" ? periodShown(ctx.days, res.start, res.end, firstDay) : undefined, keys: word ? [["bar", word]] : [],
    avg: st.asleep_h, goal: ctx.goal?.target, markers: marks, height: chartHeight(nightsEl), read, onEvent: ctx.onEvent,
  })));
  const schedEl = detail.querySelector("[data-chart=schedule]");
  if (schedEl) {
    const rows = nights.slice(-Math.min(nights.length, 90)).map((n) => ({ day: n.day, from: n.bed_min, to: n.wake_min < n.bed_min ? n.wake_min + 1440 : n.wake_min }));
    stops.push(responsive(schedEl, () => rangeChart(schedEl, rows, {
      format: clock, label: "Bedtime and wake time each night", usual, height: 240,
      range: periodShown(Math.min(ctx.days, 90), rows[0].day, res.end, rows[0].day),
    })));
  }
  const hypEl = detail.querySelector("[data-chart=hypnogram]");
  if (hypEl) {
    const used = new Set(last.segments.map((s) => s.stage));
    stops.push(responsive(hypEl, () => hypnogram(hypEl, last.segments, LANES.filter((l) => used.has(l.key)))));
  }
  return () => stops.forEach((f) => f());
}

/** How the latest night divided up, beside the average night of the period and what's typical. */
function stageTable(last, st, count) {
  const cell = (stages, asleep, s) => (stages[s.key] > 0.01 ? html`${hoursText(stages[s.key])}${s.key === "awake" ? html`<small></small>` : html`<small>${share(stages[s.key], asleep)}</small>`}` : "—");
  const rows = [...STAGES, AWAKE].filter((s) => last.stages[s.key] > 0.01 || st.stages[s.key] > 0.01);
  return html`<div class="table-wrap"><table class="table results-table stage-table"><thead><tr><th><span class="sr-only">Stage</span></th><th>${fmtDate(last.day)}</th>
    <th>${count > 1 ? `Average of ${count} nights` : "Average"}</th><th>Typical</th></tr></thead><tbody>${rows.map((s) => html`<tr>
    <td>${swatch(s)}</td><td>${cell(last.stages, last.asleep_h, s)}</td><td>${cell(st.stages, st.asleep_h, s)}</td><td class="muted">${TYPICAL[s.key] || ""}</td></tr>`)}</tbody></table></div>`;
}
