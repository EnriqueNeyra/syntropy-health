// Timeline: one health history in order. Visits, results and diagnoses from every institution, with what was logged
// and measured along the way: symptoms and doses from the Journal, ECGs and alerts from devices, and (by filter)
// workouts and daily check-ins.
import { sayAddress } from "../app.js";
import { get } from "../api.js";
import { filterBar } from "../filters.js";
import { foundIn } from "../note-text.js";
import { openRecord, recordTitle } from "./record-detail.js";
import { inWords, rowValue, valueColumn } from "./records.js";
import { openWorkout, duration } from "./workouts.js";
import { moodLabel } from "./journal.js";
import { fmtMeasure } from "../units.js";
import {
  $, emptyState, facts, html, icon, loadInto, loading, mount, onAction, parseDate, plural, recordKind, resultStatus, sourceName, busy,
} from "../ui.js";

// The local day (a check-in at 10:48 PM belongs to that evening, not to the next day in UTC).
function dayKey(r) {
  if (!r.effective_at && r.details?.date_text) return `words:${r.details.date_text}`;
  if (/^\d{4}(-\d{2})?$/.test(r.effective_at || "")) return r.effective_at;     // known only to the month or year: no day to invent
  const d = parseDate(r.effective_at);
  return d ? `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}` : "unknown";
}

/** What a medication on the timeline actually records: an order that was written, or something short of one. */
function medicationKind(r) {
  const intent = (r.details?.intent || "").toLowerCase();
  if (["draft", "intended"].includes(String(r.status).toLowerCase()) || ["proposal", "option"].includes(intent)) return "Proposed, not started";
  if (r.details?.reported || r.resource_type === "MedicationStatement") return "Reported taking";
  return intent === "plan" ? "Planned" : "Prescribed";
}

/** What happened, in a word or two. Under its name, so a day reads down one column of names. */
function kindOf(r) {
  switch (r.category) {
    case "conditions": return ["unconfirmed", "provisional", "differential"].includes(r.details?.verification) ? "Possible diagnosis, not confirmed" : "Diagnosed";
    case "medications": return medicationKind(r);
    case "immunizations": return String(r.status).toLowerCase() === "not-done" ? "Vaccine not given" : "Vaccinated";
    case "allergies": return "Allergy recorded";
    default: return recordKind(r);
  }
}

/** An entry's name, the facts under it, and what was written with it. */
function told(r) {
  if (r.kind === "workout") return { title: r.title, facts: ["Workout", r.distance_m ? fmtMeasure(r.distance_m, "m", "distance_walking_running") : "", duration(r.duration_s)] };
  if (r.kind === "journal") {
    if (r.category === "stateOfMind") return { title: r.value != null ? moodLabel(r.value) : "Mood", facts: ["Checked in"], note: r.note };
    return { title: r.title, facts: [r.category === "medication" ? "Took" : r.category === "symptoms" ? "Logged" : "", r.value_label], note: r.note };
  }
  if (r.kind === "signal") return { title: r.title, facts: [r.value_label === "Occurred" ? "" : r.value_label] };
  const measured = ["labs", "vitals"].includes(r.category);
  const value = measured && !r.details?.document ? rowValue(r) : "";
  return { title: recordTitle(r), facts: [measured ? (r.details?.document ? "Report" : "") : kindOf(r), value && inWords(value) ? value : "", measured ? resultStatus(r.status) : "",
    r.category === "encounters" ? (r.details?.clinicians || [])[0] : "", r.category === "immunizations" ? r.details?.status_reason : ""] };
}

export async function render({ el, params, state, navigate, was }) {
  const profile = state.profile;
  let items = [];
  let nextBefore = null;
  const expanded = new Set(was?.expanded);

  mount(el, html`
    <div class="page-head"><div><h1>Timeline</h1></div></div>
    <div id="tl-filters"></div>
    <div class="card card-pad" id="tl-body">${loading(4)}</div>`);
  const bar = filterBar({ el: $("#tl-filters", el), profile, view: "timeline", params, searchId: "tl-q", placeholder: "Search your timeline…",
    noun: ["entry", "entries"], onChange: () => {
      const query = bar.address();
      for (const t of chosen.type) query.append("type", t);
      sayAddress(`#/timeline${query.size ? `?${query}` : ""}`);
      expanded.clear();
      load();
    } });
  const { chosen } = bar;
  // A day's results are folded into one line among everything else. Asked for, they're what there is to see.
  const asked = () => Boolean(chosen.q || chosen.result.length || (chosen.type.length === 1 && chosen.type[0] === "labs"));

  const draw = () => {
    const body = $("#tl-body", el);
    if (!items.length) {
      mount(body, bar.active() ? emptyState("Nothing matches", chosen.q ? `Nothing on the timeline matches “${chosen.q}”.` : "", html`<button class="btn" data-action="clear-all">Clear filters</button>`)
        : emptyState("Nothing on your timeline yet", "Connect a health system or add a journal entry to start it.",
          html`<a class="btn btn-primary" href="#/sources?add=ehr">${icon("plus")} Connect a health system</a>`));
      return;
    }
    const groups = new Map();
    for (const r of items) {
      const k = dayKey(r);
      if (!groups.has(k)) groups.set(k, []);
      groups.get(k).push(r);
    }
    // Within a day show the visit first, then labs collapsed.
    let year = null;
    mount(body, html`${[...groups.entries()].map(([day, evs]) => {
      const words = day.startsWith("words:") ? day.slice(6) : null;     // as the source wrote it: "age 5" would parse as a year
      const d = words ? null : parseDate(day);
      const dayYear = d ? d.getFullYear() : "No exact date";
      const yearHead = dayYear === year ? "" : html`<h2 class="timeline-year">${dayYear}</h2>`;
      year = dayYear;
      // A day from one place says so once, by its date, instead of under every line.
      const sourceOf = (e) => (e.kind === "journal" && e.manual ? "Journal" : sourceName(e.source_name));
      const names = new Set(evs.map(sourceOf));
      const shared = names.size === 1 ? [...names][0] : "";
      const timeOf = (e) => (e.kind && e.kind !== "record" ? new Date(e.effective_at).toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" }) : "");
      const entry = (e) => {
        const { title, facts: about, note } = told(e);
        return html`<div class="ev" data-action="open" data-id="${e.id}" data-kind="${e.kind || "record"}" data-type="${e.event_type || ""}" data-on="${day}">
          <div class="rec-main"><div class="title">${title}</div>${facts(...about, timeOf(e), shared ? "" : sourceOf(e))}
            ${note ? html`<div class="ev-note">${note}</div>` : ""}${e.override ? html`<div class="meta">You said: ${e.override.text}</div>` : ""}${foundIn(e, chosen.q)}</div>
          ${e.kind && e.kind !== "record" ? "" : valueColumn(e)}</div>`;
      };
      const labs = evs.filter((e) => e.category === "labs");
      const other = evs.filter((e) => e.category !== "labs");
      const flagged = labs.filter((l) => l.interpretation && l.interpretation !== "normal");
      return html`${yearHead}<div class="timeline-day">
        <div class="timeline-date">${words || (!d ? "Unknown" : /^\d{4}$/.test(day) ? day : /^\d{4}-\d{2}$/.test(day) ? d.toLocaleDateString(undefined, { month: "short" })
          : d.toLocaleDateString(undefined, { month: "short", day: "numeric" }))}
          <small>${shared}</small></div>
        <div>
          ${other.map(entry)}
          ${labs.length > 3 && !expanded.has(day) && !asked() ? html`<div class="ev" data-action="labs" data-day="${day}" aria-expanded="false">
              <div class="rec-main"><div class="title">${plural(labs.length, "lab result")}</div>
                <div class="meta">${labs.slice(0, 5).map((l) => l.title).join(", ")}${labs.length > 5 ? "…" : ""}</div>
                ${labs.filter((l) => l.override).map((l) => html`<div class="small muted">${l.title}. You said: ${l.override.text}</div>`)}</div>
              ${flagged.length ? html`<span class="out-of-range">${flagged.length} out of range</span>` : ""}${icon("chevronDown")}</div>`
            : labs.map(entry)}
        </div></div>`;
    })}
    ${nextBefore ? html`<div style="text-align:center;padding-top:14px"><button class="btn" data-action="more">Show earlier</button></div>` : ""}`);
  };

  let loadSeq = 0;
  const load = (append = false) => {
    const seq = ++loadSeq;
    return append ? fetchInto(seq, append) : loadInto($("#tl-body", el), () => fetchInto(seq, append));
  };
  const fetchInto = async (seq, append) => {
    const res = await get("/api/timeline", { ...bar.query(), before: append ? nextBefore : undefined, limit: 150 });
    if (seq !== loadSeq) return;       // a newer filter or search is loading
    items = append ? items.concat(res.items) : res.items;
    nextBefore = res.next_before;
    draw();
  };

  const done = onAction(el, {
    "clear-all": () => { if (chosen.q) { chosen.q = ""; $("#tl-q", el).value = ""; } bar.clearAll(); },
    open: ({ id, kind, type, on }) => (kind === "workout" ? openWorkout(profile, id) : kind === "journal" ? navigate(`#/journal?from=${on}&to=${on}`)
      : kind === "signal" ? navigate(`#/trends?event=${encodeURIComponent(type)}`) : openRecord(id)),
    labs: ({ day }) => { expanded.add(day); draw(); },
    more: (_, btn) => busy(btn, () => load(true)),
  });
  await Promise.all([load(), bar.ready]);
  // Drawn again in place: as far back as it had been asked for.
  while (was && nextBefore && items.length < was.shown) await fetchInto(++loadSeq, true);
  return Object.assign(() => { bar.close(); done(); }, { place: () => ({ expanded, shown: items.length }) });
}
