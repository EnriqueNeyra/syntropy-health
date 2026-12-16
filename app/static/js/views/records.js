import { get, post } from "../api.js";
import { setToolbar } from "../app.js";
import { openDocumentEntry } from "./document-entry.js";
import { cannotPickFiles, openLabEntry } from "./lab-entry.js";
import { filterBar } from "../filters.js";
import { foundIn, oneLine } from "../note-text.js";
import { openRecord, recordTitle } from "./record-detail.js";
import { recordValue } from "../units.js";
import {
  $, CATEGORY_ICON, emptyState, fieldsChanged, flagBadge, fmtDate, html, icon, loadInto, modal, mount, onAction, parseDate, recordDate, resultStatus, statusBadge, toast,
} from "../ui.js";

const PAGE = 100;

function rowMeta(r) {
  const d = r.details || {};
  const bits = [recordDate(r)];
  if (r.category === "medications" && r.value_text) bits.push(r.value_text);
  else if (r.category === "encounters") bits.push(...(d.clinicians || []).slice(0, 1), ...(d.reasons || []).slice(0, 1));
  else if (r.category === "allergies" && r.narrative) bits.push(r.narrative);
  else if (r.category === "notes") bits.push(...(d.authors || []).slice(0, 1));
  else if (r.category === "immunizations" && d.manufacturer) bits.push(d.manufacturer);
  else if (r.category === "care_team") bits.push(r.narrative);
  const n = (r.sources || []).length;
  bits.push(n > 1 ? `${n} sources` : r.source_name);
  if (r.override) bits.push(`You said: ${r.override.text}`);
  return bits.filter(Boolean).join(" · ");
}

/** The list under its months, in the order the server sent it. By name, it stays one list. */
function byMonth(items, byName) {
  const months = [];
  for (const r of items) {
    const d = byName ? null : parseDate(r.effective_at);
    // A source that gave only a year gave no month, so the record goes under the year.
    const label = byName ? "" : /^\d{4}$/.test(r.effective_at) ? r.effective_at : d ? d.toLocaleDateString(undefined, { month: "long", year: "numeric" }) : "No date";
    if (months.at(-1)?.label !== label) months.push({ label, items: [] });
    months.at(-1).items.push(r);
  }
  return months.length === 1 && months[0].label === "No date" ? [{ label: "", items }] : months;
}

function rowRight(r) {
  if (["labs", "vitals", "observations"].includes(r.category)) {
    return html`<div class="value">${r.category === "vitals" ? recordValue(r) : oneLine(r.value_text)}</div>${resultStatus(r.status)}${flagBadge(r.interpretation)}`;
  }
  if (r.category === "goals" && r.value_text) return html`<span class="small muted">${r.value_text}</span>${statusBadge(r.status)}`;
  return statusBadge(r.status);
}

export async function render({ el, parts, params, state, navigate }) {
  const profile = state.profile;
  // Arriving from saving lab results: what was just added, on its own.
  const added = params.get("added");
  const report = params.get("report");
  const since = params.get("since") || "";
  const until = params.get("until") || "";
  let offset = 0;
  let items = [];
  let total = 0;

  // In the iPhone app, the visit summary and adding lab results are in the title bar.
  const appBar = setToolbar([
    { id: "report", title: "Visit Summary", symbol: "doc.text", run: () => navigate("#/report") },
    { id: "add-labs", title: "Add Lab Results", symbol: "plus", run: () => openLabEntry(profile, (address) => navigate(address)) },
  ]);
  mount(el, html`
    <div class="page-head"><div><h1>Records</h1></div>
      <div class="row wrap">${appBar ? "" : html`<a class="btn" href="#/report" title="A summary to print or save as PDF">${icon("printer")} Visit summary</a>
        <button class="btn btn-primary" data-action="add-labs">${icon("plus")} Add lab results</button>`}
        <button class="btn" data-action="add-own">${icon("plus")} Add a medication or allergy</button>
        <button class="btn" data-action="add-document" title="A PDF, photo or scan from a dentist, an eye doctor or anyone without a portal">${icon("upload")} Add a document</button>
        <button class="btn" data-action="add-report" hidden>${icon("upload")} Upload a lab report</button></div></div>
    ${added ? html`<div class="banner info" id="rec-added"><div class="grow"><b>Added ${added} result${added === "1" ? "" : "s"}</b> collected ${since === until ? fmtDate(since) : `${fmtDate(since)} to ${fmtDate(until)}`}.</div>
        ${report ? html`<button class="btn btn-sm" data-action="open" data-id="${report}">${icon("records")} Open the original</button>` : ""}
        <a class="btn btn-sm" href="#/trends/labs">See in Trends</a><a class="btn btn-sm" href="#/records/labs">Show all labs</a></div>` : ""}
    <div id="rec-filters"></div>
    <div class="card" id="rec-list"></div>`);

  const category = parts[0] || params.get("category") || "";
  const bar = filterBar({ el: $("#rec-filters", el), profile, view: "records", params, types: category ? category.split(",") : [], searchId: "rec-q",
    placeholder: "Search records, codes, notes…", noun: ["record", "records"], sorts: true, onChange: () => { showWayIn(); keepAddress(); load(); } });
  const { chosen } = bar;
  const only = (type) => chosen.type.length === 1 && chosen.type[0] === type;
  // Among the labs, the document to add is a lab report: its button takes the other's place, so the page stays where it was.
  const showWayIn = () => {
    const labs = only("labs") && !cannotPickFiles();
    $("[data-action=add-report]", el).hidden = !labs;
    $("[data-action=add-document]", el).hidden = labs;
  };
  // One type is a page with an address of its own (#/records/labs); several are filters like the rest.
  const keepAddress = () => {
    const query = bar.address();
    if (chosen.type.length > 1) for (const t of chosen.type) query.append("type", t);
    history.replaceState(history.state, "", `#/records${chosen.type.length === 1 ? `/${chosen.type[0]}` : ""}${query.size ? `?${query}` : ""}`);
  };

  const drawList = () => {
    const list = $("#rec-list", el);
    if (!items.length) {
      mount(list, bar.active() ? emptyState("No matching records", chosen.q ? `Nothing matches “${chosen.q}”.` : "", html`<button class="btn" data-action="clear-all">Clear filters</button>`)
        : emptyState("No records yet", "Connect a health system or import a file.",
          html`<a class="btn btn-primary" href="#/sources?add=ehr">${icon("plus")} Connect a health system</a>`));
      return;
    }
    const doses = new Map();
    if (only("immunizations")) {
      for (const r of items) doses.set(r.title.trim().toLowerCase(), [...(doses.get(r.title.trim().toLowerCase()) || []), r]);
    }
    mount(list, html`
      ${only("immunizations") ? html`<div class="list">${[...doses.values()].map((group) => html`
        <div class="list-item ${group.length === 1 ? "clickable" : ""}" ${group.length === 1 ? html`data-action="open" data-id="${group[0].id}"` : ""} style="${group.length > 1 ? "display:block" : ""}">
          ${group.length === 1 ? html`<span class="ev-icon">${icon(CATEGORY_ICON.immunizations)}</span><div class="grow" style="min-width:0"><div class="title truncate">${group[0].title}</div><div class="meta truncate">${rowMeta(group[0])}</div></div>${rowRight(group[0])}`
            : html`<div class="title">${group[0].title} <span class="badge">${group.length} doses</span></div>
              <div class="meta">${group.map((r, i) => html`${i ? ", " : ""}<a href="#" data-action="open" data-id="${r.id}">${recordDate(r)}</a>`)}</div>`}
        </div>`)}</div>` : byMonth(items, chosen.sort === "name").map((m) => html`${m.label ? html`<div class="list-head"><b>${m.label}</b></div>` : ""}
      <div class="list">${m.items.map((r) => html`
        <div class="list-item clickable" data-action="open" data-id="${r.id}">
          <span class="ev-icon">${icon(CATEGORY_ICON[r.category] || "records")}</span>
          <div class="grow" style="min-width:0"><div class="title truncate">${recordTitle(r)}</div><div class="meta truncate">${rowMeta(r)}</div>${foundIn(r, chosen.q)}</div>
          ${rowRight(r)}
        </div>`)}</div>`)}
      ${items.length < total ? html`<div class="card-body row between small muted"><span>${items.length} of ${total}</span><button class="btn btn-sm" data-action="more">Load more</button></div>` : ""}`);
  };

  let loadSeq = 0;
  const load = (append = false) => {
    const seq = ++loadSeq;
    if (!append) offset = 0;
    return append ? fetchInto(seq, append) : loadInto($("#rec-list", el), () => fetchInto(seq, append), { lines: 4 });
  };
  const fetchInto = async (seq, append) => {
    const res = await get("/api/records", { ...bar.query(), sort: chosen.sort, limit: PAGE, offset });
    if (seq !== loadSeq) return;      // a newer search or filter answered first (or will): this one is stale
    total = res.total;
    items = append ? items.concat(res.items) : res.items;
    drawList();
  };

  const again = () => { load(); bar.refresh(); };
  /** A document just added: the list has it, and it opens, so it's seen where it went. */
  const showAdded = (id) => { again(); openRecord(id, again); };

  showWayIn();
  await Promise.all([load(), bar.ready]);
  // Arriving from adding a document on another page: it opens here. The address then forgets it, so a reload doesn't open it again.
  if (params.get("open")) {
    keepAddress();
    openRecord(params.get("open"), again);
  }

  const done = onAction(el, {
    "clear-all": () => { if (chosen.q) { chosen.q = ""; $("#rec-q", el).value = ""; } bar.clearAll(); },
    open: ({ id }) => openRecord(id, again),
    "add-labs": () => openLabEntry(profile, (address) => navigate(address)),
    "add-report": () => openLabEntry(profile, (address) => navigate(address), { report: true }),
    "add-own": () => openSelfReported(profile, again),
    "add-document": () => openDocumentEntry(profile, (res) => { showAdded(res.record_id); }),
    more: () => { offset += PAGE; return load(true); },
  });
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
  m.el.querySelector("#own-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const f = new FormData(e.target);
    const name = String(f.get("name") || "").trim();
    if (!name) { toast("Type a name first.", "bad"); return; }
    try {
      await post("/api/records/self-reported", { profile_id: profile.id, kind: f.get("kind"), name,
        how: f.get("how") || null, started: f.get("started") || null, note: f.get("note") || null });
    } catch (err) { toast(err.message, "bad"); return; }
    m.close();
    toast("Added");
    done();
  });
}
