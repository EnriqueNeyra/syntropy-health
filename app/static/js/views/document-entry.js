// Add a document: a PDF, photo or scan kept as it is (a dentist's records, a letter, an X-ray), named and dated by the person.
// Nothing is taken out of it as results: a lab report goes through lab-entry.js, where each value is checked beside the page.
import { api, get } from "../api.js";
import { $, fieldsChanged, html, icon, modal, mount, toast } from "../ui.js";
import { cannotPickFiles, REPORT_FILES } from "./lab-entry.js";

const today = () => new Date().toLocaleDateString("en-CA");   // YYYY-MM-DD in local time

/** A name to start from: the file's, without its ending. "haynie_dental-records.pdf" is "haynie dental records". */
export const nameFromFile = (name) => String(name || "").replace(/\.[a-z0-9]{2,5}$/i, "").replace(/[_-]+/g, " ").replace(/\s+/g, " ").trim();

const sizeWords = (bytes) => (bytes >= 1048576 ? `${(bytes / 1048576).toFixed(1)} MB` : `${Math.max(1, Math.round(bytes / 1024))} KB`);

/**
 * The dialog. `file` is a document chosen before it opened (dropped on a box in Sources). `onSaved` is given what the
 * server said, which has the new record's id. One of several has its `place` among them, [2, 3], and `onClose` is told whether
 * the person is leaving the others too.
 */
export async function openDocumentEntry(profile, onSaved, { file: given = null, place = null, onClose = null } = {}) {
  let file = null;
  let failure = "";
  let offered = { kinds: [], max_bytes: 32 * 1024 * 1024 };

  let leavingRest = false;
  const more = place && place[0] < place[1];
  const m = modal({ title: place ? `Add a document (${place[0]} of ${place[1]})` : "Add a document", body: "",
    dirty: () => Boolean(file) || fieldsChanged(m.el), onClose: () => onClose?.(leavingRest),
    footer: html`${more ? html`<button class="btn btn-ghost" data-cancel-all>Cancel all</button><span class="grow"></span>` : ""}
      <button class="btn" data-cancel>${more ? "Skip" : "Cancel"}</button><button class="btn btn-primary" data-save>Save document</button>` });
  m.el.classList.add("doc-modal");
  m.el.querySelector("[data-cancel]").addEventListener("click", m.close);
  m.el.querySelector("[data-cancel-all]")?.addEventListener("click", () => { leavingRest = true; m.close(); });
  m.setBody(html`<form class="stack" id="doc-form" novalidate>
    <div id="doc-source"></div>
    <label class="field"><span class="label">Name</span>
      <input class="input" name="title" required maxlength="200" placeholder="e.g. Cleaning and X-rays"></label>
    <div class="grid grid-2">
      <label class="field"><span class="label">Date of the visit or document</span><input class="input" type="date" name="date" required max="${today()}"></label>
      <label class="field"><span class="label">What it is</span><select class="input" name="kind" required><option value="">Choose…</option></select></label>
    </div>
    <label class="field"><span class="label">Who it's from (optional)</span>
      <input class="input" name="source" maxlength="120" placeholder="e.g. your dentist's office"></label>
    <p class="hint">For a lab report, use <b>Add lab results</b> instead, so its values join your trends.</p>
    <p class="hint" data-reader-hint hidden></p>
  </form>`);
  const form = $("#doc-form", m.el);
  const source = $("#doc-source", m.el);

  const drawSource = () => {
    if (cannotPickFiles()) {
      mount(source, html`<div class="banner info"><div class="grow">The Android app can't open files yet. To add one, open <b>${location.origin}</b> in a browser.</div></div>`);
      return;
    }
    const touch = matchMedia("(pointer: coarse)").matches;
    if (file) {
      mount(source, html`<div class="doc-chosen">${icon("records")}
        <div class="grow truncate" title="${file.name}"><b>${file.name}</b><div class="small muted">${sizeWords(file.size)}</div></div>
        <label class="btn btn-sm">Choose another<input type="file" id="doc-file" accept="${REPORT_FILES}" aria-label="Choose another document"></label></div>`);
      return;
    }
    mount(source, html`<div class="stack">
      ${failure ? html`<div class="banner bad small" role="alert"><div class="grow">${failure}</div></div>` : ""}
      <label class="drop-zone doc-drop" data-doc-drop>
        ${icon("upload")}<div><b>${touch ? "Choose a document" : "Drop a document here, or click to choose one"}</b>
          <div class="small muted">PDF or photo, up to ${Math.floor(offered.max_bytes / 1048576)} MB.</div></div>
        <input type="file" id="doc-file" accept="${REPORT_FILES}" aria-label="Choose a document"></label>
      ${touch ? html`<label class="btn doc-camera">${icon("image")} Take a photo of a page
        <input type="file" id="doc-camera" accept="image/*" capture="environment" aria-label="Take a photo of a page"></label>` : ""}</div>`);
  };

  const useFile = (chosen) => {
    if (!chosen) return;
    if (chosen.size > offered.max_bytes) {
      failure = `That file is larger than ${Math.floor(offered.max_bytes / 1048576)} MB.`;
      file = null;
    } else {
      failure = "";
      file = chosen;
      if (!form.elements.title.value.trim()) form.elements.title.value = nameFromFile(chosen.name).slice(0, 200);
    }
    drawSource();
  };

  // The value is cleared each time, so choosing the same file again after a failure counts as a choice.
  m.el.addEventListener("change", (e) => {
    if (e.target.id === "doc-file" || e.target.id === "doc-camera") { const chosen = e.target.files[0]; e.target.value = ""; useFile(chosen); }
  });
  m.el.addEventListener("dragover", (e) => {
    if (!e.dataTransfer?.types?.includes("Files") || cannotPickFiles()) return;
    e.preventDefault();
    $("[data-doc-drop]", source)?.classList.add("over");
  });
  m.el.addEventListener("dragleave", (e) => { if (e.target === m.el) $("[data-doc-drop]", source)?.classList.remove("over"); });
  m.el.addEventListener("drop", (e) => {
    const dropped = e.dataTransfer?.files?.[0];
    if (!dropped || cannotPickFiles()) return;
    e.preventDefault();
    useFile(dropped);
  });

  const save = async (button) => {
    await ready;
    if (!file) { toast("Choose a file first.", "bad"); return; }
    if (!form.reportValidity()) return;
    const f = new FormData(form);
    const body = new FormData();
    body.append("file", file);
    body.append("entry", JSON.stringify({ profile_id: profile.id, title: String(f.get("title")).trim(), date: f.get("date"), kind: f.get("kind"),
      source: String(f.get("source") || "").trim() || null }));
    button.disabled = true;
    try {
      const res = await api("/api/documents", { method: "POST", form: body });
      // Kept either way. Where this computer can't read pictures, that's said: search won't find what the page says.
      toast(res.install ? "Saved. Its text couldn't be read here, so search finds it by name only." : "Saved", "good");
      m.close();
      if (onSaved) onSaved(res);
    } catch (err) { toast(err.message, "bad"); button.disabled = false; }
  };
  m.el.querySelector("[data-save]").addEventListener("click", (e) => save(e.currentTarget));
  form.addEventListener("submit", (e) => { e.preventDefault(); save(m.el.querySelector("[data-save]")); });

  drawSource();
  // What the dialog needs to know loads behind it and fills in. The file box isn't drawn again: a picker opened from it
  // hands its choice to that box, and to a new one in its place the choice would go nowhere.
  const ready = Promise.all([get("/api/documents/kinds"), get("/api/labs/reader")]).then(([k, reader]) => {
    offered = k;
    mount(form.elements.kind, [html`<option value="">Choose…</option>`, ...k.kinds.map((name) => html`<option value="${name}">${name}</option>`)]);
    const hint = $("[data-reader-hint]", m.el);
    if (!reader.ocr) {
      hint.hidden = false;
      mount(hint, html`This computer can't read photos and scanned pages yet, so search finds them by name only. ${reader.install}`);
    }
  }).catch((err) => { m.close(); toast(err.message, "bad"); });
  if (given) { await ready; useFile(given); }
}
