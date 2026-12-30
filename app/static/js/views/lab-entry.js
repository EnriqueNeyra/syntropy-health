// Add lab results: typed in, or read from a report (a PDF, or a photo of each page) on the server or with the person's AI provider
// key, then checked row by row beside the pages they came from, and saved with the originals kept.
import { api, get, post, whenBack } from "../api.js";
import { $, $$, fieldsChanged, fmtDate, html, icon, modal, mount, remount, toast, isoDay, prefersStill, busy, onDate } from "../ui.js";
import { confirmAiProvider } from "../consent.js";

const nativeNav = document.documentElement.hasAttribute("data-native-nav");

const NUMBER = /^-?\d+(\.\d+)?$/;
const MAX_BYTES = 15 * 1024 * 1024;
const MAX_FILES = 30;
const FIELD_WORDS = { test: "the test's name", value: "the result", unit: "the unit", range: "the range" };
const ZOOMS = [1, 1.5, 2, 3, 4];
const SHOWN = 40;           // tests listed under the box at once

/** What a report can be. The extensions are for file dialogs that don't count a .heic or .tif as an image. */
export const REPORT_FILES = "application/pdf,image/*,.pdf,.heic,.heif,.tif,.tiff";

/** The Android app's web view has no file chooser yet, so a file box there would do nothing when tapped. It's to say "files" among its capabilities once it has. */
export const cannotPickFiles = () => /SyntropyAndroid\//.test(navigator.userAgent) && !(window.SyntropyApp?.capabilities || []).includes("files");

/**
 * What's typed in a range box, the way labs print it: "200", "<200", "<=200", ">40", "3.5-5.0". Returns the bounds it gives, or
 * null when it can't be read. A one-sided bound fills its own side whichever box it was typed in.
 */
export function parseRange(text) {
  const t = String(text ?? "").trim().replace(/≤/g, "<=").replace(/≥/g, ">=").replace(/[–—]/g, "-");
  if (!t) return {};
  if (NUMBER.test(t)) return { value: Number(t) };
  let m = t.match(/^<=?\s*(\d+(?:\.\d+)?)$/);
  if (m) return { high: Number(m[1]) };
  m = t.match(/^>=?\s*(\d+(?:\.\d+)?)$/);
  if (m) return { low: Number(m[1]) };
  m = t.match(/^(\d+(?:\.\d+)?)\s*(?:-|to)\s*(\d+(?:\.\d+)?)$/i);
  if (m) return { low: Number(m[1]), high: Number(m[2]) };
  return null;
}

/** The server's form of one typed row, and what's wrong with it. A row with nothing in it isn't a row. */
export function checkRow(r) {
  const value = String(r.value ?? "").trim();
  const filled = [r.test, value, r.ref_low, r.ref_high].some((x) => String(x ?? "").trim());
  if (!filled) return { empty: true };
  const problems = [];
  if (!String(r.test ?? "").trim()) problems.push("Add the test's name.");
  if (!value) problems.push("Add the result.");
  const low = parseRange(r.ref_low);
  const high = parseRange(r.ref_high);
  if (low === null || high === null) problems.push("Range: use a number, or a form like <200 or 3.5-5.0.");
  const bounds = { ref_low: low?.low ?? low?.value ?? high?.low ?? null, ref_high: high?.high ?? high?.value ?? low?.high ?? null };
  if (bounds.ref_low != null && bounds.ref_high != null && bounds.ref_low > bounds.ref_high) problems.push("Range: the low end is above the high end.");
  return { problems, bounds };
}

/** Whether a number is outside the range printed for it. Only that: what it means is for the person and their clinician. */
function outsideRange(r) {
  const value = String(r.value ?? "").trim();
  if (!NUMBER.test(value)) return "";
  const { bounds } = checkRow(r);
  if (bounds?.ref_high != null && Number(value) > bounds.ref_high) return "Above the printed range";
  if (bounds?.ref_low != null && Number(value) < bounds.ref_low) return "Below the printed range";
  return "";
}

const words = (list) => (list.length > 1 ? `${list.slice(0, -1).join(", ")} and ${list.at(-1)}` : list[0] || "");
const sameText = (a, b) => String(a ?? "").trim().toLowerCase() === String(b ?? "").trim().toLowerCase();

/**
 * The words of a test's name the way they're compared: "Lymphs (Abs)" and "lymphocytes absolute" are the same words. `short` is
 * the server's list of how reports shorten them.
 */
export function nameWords(text, short = {}) {
  return String(text ?? "").toLowerCase().replace(/%/g, " percent ").replace(/#/g, " absolute ").split(/[^a-z0-9]+/).filter(Boolean).map((w) => short[w] || w);
}

/**
 * The tests a typed name could mean, best first: every word typed begins a word of one of the test's names. A test whose own
 * name begins with what's typed comes before one found by another of its names, and tests already on the record before the rest.
 */
export function findTests(tests, typed, short = {}) {
  const asked = nameWords(typed, short);
  if (!asked.length) return [];
  const raw = String(typed).trim().toLowerCase();
  const found = [];
  for (const t of tests) {
    t.words ??= [t.name, ...(t.names || [])].map((n) => nameWords(n, short));
    const by = t.words.findIndex((name) => asked.every((a) => name.some((w) => w.startsWith(a))));
    if (by < 0) continue;
    found.push({ t, rank: t.name.toLowerCase().startsWith(raw) ? 0 : by === 0 ? 1 : 2 });
  }
  return found.sort((a, b) => a.rank - b.rank || Number(b.t.on_record) - Number(a.t.on_record) || a.t.name.localeCompare(b.t.name)).map((f) => f.t);
}

/** The address of what was just added, where a save takes the person. `res` is what the server said, `results` what was sent. */
function addressOfAdded(res, results, collected) {
  const days = results.map((r) => r.date || collected).sort();
  const query = new URLSearchParams({ added: res.records, since: days[0], until: days.at(-1), connection: res.connection_id });
  if (res.report_id) query.set("report", res.report_id);
  return `#/records/labs?${query}`;
}

/**
 * The dialog. `file` (or `files`) is a report chosen before it opened (dropped on a box in Sources); `report` opens it ready
 * for one. `onSaved` is given the address of what was added.
 */
export async function openLabEntry(profile, onSaved, { file: given = null, files: givenFiles = null, report = false } = {}) {
  const chosenFirst = [...(givenFiles || []), ...(given ? [given] : [])];
  const blank = () => (nativeNav ? [{}] : [{}, {}, {}]);
  let rows = blank();
  let mode = chosenFirst.length || report ? "report" : "type";
  let collected = isoDay();
  let monthOnly = "";       // "2026-10" when the report names the month and not the day
  let lab = "";
  let reading = null;       // { how: "local" | "ai", done, total, name } while a report is being read
  let readAs = null;        // how the rows were read: "text", "ocr", or an AI's "image" and "document"
  let files = [];           // the report: read again another way, and kept with the results
  let pages = [];           // its pages, to check the rows against
  let notes = [];           // what the reader wants said about the files
  let failure = "";         // why the last files couldn't be read
  let retry = [];           // those files, for reading another way
  let readSeq = 0;
  let zoom = 1;
  let tests = [];
  let short = {};
  let ai = { configured: false };
  let readWith = "local";   // who read the rows that are here: this computer, or the person's AI
  let reader = { ocr: true };

  let picker = null;        // the list of tests under the name being typed: { menu, input, options, chosen }
  const closed = new AbortController();
  const m = modal({ title: "Add lab results", wide: true, body: "",
    dirty: () => fieldsChanged(m.el) || rows.some((r) => r.test || r.value),
    onClose: () => { closePicker(); closed.abort(); },
    enter: false,
    footer: html`<span class="small muted grow" id="lab-foot-note"></span><button class="btn" data-cancel>Cancel</button><button class="btn btn-primary" data-save>Save results</button>` });
  m.el.classList.add("lab-modal");
  m.el.querySelector("[data-cancel]").addEventListener("click", m.close);

  // ---- Drawing. The frame stays put; only what's inside a pane changes, so nothing jumps as parts load or as the tabs change.
  m.setBody(html`<div class="lab-entry">
    <div class="lab-tabs"><div class="seg" role="group" aria-label="How to add results">
      <button data-mode="type">Type them in</button>
      <button data-mode="report">From a report<span class="lab-long"> (PDF or photos)</span></button></div></div>
    <div class="lab-panes">
      <section class="lab-source" id="lab-source" aria-label="The report"></section>
      <section class="lab-review" id="lab-review"></section>
    </div></div>`);
  const panes = $(".lab-panes", m.el);
  const source = $("#lab-source", m.el);
  const review = $("#lab-review", m.el);

  const FIELDS = ["test", "value", "unit", "ref_low", "ref_high"];
  const readRows = () => {
    const dateBox = $("#lab-date", m.el);
    if (dateBox) collected = dateBox.value;
    lab = $("#lab-name", m.el)?.value ?? lab;
    $$(".lab-row", m.el).forEach((tr) => {
      const row = rows[Number(tr.dataset.i)];
      if (!row) return;
      for (const k of FIELDS) row[k] = tr.querySelector(`[data-k="${k}"]`).value.trim();
    });
  };

  // Whether a row is left out: as the person chose, or because it's on file already. Both are about what the row said then: with another
  // test, result or day it's another result, and counts again from that moment.
  const what = (r) => [r.test, r.value, r.date || collected].map((x) => String(x ?? "").trim().toLowerCase()).join("|");
  const onFile = (r) => (r.onFile?.about === what(r) ? r.onFile : null);
  const leftOut = (r) => (r.chosen?.about === what(r) ? r.chosen.out : Boolean(onFile(r)?.same));

  const noteFor = (r, i) => {
    const hard = (r.unsure || []).map((k) => FIELD_WORDS[k]).filter(Boolean);
    const file_ = onFile(r);
    return html`
      ${r.matched && r.printed && !sameText(r.printed, r.test) ? html`<div class="small muted">Printed as ${r.printed}</div>` : ""}
      ${!r.matched && r.test && r.checked ? html`<div class="small muted">Custom test</div>` : ""}
      ${r.date && r.date !== collected ? html`<div class="small muted">Collected ${fmtDate(r.date)}</div>` : ""}
      ${r.readHere && r.unsure?.includes("value") ? html`<div class="small lab-hard" data-read-here>${icon("alert")} This computer read ${r.readHere}: check the result.</div>`
        : hard.length ? html`<div class="small lab-hard">${icon("alert")} Hard to read: check ${words(hard)}.</div>` : ""}
      ${file_ ? html`<div class="small lab-on-file" data-on-file>
        ${file_.same ? html`Already on file for this day: ${file_.value}${file_.source ? ` (${file_.source})` : ""}. ${leftOut(r) ? "Left out, so it isn't saved twice." : ""}`
          : html`On file for this day with another result: ${file_.value}${file_.source ? ` (${file_.source})` : ""}.`}
        <button class="btn btn-sm btn-ghost" data-keep="${i}">${leftOut(r) ? "Add anyway" : "Leave out"}</button></div>` : ""}
      <div class="small muted" data-outside>${outsideRange(r)}</div>
      <div class="small lab-problem" data-row-problem role="alert"></div>`;
  };

  /** A unit filled in for the person is selected once they're in its box, so what they type takes its place. */
  const takeOver = (box, row) => {
    if (!row.givenUnit || box !== document.activeElement) return;
    if (box.value === row.givenUnit) box.setSelectionRange(0, box.value.length);
    row.givenUnit = "";
  };

  /** The rows as they are now. The boxes stay the same ones: this comes while the next is typed in, and while a button is pressed. */
  const drawRows = () => {
    const keep = review.scrollTop;
    const hard = rows.filter((r) => r.unsure?.length).length;
    const already = rows.filter(leftOut).length;
    const fromReport = Boolean(readAs);
    remount(review, html`<div class="stack">
      ${readAs ? html`<div class="banner warn small"><div class="grow">${readAs === "text" ? "Check each row against the page before saving."
          : "Photos and scanned pages are read with mistakes. Check each row against the page before saving."}
          ${hard ? ` ${hard === 1 ? "1 row was" : `${hard} rows were`} hard to read and ${hard === 1 ? "is" : "are"} marked.` : ""}</div></div>` : ""}
      ${notes.map((n) => html`<div class="banner info small"><div class="grow">${n}</div></div>`)}
      <div class="grid grid-2 lab-when">
        <div class="field"><label class="label" for="lab-date">Date collected</label>
          <input class="input ${fromReport && !collected ? "lab-unsure" : ""}" type="date" id="lab-date" value="${collected}" max="${isoDay()}" required>
          ${fromReport && !collected ? html`<div class="small lab-hard" data-date-note>${icon("alert")} ${monthOnly ? `The report says ${fmtDate(monthOnly)}, and not the day.` : "Not found on the report."}</div>` : ""}</div>
        <div class="field"><label class="label" for="lab-name">Lab or clinic (optional)</label><input class="input" id="lab-name" value="${lab}" placeholder="${fromReport ? "" : "e.g. Quest"}"></div>
      </div>
      <div class="table-wrap"><table class="table lab-table">
        <thead><tr><th>Test</th><th>Result</th><th>Unit</th><th>Range low</th><th>Range high</th><th aria-label="Remove row"></th></tr></thead>
        <tbody>${rows.map((r, i) => html`<tr class="lab-row ${leftOut(r) ? "lab-left-out" : ""}" data-i="${i}" data-loinc="${r.loinc || ""}" data-flag="${r.flag || ""}" data-date="${r.date || ""}" data-matched="${r.matched || ""}">
          <td class="lab-cell-test" data-label="Test"><input class="input ${r.unsure?.includes("test") ? "lab-unsure" : ""}" data-k="test" id="lab-test-${i}" placeholder="${fromReport ? "" : "e.g. Ferritin"}" aria-label="Test"
              role="combobox" aria-autocomplete="list" aria-expanded="false" autocomplete="off" autocapitalize="off" spellcheck="false">
            ${noteFor(r, i)}</td>
          <td class="lab-cell-value" data-label="Result"><input class="input ${r.unsure?.includes("value") ? "lab-unsure" : ""}" data-k="value" id="lab-value-${i}" placeholder="${fromReport ? "" : "48"}" aria-label="Result" autocapitalize="off" autocomplete="off"></td>
          <td class="lab-cell-unit" data-label="Unit"><input class="input ${r.unsure?.includes("unit") ? "lab-unsure" : ""}" data-k="unit" id="lab-unit-${i}" placeholder="${fromReport ? "" : "ng/mL"}" aria-label="Unit" autocapitalize="off" spellcheck="false"></td>
          <td class="lab-cell-low" data-label="Range low"><input class="input ${r.unsure?.includes("range") ? "lab-unsure" : ""}" data-k="ref_low" id="lab-ref_low-${i}" aria-label="Range low"></td>
          <td class="lab-cell-high" data-label="Range high"><input class="input ${r.unsure?.includes("range") ? "lab-unsure" : ""}" data-k="ref_high" id="lab-ref_high-${i}" aria-label="Range high"></td>
          <td class="lab-cell-remove"><button class="btn btn-ghost btn-icon btn-sm" data-remove="${i}" aria-label="Remove row">${icon("x")}</button></td></tr>`)}</tbody>
      </table></div>
      <div><button class="btn btn-sm" data-add>${icon("plus")} Add another test</button></div>
      <p class="hint">Ranges are optional. A range like "&lt;200" has only a high end.</p>
    </div>`);
    // What the boxes hold is put in them here, and only here: Safari doesn't tell of a change back to what a box was drawn with.
    // One that already says it keeps its spaces and the cursor.
    const put = (box, value) => { if (box && box.value.trim() !== value) box.value = value; };
    put($("#lab-date", review), collected);
    put($("#lab-name", review), String(lab || "").trim());
    $$(".lab-row", review).forEach((tr, i) => {
      for (const k of FIELDS) put(tr.querySelector(`[data-k="${k}"]`), String(rows[i][k] ?? "").trim());
      takeOver(tr.querySelector("[data-k=unit]"), rows[i]);
    });
    review.scrollTop = keep;
    // The list under the next test's name stays too, for as long as that box does.
    if (picker && picker.input === document.activeElement) { tiePicker(); placePicker(); } else closePicker();
    const count = rows.filter((r) => !leftOut(r) && r.test && String(r.value ?? "").trim()).length;
    // In place: Safari drops a press whose button gets another text in the middle of it, and leaving a box to press this one draws the rows.
    remount(m.el.querySelector("[data-save]"), count ? `Save ${count} result${count === 1 ? "" : "s"}` : "Save results");
    $("#lab-foot-note", m.el).textContent = already ? `${already} already on file ${already === 1 ? "is" : "are"} left out.` : "";
  };

  const dropBox = () => {
    const touch = matchMedia("(pointer: coarse)").matches;
    if (cannotPickFiles()) {
      return html`<div class="lab-drop-area"><div class="banner info"><div class="grow">The Android app can't open files yet. Type results in here, or open <b>${location.origin}</b> in a browser.</div></div></div>`;
    }
    return html`<div class="lab-drop-area">
      ${failure ? html`<div class="banner bad small" role="alert">${failureSays()}</div>` : ""}
      <label class="drop-zone lab-drop" data-lab-drop>
        ${icon("upload")}<div><b>${touch ? "Choose a lab report" : "Drop a lab report here, or click to choose one"}</b>
          <div class="small muted">A PDF, or a photo of each page. Up to 15 MB each.</div></div>
        <input type="file" id="lab-file" accept="${REPORT_FILES}" multiple aria-label="Choose a lab report"></label>
      ${touch ? html`<label class="btn lab-camera">${icon("image")} Take a photo of a report
        <input type="file" id="lab-camera" accept="image/*" capture="environment" aria-label="Take a photo of a report"></label>` : ""}
      <p class="hint" data-drop-hint>${dropHint()}</p></div>`;
  };

  // Whichever AI the person uses reads reports: one with a key, a model on their network, or an AI app on their plan.
  const aiReads = () => Boolean(ai.configured);
  // The parts of the drop box that depend on what loads behind the dialog, so they can fill in on their own.
  const failureSays = () => html`<div class="grow">${failure}</div>
    ${retry.length && aiReads() ? html`<button class="btn btn-sm" data-read="ai">${icon("sparkles")} Read with ${ai.label}</button>` : ""}`;
  const dropHint = () => html`Read on your own server. Nothing is saved until you've checked it.
    ${reader.ocr ? "" : html`Photos and scanned pages need a reader such as Tesseract. ${reader.install}`}
    ${aiReads() ? html`${ai.label} is usually better with blurry photos: you can choose it after the first read.`
      : ai.configured ? "" : html`For hard-to-read photos, <a href="#/settings/ai">add an AI</a>.`}`;
  const readingSays = () => (reading?.how === "ai" ? `With ${ai.label}.${ai.provider === "agent" ? " This can take a minute." : ""}`
    : reader.warming ? "Getting this computer's reader ready. That takes about a minute, once after each update."
      : "On this computer. A photo or a scanned page takes a few seconds a page.");

  const setZoom = (to, around = null) => {
    const box = $(".lab-pages", source);
    if (!box) return;
    const next = Math.min(ZOOMS.at(-1), Math.max(ZOOMS[0], to));
    // What's under the pointer (or in the middle of the view) stays there.
    const at = around || { x: box.clientWidth / 2, y: box.clientHeight / 2 };
    const fx = (box.scrollLeft + at.x) / box.scrollWidth;
    const fy = (box.scrollTop + at.y) / box.scrollHeight;
    zoom = next;
    box.style.setProperty("--zoom", String(zoom));
    box.scrollLeft = fx * box.scrollWidth - at.x;
    box.scrollTop = fy * box.scrollHeight - at.y;
    $("[data-zoom=reset]", source).textContent = `${Math.round(zoom * 100)}%`;
    $("[data-zoom=out]", source).disabled = zoom <= ZOOMS[0];
    $("[data-zoom=in]", source).disabled = zoom >= ZOOMS.at(-1);
  };
  const stepZoom = (by, around) => {
    const i = ZOOMS.findIndex((z) => z >= zoom - 0.001);
    setZoom(ZOOMS[Math.min(ZOOMS.length - 1, Math.max(0, (by > 0 && ZOOMS[i] > zoom + 0.001 ? i - 1 : i) + by))], around);
  };

  const drawSource = () => {
    if (reading) {
      mount(source, html`<div class="lab-drop-area" role="status"><div class="lab-reading">
        <b data-reading-what>Reading ${reading.total > 1 ? `${reading.done + 1} of ${reading.total}` : reading.name || "the report"}…</b>
        <div class="progress working"><div></div></div>
        <p class="small muted" data-reading-how>${readingSays()}</p></div></div>`);
      return;
    }
    if (!files.length || !pages.length) {
      mount(source, dropBox());
      return;
    }
    const name = files.length > 1 ? `${files.length} files` : files[0].name;
    mount(source, html`<div class="lab-pages-head">
        <span class="small truncate grow" title="${files.map((f) => f.name).join(", ")}"><b>${name}</b>${pages.length > 1 ? `, ${pages.length} pages` : ""}</span>
        ${aiReads() ? html`<button class="btn btn-sm btn-ghost" data-read="ai">${icon("sparkles")} Read with ${ai.label}</button>` : ""}
        <label class="btn btn-sm btn-ghost">${icon("plus")} Add pages<input type="file" id="lab-more" accept="${REPORT_FILES}" multiple aria-label="Add more pages of this report"></label>
        <label class="btn btn-sm btn-ghost">Choose another<input type="file" id="lab-file" accept="${REPORT_FILES}" multiple aria-label="Choose another report"></label></div>
      <div class="lab-pages-wrap">
        <div class="lab-pages" tabindex="0" aria-label="The original report" style="--zoom:${zoom}">${pages.map((p, i) => html`
          <div class="lab-page" data-page="${i}" style="aspect-ratio:${p.width}/${p.height}"><img src="${p.image}" alt="Page ${i + 1} of ${pages.length}" width="${p.width}" height="${p.height}" draggable="false"></div>`)}</div>
        <div class="lab-zoom" role="group" aria-label="Zoom">
          <button class="btn btn-ghost btn-icon btn-sm" data-zoom="out" aria-label="Zoom out" ${zoom <= ZOOMS[0] ? "disabled" : ""}>${icon("minus")}</button>
          <button class="btn btn-ghost btn-sm lab-zoom-level" data-zoom="reset" aria-label="Fit the page">${Math.round(zoom * 100)}%</button>
          <button class="btn btn-ghost btn-icon btn-sm" data-zoom="in" aria-label="Zoom in" ${zoom >= ZOOMS.at(-1) ? "disabled" : ""}>${icon("plus")}</button></div>
      </div>`);
    const box = $(".lab-pages", source);
    // Pinching on a trackpad arrives as a wheel with Ctrl held, as does Ctrl or ⌘ with the wheel.
    box.addEventListener("wheel", (e) => {
      if (!e.ctrlKey && !e.metaKey) return;
      e.preventDefault();
      const r = box.getBoundingClientRect();
      setZoom(zoom * Math.exp(-e.deltaY / 200), { x: e.clientX - r.left, y: e.clientY - r.top });
    }, { passive: false });
    box.addEventListener("dblclick", (e) => {
      const r = box.getBoundingClientRect();
      setZoom(zoom > 1 ? 1 : 2, { x: e.clientX - r.left, y: e.clientY - r.top });
    });
  };

  const layout = () => {
    // Read, with rows or with pages to type them beside. A file whose pages couldn't be drawn still gives its rows.
    const both = mode === "report" && !reading && files.length && (readAs || pages.length);
    panes.classList.toggle("lab-both", Boolean(both));
    source.hidden = mode !== "report";
    review.hidden = mode === "report" && !both;
    for (const tab of $$("[data-mode]", m.el)) {
      tab.classList.toggle("active", tab.dataset.mode === mode);
      tab.setAttribute("aria-pressed", String(tab.dataset.mode === mode));
    }
    m.el.querySelector("[data-save]").hidden = review.hidden;
  };

  const draw = () => { drawSource(); drawRows(); layout(); };

  /** Which rows the record already has for that test and day. Rows the person chose to keep stay kept. */
  const checkOnFile = async () => {
    const asked = rows.map((r, i) => ({ r, i })).filter(({ r }) => r.test && (collected || r.date));
    for (const r of rows) if (!r.test || !(collected || r.date)) r.onFile = null;
    if (!asked.length) return;
    const about = asked.map(({ r }) => what(r));
    let out;
    try {
      out = await api("/api/labs/on-file", { method: "POST", keepCache: true, body: { profile_id: profile.id, collected: collected || isoDay(), results: asked.map(({ r }) => ({
        test: r.test, loinc: r.loinc || null, value: String(r.value ?? ""), date: r.date || null })) } });
    } catch { return; }    // a convenience: being unable to check doesn't stop a save
    asked.forEach(({ r }, n) => {
      if (what(r) === about[n]) r.onFile = out.results[n] && { ...out.results[n], about: about[n] };
    });
  };

  // What leaving a box, choosing a test or changing the day has started, and hasn't come back yet. Saving waits for it.
  const looking = new Set();
  const lookUp = (started) => { looking.add(started); return started.finally(() => looking.delete(started)); };

  /** A unit that was filled in with a test goes with it when it becomes another one. One the person typed, or a report's, stays. */
  const ownUnit = (r) => Boolean(r.unit) && r.unit !== r.filledUnit;
  const fillUnit = (r, unit) => { r.unit = r.givenUnit = r.filledUnit = unit; };

  /** Which test each of these rows' names belongs with, so a result joins that test's history under its usual name. */
  const matchRows = async (which, { still = () => true, then = () => {} } = {}) => {
    const asked = which.filter((r) => String(r.test ?? "").trim());
    for (const r of which) if (!String(r.test ?? "").trim()) Object.assign(r, { loinc: "", matched: "", checked: false });
    if (!asked.length) { then(); return; }
    const names = asked.map((r) => r.test);
    let out;
    try {
      // By the name as printed while the box still shows the test that name was matched to: its unit may have been corrected since.
      out = await api("/api/labs/match", { method: "POST", keepCache: true, body: { profile_id: profile.id, tests: asked.map((r) => ({
        test: r.printed && r.matched && sameText(r.test, r.matched) ? r.printed : r.test, unit: (ownUnit(r) && r.unit) || null, value: String(r.value ?? "") || null })) } });
    } catch {
      if (!still()) return;
      // The code and the unit it was given with are the last test's, if it's another one now.
      for (const r of asked) if (!sameText(r.test, r.wasMatched)) {
        Object.assign(r, { loinc: "", matched: "", checked: false });
        if (!ownUnit(r)) fillUnit(r, "");
      }
      then();
      return;
    }
    if (!still()) return;
    asked.forEach((r, n) => {
      if (r.test !== names[n]) return;       // called something else by now, which is looked up on its own
      const found = out.tests[n], was = what(r);
      r.checked = true;
      r.loinc = found?.loinc || "";
      r.matched = found?.name || "";
      if (found) {
        r.test = found.name;
      }
      if (!r.unit || !ownUnit(r)) fillUnit(r, found?.unit || "");
      if (!found && r.printed && sameText(r.test, r.wasMatched)) r.test = r.printed;     // no longer that test: back to what's printed
      r.wasMatched = r.matched;
      r.lookedUp = r.test;
      for (const said of [r.chosen, r.onFile]) if (said?.about === was) said.about = what(r);      // the same result, by its test's usual name
    });
    then();         // at once: whatever else is answered now reads the boxes, and they'd still have the last test's unit
  };

  // ---- Reading a report

  const sameFile = (a, b) => a.name === b.name && a.size === b.size && a.lastModified === b.lastModified;

  /** New files for the dialog: a report in place of the one here, or with `add` more pages of it. */
  const useFiles = (list, { add = false } = {}) => {
    let chosen = [...(list || [])];
    if (!chosen.length) return;
    if (add) chosen = chosen.filter((f) => !files.some((g) => sameFile(f, g)));
    if (!chosen.length) return toast("Those pages are already here.");
    if ((add ? files.length : 0) + chosen.length > MAX_FILES) return toast(`A report can be up to ${MAX_FILES} files.`, "bad");
    // More pages of a report are read the way the rest of it was.
    readFiles(chosen, add ? readWith : "local", { add });
  };

  const fromReport = (r, offset, date) => ({ test: r.matched_test || r.test, printed: r.test, value: r.value ?? r.value_text ?? "", unit: r.unit, ref_low: r.ref_low, ref_high: r.ref_high,
    ref_text: r.ref_text, loinc: r.loinc, flag: r.flag, date: r.date || date || null, matched: r.matched_test || "", wasMatched: r.matched_test || "", lookedUp: r.matched_test || r.test, checked: true, unsure: r.unsure || [],
    readHere: r.read_here || "", where: r.where ? { ...r.where, page: r.where.page + offset } : null });

  const readFiles = async (list, how, { add = false } = {}) => {
    const seq = ++readSeq;
    closePicker();
    readRows();
    mode = "report";
    reading = { how, done: 0, total: list.length, name: list[0]?.name };
    drawSource(); layout();
    if (how === "local") get("/api/labs/reader").then((r) => { reader = r; const p = $("[data-reading-how]", source); if (p && reading) p.textContent = readingSays(); }).catch(() => {});
    const read = new Array(list.length);
    let next = 0;
    const one = async () => {
      while (next < list.length && seq === readSeq) {
        const at = next++;
        const f = list[at];
        let out = null, error = "";
        if (f.size > MAX_BYTES) error = "That file is larger than 15 MB.";
        else {
          try {
            const form = new FormData();
            form.append("file", f);
            form.append("method", how);
            form.append("profile_id", profile.id);
            out = await api("/api/labs/extract", { method: "POST", form, keepCache: true });
          } catch (err) { error = err.message; }
        }
        if (seq !== readSeq) return;
        read[at] = { file: f, out, error };
        reading.done++;
        const what = $("[data-reading-what]", source);
        if (what && reading.total > 1 && reading.done < reading.total) what.textContent = `Reading ${reading.done + 1} of ${reading.total}…`;
      }
    };
    // This computer reads a page at a time, using all of it. An AI is somewhere else, and reads a few files at once.
    await Promise.all(Array.from({ length: how === "ai" ? Math.min(ai.provider === "agent" ? 2 : 3, list.length) : 1 }, one));
    if (seq !== readSeq) return;
    const good = read.filter((r) => r.out);
    const bad = read.filter((r) => !r.out);
    const said = (r) => (list.length > 1 ? `${r.file.name}: ${r.error}` : r.error);
    reading = null;
    if (!good.length || (how === "ai" && bad.length)) {
      // Nothing new to show. What was here stays, and a file that couldn't be read here may still be readable with the person's AI.
      if (how === "ai") get("/api/ai/config", null, { fresh: true }).then((c) => { ai = c; }, () => {});     // it may be one to agree to first
      if (add || how === "ai") toast(said(bad[0]), "bad");
      else { failure = said(bad[0]); retry = list; files = []; pages = []; readAs = null; }
      draw();
      return;
    }
    failure = ""; retry = []; readWith = how;
    if (!add) { rows = []; pages = []; files = []; notes = []; readAs = null; collected = ""; monthOnly = ""; lab = ""; zoom = 1; }
    else rows = rows.filter((r) => r.test || String(r.value ?? "").trim());
    let found = 0;
    for (const { file: f, out } of good) {
      const offset = pages.length;
      files.push(f);
      pages.push(...(out.pages || []));
      notes.push(...(out.notes || []).map((n) => (list.length > 1 || add ? `${f.name}: ${n}` : n)));
      // The first date found is the report's. A page that names another day keeps it on its own rows.
      const other = out.collected && collected && out.collected !== collected ? out.collected : null;
      if (out.collected && !collected) { collected = out.collected; monthOnly = ""; }
      if (!collected && out.month && !monthOnly) monthOnly = out.month;
      if (out.lab && !lab) lab = out.lab;
      for (const r of out.results) {
        const row = fromReport(r, offset, other);
        // A page chosen twice, or a summary page repeating a result: one row.
        if (rows.some((x) => sameText(x.test, row.test) && sameText(x.value, row.value) && sameText(x.unit, row.unit) && (x.date || null) === (row.date || null))) continue;
        rows.push(row);
        found++;
      }
      if (out.results.length) readAs = readAs === "ocr" || out.read_as === "ocr" ? "ocr" : readAs && readAs !== "text" ? readAs : out.read_as || "text";
    }
    for (const r of bad) notes.push(`${r.file.name} wasn't read: ${r.error}`);
    if (!found && !rows.length) {
      rows = blank();
      notes.push(how === "local" && aiReads() ? `No results were found. Type them in, or read it with ${ai.label}.` : "No results were found. Type them in, or try a sharper photo.");
    } else if (!found && add) toast("No new results were found on those pages.");
    await checkOnFile();
    if (seq !== readSeq) return;
    draw();
  };

  // ---- Choosing a test: the list under the box

  function closePicker() {
    if (!picker) return;
    picker.menu.remove();
    picker.input.setAttribute("aria-expanded", "false");
    picker.input.removeAttribute("aria-activedescendant");
    picker.input.removeAttribute("aria-controls");
    picker = null;
  }
  /** Says to a screen reader that the list belongs to the box, and which test in it is chosen. */
  const tiePicker = () => {
    picker.input.setAttribute("aria-expanded", "true");
    picker.input.setAttribute("aria-controls", picker.menu.id);
    if (picker.chosen >= 0) picker.input.setAttribute("aria-activedescendant", picker.options[picker.chosen].id);
    else picker.input.removeAttribute("aria-activedescendant");
  };
  const placePicker = () => {
    const r = picker.input.getBoundingClientRect();
    const width = Math.min(Math.max(r.width, 300), window.innerWidth - 16);
    const below = window.innerHeight - r.bottom - 12;
    const above = r.top - 12;
    const up = below < 180 && above > below;
    Object.assign(picker.menu.style, { width: `${width}px`, left: `${Math.max(8, Math.min(r.left, window.innerWidth - width - 8))}px`,
      maxHeight: `${Math.max(120, Math.min(320, up ? above : below))}px`, top: up ? "" : `${r.bottom + 4}px`, bottom: up ? `${window.innerHeight - r.top + 4}px` : "" });
  };
  const choosePick = (i) => {
    picker.chosen = i;
    picker.options.forEach((o, k) => { o.classList.toggle("active", k === i); o.setAttribute("aria-selected", String(k === i)); });
    if (i >= 0) picker.options[i].scrollIntoView({ block: "nearest" });
    tiePicker();
  };
  const openPicker = (input, { all = false } = {}) => {
    const typed = input.value.trim();
    const found = (typed ? findTests(tests, typed, short) : all ? [...tests].sort((a, b) => Number(b.on_record) - Number(a.on_record) || a.name.localeCompare(b.name)) : []).slice(0, SHOWN);
    if (!found.length) return closePicker();
    if (picker?.input !== input) {
      closePicker();
      const menu = document.createElement("div");
      menu.className = "popover dropdown lab-picker";
      menu.id = "lab-picker";
      menu.setAttribute("role", "listbox");
      menu.setAttribute("aria-label", "Tests");
      document.body.append(menu);
      // The box keeps the focus, so typing carries on while a test is being chosen with the mouse.
      menu.addEventListener("mousedown", (e) => e.preventDefault());
      menu.addEventListener("click", (e) => { const o = e.target.closest("[data-n]"); if (o) pick(picker.found[Number(o.dataset.n)]); });
      picker = { menu, input, options: [], chosen: -1, found: [] };
    }
    picker.found = found;
    mount(picker.menu, found.map((t, n) => html`<div class="lab-pick" role="option" id="lab-pick-${n}" data-n="${n}" aria-selected="false">
      <span class="grow truncate">${t.name}</span>${t.unit ? html`<span class="small muted">${t.unit}</span>` : ""}</div>`));
    picker.options = [...picker.menu.children];
    picker.chosen = -1;
    tiePicker();
    placePicker();
  };
  /** A test chosen from the list: its usual name, its code (so the result joins that test's history) and its unit, unless one was typed. */
  const pick = async (t) => {
    const input = picker.input;
    const tr = input.closest(".lab-row");
    closePicker();
    // Into the boxes at once: Enter also counts as leaving the box, and what it holds then is what gets looked up.
    input.value = t.name;
    readRows();
    const row = rows[Number(tr.dataset.i)];
    if (!ownUnit(row)) { fillUnit(row, t.unit || ""); tr.querySelector("[data-k=unit]").value = row.unit; }
    Object.assign(row, { loinc: t.loinc, matched: t.name, wasMatched: t.name, lookedUp: t.name, checked: true, printed: sameText(row.printed, t.name) ? "" : row.printed });
    if (row.unsure) row.unsure = row.unsure.filter((u) => u !== "test");
    // On to the result at once: what's typed while the record is asked about this test is kept.
    tr.querySelector("[data-k=value]").focus();
    await lookUp(checkOnFile());
    readRows();
    drawRows();
  };

  m.el.addEventListener("input", (e) => { if (e.target.dataset?.k === "test") openPicker(e.target); });
  m.el.addEventListener("focusout", (e) => { if (picker && e.target === picker.input) closePicker(); });
  m.el.addEventListener("keydown", (e) => {
    if (e.target.dataset?.k !== "test") return;
    if (!picker) {
      if (e.key === "ArrowDown" && !e.altKey) { e.preventDefault(); openPicker(e.target, { all: true }); }
      return;
    }
    if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); closePicker(); return; }
    if (e.key === "Enter" && picker.chosen >= 0) { e.preventDefault(); pick(picker.found[picker.chosen]); return; }
    if (e.key !== "ArrowDown" && e.key !== "ArrowUp") return;
    e.preventDefault();
    const by = e.key === "ArrowDown" ? 1 : -1;
    const n = picker.options.length;
    choosePick(picker.chosen + by < -1 ? n - 1 : picker.chosen + by >= n ? -1 : picker.chosen + by);
  });
  review.addEventListener("scroll", () => { if (picker) placePicker(); }, { passive: true });
  window.addEventListener("resize", () => { if (picker) placePicker(); }, { signal: closed.signal });

  // ---- What the person does

  /** Shows which line of the page a row came from, so the eye doesn't have to find it. */
  const pointAt = (where) => {
    $$(".lab-mark", source).forEach((x) => x.remove());
    const page = where && source.querySelector(`.lab-page[data-page="${where.page}"]`);
    if (!page) return;
    const mark = document.createElement("div");
    mark.className = "lab-mark";
    const margin = 0.004;
    mark.style.top = `${(where.top - margin) * 100}%`;
    mark.style.height = `${(where.bottom - where.top + margin * 2) * 100}%`;
    page.append(mark);
    const box = $(".lab-pages", source);
    const top = page.getBoundingClientRect().top - box.getBoundingClientRect().top + box.scrollTop + page.offsetHeight * where.top - box.clientHeight * 0.35;
    box.scrollTo({ top: Math.max(0, top), behavior: prefersStill() ? "auto" : "smooth" });
  };

  m.el.addEventListener("focusin", (e) => {
    const tr = e.target.closest(".lab-row");
    if (tr && rows[Number(tr.dataset.i)]?.where) pointAt(rows[Number(tr.dataset.i)].where);
  });
  m.el.addEventListener("click", async (e) => {
    const t = e.target.closest("button");
    if (!t) return;
    if (t.dataset.mode) { readRows(); mode = t.dataset.mode; failure = ""; drawRows(); layout(); }
    else if (t.hasAttribute("data-add")) { readRows(); rows.push({}); drawRows(); $$(".lab-row [data-k=test]", m.el).at(-1).focus(); }
    else if (t.dataset.remove !== undefined) {
      readRows(); rows.splice(Number(t.dataset.remove), 1); if (!rows.length) rows.push({}); drawRows();
      // The last one's button went with it: on to the one above.
      if (!t.isConnected) $$("[data-remove]", m.el).at(-1).focus();
    }
    else if (t.dataset.keep !== undefined) { readRows(); const r = rows[Number(t.dataset.keep)]; r.chosen = { out: !leftOut(r), about: what(r) }; drawRows(); }
    else if (t.dataset.zoom) { if (t.dataset.zoom === "reset") setZoom(1); else stepZoom(t.dataset.zoom === "in" ? 1 : -1); }
    else if (t.dataset.read) {
      const again = files.length ? files : retry;
      if (!again.length) return toast("Choose a PDF or photo first.");
      if (ai.sends_elsewhere && !ai.cloud_ack) {
        if (!(await confirmAiProvider(ai.vendor_name, ai.vendor_key))) return;
        ai.cloud_ack = true;
      }
      readFiles(again, t.dataset.read);
    }
  });
  // The value is cleared each time, so choosing the same file again after a failure counts as a choice.
  m.el.addEventListener("change", (e) => {
    if (!["lab-file", "lab-camera", "lab-more"].includes(e.target.id)) return;
    const chosen = [...e.target.files];
    const add = e.target.id === "lab-more";
    e.target.value = "";
    useFiles(chosen, { add });
  });
  m.el.addEventListener("dragover", (e) => {
    if (!e.dataTransfer?.types?.includes("Files") || cannotPickFiles()) return;
    e.preventDefault();
    $("[data-lab-drop]", source)?.classList.add("over");
  });
  m.el.addEventListener("dragleave", (e) => { if (e.target === m.el) $("[data-lab-drop]", source)?.classList.remove("over"); });
  m.el.addEventListener("drop", (e) => {
    const dropped = [...(e.dataTransfer?.files || [])];
    if (!dropped.length || cannotPickFiles()) return;
    e.preventDefault();
    // Onto a report that's already here, more pages of it. Onto the empty box, the report.
    useFiles(dropped, { add: files.length > 0 && pages.length > 0 && mode === "report" });
  });
  onDate(m.el, "#lab-date", async (field, paused) => {
    readRows();
    await lookUp(checkOnFile());
    // Stopped for a moment in the middle of typing it: the rows say what's on file once the field is left.
    if (paused && document.activeElement === field) field.addEventListener("blur", () => { readRows(); drawRows(); }, { once: true });
    else { readRows(); drawRows(); }
  });
  // A name or unit typed in is looked up, so the result joins its test's history under that test's usual name. What the page says
  // about a corrected value no longer applies.
  m.el.addEventListener("change", (e) => { if (e.target.dataset?.k) lookUp(boxLeft(e)); });
  const boxLeft = async (e) => {
    const k = e.target.dataset.k;
    const tr = e.target.closest(".lab-row");
    readRows();
    const row = rows[Number(tr.dataset.i)];
    if (k === "value") row.flag = "";
    if (k === "unit") row.filledUnit = "";
    if (k === "ref_low" || k === "ref_high") row.ref_text = "";
    if (row.unsure) row.unsure = row.unsure.filter((u) => u !== k && !(u === "range" && (k === "ref_low" || k === "ref_high")));
    e.target.classList.remove("lab-unsure");
    if (k !== "test" && k !== "unit" && k !== "value") return;
    const asked = `${row.test}|${row.unit}`;
    // Not once it was typed on while it was being looked up: what's in the boxes then is looked up when they're left.
    const still = () => {
      const at = rows.indexOf(row), box = (name) => $(`.lab-row[data-i="${at}"] [data-k=${name}]`, m.el);      // one above it may have been removed
      return m.el.isConnected && at >= 0 && (!box("test") || `${box("test").value.trim()}|${box("unit").value.trim()}` === asked);
    };
    let shown = false;
    const found = () => {
      const { test, unit } = row;
      readRows();
      Object.assign(row, { test, unit });        // as it was found to be called
      drawRows();
      shown = true;
    };
    if (k !== "value" && !(k === "test" && row.matched && row.test === row.matched)) await matchRows([row], { still, then: found });
    else found();
    if (!shown) return;
    await checkOnFile();
    readRows();
    drawRows();
  };
  m.el.addEventListener("click", (e) => {
    if (e.target.dataset?.k === "unit") takeOver(e.target, rows[Number(e.target.closest(".lab-row").dataset.i)]);
  });
  m.el.addEventListener("input", (e) => {
    const tr = e.target.closest?.(".lab-row");
    if (!tr) return;
    const get_ = (k) => tr.querySelector(`[data-k="${k}"]`).value;
    tr.querySelector("[data-outside]").textContent = outsideRange({ value: get_("value"), ref_low: get_("ref_low"), ref_high: get_("ref_high") });
  });
  const saveButton = m.el.querySelector("[data-save]");
  /** What's saved is what's in the boxes: they can't be changed while something is waited for. False if the dialog was closed meanwhile. */
  const waitFor = async (doing) => {
    const frame = $(".lab-entry", m.el);
    frame.inert = true;
    try { await doing; } finally { frame.inert = false; }
    return !closed.signal.aborted;
  };
  /** Another page was opened meanwhile. (Someone who discarded them was told already.) */
  const notSaved = (startedAt) => { if (location.hash !== startedAt) toast("The lab results weren't saved: the page was left before that.", "bad"); };
  const save = async () => {
    const startedAt = location.hash;
    closePicker();
    // A box still being typed in counts as left. On an iPhone, pressing the button doesn't take the focus out of it.
    const typing = document.activeElement;
    if (m.el.contains(typing) && typing.matches("input, textarea, select")) typing.blur();
    if (!(await waitFor(Promise.all([ready, ...looking])))) return notSaved(startedAt);
    readRows();
    const dateBox = $("#lab-date", m.el);
    if (dateBox && !dateBox.reportValidity()) return;
    // A half-filled row or an unreadable range is pointed out where it is. It's never left out with a message that sounds like success.
    const checks = rows.map(checkRow);
    let blocked = false;
    $$(".lab-row", m.el).forEach((tr) => {
      const i = Number(tr.dataset.i);
      const problems = leftOut(rows[i]) ? [] : checks[i].problems || [];
      tr.querySelector("[data-row-problem]").textContent = problems.join(" ");
      blocked = blocked || problems.length > 0;
    });
    if (blocked) {
      $$(".lab-row", m.el).find((tr) => tr.querySelector("[data-row-problem]").textContent)?.scrollIntoView({ block: "center" });
      return toast("Some rows need fixing before they can be saved. Fix them, or remove them.", "bad");
    }
    // A name that couldn't be looked up when its box was left. Never saved with the code of what it was called before.
    const unknown = rows.filter((r, i) => !checks[i].empty && !leftOut(r) && (!r.checked || !sameText(r.test, r.lookedUp)));
    if (unknown.length && !(await waitFor(matchRows(unknown, { then: drawRows })))) return notSaved(startedAt);
    const results = rows.flatMap((r, i) => {
      if (checks[i].empty || leftOut(r)) return [];
      const v = String(r.value).trim();
      return [{ test: r.test, loinc: r.loinc || null,
                ...(NUMBER.test(v) ? { value: Number(v) } : { value_text: v }), unit: r.unit || null,
                ...checks[i].bounds, ref_text: r.ref_text || null, flag: r.flag || null, date: r.date || null }];
    });
    if (!results.length) {
      return toast(rows.some(leftOut) ? "Every result here is already on file, so there's nothing new to save." : "Enter at least one test and its result.", "bad");
    }
    const entry = { profile_id: profile.id, collected, lab: lab || null, results };
    let sending;
    if (files.length && (readAs || pages.length)) {
      const form = new FormData();
      for (const f of files) form.append("files", f);
      form.append("entry", JSON.stringify(entry));
      sending = api("/api/labs/report", { method: "POST", form });
    } else sending = post("/api/labs", entry);
    try {
      const here = await waitFor(sending), res = await sending;
      toast(`Saved ${res.records} result${res.records === 1 ? "" : "s"}`, "good");
      if (!here) return;           // it was on its way already, and they're somewhere else by now
      m.close();
      if (onSaved) onSaved(addressOfAdded(res, results, collected));
    } catch (err) { toast(err.message, "bad"); }
  };
  saveButton.addEventListener("click", () => busy(saveButton, save));      // held from the start: what comes before the save is asked for too

  draw();
  // What the dialog needs to know loads behind it, and fills in without moving anything.
  const learn = () => Promise.all([get("/api/labs/catalog", { profile: profile.id }), get("/api/ai/config"), get("/api/labs/reader")]
    .map((asked) => asked.catch(() => null))).then(([c, a, r]) => {
    if (c) { tests = c.tests; short = c.short || {}; }
    if (a) ai = a;
    if (r) reader = r;
    m.el.dataset.loaded = "";
    // Only the words change, not the box: a file picker opened from the box hands its choice to that box, and to a new
    // one in its place the choice would go nowhere.
    mount($("[data-drop-hint]", source), dropHint());
    mount($(".lab-drop-area > .banner.bad", source), failureSays());
    return Boolean(c && a && r);
  });
  // Results can be typed in without any of it. What didn't come is asked for once more when the server answers again.
  const ready = learn().then((all) => { if (!all && !closed.signal.aborted) closed.signal.addEventListener("abort", whenBack(learn)); });
  if (chosenFirst.length) { await ready; useFiles(chosenFirst); }
}
