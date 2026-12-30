// Dependency-free SVG charts: lines, daily bars, nights, sleep stages, one measure against another, and small ones for lists.
//
// One language for all of them, so what's learned on one chart holds on the next:
// - What was measured is in the accent (--series-1), and a second measure beside it blue or orange, whichever is further from
//   it. Beside a range, a point in it is hollow and one out of it is filled. A triangle is a limit, like "<5".
// - The values are on the right, at round numbers, from one below everything drawn to one above. An average's or a goal's
//   number is with its name under the chart. A range's limits have theirs inside it.
// - The line goes straight from one value to the next: how it went between them wasn't measured. It stops where there's
//   nothing to join.
// - Every point has a dot only while there's room for them. The latest always does.
// - Green is where a lab's range holds, for as long as it did: a result out of its range is never on it. What's usual for the
//   person is gray: it says nothing about good or bad.
// - The pointer only has to be near a value: a chart snaps to the closest one, by mouse, finger or the arrow keys.

import { esc, fmtDate, fmtDateTime, fmtNum, parseDate, isoDay, powers } from "./ui.js";

const TOP = 12, BOTTOM = 26;   // room above the plot, and for the dates under it
const SIDE = 7;                // so the first and last points aren't cut by the edge of the plot
const RAIL = 24;               // the row above the plot where events (a medication, a diagnosis) sit
const CALLOUT = 32;            // room above that for the value being read with a mouse, on a chart whose heading follows it
const above = (opts) => (opts.read && matchMedia("(hover: hover)").matches ? CALLOUT : TOP);
const DAY_MS = 86400000;

// ------------------------------------------------------------------ words
/** What a chart shows, in words, for those who can't see it: how many values, over which dates, the latest, lowest and highest. */
function summary(label, rows, text) {
  if (!rows.length) return label;
  const shown = (r) => `${r.prefix || ""}${text(r.value)}`;
  // Of equal values the limit is the one to name: "<5" says less than "5" does.
  const lowest = rows.reduce((a, r) => (r.value < a.value || (r.value === a.value && /^[<≤]/.test(r.prefix)) ? r : a));
  const highest = rows.reduce((a, r) => (r.value > a.value || (r.value === a.value && /^[>≥]/.test(r.prefix)) ? r : a));
  const span = rows.length > 1 ? ` from ${fmtDate(rows[0].day)} to ${fmtDate(rows.at(-1).day)}` : ` on ${fmtDate(rows[0].day)}`;
  return `${label}: ${rows.length} value${rows.length === 1 ? "" : "s"}${span}. Latest ${shown(rows.at(-1))}, lowest ${shown(lowest)}, highest ${shown(highest)}.`;
}

/**
 * The chart's values as a table under it, written when it's opened (years of days take a while to put into words), and still
 * open if the chart is redrawn. rows() is [{ day, when?, text, note? }], oldest first.
 */
function valuesTable(container, rows, wasOpen) {
  const box = document.createElement("details");
  box.className = "chart-table";
  box.innerHTML = `<summary><span class="when-shut">Show as table</span><span class="when-open">Hide table</span></summary>`;
  const fill = () => {
    box.style.setProperty("--keys", `${container.querySelector(":scope > .chart-keys")?.offsetHeight || 0}px`);
    if (box.querySelector("table")) return;
    box.insertAdjacentHTML("beforeend", `<div class="table-wrap" tabindex="0"><table class="table"><thead><tr><th>Date</th><th>Value</th></tr></thead><tbody>${
      rows().reverse().map((r) => `<tr><td>${esc(r.when || fmtDate(r.day))}</td><td>${esc(r.text)}${r.note ? ` <span class="muted">${esc(r.note)}</span>` : ""}</td></tr>`).join("")}</tbody></table></div>`);
  };
  box.firstChild.addEventListener("click", fill);      // before it opens, so it never opens empty
  container.appendChild(box);
  box.open = !!wasOpen;
  if (wasOpen) fill();
}

/** What the marks under a chart are: only the ones it has. keys: [[kind, words, color?]]. */
const keyRow = (keys) => (keys.length ? `<div class="chart-keys">${keys.map(([kind, words, color]) =>
  `<span><i class="key-${kind}"${color ? ` style="--key:${esc(color)}"` : ""}></i>${esc(words)}</span>`).join("")}</div>` : "");

// ------------------------------------------------------------------ scales
/** [min, max] of numbers, without spreading them into arguments (years of points overflow the call stack). */
function extent(values) {
  let lo = Infinity, hi = -Infinity;
  for (const v of values) { if (v < lo) lo = v; if (v > hi) hi = v; }
  return [lo, hi];
}

/** Where in an ascending array t belongs: the index of the closest value. */
function closest(sorted, t) {
  let a = 0, b = sorted.length - 1;
  while (b - a > 1) { const m = (a + b) >> 1; if (sorted[m] < t) a = m; else b = m; }
  return Math.abs(sorted[b] - t) < Math.abs(sorted[a] - t) ? b : a;
}

/** The step between round numbers (1, 2 or 5 of something) that gives about `count` of them over a span. */
function niceStep(span, count) {
  const raw = span / count, mag = 10 ** Math.floor(Math.log10(raw)), norm = raw / mag;
  return (norm > 7 ? 10 : norm > 3.2 ? 5 : norm > 1.5 ? 2 : 1) * mag;
}

/** Axis numbers in one style: all in full, or all short (10K) from ten thousand unless a number among them has to be in `full`, and
    all to the same decimals, `least` or more. `steps` are the round ones for numbers that aren't written in tens (minutes and seconds). */
const COMPACT = new Intl.NumberFormat(undefined, { notation: "compact", maximumFractionDigits: 1 });
const axisStep = (lo, hi, count, steps) => steps?.find((n) => (hi - lo) / n <= count + 0.5) || niceStep(hi - lo, count);
function axisTicks(lo, hi, count, { write, least = 0, full = false, steps, step = axisStep(lo, hi, count, steps) } = {}) {
  const places = Math.max(least, Math.min(6, -Math.floor(Math.log10(step) + 1e-9)));
  const biggest = Math.max(Math.abs(lo), Math.abs(hi));
  const out = [];
  for (let n = Math.ceil(lo / step - 1e-9); n * step <= hi + step * 1e-9; n++) {
    const v = Number((n * step).toFixed(10)) || 0;     // "|| 0": counting up to zero from below stops at -0, which would print "-0"
    out.push({ v, label: write ? write(v) : !full && biggest >= 10000 && step >= 100 ? COMPACT.format(v)
      : v.toLocaleString(undefined, { minimumFractionDigits: places, maximumFractionDigits: places }).replace("-", "−") });
  }
  return out;
}

/** The limits of a range that a value is beyond. */
const beyond = (v, range) => [range?.low != null && v < range.low ? range.low : null, range?.high != null && v > range.high ? range.high : null].filter((l) => l != null);

/**
 * The span of values to draw: what was measured and the lines it's read against, with a little air, and no more. A limit so
 * far off that it would press everything measured flat is left out (its number is still given), unless something is beyond it:
 * how far out of range a result is matters more than how two like it differ.
 */
function fit([lo, hi], limits, passed = [], little = 0.07) {
  const measured = hi - lo, off = (v) => Math.max(lo - v, v - hi);
  let kept = limits.filter((v) => v != null);
  let [a, b] = extent([lo, hi, ...kept]);
  const spare = kept.filter((v) => !passed.includes(v)).sort((x, y) => off(y) - off(x));
  for (const v of spare) {
    if (!(measured > 0 && measured < (b - a) * 0.03) || (v > hi) !== (spare[0] > hi)) break;
    kept = kept.filter((k) => k !== v);
    [a, b] = extent([lo, hi, ...kept]);
  }
  // A few grams of difference shouldn't fill the plot like a landslide, nor one value have an axis of its own hundredths.
  const least = Math.abs((a + b) / 2) * (b > a ? 0.02 : 0.2);
  if (b - a < least) { const mid = (a + b) / 2; a = mid - least / 2; b = mid + least / 2; }
  // Where a range reaches past everything measured, a little more, so it still reads as a band and not as the background. An axis
  // that goes on to the next round number has its air from that.
  const air = (b - a) * (little < 0.07 ? little : a < lo || b > hi ? 0.12 : little) || 1;
  // Values that can't go below zero (steps, minutes) never get a negative axis from the air around them.
  return [lo >= 0 && a >= 0 ? Math.max(0, a - air) : a - air, b + air];
}

/** An axis from the round number below a span to the one above it, so nothing is drawn past the last number: [lo, hi, step]. It
 * stops at `most`, when what's measured can't be more. */
function rounded([lo, hi], count, steps, most = Infinity) {
  hi = Math.min(hi, most);
  const step = axisStep(lo, hi, count, steps), to = (way, v) => Number((way(Number((v / step).toFixed(6))) * step).toFixed(10));
  return [to(Math.floor, lo), to(Math.ceil, hi), step];
}

const MONTH = new Intl.DateTimeFormat(undefined, { month: "short" });
const MONTH_DAY = new Intl.DateTimeFormat(undefined, { month: "short", day: "numeric" });
const WEEKDAY = new Intl.DateTimeFormat(undefined, { weekday: "short" });
const CLOCK = new Intl.DateTimeFormat(undefined, { hour: "numeric", minute: "2-digit" });
/** "11:00 PM" as "11 PM", where a clock has the words to tell them by. */
const onTheHour = (text) => text.replace(/[:.]00(?=\s)/, "");
const clockText = (t) => CLOCK.format(new Date(t));

/**
 * Dates on real boundaries (a Monday, the 1st of a month, the start of a year), so the axis reads like a calendar rather
 * than a run of arbitrary dates. Returns [{ t, label, year? }], never closer together than the labels can bear.
 */
function timeTicks(tmin, tmax, width) {
  const most = Math.max(2, Math.floor(width / 64));
  const span = tmax - tmin, out = [];
  if (span < DAY_MS * 2) {
    const wide = Math.max(2, Math.floor(width / 78));
    const minutes = [5, 10, 15, 30, 60, 120, 180, 240, 360, 720].find((n) => span / (n * 60000) <= wide) || 1440;
    const d = new Date(tmin);
    d.setHours(0, 0, 0, 0);
    for (; d.getTime() <= tmax; d.setMinutes(d.getMinutes() + minutes)) if (d.getTime() >= tmin) out.push({ t: d.getTime(), label: minutes < 60 ? clockText(d) : onTheHour(clockText(d)) });
    return out;
  }
  const days = Math.round(span / DAY_MS);
  if (days < 140) {
    const step = [1, 2, 3, 7, 14, 28].find((n) => days / n <= most) || 28;
    const d = new Date(step < 7 ? tmax : tmin);
    d.setHours(12, 0, 0, 0);
    if (step < 7) while (d.getTime() - step * DAY_MS >= tmin - DAY_MS / 2) d.setDate(d.getDate() - step);     // counted back from the last day
    else d.setDate(d.getDate() + ((8 - d.getDay()) % 7));                                                     // weeks start on a Monday
    for (; d.getTime() <= tmax + DAY_MS / 2; d.setDate(d.getDate() + step)) {
      out.push({ t: d.getTime(), label: days <= 7 ? (width / (days + 1) >= 58 ? `${WEEKDAY.format(d)} ${d.getDate()}` : WEEKDAY.format(d)) : MONTH_DAY.format(d) });
    }
    return out;
  }
  const months = span / (DAY_MS * 30.44);
  const step = [1, 2, 3, 6, 12, 24, 60, 120].find((n) => months / n <= most) || 240;
  const first = new Date(tmin);
  let y = first.getFullYear(), m = Math.ceil(first.getMonth() / step) * step;
  if (step >= 12) { y = Math.ceil(y / (step / 12)) * (step / 12); m = 0; }
  for (;;) {
    const d = new Date(y, m, 1, 12);
    if (d.getTime() > tmax) return out;
    if (d.getTime() >= tmin) out.push({ t: d.getTime(), label: m % 12 === 0 ? String(d.getFullYear()) : MONTH.format(d), year: m % 12 === 0 });
    m += step;
  }
}

// ------------------------------------------------------------------ drawing
let ruler = null;
/** How wide a label will be. Drawn text can only be measured once it's on the page. */
function textWidth(text) {
  if (!ruler) {
    ruler = document.createElement("canvas").getContext("2d") || { measureText: (s) => ({ width: s.length * 6.4 }) };
    ruler.font = `600 11px ${getComputedStyle(document.body).fontFamily}`;
  }
  return ruler.measureText(text).width;
}

const f1 = (n) => n.toFixed(1);
const crisp = (n) => Math.round(n) + 0.5;      // a hairline between two rows of pixels is a blur

/** Enough points for the pixels there are: of those that share a column, the first, last, lowest and highest. The line drawn is the same. */
function thin(pts, columns) {
  if (pts.length <= columns * 3) return pts;
  const out = [];
  for (let i = 0; i < pts.length;) {
    const column = Math.floor(pts[i][0]);
    let j = i, low = i, high = i;
    for (; j < pts.length && Math.floor(pts[j][0]) === column; j++) { if (pts[j][1] < pts[low][1]) low = j; if (pts[j][1] > pts[high][1]) high = j; }
    for (const k of [...new Set([i, low, high, j - 1])].sort((a, b) => a - b)) out.push(pts[k]);
    i = j;
  }
  return out;
}

/** A path straight from each point to the next. */
const pathThrough = (pts, plotWidth) => thin(pts, plotWidth).map((p, i) => `${i ? "L" : "M"}${f1(p[0])},${f1(p[1])}`).join("");

/** The space between two lines over the same dates. */
const areaBetween = (upper, lower) => (upper.length < 2 ? "" : `M${[...upper, ...lower.slice().reverse()].map((p) => p.map(f1).join(",")).join("L")}Z`);

/** A point: round, or for a limit a triangle to the side the value is on, down for "<5". */
const mark = (p, x, y, r) => {
  if (!p?.bound) return `M${f1(x - r)},${f1(y)}a${r},${r} 0 1,0 ${r * 2},0a${r},${r} 0 1,0 ${-r * 2},0z`;
  const up = /^[>≥]/.test(p.prefix || "") ? -1 : 1, w = r * 1.25;
  return `M${f1(x - w)},${f1(y - up * w * 0.8)}h${f1(w * 2)}l${f1(-w)},${f1(up * w * 1.7)}z`;
};

/**
 * The plot every chart is drawn on. rules: [{ v, label, kind }] are the lines with a meaning. The room at the right is as
 * wide as its widest number, and a rule's number takes the place of an axis number it would sit on.
 */
function frame(container, { height, lo, hi, ticks, rules = [], rail = false, bottom = BOTTOM, left = 0, top = TOP }) {
  const width = Math.max(container.clientWidth || 600, 240);
  const gutter = Math.ceil(Math.max(0, ...[...ticks, ...rules].map((t) => textWidth(t.label || "")))) + 12;
  const plot = { left, top: top + (rail ? RAIL : 0), right: width - gutter, bottom: height - bottom };
  const y = (v) => plot.bottom - ((v - lo) / (hi - lo)) * (plot.bottom - plot.top);
  const placed = [];
  for (const r of rules.filter((q) => q.label).sort((a, b) => y(a.v) - y(b.v))) if (r.label !== placed.at(-1)?.label) placed.push({ ...r, at: Math.max(y(r.v), (placed.at(-1)?.at ?? -Infinity) + 13) });
  const across = (v, cls) => `<line class="${cls}" x1="${plot.left}" x2="${plot.right}" y1="${crisp(y(v))}" y2="${crisp(y(v))}"/>`;
  const number = (at, label, cls = "") => `<text class="${cls}" x="${width}" y="${f1(at + 3.8)}" text-anchor="end">${esc(label)}</text>`;
  const clear = ticks.filter((t) => !placed.some((r) => Math.abs(r.at - y(t.v)) < 15) && !rules.some((r) => r.label && Math.abs(y(r.v) - y(t.v)) < 5));
  const grid = clear.map((t) => across(t.v, "grid-line")).join("");
  const numbers = clear.map((t) => number(y(t.v), t.label)).join("")
    + placed.map((r) => number(r.at, r.label, "strong")).join("");
  return { width, height, plot, y, w: plot.right - plot.left, written: [...clear, ...rules].map((t) => t.v),
    axis: `<g class="axis" aria-hidden="true">${grid}${numbers}</g>`,
    rules: rules.filter((r) => r.kind !== "limit").map((r) => across(r.v, `rule ${r.kind}`)).join("") };
}

/** The dates under a plot. One that would touch the last is left out. */
function dateLabels(f, ticks, x) {
  let out = "", end = -Infinity;
  for (const t of ticks) {
    const at = x(t.t);
    if (at == null) continue;
    const w = textWidth(t.label), from = Math.max(0, Math.min(f.width - w, at - w / 2));
    if (from < end + 12) continue;
    end = from + w;
    out += `<text class="date${t.year ? " strong" : ""}" x="${f1(from)}" y="${f.plot.bottom + 20}">${esc(t.label)}</text>`;
  }
  return `<g class="axis" aria-hidden="true">${out}</g>`;
}

/** Puts a finished drawing in its container, fading in the first time it's shown there. */
function place(container, { f, label, body, keys = [], cls = "" }) {
  const first = !container.dataset.drawn && document.visibilityState === "visible";
  container.dataset.drawn = "1";
  container.classList.add("chart");
  container.innerHTML = `<svg class="${cls}${first ? " intro" : ""}" viewBox="0 0 ${f.width} ${f.height}" height="${f.height}" role="img" aria-label="${esc(label)}">${body}</svg>${keyRow(keys)}`;
  return container.querySelector("svg");
}

function nothing(container, words) {
  container.innerHTML = `<div class="empty small">${esc(words)}</div>`;
  return { show() {} };
}
const tableOpen = (container) => container.querySelector(":scope > .chart-table")?.open;

// ------------------------------------------------------------------ reading a chart
/**
 * What every chart answers a pointer, a finger and the keyboard with. `at(x, y)` is given a place in the chart's own units
 * and says what's nearest, or null; `draw(found)` marks it, `clear()` unmarks it. `words(found)` is its tooltip: { x, html,
 * said }. `step(found, by)` is where the arrow keys go. `read(found or null)` tells the page, whose heading can follow along.
 * With `read`, a finger gets no tooltip: it would be under the hand, and the heading says the same. A mouse gets a line above
 * the plot (`brief`, where there's nothing the heading leaves out), so what's being read never hides what's around it.
 * `onScrub` is told the same things, for another chart to follow. `level` is how far down any other tooltip sits.
 *
 * A finger scrubs sideways and scrolls up and down: nothing is shown until it's clear which, so a chart scrolled past
 * doesn't flicker. What was tapped stays until something else is. On a touch screen the first tap only shows the value,
 * since opening something would hide what was tapped to read.
 */
function interact(container, svg, f, { at, draw, clear, words, step, read, onScrub, onPick, level = f.plot.top }) {
  const tip = Object.assign(document.createElement("div"), { className: "chart-tip", hidden: true });
  const said = Object.assign(document.createElement("div"), { className: "sr-only" });
  said.setAttribute("aria-live", "polite");
  container.append(tip, said);
  // Drawn again (a phone turned on its side) while something was being read: the heading goes back to the latest with it.
  if (container.dataset.reading) { delete container.dataset.reading; read?.(null); onScrub?.(null); }
  let current = null, touch = false;
  const locate = (ev) => {
    const r = svg.getBoundingClientRect();
    return at(((ev.clientX - r.left) / r.width) * f.width, ((ev.clientY - r.top) / r.height) * f.height);
  };
  const set = (found, { quiet = false } = {}) => {
    if (found?.key === current?.key) return;
    current = found;
    if (!quiet) {
      if (found) container.dataset.reading = "1"; else delete container.dataset.reading;
      read?.(found);
      onScrub?.(found);
    }
    if (!found) { tip.hidden = true; clear(); return; }
    draw(found);
    const w = words(found);
    if (quiet || (touch && read && !found.event)) { tip.hidden = true; return; }
    let brief = Boolean(read && w.brief);
    const was = !tip.hidden && tip.classList.contains("above") === brief;
    const say = () => {
      tip.innerHTML = brief ? w.brief : w.html;
      tip.classList.toggle("above", brief);
    };
    tip.hidden = false;
    say();
    // More than fits on a line of this chart goes in the box beside the value.
    if (brief && tip.offsetWidth > svg.clientWidth) { brief = false; say(); }
    const glides = was && brief === tip.classList.contains("above");
    const across = (((brief && w.middle) || w.x) / f.width) * svg.clientWidth, wide = tip.offsetWidth;
    if (brief) {
      tip.classList.toggle("moving", glides);
      tip.style.transform = `translate(${Math.round(Math.max(0, Math.min(svg.clientWidth - wide, across - wide / 2)))}px, 0)`;
      return;
    }
    // Beside the value being read, never over it, and inside the chart. It stays level, so along the chart it glides rather than hops.
    const down = Math.max(0, Math.min(level, f.plot.bottom - tip.offsetHeight));      // a tall one goes higher rather than over the dates
    tip.classList.toggle("moving", glides);
    tip.style.transform = `translate(${Math.round(across + 14 + wide <= svg.clientWidth ? across + 14 : Math.max(0, across - 14 - wide))}px, ${Math.round(down)}px)`;
  };
  // A tap anywhere else puts the chart back as it was.
  const elsewhere = (ev) => { if (!svg.isConnected || !svg.contains(ev.target)) { document.removeEventListener("pointerdown", elsewhere, true); if (svg.isConnected) set(null); } };
  let down = null, before = null;
  const letGo = () => { clearTimeout(down?.timer); down = null; };
  svg.addEventListener("pointerdown", (ev) => {
    touch = ev.pointerType === "touch";
    before = touch ? current : undefined;
    if (!touch) return;
    letGo();
    down = { x: ev.clientX, y: ev.clientY, on: false, timer: setTimeout(() => { if (down) { down.on = true; set(locate(ev)); } }, 140) };
    document.addEventListener("pointerdown", elsewhere, true);
  });
  svg.addEventListener("pointermove", (ev) => {
    if (ev.pointerType !== "touch") { touch = false; set(locate(ev)); return; }
    if (down && !down.on && Math.abs(ev.clientX - down.x) > 5) { clearTimeout(down.timer); down.on = true; }
    if (!down || down.on) set(locate(ev));
  });
  svg.addEventListener("pointerup", (ev) => { if (down && !down.on) set(locate(ev)); letGo(); });
  svg.addEventListener("pointercancel", () => { if (down?.on) set(before || null); letGo(); });      // the page scrolled after all
  svg.addEventListener("pointerleave", (ev) => { if (ev.pointerType !== "touch") set(null); });
  if (onPick) {
    svg.addEventListener("click", (ev) => {
      const found = locate(ev);
      if (!found) return;
      if (before !== undefined && before?.key !== found.key) { set(found); return; }
      onPick(found);
    });
  }
  if (step) {
    svg.tabIndex = 0;
    svg.addEventListener("keydown", (ev) => {
      if (ev.key === "Escape") { set(null); return; }
      if (ev.key === "Enter" && current && onPick) { ev.preventDefault(); onPick(current); return; }
      const by = { ArrowLeft: -1, ArrowRight: 1, PageDown: "page", PageUp: "-page", Home: -Infinity, End: Infinity }[ev.key];
      if (!by || ev.metaKey || ev.ctrlKey || ev.altKey) return;
      ev.preventDefault();
      touch = false;
      set(step(current, by));
      if (current) said.textContent = words(current).said;
    });
    svg.addEventListener("blur", () => { if (!touch) set(null); });
  }
  return { show: (found) => set(found, { quiet: true }) };
}

/** The height at which a tooltip would cover the fewest of a chart's points. The top, when it makes no difference. */
function quietLevel(ys, plot, tall = 76) {
  const spots = [plot.top, plot.bottom - tall - 6, (plot.top + plot.bottom - tall) / 2].map((at) => [at, ys.reduce((n, y) => n + (y > at - 6 && y < at + tall + 6), 0)]);
  return Math.max(plot.top, spots.reduce((a, b) => (b[1] < a[1] ? b : a))[0]);
}

/** The next index for a key: one along, a tenth of the way, or an end. */
function stepped(from, by, count) {
  const page = Math.max(1, Math.round(count / 10));
  const n = by === "page" ? page : by === "-page" ? -page : by;
  return Math.max(0, Math.min(count - 1, (from ?? (n > 0 && n !== Infinity ? -1 : count)) + n));
}

/** A tooltip's lines: the value first, then when, then anything else. */
const tipHtml = (values, when, notes = []) => `${values.map((v) => `<div class="tip-value">${v.color ? `<i style="background:${esc(v.color)}"></i>` : ""}<b>${esc(v.text)}</b>${v.name ? ` <span>${esc(v.name)}</span>` : ""}</div>`).join("")}<div class="tip-when">${esc(when)}</div>${
  notes.filter(Boolean).map((n) => `<div class="tip-note">${esc(n)}</div>`).join("")}`;

/** The same on one line, above the plot. */
const briefHtml = (values, when, notes = []) => `${values.map((v) => `<span class="tip-value">${v.color ? `<i style="background:${esc(v.color)}"></i>` : ""}<b>${esc(v.text)}</b></span>`).join("")}${
  [when, ...notes].filter(Boolean).map((n) => `<span class="tip-when">${esc(n)}</span>`).join("")}`;

/** The lowest and highest day behind an average, when it has more than one day behind it. */
const between = ({ low, high }, num) => (low != null && high > low ? `${num(low)} to ${num(high)}` : "");

/** The events on a day, for what's said about it. */
const eventsOn = (markers, when) => {
  if (!markers?.length) return [];
  const day = fmtDate(typeof when === "number" ? new Date(when) : when);
  return markers.filter((m) => fmtDate(m.t) === day).map((m) => m.label);
};

/** What a mark for several events says: the first few, with those of one day under one date. The list under the chart has them all. */
const EVENTS_NAMED = 3;
function eventsTip(items) {
  const days = [];
  for (const m of items.slice(0, EVENTS_NAMED)) { const day = fmtDate(m.t); if (days.at(-1)?.day === day) days.at(-1).labels.push(m.label); else days.push({ day, labels: [m.label] }); }
  const more = items.length - EVENTS_NAMED;
  return days.map((d) => tipHtml(d.labels.map((text) => ({ text })), d.day)).join("") + (more > 0 ? `<div class="tip-note">and ${more} more</div>` : "");
}

/** A mark for one event opens it. One that stands for several only names them. */
const openOnly = (group, opts) => { if (group.items.length === 1) opts.onEvent?.(group.items[0]); };

const GLYPHS = {
  medications: '<path d="M-3.4,3.4a2.4,2.4 0 0 1 0,-3.4l3.4,-3.4a2.4,2.4 0 0 1 3.4,3.4l-3.4,3.4a2.4,2.4 0 0 1 -3.4,0zM-1.7,-1.7l3.4,3.4"/>',
  conditions: '<path d="M0,-3.8v7.6M-3.8,0h7.6"/>',
  device: '<path d="M-2.8,-2.4h5.6v4.8h-5.6zM-1.4,-2.4l.4,-2h2l.4,2M-1.4,2.4l.4,2h2l.4,-2"/>',
};

/**
 * Events (a medication started, a diagnosis, another device) in a row above the plot, each with a hairline down to its day,
 * so they never get between the pointer and the values. Ones too close to tell apart share a mark with their number.
 */
function eventRail(markers, xOf, f) {
  const placed = (markers || []).map((m) => ({ m, x: xOf(m) })).filter((e) => e.x != null).sort((a, b) => a.x - b.x);
  const groups = [];
  for (const e of placed) {
    const last = groups.at(-1);
    if (last && e.x - last.x < 22) last.items.push(e.m);
    else groups.push({ key: `e${e.x}`, x: e.x, items: [e.m] });
  }
  const row = f.plot.top - 25, few = groups.length <= 12;
  const at = (g) => Math.max(10, Math.min(f.width - 10, g.x));
  let nodes = [];
  return {
    svg: groups.map((g) => `<g class="event${few ? "" : " many"}" aria-hidden="true"><line x1="${crisp(g.x)}" x2="${crisp(g.x)}" y1="${row + 10}" y2="${f.plot.bottom}"/>`
      + `<circle cx="${f1(at(g))}" cy="${row}" r="9"/><g transform="translate(${f1(at(g))},${row})">${g.items.length > 1 ? `<text y="3.8" text-anchor="middle">${g.items.length}</text>`
        : GLYPHS[g.items[0].kind] || GLYPHS.device}</g></g>`).join(""),
    attach: (svg) => { nodes = [...svg.querySelectorAll(".event")]; },
    near: (px, py) => (py > f.plot.top - 2 ? null : groups.reduce((best, g) => (Math.abs(at(g) - px) < 16 && (!best || Math.abs(at(g) - px) < Math.abs(at(best) - px)) ? g : best), null)),
    highlight: (group) => { nodes.forEach((n, i) => n.classList.toggle("lit", groups[i] === group)); },
    words: (g) => ({ x: g.x, html: eventsTip(g.items), said: g.items.map((m) => `${m.label}, ${fmtDate(m.t)}`).join(". ") }),
  };
}

// ------------------------------------------------------------------ lines
/** Days between readings, and the most a line joins across: a missed day or two, not a week without the device. */
const JOINS = { day: [1, 3], week: [7, 10], month: [31, 45] };

/**
 * Whether a line goes on from each point to the next. What's measured once a week, or whenever someone steps on a scale,
 * keeps its own pace: a gap is one that's long beside those around it.
 */
function joining(pts, every) {
  if (!every) return () => true;
  const [pace, most] = JOINS[every], days = (i) => (pts[i + 1].time - pts[i].time) / DAY_MS;
  return (i) => {
    const gap = days(i), near = [];
    if (gap <= most) return true;
    for (let k = Math.max(0, i - 3); k <= Math.min(pts.length - 2, i + 3); k++) near.push(days(k));
    const usual = near.sort((a, b) => a - b)[(near.length - 1) >> 1];
    return usual > pace * 1.5 && gap <= usual * 2 + 1;
  };
}

/** How far down the plot a range goes: [top, bottom], as far as the axis does. */
const rangeEdges = ({ low, high }, f, [lo, hi]) => [high != null && high < hi ? f.y(Math.max(high, lo)) : f.plot.top, low != null && low > lo ? f.y(Math.min(low, hi)) : f.plot.bottom];

/** Room for a mark and its edge, beside green that isn't its own. */
const CLEAR = 6;

/**
 * Where each range holds along a chart. A result has the range it was reported with (`ref`), so an old one is never read against
 * today's: the range changes halfway between two results that came with different ones. Around results without one, the range before
 * them goes on (or else the one after), paler: nothing says it ended, and a range that stops looks like something that happened that day.
 * Not around one its lab marked out of range that would lie inside it: that lab's range was another.
 * Where two are nearly on top of one another, another result's green stops short of one that's out of its own range.
 */
function rangeSpans(pts, f, axis) {
  const out = [], limit = (r, side) => r?.[side] ?? null, has = (p) => limit(p.ref, "low") != null || limit(p.ref, "high") != null;
  let held = pts.find(has)?.ref;
  if (!held) return [];
  pts.forEach((p, i) => {
    const last = out.at(-1), own = has(p);
    if (own) held = p.ref;
    const ref = own || !p.flag || beyond(p.v, held).length ? held : null;
    if (last && last.own === own && ["low", "high"].every((side) => limit(last.ref, side) === limit(ref, side))) { last.end = i; return; }
    // From the last result that came with it, or up to the first: only another range takes over halfway.
    const from = !last ? f.plot.left : own === last.own || !ref || !last.ref ? Math.round((pts[i - 1].px + p.px) / 2) : (own ? Math.floor(p.px) : Math.ceil(pts[i - 1].px));
    if (last) last.to = from;
    out.push({ ref, own, from, to: f.plot.right, start: i, end: i });
  });
  const spans = out.filter((s) => s.ref);
  for (const s of spans) {
    const { from, to } = s, [top, bottom] = rangeEdges(s.ref, f, axis);
    const astray = (p) => (p.flag || beyond(p.v, p.ref).length) && p.py > top - CLEAR && p.py < bottom + CLEAR;
    for (let i = s.end + 1; i < pts.length && pts[i].px < to + CLEAR; i++) if (astray(pts[i])) s.to = Math.min(s.to, pts[i].px - CLEAR);
    for (let i = s.start - 1; i >= 0 && pts[i].px > from - CLEAR; i--) if (astray(pts[i])) s.from = Math.max(s.from, pts[i].px + CLEAR);
  }
  return spans.filter((s) => s.to > s.from);
}

/** A range over its stretch of the plot, with a line at each limit a lab gave. */
function rangeArea({ ref, from, to, usual, own = true }, f, axis) {
  const [top, bottom] = rangeEdges(ref, f, axis);
  const area = bottom > top ? `<rect class="band${usual ? " usual" : own ? "" : " held"}" x="${f1(from)}" width="${f1(to - from)}" y="${f1(top)}" height="${f1(bottom - top)}"/>` : "";
  if (usual) return area;
  return area + [ref.low, ref.high].filter((v) => v != null && v >= axis[0] && v <= axis[1])
    .map((v) => `<line class="rule limit${own ? "" : " held"}" x1="${f1(from)}" x2="${f1(to)}" y1="${crisp(f.y(v))}" y2="${crisp(f.y(v))}"/>`).join("");
}

/** The limits whose numbers the axis hasn't got: each written once, at the latest of its lines with room for it and nothing in the way. */
function rangeNumbers(spans, f, [lo, hi], num, pts) {
  const lineAt = (x) => { const i = pts.findIndex((p) => p.px >= x); if (i < 1) return pts.at(i).py;
    const a = pts[i - 1], b = pts[i]; return a.py + (b.py - a.py) * (b.px > a.px ? (x - a.px) / (b.px - a.px) : 1); };
  const written = [...f.written], out = [];
  // Inside its own green if it fits there, or else centred on its line.
  for (const { ref, from, to, edge } of [6, 2, null].flatMap((edge) => spans.slice().reverse().map((s) => ({ ...s, edge })))) {
    for (const [v, inward] of [[ref.high, 1], [ref.low, -1]]) {
      if (v == null || v < lo || v > hi || written.some((w) => Math.abs(w - v) < (hi - lo) * 1e-6)) continue;
      const label = num(v), w = textWidth(label), y = f.y(v);
      if (edge && to - from < w + edge * 2) continue;
      const across = edge ? [to - w - edge, from + edge] : [Math.max(f.plot.left + 2, Math.min((from + to - w) / 2, f.plot.right - w - 2))];
      const spots = [inward, -inward].map((way) => y + way * 9).filter((middle) => middle >= f.plot.top + 4 && middle <= f.plot.bottom - 4)
        .flatMap((middle) => across.map((x) => [x, middle]));
      const clear = spots.find(([x, middle]) => [0, 0.25, 0.5, 0.75, 1].every((n) => Math.abs(lineAt(x - 4 + (w + 8) * n) - middle) >= 13));
      if (!clear) continue;
      written.push(v);
      out.push(`<text class="limit-number" x="${f1(clear[0])}" y="${f1(clear[1] + 3.8)}">${esc(label)}</text>`);
    }
  }
  return out.join("");
}

/**
 * series: [{ name, points: [{ t, v, flag?, bound?, prefix?, ref?, label?, notes?, when?, low?, high? }], alt?, faint?, key? }]
 * `ref` ({ low, high }) is the range a result was reported with, drawn behind the first series for as long as it held. `low` and
 * `high` are the lowest and highest behind an average, drawn as a pale band around it. `key` names a faint line under the chart
 * (null for one that's named already).
 * opts: { unit, digits, num(v), band: { low, high, name } (one range for the whole chart), goal, goalText, markers: [{ t, label,
 * kind }], range: [first, last], every: "day" | "week" | "month" (breaks the line where readings are missing; without it, all are
 * joined), keys: [[kind, words]] put first, height, noTable, tick(v), tickSteps, places (the fewest decimals on the axis),
 * most (what a value can't be more than, like 100 of a score),
 * read(found), onScrub(found), onPointClick(p), onEvent(marker) }
 */
export function lineChart(container, series, opts = {}) {
  const lines = series.map((s) => ({ ...s, pts: s.points.map((p) => ({ ...p, time: parseDate(p.t)?.getTime() }))
    .filter((p) => p.time && Number.isFinite(p.v)).sort((a, b) => a.time - b.time) }));
  const all = lines.flatMap((s) => s.pts);
  if (!all.length) return nothing(container, "No data points yet.");
  const num = opts.num || ((v) => fmtNum(v, opts.digits ?? (v && Math.abs(v) < 0.1 ? 4 : undefined)));
  const text = (v) => `${num(v)}${opts.unit ? ` ${powers(opts.unit)}` : ""}`;
  const band = opts.band && (opts.band.low != null || opts.band.high != null) ? opts.band : null;
  const spread = all.some((p) => p.low != null);
  const measured = extent(spread ? all.flatMap((p) => [p.low ?? p.v, p.high ?? p.v]) : all.map((p) => p.v));
  const refs = band ? [band] : [...new Map(lines[0].pts.filter((p) => p.ref).map((p) => [`${p.ref.low}/${p.ref.high}`, p.ref])).values()];
  const passed = lines[0].pts.flatMap((p) => beyond(p.v, band || p.ref));
  const height = opts.height || 240, rail = Boolean(opts.markers?.length), top = above(opts), count = Math.max(2, Math.round((height - top - BOTTOM) / 62));
  const most = opts.unit === "%" && measured[1] <= 100 ? 100 : opts.most;
  const [lo, hi, step] = rounded(fit(measured, [...refs.flatMap((r) => [r.low, r.high]), opts.goal], passed, 0.02), count, opts.tickSteps, most);
  const inside = (v) => v != null && v >= lo && v <= hi;
  const rules = inside(opts.goal) ? [{ v: opts.goal, label: opts.noKeys ? opts.goalText || num(opts.goal) : "", kind: "goal" }] : [];
  const f = frame(container, { height, lo, hi, rules, rail, top, ticks: axisTicks(lo, hi, count, { write: opts.tick, least: opts.places, full: rules.length > 0, step }) });
  let [tmin, tmax] = extent(all.map((p) => p.time));
  if (opts.range) { tmin = Math.min(tmin, parseDate(opts.range[0]).getTime()); tmax = Math.max(tmax, parseDate(opts.range[1]).getTime()); }
  const lone = tmin === tmax;
  if (lone) { tmin -= DAY_MS * 15; tmax += DAY_MS * 15; }
  const x = (t) => f.plot.left + SIDE + ((t - tmin) / (tmax - tmin)) * (f.w - SIDE * 2);
  const short = tmax - tmin < DAY_MS * 2;

  // What to call each moment: its date, or its time too when a day has several.
  const perDay = new Map();
  if (!short) for (const p of lines[0].pts) { const d = String(p.t).slice(0, 10); perDay.set(d, (perDay.get(d) || 0) + 1); }
  const whenOf = (p) => p.when || (short ? clockText(p.time) : perDay.get(String(p.t).slice(0, 10)) > 1 ? fmtDateTime(p.t) : fmtDate(p.t));

  let body = f.axis;
  body += dateLabels(f, lone ? [{ t: all[0].time, label: fmtDate(all[0].t) }] : timeTicks(tmin, tmax, f.w), x);
  for (const s of lines) for (const p of s.pts) { p.px = x(p.time); p.py = f.y(p.v); }
  const spans = band ? [{ ref: band, from: f.plot.left, to: f.plot.right, usual: band.usual }] : rangeSpans(lines[0].pts, f, [lo, hi]);
  body += spans.map((s) => rangeArea(s, f, [lo, hi])).join("");
  const events = eventRail(opts.markers, (m) => { const t = parseDate(m.t)?.getTime(); return t >= tmin - DAY_MS / 2 && t <= tmax + DAY_MS / 2 ? x(Math.max(tmin, Math.min(tmax, t))) : null; }, f);
  body += events.svg + f.rules;

  const ranged = refs.length > 0 && !band?.usual;
  // Filled is out of range and hollow is in it. A result that came with no range is neither, and with none that did, those a lab
  // called high or low still stand out.
  const judged = ranged || lines.some((s) => s.pts.some((p) => p.flag));
  const compared = (p) => Boolean(band) || p.ref?.low != null || p.ref?.high != null;
  const look = (p) => (p.flag ? " flag" : p.bound ? " open" : !judged ? "" : compared(p) ? " open" : " unsure");
  let flagged = false, bounded = false, unsure = false;
  for (const s of lines) {
    // Pieces with nothing missing in them. Where days are missing, so is the line.
    const pieces = [], goesOn = joining(s.pts, opts.every);
    s.pts.forEach((p, i) => { flagged ||= Boolean(p.flag); bounded ||= Boolean(p.bound); unsure ||= look(p) === " unsure"; if (i && goesOn(i - 1)) pieces.at(-1).push(p); else pieces.push([p]); });
    const cls = `${s.alt ? " alt" : ""}${s.faint ? " faint" : ""}`;
    if (spread) {
      body += pieces.map((piece) => `<path class="spread${cls}" d="${areaBetween(piece.map((p) => [p.px, f.y(p.high ?? p.v)]), piece.map((p) => [p.px, f.y(p.low ?? p.v)]))}"/>`).join("");
    }
    body += `<path class="line${cls}" d="${pieces.filter((piece) => piece.length > 1).map((piece) => pathThrough(piece.map((p) => [p.px, p.py]), f.w)).join("")}"/>`;
    // What's out of range on top, and never left out however close the next one is; then limits, the latest, and the rest while
    // there's room. One of the rest that would sit on another is left to the line, which still goes through it: two results days
    // apart are one mark until they're pointed at. A limit gives way only to another limit, whose mark says the same.
    const roomy = s.pts.length <= 26 && f.w / s.pts.length >= 14 && !s.faint;
    const alone = new Set(pieces.filter((piece) => piece.length === 1).map((piece) => piece[0]));
    const latest = s.pts.at(-1);
    const taken = new Map();
    const small = s.pts.length > 60 || s.faint;
    const newest = s.faint ? null : latest, rank = (p) => (p.flag ? 0 : p.bound ? 2 : 4) + (p === newest ? 0 : 1);
    const wanted = s.pts.filter((p) => p === newest || p.flag || p.bound || roomy || alone.has(p)).reverse().sort((a, b) => rank(a) - rank(b));
    const dots = [];
    for (const p of wanted) {
      const column = Math.floor(p.px / 9);
      const near = () => [column - 1, column, column + 1].some((c) => (taken.get(c) || []).some((q) => (q.bound || !p.bound) && (q.px - p.px) ** 2 + (q.py - p.py) ** 2 < 81));
      if (!p.flag && p !== newest && near()) continue;
      if (!taken.has(column)) taken.set(column, []);
      taken.get(column).push(p);
      dots.push(`<path class="pt${cls}${p === newest ? " now" : ""}${look(p)}${p.bound ? " bound" : ""}" d="${mark(p, p.px, p.py, p === latest && !s.faint ? 4.5 : small ? 2.5 : 3.25)}"/>`);
    }
    body += dots.reverse().join("");
  }
  body += `<g class="axis" aria-hidden="true">${rangeNumbers(spans.filter((s) => !s.usual), f, [lo, hi], num, lines[0].pts)}</g>`;
  if (lines.length === 1) body += farValue(lines[0].pts, f, num);
  body += `<line class="cursor" y1="${top === CALLOUT ? CALLOUT - 5 : f.plot.top}" y2="${f.plot.bottom}" x1="-10" x2="-10"/>${lines.map((s) => `<path class="hover-dot${s.alt ? " alt" : ""}"/>`).join("")}`;
  body += `<rect class="hit" width="${f.width}" height="${f.height}"/>`;

  // Oldest first, and of one moment's values the first series last: the table under the chart is the other way up.
  const rows = lines.slice().reverse().flatMap((s) => s.pts.map((p) => ({ day: p.t, value: p.v, prefix: p.prefix, time: p.time, of: p, series: s.name, low: p.low, high: p.high })))
    .sort((a, b) => a.time - b.time);
  const name = opts.label || series.map((s) => s.name).join(", ");
  // Systolic and diastolic are two measures: one "latest, lowest, highest" across them would describe neither.
  const label = series.length > 1 ? [`${name}.`, ...series.map((s) => summary(s.name, rows.filter((r) => r.series === s.name), text))].join(" ") : summary(name, rows, text);
  const keys = [
    ...(opts.keys || []),
    ...(series.length > 1 ? series.filter((s) => s.key !== null).map((s) => [s.faint ? "line faint" : s.alt ? "line alt" : "line", s.key || s.name]) : []),
    ...(spans.length ? [[band?.usual ? "band usual" : "band", band?.name || "Reference range"]] : []),
    ...(flagged ? [["flag", "Out of range"]] : []),
    ...(unsure ? [["unsure", "No range given"]] : []),
    ...(bounded ? [["bound", "A limit, like “<5”"]] : []),
    ...(opts.goal != null ? [["goal", `Goal ${opts.goalText || num(opts.goal)}`]] : []),
  ];
  const wasOpen = tableOpen(container);
  const svg = place(container, { f, label, body, keys: opts.noKeys ? [] : keys });
  if (!opts.noTable) valuesTable(container, () => rows.map((r) => ({ when: whenOf(r.of), text: `${r.prefix || ""}${text(r.value)}`,
    note: series.length > 1 ? r.series : between(r, num) })), wasOpen);

  events.attach(svg);
  const cursor = svg.querySelector(".cursor"), dots = [...svg.querySelectorAll(".hover-dot")];
  const points = all.slice().sort((a, b) => a.time - b.time), xs = points.map((p) => p.px);
  const at = new Map();
  lines.forEach((s, i) => { for (const p of s.pts) { if (!at.has(p.time)) at.set(p.time, []); at.get(p.time).push({ series: i, name: s.name, p }); } });
  const times = [...at.keys()].sort((a, b) => a - b);
  const found = (time) => ({ key: time, time, day: at.get(time)[0].p.t, when: whenOf(at.get(time)[0].p), points: at.get(time) });
  const reader = interact(container, svg, f, {
    at: (px, py) => {
      const event = events.near(px, py);
      if (event) return { key: event.key, event };
      // The closest across the chart, and between ones a hair apart the one nearest up and down.
      let best = closest(xs, px);
      const least = Math.abs(xs[best] - px) + 3, score = (p) => Math.abs(p.px - px) + Math.abs(p.py - py) / 20;
      for (let i = best - 1; i >= 0 && Math.abs(xs[i] - px) <= least; i--) if (score(points[i]) < score(points[best])) best = i;
      for (let i = best + 1; i < points.length && Math.abs(xs[i] - px) <= least; i++) if (score(points[i]) < score(points[best])) best = i;
      return found(points[best].time);
    },
    draw: ({ event, points: here }) => {
      events.highlight(event || null);
      const px = event ? event.x : here[0].p.px;
      cursor.setAttribute("x1", px); cursor.setAttribute("x2", px);
      svg.classList.add("reading");
      dots.forEach((d, i) => {
        const hit = here?.find((h) => h.series === i)?.p;
        d.setAttribute("d", hit ? mark(hit, hit.px, hit.py, 5) : "");
        d.setAttribute("class", `hover-dot${lines[i].alt ? " alt" : ""}${hit ? look(hit) : ""}`);
      });
    },
    clear: () => { svg.classList.remove("reading"); dots.forEach((d) => d.setAttribute("d", "")); events.highlight(null); },
    words: ({ event, points: here, when, time }) => {
      if (event) return events.words(event);
      const values = here.map(({ p, name: which }) => ({ text: `${p.prefix || ""}${text(p.v)}`, name: series.length > 1 ? which : "" }));
      const first = here[0].p;
      const days = between(first, num);
      const own = [days && `Days from ${days}`, ...new Set(here.flatMap(({ p }) => p.notes || []))], onDay = eventsOn(opts.markers, time);
      const notes = [...own, ...new Set(here.map(({ p }) => p.label)), ...onDay];
      const colors = here.map(({ p, series: i }) => ({ text: `${p.prefix || ""}${text(p.v)}`, color: series.length > 1 ? `var(--series-${series[i].alt ? 2 : 1})` : "" }));
      return { x: first.px, html: tipHtml(values, when, notes), brief: onDay.length ? "" : briefHtml(colors, when, own), said: `${when}: ${values.map((v) => `${v.name} ${v.text}`.trim()).join(", ")}${first.flag ? ", out of range" : ""}${days ? `, days from ${days}` : ""}` };
    },
    step: (current, by) => found(times[stepped(current?.time ? times.indexOf(current.time) : null, by, times.length)]),
    read: opts.read,
    onScrub: opts.onScrub,
    level: quietLevel(points.map((p) => p.py), f.plot),
    onPick: (opts.onPointClick || opts.onEvent) && (({ event, points: here }) => (event ? openOnly(event, opts) : opts.onPointClick?.(here[0].p))),
  });
  svg.classList.toggle("pickable", Boolean(opts.onPointClick));
  return { show: (day) => { const time = day && times.find((t) => String(at.get(t)[0].p.t).slice(0, 10) === day); reader.show(time ? found(time) : null); } };
}

/** The number beside one value far from all the others, which would otherwise look like a slip of the drawing. */
function farValue(pts, f, num) {
  if (pts.length < 4) return "";
  const sorted = pts.slice().sort((a, b) => a.v - b.v);
  const spare = (list) => Math.abs(list[0].py - list.at(-1).py);
  const far = [[sorted.at(-1), sorted.slice(0, -1)], [sorted[0], sorted.slice(1)]].find(([one, rest]) =>
    Math.min(Math.abs(one.py - rest[0].py), Math.abs(one.py - rest.at(-1).py)) > Math.max(70, spare(rest) * 1.5));
  if (!far) return "";
  const [p] = far, label = `${p.prefix || ""}${num(p.v)}`, right = p.px + 14 + textWidth(label) < f.plot.right;
  return `<text class="far" x="${f1(p.px + (right ? 10 : -10))}" y="${f1(p.py + 4)}" text-anchor="${right ? "start" : "end"}">${esc(label)}</text>`;
}

/**
 * One result, against its range: there's no change over time to draw yet, so its place in the range is the picture.
 * point: { t, v, flag?, bound?, prefix?, label? }; opts: { label, num(v), unit, band: { low, high } }
 */
export function rangeStrip(container, point, opts) {
  const { low, high } = opts.band, text = `${point.prefix || ""}${opts.num(point.v)}${opts.unit ? ` ${powers(opts.unit)}` : ""}`;
  const f = { width: Math.max(container.clientWidth || 600, 240), height: 92, plot: { left: 0, top: 0 } };
  const known = [point.v, low, high].filter((v) => v != null);
  let [a, b] = extent(known);
  const air = (b - a) * 0.28 || Math.abs(b) * 0.2 || 1;
  a = a >= 0 ? Math.max(0, a - air) : a - air;
  b += air;
  const x = (v) => SIDE + ((v - a) / (b - a)) * (f.width - SIDE * 2), row = 44;
  // Rounded where the range is open, square at a limit: a rounded end would reach past it, under a result that's just outside.
  const from = low != null ? x(low) : SIDE - 3, to = high != null ? x(high) : f.width - SIDE + 3, cap = Math.min(3, (to - from) / 2);
  const end = (open, at, out) => (open ? `H${f1(at - out * cap)}a${cap},3 0 0 1 0,${out * 6}` : `H${f1(at)}v${out * 6}`);
  const place1 = (v, label, at, cls) => { const w = textWidth(label); return `<text class="${cls}" x="${f1(Math.max(0, Math.min(f.width - w, x(v) - w / 2)))}" y="${at}">${esc(label)}</text>`; };
  const body = `<line class="strip" x1="${SIDE}" x2="${f.width - SIDE}" y1="${row}" y2="${row}"/><path class="strip in" d="M${f1((from + to) / 2)},${row - 3}${end(high == null, to, 1)}${end(low == null, from, -1)}z"/>`
    + `<g class="axis" aria-hidden="true">${[low, high].filter((v) => v != null).map((v) => `<line class="tick" x1="${crisp(x(v))}" x2="${crisp(x(v))}" y1="${row + 7}" y2="${row + 12}"/>${place1(v, opts.num(v), row + 26, "strong")}`).join("")}</g>`
    + `<path class="pt${point.flag ? " flag" : " open"}${point.bound ? " bound" : ""}" d="${mark(point, x(point.v), row, 6.5)}"/>${place1(point.v, `${point.prefix || ""}${opts.num(point.v)}`, row - 16, "far")}`;
  const row1 = { day: point.t, value: point.v, prefix: point.prefix, text };
  const wasOpen = tableOpen(container);
  place(container, { f, label: summary(opts.label, [row1], (v) => `${opts.num(v)}${opts.unit ? ` ${powers(opts.unit)}` : ""}`), body,
    keys: [["band", "Reference range"], ...(point.flag ? [["flag", "Out of range"]] : []), ...(point.bound ? [["bound", "A limit, like “<5”"]] : [])] });
  valuesTable(container, () => [row1], wasOpen);
  return { show() {} };
}

// ------------------------------------------------------------------ bars
const noon = (day) => new Date(`${String(day).slice(0, 10)}T12:00:00`);

/** How far apart a run of days is: one a day, one a week, or one a month. */
function rhythm(days) {
  const at = days.map((d) => noon(d).getTime());
  const gaps = at.slice(1).map((t, i) => Math.round((t - at[i]) / DAY_MS)).filter((g) => g > 0);
  if (gaps.length && gaps.every((g) => g % 7 === 0)) return "week";
  return gaps.length && gaps.every((g) => g >= 28) && days.every((d) => String(d).slice(8, 10) === "01") ? "month" : "day";
}

/** A place for every day (week, month) from the first to the last, so days with nothing are gaps rather than closed up. */
function calendarSlots(points, range, every = rhythm(points.map((p) => p.day))) {
  const has = new Map(points.map((p) => [String(p.day).slice(0, 10), p]));
  const days = [...has.keys()].sort();
  const first = range && every === "day" && range[0] < days[0] ? range[0] : days[0], last = range && every === "day" && range[1] > days.at(-1) ? range[1] : days.at(-1);
  const slots = [];
  for (const d = noon(first); isoDay(d) <= last && slots.length < 1500; every === "month" ? d.setMonth(d.getMonth() + 1) : d.setDate(d.getDate() + (every === "week" ? 7 : 1))) {
    slots.push({ day: isoDay(d), t: d.getTime(), p: has.get(isoDay(d)) || null });
  }
  // Days that don't keep to the rhythm (or years of them) are drawn one after another, as they come.
  return slots.filter((s) => s.p).length === points.length ? slots : points.map((p) => ({ day: p.day, t: noon(p.day).getTime(), p }));
}

/** Where bars go: a slot each, thinner than it, with a gap that stays visible for as long as it can. */
function slotting(slots, f) {
  const slot = f.w / slots.length, bar = Math.max(1, Math.min(24, slot >= 9 ? slot * 0.64 : slot >= 4 ? slot - 1.6 : slot * 0.75));
  const centre = (i) => f.plot.left + slot * (i + 0.5), times = slots.map((s) => s.t);
  const span = times.at(-1) - times[0];
  return { slot, bar, centre, left: (i) => centre(i) - bar / 2, index: (px) => Math.max(0, Math.min(slots.length - 1, Math.floor((px - f.plot.left) / slot))),
    dates: () => dateLabels(f, slots.length === 1 ? [{ t: times[0], label: fmtDate(slots[0].day) }] : timeTicks(times[0], times.at(-1), f.w),
      (t) => (t < times[0] - DAY_MS / 2 || t > times.at(-1) + DAY_MS / 2 ? null : span ? centre(closest(times, t)) : centre(0))) };
}

/**
 * Daily bars. points: [{ day, value, source?, partial?, parts?: { key: hours }, tipLabel?, notes?: [words], low?, high? }]
 * `low` and `high`, the lowest and highest day behind an average, are said rather than drawn: one 40,000-step day would flatten the rest.
 * opts: { unit, avg, avgName, digits, goal, markers, stack: [{ key, name, color }], format, tick, range: [first, last], onEvent(marker), every: "day" | "week" |
 * "month", keys, stackNamed (the parts' names are on the page already), height, noTable, read(found), onScrub(found) }. `format(v)` writes a value with its unit (hours as "7h 13m"); `tick(v)` labels
 * the axis. With `stack` each bar is split into its parts, bottom up in the stack's order.
 */
export function barChart(container, points, opts = {}) {
  const has = points.filter((p) => p.value != null);
  if (!has.length) return nothing(container, "No data for this range.");
  const text = opts.format || ((v) => `${fmtNum(v, opts.digits)}${opts.unit ? ` ${powers(opts.unit)}` : ""}`);
  const bare = (v) => (opts.format ? opts.format(v) : fmtNum(v, opts.digits));
  const hi = Math.max(extent(has.map((p) => p.value))[1], opts.avg || 0, opts.goal || 0) * 1.06 || 1;
  const height = opts.height || 220, top = above(opts);
  const named = !opts.noKeys && !opts.noTable;      // with no names under it, their numbers are on the axis
  const rules = [["avg", opts.avg || null], ["goal", opts.goal]].filter(([, v]) => v != null).map(([kind, v]) => ({ v, kind, label: named ? "" : bare(v) }));
  const f = frame(container, { height, lo: 0, hi, rules, rail: Boolean(opts.markers?.length), top, ticks: axisTicks(0, hi, Math.max(2, Math.round((height - top - BOTTOM) / 62)), { write: opts.tick, full: rules.length > 0 }) });
  const slots = calendarSlots(has, opts.range, opts.every), s = slotting(slots, f), base = f.plot.bottom;
  const events = eventRail(opts.markers, (m) => {
    const t = noon(m.t).getTime();
    return t < slots[0].t - DAY_MS / 2 || t > slots.at(-1).t + 31 * DAY_MS ? null : s.centre(slots.length - 1 - [...slots].reverse().findIndex((q) => q.t <= t + DAY_MS / 2));
  }, f);
  // Rounded at the end that's the value, square at the baseline.
  const bar = (i, from, to, r) => {
    const x0 = s.left(i), x1 = x0 + s.bar, c = Math.min(r, s.bar / 2.5, from - to);
    return `M${f1(x0)},${f1(from)}V${f1(to + c)}Q${f1(x0)},${f1(to)} ${f1(x0 + c)},${f1(to)}H${f1(x1 - c)}Q${f1(x1)},${f1(to)} ${f1(x1)},${f1(to + c)}V${f1(from)}Z`;
  };
  let bars = "";
  slots.forEach(({ p }, i) => {
    if (!p) return;
    if (!opts.stack || !p.parts) { bars += `<path class="bar${p.partial ? " partial" : ""}" data-i="${i}" d="${bar(i, base, Math.min(base - 1, f.y(p.value)), 4)}"/>`; return; }
    let sum = 0;
    const parts = opts.stack.filter((st) => p.parts[st.key] > 0);
    parts.forEach((st, k) => {
      const from = f.y(sum) - (k ? 1 : 0), to = Math.min(from - 1, f.y(sum += p.parts[st.key]));
      bars += `<path class="bar seg" data-i="${i}" style="fill:${esc(st.color)}" d="${bar(i, from, to, k === parts.length - 1 ? 4 : 0)}"/>`;
    });
  });
  const body = `${f.axis}<line class="base" x1="${f.plot.left}" x2="${f.plot.right}" y1="${crisp(base)}" y2="${crisp(base)}"/>${s.dates()}${events.svg}${bars}${f.rules}<rect class="hit" width="${f.width}" height="${f.height}"/>`;
  const keys = [
    ...(opts.stackNamed ? [] : opts.stack || []).filter((st) => has.some((p) => p.parts?.[st.key] > 0)).map((st) => ["part", st.name, st.color]),
    ...(opts.keys || []),
    ...(opts.avg ? [["avg", `${opts.avgName || "Average"} ${bare(opts.avg)}`]] : []),
    ...(opts.goal != null ? [["goal", `Goal ${bare(opts.goal)}`]] : []),
    ...(has.at(-1).partial ? [["partial", "So far"]] : []),
  ];
  const whenOf = (p) => `${p.tipLabel || fmtDate(p.day)}${p.partial ? ", so far" : ""}`;
  const wasOpen = tableOpen(container);
  const svg = place(container, { f, label: summary(opts.label || "Daily values", has.map((p) => ({ day: p.day, value: p.value })), text), body, keys: named ? keys : [], cls: "bars" });
  if (!opts.noTable) valuesTable(container, () => has.map((p) => ({ when: whenOf(p), text: text(p.value), note: between(p, text) })), wasOpen);
  events.attach(svg);
  const lit = litBars(svg), filled = slots.map((q, i) => (q.p ? i : -1)).filter((i) => i >= 0);
  const found = (i) => ({ key: i, i, day: slots[i].day, when: whenOf(slots[i].p), point: slots[i].p });
  const reader = interact(container, svg, f, {
    at: (px, py) => {
      const event = events.near(px, py);
      return event ? { key: event.key, event } : found(filled[closest(filled, s.index(px))]);
    },
    draw: ({ i, event }) => { events.highlight(event || null); lit(event ? null : i); },
    clear: () => { lit(null); events.highlight(null); },
    words: ({ i, event, when, point: p }) => {
      if (event) return events.words(event);
      const parts = opts.stack && p.parts ? opts.stack.filter((st) => p.parts[st.key] > 0).map((st) => ({ text: text(p.parts[st.key]), name: st.name, color: st.color })) : [];
      const days = between(p, text);
      const own = [days && `Days from ${days}`, ...(p.notes || [])], onDay = eventsOn(opts.markers, p.day);
      return { x: s.centre(i) + s.bar / 2 - 6, middle: s.centre(i), brief: onDay.length ? "" : briefHtml([{ text: text(p.value) }], when, own),
        html: tipHtml([{ text: text(p.value) }], when, [...own, p.source, ...onDay])
          + (parts.length ? `<div class="tip-parts">${tipHtml(parts.reverse(), "").replace('<div class="tip-when"></div>', "")}</div>` : ""),
        said: `${when}: ${text(p.value)}${days ? `, days from ${days}` : ""}${parts.length ? `, ${parts.map((q) => `${q.name} ${q.text}`).join(", ")}` : ""}` };
    },
    step: (current, by) => found(filled[stepped(current?.i != null ? filled.indexOf(current.i) : null, by, filled.length)]),
    read: opts.read,
    onScrub: opts.onScrub,
    onPick: opts.onEvent && (({ event }) => event && openOnly(event, opts)),
  });
  return { show: (day) => { const i = slots.findIndex((q) => q.p && q.day === day); reader.show(i < 0 ? null : found(i)); } };
}

/** Lights one bar (all its parts) while the others step back. */
function litBars(svg) {
  const at = new Map();
  for (const b of svg.querySelectorAll("[data-i]")) { if (!at.has(b.dataset.i)) at.set(b.dataset.i, []); at.get(b.dataset.i).push(b); }
  let lit = [];
  return (i) => {
    lit.forEach((b) => b.classList.remove("lit"));
    lit = i == null ? [] : at.get(String(i)) || [];
    lit.forEach((b) => b.classList.add("lit"));
    svg.classList.toggle("reading", i != null);
  };
}

/**
 * Floating bars from one clock time to another, one per day: when you went to bed and got up.
 * rows: [{ day, from, to }] in minutes after noon (so 23:00 is 660 and 07:00 is 1140). opts: { format(minutes), usual: { from, to }, range }.
 */
export function rangeChart(container, rows, opts = {}) {
  if (!rows.length) return nothing(container, "No nights in this range.");
  const clock = opts.format || String, height = opts.height || 240;
  const lo = extent(rows.map((r) => r.from))[0] - 25, hi = extent(rows.map((r) => r.to))[1] + 25;
  const step = [60, 120, 180, 240].find((n) => (hi - lo) / n <= 6) || 360;
  const ticks = [];
  for (let m = Math.ceil(lo / step) * step; m <= hi; m += step) ticks.push({ v: m, label: onTheHour(clock(m)) });
  const rules = [opts.usual?.from, opts.usual?.to].filter((m) => m != null && m >= lo && m <= hi).map((m) => ({ v: m, kind: "avg" }));
  const f = frame(container, { height, lo: hi, hi: lo, ticks, rules });     // earlier times at the top
  const slots = calendarSlots(rows, opts.range, "day"), s = slotting(slots, f);
  const span = (r) => `${clock(r.from)} – ${clock(r.to)}`;
  const body = `${f.axis}${s.dates()}${slots.map(({ p }, i) => (p ? `<rect class="bar" data-i="${i}" x="${f1(s.left(i))}" y="${f1(f.y(p.from))}" width="${f1(s.bar)}" height="${f1(Math.max(2, f.y(p.to) - f.y(p.from)))}" rx="${f1(Math.min(4, s.bar / 2.5))}"/>` : "")).join("")}`
    + `${f.rules}<rect class="hit" width="${f.width}" height="${f.height}"/>`;
  const wasOpen = tableOpen(container);
  const svg = place(container, { f, body, cls: "bars", keys: rules.length ? [["avg", `Usual times ${rules.map((q) => clock(q.v)).join(" – ")}`]] : [],
    label: `${opts.label || "Bedtime and wake time"}: ${rows.length} night${rows.length === 1 ? "" : "s"} from ${fmtDate(rows[0].day)} to ${fmtDate(rows.at(-1).day)}.` });
  valuesTable(container, () => rows.map((r) => ({ day: r.day, text: span(r) })), wasOpen);
  const lit = litBars(svg), filled = slots.map((q, i) => (q.p ? i : -1)).filter((i) => i >= 0);
  const found = (i) => ({ key: i, i, day: slots[i].day, point: slots[i].p });
  interact(container, svg, f, {
    at: (px) => found(filled[closest(filled, s.index(px))]),
    draw: ({ i }) => lit(i),
    clear: () => lit(null),
    words: ({ i, point }) => ({ x: s.centre(i) + s.bar / 2 - 6, html: tipHtml([{ text: span(point) }], fmtDate(point.day)), said: `${fmtDate(point.day)}: ${span(point)}` }),
    step: (current, by) => found(filled[stepped(current ? filled.indexOf(current.i) : null, by, filled.length)]),
  });
  return { show() {} };
}

// ------------------------------------------------------------------ a night, stage by stage
const lasted = (ms) => { const m = Math.round(ms / 60000); return m < 60 ? `${m} min` : `${Math.floor(m / 60)}h ${m % 60}m`; };

/** segments: [{ start, end, stage }] (ISO times); lanes: [{ key, name, color }], top to bottom. */
export function hypnogram(container, segments, lanes, opts = {}) {
  const lane = new Map(lanes.map((l, i) => [l.key, i]));
  const segs = segments.map((s) => ({ ...s, a: parseDate(s.start).getTime(), b: parseDate(s.end).getTime(), i: lane.get(s.stage) }))
    .filter((s) => s.b > s.a && s.i != null).sort((a, b) => a.a - b.a);
  if (!segs.length) return nothing(container, "This night wasn't split into stages.");
  const width = Math.max(container.clientWidth || 600, 240), laneH = 38, top = 4;
  const left = Math.ceil(Math.max(...lanes.map((l) => textWidth(l.name)))) + 14;
  const f = { width, height: top + lanes.length * laneH + BOTTOM, plot: { left, top, right: width - 1, bottom: top + lanes.length * laneH }, w: width - left - 1 };
  const t0 = segs[0].a, t1 = extent(segs.map((s) => s.b))[1], x = (t) => left + ((t - t0) / (t1 - t0)) * f.w;
  const row = (i) => top + i * laneH;
  let body = `<g class="axis" aria-hidden="true">${lanes.map((l, i) => `<line class="grid-line" x1="${left}" x2="${f.plot.right}" y1="${crisp(row(i + 1))}" y2="${crisp(row(i + 1))}"/>`
    + `<text x="0" y="${row(i) + laneH / 2 + 4}">${esc(l.name)}</text>`).join("")}</g>${dateLabels(f, timeTicks(t0, t1, f.w), x)}`;
  // A thin line from each stage to the next, so the night reads as one path through them.
  segs.forEach((s, n) => {
    const next = segs[n + 1];
    if (next && next.i !== s.i && next.a - s.b < 60000) body += `<line class="step" x1="${f1(x(s.b))}" x2="${f1(x(s.b))}" y1="${row(Math.min(s.i, next.i)) + laneH / 2}" y2="${row(Math.max(s.i, next.i)) + laneH / 2}"/>`;
  });
  segs.forEach((s, n) => {
    const w = Math.max(1.5, x(s.b) - x(s.a));
    body += `<rect class="bar seg" data-i="${n}" x="${f1(x(s.a))}" y="${row(s.i) + 6}" width="${f1(w)}" height="${laneH - 12}" rx="${f1(Math.min(4, w / 2))}" style="fill:${esc(lanes[s.i].color)}"/>`;
  });
  body += `<rect class="hit" width="${f.width}" height="${f.height}"/>`;
  const totals = lanes.map((l, i) => [l.name, segs.filter((s) => s.i === i).reduce((sum, s) => sum + s.b - s.a, 0)]).filter(([, ms]) => ms);
  const svg = place(container, { f, body, cls: "bars", label: `${opts.label || "Sleep stages through the night"}, ${clockText(t0)} to ${clockText(t1)}: ${totals.map(([name, ms]) => `${name} ${lasted(ms)}`).join(", ")}.` });
  const lit = litBars(svg), starts = segs.map((s) => s.a);
  const found = (i) => ({ key: i, i });
  interact(container, svg, f, {
    at: (px) => { const t = t0 + ((px - left) / f.w) * (t1 - t0); let i = closest(starts, t); if (i && segs[i].a > t) i--; return found(i); },
    draw: ({ i }) => lit(i),
    clear: () => lit(null),
    words: ({ i }) => { const s = segs[i], when = `${clockText(s.a)} – ${clockText(s.b)}`;
      return { x: Math.min(f.width - 20, x(s.b)), html: tipHtml([{ text: lanes[s.i].name, color: lanes[s.i].color }], when, [lasted(s.b - s.a)]), said: `${when}: ${lanes[s.i].name}, ${lasted(s.b - s.a)}` }; },
    step: (current, by) => found(stepped(current?.i, by, segs.length)),
  });
  return { show() {} };
}

// ------------------------------------------------------------------ one measure against another
/** One dot per day. points: [{ x, y, day, when? }] (`when` for a pair from two days); opts: { xLabel, yLabel, fx(v), fy(v), tickX(v), tickY(v), height, onScrub(found) } */
export function scatterChart(container, points, opts = {}) {
  if (points.length < 3) return nothing(container, "Not enough days with both measures.");
  const fx = opts.fx || fmtNum, fy = opts.fy || fmtNum, height = opts.height || 260;
  const [xlo, xhi] = fit(extent(points.map((p) => p.x)), []), [ylo, yhi] = fit(extent(points.map((p) => p.y)), []);
  const f = frame(container, { height, lo: ylo, hi: yhi, bottom: 42, ticks: axisTicks(ylo, yhi, Math.max(2, Math.round((height - 60) / 62)), { write: opts.tickY }) });
  const x = (v) => f.plot.left + ((v - xlo) / (xhi - xlo)) * f.w;
  const across = axisTicks(xlo, xhi, Math.max(3, Math.floor(f.w / 64)), { write: opts.tickX }).map((t) => ({ t: t.v, label: t.label }));
  for (const p of points) { p.px = x(p.x); p.py = f.y(p.y); }
  const whenOf = (p) => p.when || fmtDate(p.day);
  const body = `${f.axis}${dateLabels(f, across, x)}<g class="axis" aria-hidden="true"><text class="name" x="${f.plot.left + f.w / 2}" y="${height - 4}" text-anchor="middle">${esc(opts.xLabel || "")}</text></g>`
    + points.map((p) => `<path class="dot" d="${mark(null, p.px, p.py, 3.75)}"/>`).join("") + `<path class="hover-dot"/><rect class="hit" width="${f.width}" height="${f.height}"/>`;
  const wasOpen = tableOpen(container);
  const svg = place(container, { f, label: `${opts.yLabel} against ${opts.xLabel}, ${points.length} days`, body });
  valuesTable(container, () => points.map((p) => ({ when: whenOf(p), text: `${opts.xLabel} ${fx(p.x)}, ${opts.yLabel} ${fy(p.y)}` })), wasOpen);
  const hover = svg.querySelector(".hover-dot");
  const found = (p) => ({ key: p.day, day: p.day, point: p });
  const reader = interact(container, svg, f, {
    at: (px, py) => {
      let best = null, least = 40 ** 2;
      for (const p of points) { const d = (p.px - px) ** 2 + (p.py - py) ** 2; if (d < least) { least = d; best = p; } }
      return best && found(best);
    },
    draw: ({ point: p }) => { svg.classList.add("reading"); hover.setAttribute("d", mark(null, p.px, p.py, 5.5)); },
    clear: () => { svg.classList.remove("reading"); hover.setAttribute("d", ""); },
    words: ({ point: p }) => ({ x: p.px, html: tipHtml([{ text: fx(p.x), name: opts.xLabel }, { text: fy(p.y), name: opts.yLabel }], whenOf(p)),
      said: `${whenOf(p)}: ${opts.xLabel} ${fx(p.x)}, ${opts.yLabel} ${fy(p.y)}` }),
    level: quietLevel(points.map((p) => p.py), f.plot),
    step: (current, by) => found(points[stepped(current ? points.indexOf(current.point) : null, by, points.length)]),
    read: opts.read,
    onScrub: opts.onScrub,
  });
  return { show: (day) => { const p = points.find((q) => q.day === day); reader.show(p ? found(p) : null); } };
}

// ------------------------------------------------------------------ small ones
/** The values a small line's height stands for: its own lowest to highest, or 4% of them if they hardly differ. Height measured at two clinics isn't a mountain range. */
function smallSpan(values) {
  const [min, max] = extent(values), middle = (min + max) / 2, least = Math.abs(middle) * 0.04;
  return max - min >= least ? [min, max] : [middle - least / 2, middle + least / 2];
}

/** A tile's line (returns SVG markup). It stretches to the tile. */
export function sparkline(values) {
  const vals = values.filter((v) => v !== null && v !== undefined);
  if (vals.length < 2) return "";
  const w = 160, h = 34, pad = 5;
  const [min, max] = smallSpan(vals), span = max - min;
  const pts = vals.map((v, i) => [(i / (vals.length - 1)) * (w - 4), !span ? h / 2 : h - pad - ((v - min) / span) * (h - pad * 2)]);
  const last = pts.at(-1);
  // The line stretches to the tile's shape. The latest value's dot is drawn over it in page units, or it would stretch too.
  return `<span class="spark ${document.visibilityState === "visible" ? "intro" : ""}" aria-hidden="true"><svg viewBox="0 0 ${w} ${h}" preserveAspectRatio="none"><path d="${pathThrough(pts, w * 4)}" vector-effect="non-scaling-stroke"/></svg>`
    + `<i style="left:${f1((last[0] / w) * 100)}%;top:${f1((last[1] / h) * 100)}%"></i></span>`;
}

/**
 * A month of days, or twenty results, in the width of a word is a scribble. More than fit are averaged over even stretches of
 * time, which leaves which way they've gone. The latest is always itself.
 */
const GIST = 7;
function gist(pts, t0, t1) {
  if (pts.length <= GIST + 2) return pts;
  const last = pts.at(-1), parts = Array.from({ length: GIST }, () => []);
  for (const p of pts.slice(0, -1)) parts[Math.min(GIST - 1, Math.floor(((p[0] - t0) / (t1 - t0 || 1)) * GIST))].push(p);
  const mean = (list, i) => list.reduce((a, p) => a + p[i], 0) / list.length;
  const folded = parts.filter((list) => list.length).map((list, i) => [i ? mean(list, 0) : t0, mean(list, 1)]);
  return [...folded, last];
}

/** The line beside a name in a list (returns SVG markup): points: [[date, value]], oldest first. */
export function listLine(points) {
  const pts = points.map(([t, v]) => [parseDate(t)?.getTime(), v]).filter(([t, v]) => t && Number.isFinite(v));
  if (pts.length < 2) return "";
  const w = 52, h = 24, edge = 4;
  // Its height is still the lowest to highest of them all, so what only goes up and down comes out nearly level.
  const [t0, t1] = extent(pts.map((p) => p[0])), [min, max] = smallSpan(pts.map((p) => p[1]));
  const at = gist(pts, t0, t1).map(([t, v]) => [edge + ((t - t0) / (t1 - t0 || 1)) * (w - edge * 2), max === min ? h / 2 : h - edge - ((v - min) / (max - min)) * (h - edge * 2)]);
  const [x, y] = at.at(-1);
  return `<svg class="list-line" viewBox="0 0 ${w} ${h}" width="${w}" height="${h}" aria-hidden="true"><path class="line" d="${pathThrough(at, w * 4)}"/><path class="pt" d="${mark(null, x, y, 2.5)}"/></svg>`;
}

// ------------------------------------------------------------------ size
/**
 * Draws a chart once its container has a size, and again when that changes, once it has stopped changing: redrawing on every
 * frame of a resize is what makes it stutter, and meanwhile the drawing just stretches. `tall` follows its height too.
 */
export function responsive(container, draw, { tall = false } = {}) {
  let lastWidth = 0, lastHeight = 0, timer = null, frame = 0, hidden = true;
  const stopWaiting = () => { clearTimeout(timer); cancelAnimationFrame(frame); timer = null; frame = 0; };
  const check = (watched = false) => {
    const w = container.clientWidth, h = tall ? container.clientHeight : 0;
    // Out of sight there's nothing to draw for. Back at the size it was drawn at, it's still right.
    if (!w) { if (timer || frame) lastWidth = 0; stopWaiting(); hidden = true; return; }
    const back = hidden;
    hidden = false;
    if (Math.abs(w - lastWidth) <= 8 && Math.abs(h - lastHeight) <= 8) return;
    lastWidth = w;
    lastHeight = h;
    stopWaiting();
    if (!back) timer = setTimeout(() => { timer = null; draw(); }, 90);
    else if (watched) frame = requestAnimationFrame(() => { frame = 0; draw(); });      // not while sizes are being told: the chart's own height would change them
    else draw();
  };
  const ro = new ResizeObserver(() => check(true));
  ro.observe(container);
  // A page is built before it's on screen. Drawn the moment it arrives, its first frame already has the chart.
  const page = container.closest("main.content");
  const shown = () => check();
  page?.addEventListener("page-shown", shown, { once: true });
  // Already on screen, it's drawn now rather than from the observer, where the chart's own height would set it off again.
  if (container.isConnected) check();
  return () => { ro.disconnect(); stopWaiting(); page?.removeEventListener("page-shown", shown); };
}
