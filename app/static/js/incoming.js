// Files on their way into someone's record, kept apart from the page that shows them: leaving Sources loses none of those still
// waiting, one that can't be read doesn't hold up the rest, and coming back says how each one went.
import { api, get } from "./api.js";
import { state as appState } from "./app.js";
import { sourceMark } from "./brands.js";
import { html, icon, plural, toast } from "./ui.js";

const WORKING = ["waiting", "sending", "importing"];
const NOT_ADDED = ["failed", "skipped"];
const SIGNED_OUT_FIRST = "You were signed out before it was added. Add it again.";
const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
const signedInAs = () => (appState.status?.authenticated === false ? null : appState.status?.account?.id ?? "");

const queues = new Map();
/** One person's files, for whoever is signed in: someone else who signs in here isn't shown them. */
export function filesFor(profile) {
  const key = `${signedInAs()} ${profile.id}`;
  if (!queues.has(key)) queues.set(key, queue(profile, signedInAs()));
  return queues.get(key);
}

// Reloading or closing the window would lose what hasn't reached the server, so the browser asks first.
const unsent = () => [...queues.values()].some((q) => q.rows().some((r) => ["waiting", "sending"].includes(r.state)));
window.addEventListener("beforeunload", (e) => { if (unsent()) e.preventDefault(); });

function queue(profile, owner) {
  let rows = [];          // { id, name, state, say, notes, job }: the last batch, until it has been seen
  let page = null;        // { draw, refresh, visible } of Sources, while it's open
  let sending = false;
  let unseen = false;     // how it went was only drawn under a dialog, or under the sign-in screen
  let lastId = 0;
  let put = null;         // the interrupted import someone has already closed
  const busy = () => rows.some((r) => WORKING.includes(r.state));
  const add = (more) => {
    if (!busy()) rows = [];
    const added = more.map((r) => ({ id: ++lastId, state: "waiting", say: "", notes: [], ...r }));
    rows.push(...added);
    return added;
  };
  const set = (row, change) => { Object.assign(row, change); page?.draw(); };

  /** Once nothing is under way: said on the page if there's something to read, and otherwise in passing. */
  const settle = () => {
    if (busy() || !rows.length) { page?.draw(); return; }
    const missed = rows.filter((r) => NOT_ADDED.includes(r.state));
    const toRead = missed.length || rows.some((r) => r.keep) || (rows.length > 1 && rows.some((r) => r.state === "same"));
    if (!toRead) {
      const [only] = rows;
      if (rows.length > 1) toast(`${plural(rows.length, "file")} added.`, "good");
      else toast(only.say, only.state === "same" ? "" : "good");
      rows = [];
    } else if (!page) {
      const cutOff = rows.find((r) => r.head);
      if (missed.length) toast(`${missed.length > 1 ? `${missed.length} files weren't` : `${missed[0].name} wasn't`} added. Sources says why.`, "bad");
      else if (cutOff) toast(`${cutOff.head}. Sources says more.`, "bad");
      else toast(`${rows.length > 1 ? plural(rows.length, "file") : rows[0].name} added. Sources says more.`, "good");
    } else unseen = !page.visible();
    page?.draw();
  };

  /** An Apple Health export takes the server a while: how far it is, then how it went. */
  const watch = async (row) => {
    let misses = 0;
    for (;;) {
      await wait(page ? 800 : 3000);
      let job;
      try { job = await get(`/api/imports/${row.job}`, undefined, { fresh: true }); misses = 0; }
      catch (err) {
        // The server carries on without us, and the page finds the import again after signing in.
        if (err.status === 401) { rows = rows.filter((r) => r !== row); return; }
        // A moment without an answer (the server busy with a big import) isn't a failure; a lasting one is.
        if (err.status || ++misses > 10) { set(row, { state: "stopped", keep: true, head: "Lost touch with an import", say: `It may still be running. ${err.message}` }); return; }
        continue;
      }
      if (job.status === "error" || job.status === "interrupted") {
        if (job.processed) set(row, { state: "stopped", keep: true, head: "An import stopped partway", say: job.error });
        else set(row, { state: "failed", say: job.error });
        return;
      }
      if (job.status === "completed") { set(row, { ...outcome(job.result || {}), keep: true }); return; }
      set(row, { say: `Importing… ${plural(job.processed, "sample")} processed` });
    }
  };

  const sendOne = async (row) => {
    set(row, { state: "sending", say: "Adding…" });
    const form = new FormData();
    form.append("file", row.file);
    form.append("profile_id", profile.id);
    const r = await api("/api/imports/file", { method: "POST", form });
    row.file = null;
    if (r.job_id) {
      set(row, { state: "importing", job: r.job_id, say: "Importing…" });
      await watch(row);
      return;
    }
    const again = r.unchanged ? ` ${plural(r.unchanged, "record")} already here.` : "";
    const kept = r.kept_both ? ` ${plural(r.kept_both, "record")} differed from what's here, so both were kept.` : "";
    if (r.already_imported) set(row, { state: "same", say: "This file has already been imported, so nothing changed." });
    else if (r.warnings?.length) set(row, { state: "warned", keep: true, say: `Imported ${plural(r.records, "record")}.`, notes: r.warnings });
    else if (r.matched_earlier) set(row, { state: "added", say: `Updated the earlier import from this source: ${plural(r.inserted, "new record")}, ${plural(r.updated, "change")}${r.removed ? `, ${r.removed} taken back` : ""}.` });
    else set(row, { state: "added", say: `Imported ${plural(r.inserted, "new record")}.${again}${kept}` });
  };

  // One at a time, and an export is let finish first: two at once would each make the source they go in.
  const send = async () => {
    if (sending) return;
    sending = true;
    for (let row; (row = rows.find((r) => r.state === "waiting"));) {
      try {
        if (signedInAs() !== owner) throw Object.assign(new Error(SIGNED_OUT_FIRST), { status: 401 });
        await sendOne(row);
      } catch (err) {
        const out = err.status === 401;
        for (const r of out ? rows.filter((x) => ["waiting", "sending"].includes(x.state)) : [row]) set(r, { state: "failed", say: out ? SIGNED_OUT_FIRST : err.message, file: null });
      }
      if (["added", "warned", "same", "stopped"].includes(row.state)) page?.refresh();
    }
    sending = false;
    settle();
  };

  return {
    rows: () => rows,
    /** Takes files in. `problemWith` says what's wrong with one that can't be sent, or "". */
    add(files, problemWith) {
      add(files.map((file) => {
        const problem = problemWith(file);
        return problem ? { name: file.name, state: "failed", say: problem } : { name: file.name, file };
      }));
      page?.draw();
      if (rows.some((r) => r.state === "waiting")) send(); else settle();
    },
    /** What became of files that went in some other way: { name, state: "added" | "skipped", say }. */
    report(done) { add(done); settle(); },
    /** Finds an import again that another visit or another window started, or one a restart cut off in the last day. */
    async resume() {
      const { imports = [] } = await get("/api/imports", { profile: profile.id }, { fresh: true }).catch(() => ({}));
      // One brought in from Settings says how it's going there.
      const job = imports.find((j) => j.kind === "apple_health");
      if (!job || rows.some((r) => r.job === job.id || r.state === "sending")) return;      // one being sent may be this one
      if (["queued", "running"].includes(job.status)) {
        const [row] = add([{ name: job.filename, state: "importing", say: "Importing…", job: job.id }]);
        page?.draw();
        await watch(row);
        page?.refresh();
        settle();
      } else if (job.status === "interrupted" && job.finished_at > Date.now() / 1000 - 86400 && job.id !== put && !rows.length) {
        add([{ name: job.filename, state: "stopped", keep: true, head: "An import stopped partway", say: job.error, job: job.id }]);
        page?.draw();
      }
    },
    clear() { put = rows.find((r) => r.state === "stopped")?.job || put; rows = []; page?.draw(); },
    /** Sources is open: it draws what's here, until the function this returns is called. */
    show(shown) {
      page = shown;
      return () => {
        if (page !== shown) return;
        page = null;
        // Read, and the person has gone elsewhere. The same page drawn afresh (back in the window, signed in again) still shows it.
        if (busy()) return;
        if (unseen) settle(); else if (!location.hash.startsWith("#/sources")) rows = [];
        unseen = false;
      };
    },
  };
}

/** What an Apple Health export brought in, and what it left out. */
function outcome(r) {
  const leftAside = Object.values(r.types?.skipped || {}).reduce((a, b) => a + b, 0);
  const notes = [r.warning,
    r.flagged ? `Kept but out of your charts, because they can't be right: ${plural(r.flagged, "reading")}.` : "",
    r.rejected ? `Couldn't be read: ${plural(r.rejected, "row")}.` : "",
    r.clinical?.not_read ? `Couldn't be read: ${plural(r.clinical.not_read, "health record")}.` : "",
    r.unread ? `Couldn't be read: ${r.unread}.` : "",
    r.skipped_files?.length ? `Left out because they're far larger than an export's files should be: ${r.skipped_files.join(", ")}.` : "",
    leftAside ? `Skipped, as Syntropy Health doesn't use these kinds of record: ${plural(leftAside, "record")}.` : ""].filter(Boolean);
  const missing = r.warning || r.rejected || r.clinical?.not_read || r.unread || r.skipped_files?.length;
  return { state: missing ? "warned" : "added", notes,
    say: `Imported ${plural(r.inserted || 0, "new sample")} (${plural(r.samples || 0, "sample")} read)${r.clinical ? ` and ${plural(r.clinical.records, "clinical record")}` : ""}.` };
}

/** The batch in a few words. */
export function filesHeading(rows) {
  if (rows.some((r) => WORKING.includes(r.state))) return rows.length > 1 ? `Adding ${rows.length} files` : "Adding a file";
  const missed = rows.filter((r) => NOT_ADDED.includes(r.state)).length;
  if (missed) return rows.length === 1 ? "This file wasn't added" : missed === rows.length ? `These ${rows.length} files weren't added` : `${missed} of ${rows.length} files ${missed > 1 ? "weren't" : "wasn't"} added`;
  return rows.find((r) => r.head)?.head || (rows.some((r) => r.state === "warned") ? "Added, with something to check" : "Added");
}

/** The files as a group of rows, like the sources under it. */
export function filesList(rows) {
  if (!rows.length) return "";
  const working = rows.some((r) => WORKING.includes(r.state));
  return html`<section class="src-group"><header><h2>${filesHeading(rows)}</h2>
      ${working ? "" : html`<button type="button" class="btn btn-ghost btn-icon btn-sm" data-action="files-seen" aria-label="Dismiss" title="Dismiss">${icon("x")}</button>`}</header>
    <div class="src-rows">${rows.map((r) => html`<div class="src-row src-file" data-file="${r.id}">${sourceMark({ iconName: "records" })}
      <div class="src-main"><div class="src-title"><span class="src-name">${r.name}</span></div>
        <div class="${{ failed: "src-problem bad", stopped: "src-problem" }[r.state] || "src-line"}" data-say>${r.say || (r.state === "waiting" ? "Waiting" : "")}</div>
        ${r.notes.map((note) => html`<div class="${r.state === "warned" ? "src-problem" : "src-notes"}">${note}</div>`)}
        ${["sending", "importing"].includes(r.state) ? html`<div class="progress working"><div></div></div>` : ""}</div></div>`)}</div></section>`;
}
