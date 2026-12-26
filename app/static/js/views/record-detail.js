// One clinical record, in a drawer (or its own screen in the iPhone app): normalized fields, sources, note text and raw FHIR.

import { del, get, put } from "../api.js";
import { appBridge, nativeNav } from "../app.js";
import { plainUnits, recordValue } from "../units.js";
import { noteHtml, oneLine, plainNote } from "../note-text.js";
import { printLetter } from "./records-request.js";
import { lineChart, rangeStrip, responsive } from "../charts.js";
import { decimals, flagWord, isFlagged, orderedParts, pressureName, resultFormat, splitUnit } from "./trend-tools.js";
import {
  capitalize, confirmDialog, fmtDate, fmtDateTime, html, icon, loading, modal, mount, rangeSaid, recordDate, recordKind, resultStatus, signed, sourceName, toast,
} from "../ui.js";

const some = (v) => v !== null && v !== undefined && v !== "" && !(Array.isArray(v) && !v.filter(Boolean).length);
function kv(rows) {
  const filtered = rows.filter(([, v]) => some(v));
  if (!filtered.length) return "";
  return html`<dl class="kv">${filtered.map(([k, v]) => html`<dt>${k}</dt><dd>${Array.isArray(v) ? v.filter(Boolean).map((line) => html`<div>${line}</div>`) : v}</dd>`)}</dl>`;
}

const MEASURED = ["labs", "vitals", "observations"];
/** A vaccine on record as refused, put off or not needed. */
export const notGiven = (r) => r.category === "immunizations" && /^not.done$/i.test(r.status || "");
const statusWords = (status) => (status ? capitalize(String(status).toLowerCase().replace(/-/g, " ")) : null);
const reactions = (r) => (r.details?.reactions || []).map((x) => `${x.manifestation || "Reaction"}${x.severity ? ` (${x.severity})` : ""}`);
/** One part of a panel: "121 mmHg". */
const partValue = (c) => splitUnit(c.text ?? (c.value == null ? "No value" : `${c.value} ${c.unit || ""}`.trim()));

/**
 * What a record says first: { value, flag?, when: [the line under it] }. For a result that's the result; for a medication, how it's
 * taken; for a condition, whether it's current; for a visit or a note, its day.
 */
function lead(r) {
  const d = r.details || {};
  const day = r.effective_at || d.date_text ? recordDate(r) : null;
  const status = statusWords(r.status);
  switch (r.category) {
    case "labs": case "vitals": case "observations": {
      const value = wholeValue(r), when = r.effective_at ? fmtDateTime(r.effective_at) : day;
      return value && value !== "—" ? { value: splitUnit(value), words: splitUnit(value) === value && !/^\W*\d[\d.,\s/:+–−′″'"-]*$/.test(value), flag: flagWord(r.interpretation), when: [when, resultStatus(r.status)] }
        : { value: when, words: true, flag: flagWord(r.interpretation), when: [resultStatus(r.status)] };
    }
    case "medications": return { value: d.dosage || status || day, words: true, when: [d.dosage ? status : null, d.dosage || status ? day : null] };
    case "allergies": {
      const does = reactions(r).join(", ");
      return { value: does || status || day, words: true, flag: d.criticality === "high" ? "Marked high risk" : "", when: [does ? status : null, does || status ? day : null] };
    }
    case "goals": {
      const target = plainUnits((d.targets || [])[0] || r.value_text);
      return { value: target ? splitUnit(target) : status || day, words: true, when: [target ? status : null, target || status ? day : null] };
    }
    case "conditions": return { value: status || (day ? `Since ${day}` : null), words: true, when: [status && day ? `Since ${day}` : null] };
    case "care_plans": case "devices": case "coverage": case "care_team": return { value: r.category === "care_team" ? null : status || day, words: true, when: [status && r.category !== "care_team" ? day : null] };
    case "encounters": return { value: r.effective_at ? fmtDateTime(r.effective_at) : day, words: true, when: [] };
    case "immunizations": return { value: day, words: true, flag: notGiven(r) ? "Not given" : "", when: [] };
    default: return { value: day, words: true, when: [] };
  }
}

const leadBlock = (r, { value, words, flag, when }) => html`<div class="record-lead">
  ${value ? html`<div class="trend-value ${words ? "words" : ""} ${words && String(value).length > 90 ? "long" : ""}"><span>${value}</span>${flag ? html`<span class="out-of-range">${flag}</span>` : ""}</div>` : ""}
  <div class="trend-when">${[when, [sourceName(r.source_name), recordKind(r)]].map((part) => part.filter(Boolean)).filter((part) => part.length)
    .map((part) => html`<div>${part.map((w) => html`<span>${w}</span>`)}</div>`)}</div></div>`;

/** Everything else the record says, by name. What's said at the top isn't said again. */
function detailRows(r) {
  const d = r.details || {};
  const status = ["Status", statusWords(r.status)];
  switch (r.category) {
    case "labs": case "vitals": case "observations":
      return [
        ...(d.components || []).map((c) => [capitalize(pressureName(c.name || "")), partValue(c)]),
        ["Reference range", r.ref_text && rangeSaid(r.ref_text)], ["All ranges reported", (d.ranges || []).map((x) => `${rangeSaid(x.text) || "—"}${x.for ? ` (${x.for})` : ""}`)],
        ["Interpretation", isFlagged(r.interpretation) ? null : r.interpretation ? capitalize(r.interpretation) : null],
        ["Previous result", r.previous ? html`${(r.category === "vitals" ? recordValue(r.previous) : signed(oneLine(r.previous.value_text, 240))) || "—"}<div class="muted">${[fmtDate(r.previous.effective_at), sourceName(r.previous.source_name)].filter(Boolean).join(", ")}</div>` : null],
        ["In standard units", r.category === "vitals" ? null : d.converted_value], ["As reported", d.original_value], ["Panel", d.panel],
      ];
    case "medications":
      return [[r.history?.reported_taking ? "First reported" : "First ordered", r.history ? fmtDate(r.history.first) : null],
              ["Last ordered", r.history?.last_ordered ? fmtDate(r.history.last_ordered) : null],
              ["Reported, not prescribed", d.reported ? "Yes" : null], ["As needed", d.as_needed ? "Yes" : null],
              ["Prescriber", d.prescriber], ["Refills", d.refills], ["Valid until", d.valid_until ? fmtDate(d.valid_until) : null], ["Reason", d.reason]];
    case "conditions":
      return [["Onset", d.onset_text], ["Resolved", r.effective_end ? fmtDate(r.effective_end) : d.abatement_text],
              ["Type", d.categories], ["Verification", d.verification ? capitalize(d.verification) : null], ["Severity", d.severity]];
    case "allergies":
      return [["Category", d.category ? capitalize(d.category) : null], ["Criticality", d.criticality && d.criticality !== "high" ? capitalize(d.criticality.replace(/-/g, " ")) : null], ["Note", d.note]];
    case "immunizations":
      return [status, ["Reason not given", d.status_reason], ["Dose", d.dose], ["Lot", d.lot], ["Manufacturer", d.manufacturer], ["Site", d.site], ["Route", d.route]];
    case "encounters":
      return [status, ["Ended", r.effective_end ? fmtDateTime(r.effective_end) : null], ["Type", d.class ? capitalize(d.class) : null],
              ["Reason", d.reasons], ["Diagnoses", d.diagnoses], ["Clinicians", d.clinicians], ["Location", d.locations], ["Organization", d.provider]];
    case "procedures":
      return [status, ["Performed by", d.performers], ["Reason", d.reasons], ["Outcome", d.outcome], ["Body site", d.body_site]];
    case "reports":
      return [...(r.resource_type === "ImagingStudy" ? [] : [status]), ["Type", d.categories], ["Performed by", d.performer], ["Images", d.images ? String(d.images) : null], ["Series", d.series_names]];
    case "notes":
      return [status, ["Type", d.type], ["Authors", d.authors]];
    case "care_team":
      return [...(d.members || []).map((m) => [m.role || "Member", m.name]),
              ["Others", d.unnamed_members ? `${d.unnamed_members} whose names this source didn't send` : null]];
    case "care_plans":
      return [["Addresses", d.addresses], ["Activities", (d.activities || []).map((a) => a.description)]];
    case "goals":
      return [["Targets", (d.targets || []).length > 1 ? d.targets.map(plainUnits) : null], ["Achievement", d.achievement]];
    case "devices":
      return [["Type", d.type], ["Manufacturer", d.manufacturer], ["Model", d.model], ["UDI", d.udi]];
    case "other":
      return [status, ["Kind of record", capitalize(d.type || "")]];
    case "coverage":
      return [["Payor", d.payor], ["Plan", d.plan], ["Member ID", d.subscriber_id], ["Relationship", d.relationship ? capitalize(d.relationship) : null]];
    default:
      return [status];
  }
}

const opens = (x, words) => html`<button class="link-btn" data-open-result="${x.id}">${words}</button>`;
/** The visit it belongs to and the document it was read from. */
const cameFrom = (r) => [
  ["From the visit", r.visit ? html`${opens(r.visit, r.visit.title)}<div class="muted">${fmtDate(r.visit.effective_at)}</div>` : null],
  ["Read from", r.from_report ? opens(r.from_report, r.from_report.title) : null],
];

const CODE_SYSTEMS = [[/loinc/i, "LOINC"], [/rxnorm/i, "RxNorm"], [/snomed/i, "SNOMED CT"], [/icd-?10/i, "ICD-10"], [/cvx/i, "CVX"], [/ndc/i, "NDC"], [/cpt/i, "CPT"]];
function codes(r) {
  const d = r.details || {};
  const known = [["ICD-10", d.icd10], ["SNOMED CT", d.snomed]];
  if (r.code && ![d.icd10, d.snomed].includes(r.code)) known.push([CODE_SYSTEMS.find(([is]) => is.test(r.code_system || ""))?.[1] || "Code", r.code]);
  return known;
}

const VISIT_GROUPS = [["notes", "Notes"], ["labs", "Results"], ["vitals", "Vital signs"], ["reports", "Reports"], ["conditions", "Diagnoses"],
  ["medications", "Medications ordered"], ["procedures", "Procedures"], ["observations", "Other observations"], ["immunizations", "Vaccines"]];

/** A result's value, for a line of its own. One that's a page of text says so; its text is read by opening it. */
/** A result as its source gave it, however long. A list has room for a line of it (shownValue). */
const wholeValue = (x) => (x.details?.document || x.text ? "" : x.category === "vitals" ? recordValue(x) : signed(plainNote(x.value_text).trim()));
const shownValue = (x) => (x.details?.document || x.text ? "" : x.category === "vitals" ? recordValue(x) : signed(oneLine(x.value_text)));
/** Sources name such a result "REPORT" or "NARRATIVE": what it's a report of says more. */
export const recordTitle = (r) => (r.details?.document && r.details.panel ? r.details.panel : r.title);

/** One of the records that belong to this one, on a line of its own. */
const linkRow = (x) => html`<button class="record-row" data-open-result="${x.id}">
  <span class="grow">${recordTitle(x)}</span>${notGiven(x) ? html`<span class="muted">Not given</span>` : resultStatus(x.status)}
  ${shownValue(x) || flagWord(x.interpretation) ? html`<span class="rec-value">${flagWord(x.interpretation) ? html`<span class="out-of-range">${flagWord(x.interpretation)}</span>` : ""}<b>${splitUnit(shownValue(x))}</b></span>` : ""}</button>`;
const section = (title, body) => html`<section class="record-section"><h3>${title}</h3>${body}</section>`;

/** The words for what's out of range among these, critical ones first: "Critical high, Low". */
const flagsIn = (rows) => [...new Set(rows.map((x) => flagWord(x.interpretation)).filter(Boolean))].sort((a, b) => /^critical/i.test(b) - /^critical/i.test(a)).join(", ");

/** A visit's results, with each panel folded under its name. */
function visitResults(rows) {
  const panels = new Map();
  const loose = [];
  for (const x of rows) {
    if (x.details?.panel) panels.set(x.details.panel, [...(panels.get(x.details.panel) || []), x]);
    else loose.push(x);
  }
  return html`${loose.map(linkRow)}${[...panels].map(([name, members]) => html`<details class="record-fold">
    <summary><span class="grow">${name}</span>${flagsIn(members) ? html`<span class="out-of-range">${flagsIn(members)}</span>` : ""}<span class="muted">${members.length}</span>${icon("chevronDown")}</summary><div class="record-inside">${members.map(linkRow)}</div></details>`)}`;
}

const visitBlock = (r) => (r.category === "encounters" ? VISIT_GROUPS.filter(([key]) => r.visit_records?.[key]?.length).map(([key, label]) =>
  section(label, key === "labs" ? visitResults(r.visit_records[key]) : r.visit_records[key].map(linkRow))) : "");

const seriesLink = (r) => (!r.details?.document && (r.category === "labs" || r.category === "vitals")
  ? `#/trends/${r.category}?${r.code ? `code=${encodeURIComponent(r.code)}` : `title=${encodeURIComponent(r.title)}`}` : null);
/** The record's content: shown in the drawer, or as its own screen in the iPhone app. `chart` is historyOf(r). */
function recordBody(r, text, chart) {
  const facts = kv([...detailRows(r), ...cameFrom(r)]);
  const reading = r.category === "notes" || r.category === "reports";
  return html`
    <div class="record">
      ${leadBlock(r, lead(r))}
      ${r.override ? html`<div class="banner info small" data-said><div class="grow"><b>In your own words:</b> ${r.override.text}<div class="muted">Added ${fmtDateTime(new Date(r.override.set_at * 1000).toISOString())}.</div></div></div>` : ""}
      ${r.status_note ? html`<div class="banner warn small"><div class="grow">${r.status_note}</div></div>` : ""}
      ${r.details?.body_stale ? html`<div class="banner warn small"><div class="grow">This changed at the source. Until the next sync, this is the earlier version.</div></div>` : ""}
      ${seriesLink(r) ? html`<div class="record-history">${chart ? html`<div class="record-chart ${chart.strip ? "strip" : ""}" data-history></div>` : ""}
        <a class="widget-more" href="${seriesLink(r)}">See history ${icon("chevronRight")}</a></div>` : ""}
      ${r.scan_id ? html`<div class="record-history"><a class="btn btn-sm" href="#/scans/${encodeURIComponent(r.scan_id)}">${icon("layers")}<span>View the images</span></a></div>` : ""}
      ${reading ? "" : facts}
      ${visitBlock(r)}
      ${r.results?.some((x) => !x.text) ? section("Results", r.results.filter((x) => !x.text).map((x) => linkRow({ ...x, value_text: x.value_text || "—" }))) : ""}
      ${r.narrative && !text && !shownAbove(r) ? section("Notes", noteHtml(r.narrative)) : ""}
      ${text ? html`<section class="record-section record-text"><div class="record-bar"><h3>Full text</h3>
        <div class="row"><button class="btn btn-sm" data-print>${icon("printer")} Print</button><button class="btn btn-sm" data-copy>Copy</button></div></div>${noteHtml(text)}</section>` : ""}
      ${filesBlock(r)}
      ${reading ? facts : ""}
      ${r.duplicates?.length || r.renewals?.length ? section("Also reported by", [
        ...r.duplicates.map((dup) => [dup, "", ["conditions", "allergies", "medications"].includes(r.category)]), ...(r.renewals || []).map((dup) => [dup, "Another order", true]),
      ].map(([dup, note, withStatus]) => html`<div class="record-row"><span class="grow">${sourceName(dup.source_name)}${note ? html` <span class="muted">${note}</span>` : ""}</span>
        ${withStatus && dup.status ? html`<span class="muted">${statusWords(dup.status)}</span>` : ""}<span class="muted record-day">${fmtDate(dup.effective_at)}</span></div>`)) : ""}
      <div class="record-end">
        ${r.editable ? html`<div class="record-row"><span class="grow muted">${r.category === "notes" ? "You added this." : "You entered this."}</span>
          <button class="btn btn-sm btn-ghost btn-danger" data-delete>${icon("trash")} Delete</button></div>` : correctionBlock(r)}
        <details class="record-fold"><summary><span class="grow">Codes and original data</span>${icon("chevronDown")}</summary>
          <div class="record-inside">${kv(codes(r))}<pre class="raw" tabindex="0" aria-label="Original record data (FHIR)">${JSON.stringify(r.raw, null, 2)}</pre></div></details>
      </div>
    </div>`;
}

/**
 * Where a result sits in its range, and how it has gone: drawn as in Trends, from the same results. They come with the record, so
 * what's drawn is known before anything is on screen: { strip, draw(box) }, or null when there's nothing to draw.
 */
function historyOf(r) {
  const all = seriesLink(r) ? r.series : null;
  const day = String(r.effective_at || "").slice(0, 10);
  const holds = (points) => points.some((p) => p.record_id === r.id) || points.some((p) => String(p.t).slice(0, 10) === day);
  const sets = all ? [{ unit: all.unit, ref_low: all.ref_low, ref_high: all.ref_high, points: all.points }, ...(all.other_units || [])].filter((u) => u.points.length) : [];
  const set = sets.find((u) => holds(u.points));
  const parts = all && !set ? orderedParts(all.components || []).slice(0, 2).filter((c) => c.points.length) : [];
  const height = 176;
  let box = null, draw = null;
  if (parts.some((c) => c.points.length > 1)) {
    draw = () => lineChart(box, parts.map((c, i) => ({ name: c.name, key: pressureName(c.name), alt: i === 1, points: c.points })), { unit: parts[0].unit, label: all.title, height, noTable: true });
  } else if (set) {
    const f = resultFormat({ title: all.title, ...set }, r.category);
    const only = f.pts.find((p) => p.record_id === r.id) || f.pts[0];
    if (f.pts.length > 1) {
      draw = () => lineChart(box, [{ name: all.title, points: f.pts.map((p) => ({ t: p.t, v: p.v, flag: isFlagged(p.interpretation), bound: Boolean(p.comparator), prefix: f.bound(p), ref: p.ref, label: sourceName(p.source_name) })) }],
        { ...f.chart, places: !f.wide && !f.body ? Math.max(f.places || 0, ...[f.ref_low, f.ref_high].filter((v) => v != null).map(decimals)) : f.places, label: all.title, height, noTable: true });
    } else if (r.category === "labs" && only.ref) {
      draw = () => rangeStrip(box, { t: only.t, v: only.v, flag: isFlagged(only.interpretation), bound: Boolean(only.comparator), prefix: f.bound(only) }, { label: all.title, ...f.chart, band: only.ref });
    }
  }
  return draw && { draw: (el) => { box = el; return draw(); }, strip: !(parts.length || set.points.length > 1) };
}
/** Draws it into the record's body, and again when its width changes. Returns how to stop. */
function drawHistory(el, chart) {
  const box = el.querySelector("[data-history]");
  return box ? responsive(box, () => chart.draw(box)) : null;
}

// The Mac, Windows and phone apps send a new window to the system browser, which isn't signed in: there, a document is downloaded.
const inApp = document.documentElement.hasAttribute("data-shell") || document.documentElement.hasAttribute("data-embedded");
const READ_IT = "Open it to read it.";
const FILE_WORDS = {
  scanned: `Scanned document, no text. ${READ_IT}`, unreadable: `This document's text couldn't be read. ${READ_IT}`,
  read_later: `This document's text hasn't been read yet. ${READ_IT}`,
  too_large: "This document is too large to keep here. It's still at the source.",
};

/** PDFs and images that came with the record, and the health summary a file import was read from. */
function filesBlock(r) {
  if (!r.files?.length) return "";
  return section("Documents", r.files.map((f) => {
    const url = `/api/records/${encodeURIComponent(r.id)}/files/${encodeURIComponent(f.id)}`;
    const canShow = !inApp && ["application/pdf", "image/png", "image/jpeg", "image/gif", "image/webp"].includes(f.content_type);
    // Where the browser can't open it (the apps' windows, a HEIC anywhere), its pages are drawn here instead.
    const canDraw = !canShow && (f.content_type === "application/pdf" || f.content_type.startsWith("image/"));
    return html`<div class="record-row"><div class="grow">${f.name || (f.content_type === "application/pdf" ? "PDF document" : "Document")}
      ${FILE_WORDS[f.state] ? html`<div class="muted">${FILE_WORDS[f.state]}</div>` : ""}</div>
      ${f.state === "too_large" ? "" : html`<div class="row">${canShow ? html`<a class="btn btn-sm" href="${url}" target="_blank" rel="noopener">Open</a>` : ""}
      ${canDraw ? html`<button class="btn btn-sm" data-view-file="${f.id}" data-name="${f.name || "Document"}">Open</button>` : ""}
      <a class="btn btn-sm btn-ghost" href="${url}?download=true">Download</a></div>`}</div>`;
  }));
}

const CORRECTIONS = { medications: [["not_taking", "I'm not taking this"], ["taking_differently", "I take this differently"], ["wrong", "This is wrong or not me"]] };
const CORRECTABLE = ["medications", "conditions", "allergies", "labs", "vitals", "observations", "immunizations", "procedures", "encounters", "reports", "notes"];

/** What the person says about this entry: beside what the source says, never over it. */
function correctionBlock(r) {
  if (!CORRECTABLE.includes(r.category)) return "";
  const said = r.override;
  const choices = CORRECTIONS[r.category] || [["wrong", "This is wrong or not me"]];
  return html`<details class="record-fold" data-correction-form><summary><span class="grow">${said ? "Change what you said" : "Something wrong with this?"}</span>${icon("chevronDown")}</summary>
      <div class="record-inside stack">
        <p class="small muted">Shown beside what the source says. Nothing changes at the source.</p>
        <select class="input" data-correction-state aria-label="What's wrong"><option value="">Just add a note</option>
          ${choices.map(([v, label]) => html`<option value="${v}" ${said?.state === v ? "selected" : ""}>${label}</option>`)}</select>
        <textarea class="input" rows="2" maxlength="2000" data-correction-note aria-label="Note" placeholder="Add a note, in your own words">${said?.note || ""}</textarea>
        <div class="row"><button class="btn btn-primary" data-correction-save>Save</button>
          ${said ? html`<button class="btn btn-ghost" data-correction-clear>Remove</button>` : ""}</div>
      </div></details>`;
}

const squeezed = (t) => plainNote(t).replace(/[\s.,;]+/g, "").toLowerCase();
/** What's listed above from the record's own fields, which some sources and imports also write out as its text. */
function shownAbove(r) {
  const d = r.details || {};
  if (r.category === "allergies") {
    // Only when the reactions are all it says: anything written beside them is still shown.
    const rest = (d.reactions || []).flatMap((x) => [x.manifestation || "Reaction", x.severity]).filter(Boolean).reduce((left, x) => left.replace(squeezed(x), ""), squeezed(r.narrative));
    return !/[\p{L}\p{N}]/u.test(rest);
  }
  const said = { medications: d.dosage, procedures: d.outcome, coverage: d.payor, encounters: (d.reasons || []).join(), care_plans: (d.activities || []).map((a) => a.description).join(),
    care_team: (d.members || []).map((m) => `${m.name} (${m.role})`).join() }[r.category];
  return Boolean(said) && squeezed(said) === squeezed(r.narrative);
}

/** Everything there is to read in a record. Some sources send a report's text as a "result" of it: it's read with the report. */
function fullText(r) {
  const own = r.category === "notes" ? r.narrative : r.category === "reports" ? r.details?.full_text || r.narrative : r.details?.document ? r.narrative : null;
  const parts = own ? [own] : [];
  const linked = (r.results || []).filter((x) => x.text && !parts.some((p) => squeezed(p).includes(squeezed(x.text))));
  for (const x of linked) parts.push(parts.length || linked.length > 1 ? `## ${x.title}\n${x.text}` : x.text);
  return parts.join("\n\n") || null;
}

/** A kept file's pages as pictures, which every browser and web view can show. */
async function viewFile(recordId, fileId, name) {
  const m = modal({ title: name, wide: true, body: loading(4) });
  m.el.classList.add("lab-viewer");
  try {
    const { pages } = await get(`/api/records/${encodeURIComponent(recordId)}/files/${encodeURIComponent(fileId)}/pages`);
    m.setBody(html`<div class="stack">${pages.map((p, i) => html`<img src="${p.image}" alt="Page ${i + 1} of ${pages.length}" width="${p.width}" height="${p.height}" style="width:100%;height:auto;border:1px solid var(--border)">`)}</div>`);
  } catch (err) { m.close(); toast(err.message, "bad"); }
}

/** The record's buttons: another result, delete (a result entered by hand), copy the note. `done` runs after a delete. */
function wire(el, r, text, { leave, done }) {
  el.querySelectorAll("[data-view-file]").forEach((b) => b.addEventListener("click", () => viewFile(r.id, b.dataset.viewFile, b.dataset.name)));
  el.querySelectorAll("[data-open-result]").forEach((b) => b.addEventListener("click", () => {
    leave(); openRecord(b.dataset.openResult);
  }));
  el.querySelector("[data-delete]")?.addEventListener("click", async () => {
    const asked = r.category === "reports"
      ? ["Delete report", `Delete ${r.title} and its original file? The results read from it stay.`]
      : r.category === "notes" ? ["Delete document", `Delete ${r.title} and its file?`]
      : ["Delete result", `Delete ${r.title} from ${fmtDate(r.effective_at)}?`];
    if (!(await confirmDialog(asked[0], asked[1], { confirmLabel: "Delete", danger: true }))) return;
    try { await del(`/api/labs/${encodeURIComponent(r.id)}`); } catch (err) { toast(err.message, "bad"); return; }
    toast("Deleted");
    done();
  });
  el.querySelector("[data-correction-save]")?.addEventListener("click", async () => {
    const state = el.querySelector("[data-correction-state]").value || null;
    const note = el.querySelector("[data-correction-note]").value.trim() || null;
    try { await put(`/api/records/${encodeURIComponent(r.id)}/override`, { state, note }); }
    catch (err) { toast(err.message, "bad"); return; }
    toast("Saved");
    done();
  });
  el.querySelector("[data-correction-clear]")?.addEventListener("click", async () => {
    try { await del(`/api/records/${encodeURIComponent(r.id)}/override`); } catch (err) { toast(err.message, "bad"); return; }
    toast("Removed");
    done();
  });
  el.querySelector("[data-print]")?.addEventListener("click", () => {
    printLetter(`${r.title}\n${[fmtDate(r.effective_at), sourceName(r.source_name)].filter(Boolean).join(", ")}\n\n${plainNote(text)}`);
  });
  // The clipboard needs a secure page: opened by its home-network address over plain http, it isn't there.
  const copy = el.querySelector("[data-copy]");
  if (copy) copy.addEventListener("click", async () => {
    try { await navigator.clipboard.writeText(plainNote(text)); toast("Copied"); }
    catch { toast("Copy isn't available here; select the text instead.", "bad"); }
  });
}

export async function openRecord(id, onChange) {
  // In the iPhone app a record opens as its own screen, with a back button.
  if (nativeNav && id && appBridge({ type: "visit", hash: `#/_record/${encodeURIComponent(id)}` })) return;
  let stop = null;
  const m = modal({ title: "Record", body: loading(3), drawer: true, onClose: () => stop?.() });
  let r;
  try { r = await get(`/api/records/${encodeURIComponent(id)}`); }
  catch (err) { m.close(); toast(err.message, "bad"); return; }
  if (!m.el.isConnected) return;      // closed while it loaded
  const text = fullText(r), chart = historyOf(r);
  m.el.querySelector(".modal-head h2").textContent = recordTitle(r);
  m.el.setAttribute("aria-label", recordTitle(r));
  m.setBody(recordBody(r, text, chart));
  wire(m.el, r, text, { leave: () => m.close(), done: () => { m.close(); onChange && onChange(); } });
  stop = drawHistory(m.el, chart);
}

/** A record as a page (#/_record/<id>): the iPhone app's record screen. Its heading becomes the screen's title. */
export async function render({ el, parts }) {
  const id = decodeURIComponent(parts[0] || "");
  let r;
  try { r = await get(`/api/records/${encodeURIComponent(id)}`); }
  catch (err) { mount(el, html`<div class="banner bad"><div class="grow"><b>This record couldn't be opened.</b><p>${err.message}</p></div></div>`); return; }
  const text = fullText(r), chart = historyOf(r);
  mount(el, html`<div class="page-head"><div><h1>${recordTitle(r)}</h1></div></div><div class="card record-page">${recordBody(r, text, chart)}</div>`);
  // After a delete the screen has nothing left to show: back to where it was opened from (which then redraws).
  wire(el, r, text, { leave: () => {}, done: () => appBridge({ type: "back" }) });
  return drawHistory(el, chart);
}
