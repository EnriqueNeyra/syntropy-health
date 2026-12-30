import { get, post } from "../api.js";
import { nativeNav, sayAddress, setToolbar } from "../app.js";
import { openDocumentEntry } from "./document-entry.js";
import { cannotPickFiles, openLabEntry } from "./lab-entry.js";
import { filterBar } from "../filters.js";
import { foundIn, oneLine } from "../note-text.js";
import { notGiven, openRecord, recordTitle } from "./record-detail.js";
import { plainUnits, recordValue } from "../units.js";
import { flagWord, splitUnit } from "./trend-tools.js";
import {
  $, capitalize, dropdown, emptyState, fieldsChanged, fmtDate, fmtShortDate, html, icon, loadInto, modal, mount, onAction, parseDate, plural, recordDate, recordKind,
  resultStatus, sourceName, toast, busy,
} from "../ui.js";

const PAGE = 100, MOST = 1000;     // rows at a time, and the most one request brings

const MEASURED = ["labs", "vitals", "observations"];
/** A result's value, as one line. A long one in words is read under the name instead, and a page of text by opening it. */
export function rowValue(r) {
  if (!MEASURED.includes(r.category)) return r.category === "goals" ? plainUnits(r.value_text) : "";
  return r.category === "vitals" ? recordValue(r) : oneLine(r.value_text);
}
export const inWords = (value) => value.length > 24 && splitUnit(value) === value;

// What a finished visit, a final report or a given vaccine always says isn't news. Whether a medication or condition is current is.
const USUAL = ["final", "completed", "finished", "current", "available"];
const STANDING = ["conditions", "medications", "allergies", "care_team", "care_plans", "goals", "devices", "coverage"];
export function rowStatus(r) {
  if (!r.status) return "";
  if (MEASURED.includes(r.category)) return resultStatus(r.status);
  if (notGiven(r)) return "Not given";
  const status = String(r.status).toLowerCase();
  return USUAL.includes(status) && !STANDING.includes(r.category) ? "" : capitalize(status.replace(/-/g, " "));
}

/** The line under a record's name: what else tells it from the next one. */
function rowFacts(r) {
  const d = r.details || {};
  const value = rowValue(r);
  return [
    value && inWords(value) ? value : null,
    r.category === "medications" ? r.value_text : null,
    ...(r.category === "encounters" ? [(d.clinicians || [])[0], (d.reasons || [])[0]] : []),
    r.category === "allergies" || r.category === "care_team" ? r.narrative : null,
    r.category === "notes" ? (d.authors || [])[0] : null,
    r.category === "immunizations" ? d.manufacturer : null,
    (r.sources || []).length > 1 ? plural(r.sources.length, "source") : null,
  ].filter(Boolean);
}

/** A result at the end of its row: the value over its unit's column, and the word for one out of range. */
export function valueColumn(r) {
  const value = rowValue(r);
  const shown = value && !inWords(value);
  const flag = flagWord(r.interpretation);
  return shown || flag ? html`<div class="rec-value">${flag ? html`<span class="out-of-range">${flag}</span>` : ""}<b>${shown ? splitUnit(value) : ""}</b></div>` : "";
}

/** One record. `mixed` lists say what kind each one is; `dated` ones, which have no days to stand under, say when and where from. */
function recordRow(r, { mixed, dated = false, q = "" }) {
  const status = rowStatus(r);
  const kind = mixed ? recordKind(r) : "";
  const facts = [...(dated ? [recordDate(r), (r.sources || []).length > 1 ? null : sourceName(r.source_name)] : []), ...rowFacts(r)].filter(Boolean);
  return html`<div class="list-item clickable" data-action="open" data-id="${r.id}">
    <div class="rec-main"><div class="title">${recordTitle(r)}</div>
      ${kind || status || facts.length ? html`<div class="meta facts">${kind ? html`<span class="rec-kind">${kind}</span>` : ""}${status ? html`<span class="rec-status">${status}</span>` : ""}${facts.map((f) => html`<span>${f}</span>`)}</div>` : ""}
      ${r.override ? html`<div class="meta">You said: ${r.override.text}</div>` : ""}${foundIn(r, q)}</div>
    ${valueColumn(r)}
  </div>`;
}

/** Records in the order they came, together under each key: `[{ key, items }]`. */
function grouped(items, keyOf) {
  const groups = new Map();
  for (const r of items) {
    const key = keyOf(r);
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(r);
  }
  return [...groups].map(([key, list]) => ({ key, items: list }));
}

/** The month a record stands under. A source that gave only a year gave no month, so it goes under the year. */
function monthOf(r) {
  const d = parseDate(r.effective_at);
  return /^\d{4}$/.test(r.effective_at) ? r.effective_at : d ? d.toLocaleDateString(undefined, { month: "long", year: "numeric" }) : "No date";
}
const yearOf = (r) => { const d = parseDate(r.effective_at); return d ? String(d.getFullYear()) : "No date"; };
/** A few visits or vaccines over many years would be nearly all headings by month: they go by year. */
const isSparse = (items) => items.length > 3 && new Set(items.map(monthOf)).size > items.length / 2;
/** The day, beside its records. A month or year alone is said once, by the heading if it says it already. */
function dayOf(r, sparse) {
  if (!r.effective_at) return r.details?.date_text || "";
  if (/^\d{4}$/.test(r.effective_at)) return "";
  if (!/^\d{4}-\d{2}$/.test(r.effective_at)) return fmtShortDate(r.effective_at);
  return sparse ? parseDate(r.effective_at).toLocaleDateString(undefined, { month: "short" }) : "";
}

// A day reads from the visit to what came out of it.
const DAY_ORDER = ["encounters", "notes", "procedures", "immunizations", "conditions", "medications", "allergies", "reports", "labs", "vitals", "observations"];
const placeInDay = (r) => (DAY_ORDER.indexOf(r.category) + 1) || DAY_ORDER.length + 1;

/** A day's records from one source. Results that came together stand under the panel's name, or the kind of result they are. */
function dayRows(items, { mixed, q }) {
  const ordered = [...items].sort((a, b) => placeInDay(a) - placeInDay(b));
  const panels = new Map();
  for (const r of ordered) if (r.category === "labs" && r.details?.panel) panels.set(r.details.panel, (panels.get(r.details.panel) || 0) + 1);
  const heading = (r) => (panels.get(r.details?.panel) > 1 && r.category === "labs" ? r.details.panel
    : r.category === "labs" ? "Lab results" : r.category === "vitals" ? "Vital signs" : "");
  // Results outside a panel first, so none of them seem to belong to the panel before them.
  const runs = grouped(ordered, (r) => (MEASURED.includes(r.category) ? `${r.category} ${panels.get(r.details?.panel) > 1 ? r.details.panel : ""}` : ""))
    .sort((a, b) => placeInDay(a.items[0]) - placeInDay(b.items[0]) || (heading(a.items[0]) === "Lab results" ? -1 : heading(b.items[0]) === "Lab results" ? 1 : 0));
  return runs.map(({ items: run }) => {
    const said = run.length > 1 && heading(run[0]) && (mixed || runs.length > 1) ? heading(run[0]) : "";
    return html`${said ? html`<div class="rec-caption">${said}</div>` : ""}${run.map((r) => recordRow(r, { mixed: mixed && !said, q }))}`;
  });
}

/** The list by month or year, and in it by day: the day and where its records came from are said once, beside them. */
function byDate(items, shown, sparse) {
  const groups = grouped(items, sparse ? yearOf : monthOf);
  const undated = groups.length === 1 && groups[0].key === "No date";
  return groups.map((month) => html`<section>${undated ? "" : html`<div class="list-head" role="heading" aria-level="2"><b>${month.key}</b></div>`}
    <div class="card">${grouped(month.items, (r) => JSON.stringify([dayOf(r, sparse), r.source_name || ""])).map(({ items: day }) => html`<div class="rec-day">
      <div class="rec-when">${dayOf(day[0], sparse) ? html`<b>${dayOf(day[0], sparse)}</b>` : ""}<span>${sourceName(day[0].source_name)}</span></div>
      <div class="rec-rows">${dayRows(day, shown)}</div></div>`)}</div></section>`);
}

/** Vaccines, each once with the days it was given. One that was refused or put off is a day too, and not a dose. */
function vaccines(items, q) {
  const count = (doses) => { const given = doses.filter((r) => !notGiven(r)).length; return given ? plural(given, "dose") : ""; };
  return html`<div class="card">${grouped(items, (r) => r.title.trim().toLowerCase()).map(({ items: doses }) => (doses.length === 1 ? recordRow(doses[0], { dated: true, q })
    : html`<div class="list-item"><div class="rec-main"><div class="title">${doses[0].title}</div>
      <div class="rec-doses">${doses.map((r) => html`<span><a href="#" data-action="open" data-id="${r.id}">${recordDate(r)}</a>${notGiven(r) ? " Not given" : ""}</span>`)}</div></div>
      <span class="small muted">${count(doses)}</span></div>`))}</div>`;
}

export async function render({ el, parts, params, state, navigate }) {
  const profile = state.profile;
  // Arriving from saving lab results: what was just added, on its own.
  const added = params.get("added");
  const report = params.get("report");
  const since = params.get("since") || "";
  const until = params.get("until") || "";
  let wanted = Math.max(PAGE, history.state?.rows || 0);      // Back to a list is back to as many of its rows
  let items = [];
  let total = 0;
  let sparse = false;

  // Everything that can be put in by hand, behind one button: in the iPhone app it's in the title bar, with the visit summary.
  const goTo = (address) => navigate(address);
  const adds = profile.access === "view" ? [] : [
    { id: "add-labs", title: "Type In Lab Results", label: "Lab results", icon: "flask", symbol: "flask", run: () => openLabEntry(profile, goTo) },
    ...(cannotPickFiles() ? [] : [{ id: "add-report", title: "Read a Lab Report", label: "Lab report", icon: "upload", symbol: "doc.viewfinder", run: () => openLabEntry(profile, goTo, { report: true }) }]),
    { id: "add-own", title: "Medication or Allergy", label: "Medication or allergy", icon: "pill", symbol: "pills", run: () => openSelfReported(profile, () => again()) },
    { id: "add-document", title: "Document", label: "Document", icon: "note", symbol: "doc.badge.plus", run: () => openDocumentEntry(profile, (res) => { showAdded(res.record_id); }) },
  ];
  const appBar = setToolbar([
    { id: "report", title: "Visit Summary", symbol: "doc.text", run: () => navigate("#/report") },
    ...(adds.length ? [{ id: "add", title: "Add to Records", symbol: "plus", menu: [{ items: adds.map(({ id, title, symbol, run }) => ({ id, title, symbol, run })) }] }] : []),
  ]);
  mount(el, html`
    <div class="page-head"><div><h1>Records</h1></div>
      ${appBar ? "" : html`<div class="row"><a class="btn" href="#/report" title="A summary to print or save as PDF">${icon("printer")} Visit summary</a>
        ${adds.length ? html`<button class="btn btn-primary" data-action="add" aria-haspopup="menu" aria-expanded="false">${icon("plus")} Add</button>` : ""}</div>`}</div>
    ${added ? html`<div class="banner info" id="rec-added"><div class="grow"><b>Added ${added} result${added === "1" ? "" : "s"}</b> collected ${since === until ? fmtDate(since) : `${fmtDate(since)} to ${fmtDate(until)}`}.</div>
        ${report ? html`<button class="btn btn-sm" data-action="open" data-id="${report}">${icon("records")} Open the original</button>` : ""}
        <a class="btn btn-sm" href="#/trends/labs">See in Trends</a><a class="btn btn-sm" href="#/records/labs">Show all labs</a></div>` : ""}
    <div id="rec-filters"></div>
    <div id="rec-list" class="rec-list"></div>`);

  const category = parts[0] || params.get("category") || "";
  const bar = filterBar({ el: $("#rec-filters", el), profile, view: "records", params, types: category ? category.split(",") : [], searchId: "rec-q",
    placeholder: nativeNav ? "Search records" : "Search records, codes, notes…", noun: ["record", "records"], sorts: true, onChange: () => { wanted = PAGE; keepAddress(); load(); } });
  const { chosen } = bar;
  const only = (type) => chosen.type.length === 1 && chosen.type[0] === type;
  // One type is a page with an address of its own (#/records/labs); several are filters like the rest.
  const keepAddress = () => {
    const query = bar.address();
    if (chosen.type.length > 1) for (const t of chosen.type) query.append("type", t);
    sayAddress(`#/records${chosen.type.length === 1 ? `/${chosen.type[0]}` : ""}${query.size ? `?${query}` : ""}`, { rows: wanted });
  };

  const drawList = () => {
    const list = $("#rec-list", el);
    if (!items.length) {
      mount(list, html`<div class="card">${bar.active() ? emptyState("No matching records", chosen.q ? `Nothing matches “${chosen.q}”.` : "", html`<button class="btn" data-action="clear-all">Clear filters</button>`)
        : emptyState("No records yet", "Connect a health system or import a file.",
          html`<a class="btn btn-primary" href="#/sources?add=ehr">${icon("plus")} Connect a health system</a>`)}</div>`);
      return;
    }
    const shown = { mixed: chosen.type.length !== 1, q: chosen.q };
    mount(list, html`${only("immunizations") ? vaccines(items, chosen.q)
      : chosen.sort === "name" ? html`<div class="card">${items.map((r) => recordRow(r, { ...shown, dated: true }))}</div>` : byDate(items, shown, sparse)}
      ${items.length < total ? html`<div class="rec-more"><span>${items.length.toLocaleString()} of ${total.toLocaleString()}</span><button class="btn" data-action="more">Load more</button></div>` : ""}`);
  };

  let loadSeq = 0;
  const load = (append = false) => {
    const seq = ++loadSeq;
    return append ? fetchInto(seq, append) : loadInto($("#rec-list", el), () => fetchInto(seq, append), { lines: 4 });
  };
  const fetchInto = async (seq, append) => {
    let got = append ? items : [], res;
    do {
      res = await get("/api/records", { ...bar.query(), sort: chosen.sort, limit: Math.min(wanted - got.length, MOST), offset: got.length });
      if (seq !== loadSeq) return;      // a newer search or filter answered first (or will): this one is stale
      got = got.concat(res.items);
    } while (res.items.length && got.length < Math.min(wanted, res.total));
    total = res.total;
    items = got;
    if (!append) sparse = isSparse(items.slice(0, PAGE));
    drawList();
  };

  const again = () => { load(); bar.refresh(); };
  /** A document just added: the list has it, and it opens, so it's seen where it went. */
  const showAdded = (id) => { again(); openRecord(id, again); };

  const done = onAction(el, {
    "clear-all": () => { if (chosen.q) { chosen.q = ""; $("#rec-q", el).value = ""; } bar.clearAll(); },
    open: ({ id }) => openRecord(id, again),
    add: (data, button) => dropdown(button, adds),
    more: (_, btn) => busy(btn, () => { wanted = items.length + PAGE; keepAddress(); return load(true); }),
  });

  await Promise.all([load(), bar.ready]);
  // Arriving from adding a document on another page: it opens here. The address then forgets it, so a reload doesn't open it again.
  if (params.get("open")) {
    keepAddress();
    openRecord(params.get("open"), again);
  }
  return () => { bar.close(); done(); };
}

/** A medication, supplement or allergy no source lists. Goes in as the person's own word, and says so wherever it's shown. */
function openSelfReported(profile, done) {
  const m = modal({ title: "Add a medication or allergy", dirty: () => fieldsChanged(m.el), body: html`<form class="stack" id="own-form">
    <p class="small muted">For what your record is missing, such as something bought over the counter.</p>
    <label class="field"><span class="label">What is it</span><select class="input" name="kind">
      <option value="medication">A medication</option><option value="supplement">A supplement</option><option value="allergy">An allergy</option></select></label>
    <label class="field"><span class="label">Name</span><input class="input" name="name" required maxlength="200"></label>
    <label class="field"><span class="label">How it's taken, or the reaction</span><input class="input" name="how" maxlength="500"></label>
    <label class="field"><span class="label">Since (optional)</span><input class="input" type="date" name="started"></label>
    <label class="field"><span class="label">Note (optional)</span><textarea class="input" name="note" rows="2" maxlength="2000"></textarea></label>
    <div class="row"><button class="btn btn-primary" type="submit">Add</button></div></form>` });
  const add = m.el.querySelector("#own-form [type=submit]");
  m.el.querySelector("#own-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    if (add.disabled) return;
    const f = new FormData(e.target);
    const name = String(f.get("name") || "").trim();
    if (!name) { toast("Type a name first.", "bad"); return; }
    try {
      await busy(add, () => post("/api/records/self-reported", { profile_id: profile.id, kind: f.get("kind"), name,
        how: f.get("how") || null, started: f.get("started") || null, note: f.get("note") || null }));
    } catch (err) { toast(err.message, "bad"); return; }
    m.close();
    toast("Added");
    done();
  });
}
