// Files on their way into someone's record, kept apart from the page that shows them: leaving Sources loses none of those still
// waiting, one that can't be read doesn't hold up the rest, and coming back says how each one went.
import { api, get } from "./api.js";
import { appBridge, appCan, embedded, state as appState } from "./app.js";
import { sourceMark } from "./brands.js";
import { html, icon, plural, toast } from "./ui.js";

const WORKING = ["waiting", "sending", "importing"];
const NOT_ADDED = ["failed", "skipped"];
const SIGNED_OUT_FIRST = "You were signed out before it was added. Add it again.";
const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
export const signedInAs = () => (appState.status?.authenticated === false ? null : appState.status?.account?.id ?? "");

const queues = new Map();
/** One person's files, for whoever is signed in: someone else who signs in here isn't shown them. */
export function filesFor(profile) {
  const key = `${signedInAs()} ${profile.id}`;
  if (!queues.has(key)) queues.set(key, queue(profile, signedInAs()));
  return queues.get(key);
}

// Reloading or closing the window would lose what hasn't reached the server, so the browser asks first.
const scansGoing = new Set();         // discs and folders on their way from Scans, which sends its own
const scansLost = new Set();          // those whose session ended first
const unsent = () => scansGoing.size + [...queues.values()].flatMap((q) => q.rows()).filter((r) => ["waiting", "sending"].includes(r.state)).length;
let asked = false;
window.addEventListener("beforeunload", (e) => { if (unsent()) { asked = true; e.preventDefault(); } });
/** Scans: one more to send, from the moment it's added. `wanted` is false once the session it came in has ended: it's never sent
 * then, and `lost` says the server found that out. `done` is called when it's there, or with what went wrong. */
export function scansUnsent() {
  const one = { owner: signedInAs() };
  scansGoing.add(one);
  tellApp();
  return {
    wanted: () => scansGoing.has(one),
    done(problem) { if (!problem) scansLost.delete(one); if (scansGoing.delete(one)) tellApp(problem); },
    lost() { if (scansGoing.delete(one)) { scansLost.add(one); tellApp(); } },
  };
}

// An app that can keeps this page, once it's left, until it says there's nothing more to send, and shows the `problem` then.
let toldUnsent = 0;
function tellApp(problem) {
  if (!appCan("unsent")) return;
  const count = unsent();
  if (count === toldUnsent) return;
  toldUnsent = count;
  appBridge({ type: "unsent", count, ...(count || !problem ? {} : { problem }) });
}

/** The session has ended: what's still waiting is never sent, whoever signs in next, and doesn't hold up the page going. */
export function stopFiles() {
  for (const q of queues.values()) q.stop();
  for (const one of scansGoing) scansLost.add(one);
  scansGoing.clear();
  tellApp();
}
/** Reloads because someone is signed out, or may no longer see the same things: at once, with nothing asked. */
export function startAgain() { stopFiles(); reload(); }
/** The app's own reloads. Once someone has been asked and stayed, Firefox does nothing at a page's reload(), and a page that was
 * locked would stay on the screen: it goes to its own address then, which an empty "?" makes another one. */
export function reload() {
  if (!asked) location.reload();
  else location.replace(location.pathname + (location.href.split("#")[0].endsWith("?") ? "" : "?") + location.hash);
}
/** Signed in after all, or again: how it went is said now, to the one whose files they were. */
export function tellFiles() {
  for (const q of queues.values()) q.tell();
  const lost = [...scansLost].filter((one) => one.owner === signedInAs());
  lost.forEach((one) => scansLost.delete(one));
  if (lost.length) toast("You were signed out before your scans were added. Add them again.", "bad");
}

function queue(profile, owner) {
  let rows = [];          // { id, name, state, say, notes, job }: the last batch, until it has been seen
  let page = null;        // { draw, refresh, visible } of Sources, while it's open
  let sending = false;
  let ended = false;      // the session these came in has ended, and its owner isn't back yet
  let unseen = false;     // how it went was only drawn under a dialog, or came while they were signed out
  let lastId = 0;
  let put = null;         // the interrupted import someone has already closed
  const signedOut = () => ended || signedInAs() !== owner;
  const busy = () => rows.some((r) => WORKING.includes(r.state));
  const add = (more) => {
    if (!busy()) rows = [];
    const added = more.map((r) => ({ id: ++lastId, state: "waiting", say: "", notes: [], ...r }));
    rows.push(...added);
    return added;
  };
  const notAdded = () => {
    const missed = rows.filter((r) => NOT_ADDED.includes(r.state));
    if (!missed.length) return "";
    return missed.length > 1 ? `${missed.length} files weren't added to ${profile.name}'s records: ${missed.map((r) => r.name).join(", ")}.`
      : `${missed[0].name} wasn't added to ${profile.name}'s records. ${missed[0].say}`;
  };
  const set = (row, change) => { Object.assign(row, change); tellApp(notAdded()); page?.draw(); };
  const stop = () => { ended = true; for (const r of rows) if (["waiting", "sending"].includes(r.state)) set(r, { state: "failed", say: SIGNED_OUT_FIRST, file: null }); };

  /** Once nothing is under way: said on the page if there's something to read, and otherwise in passing. */
  const settle = () => {
    if (busy() || !rows.length) { page?.draw(); return; }
    // The names of someone's files are for them alone, not for the sign-in screen or whoever signs in next.
    if (signedOut()) { unseen = true; return; }
    const other = appState.profile?.id !== profile.id;       // someone else is on screen now
    const to = other ? ` to ${profile.name}'s records` : "";
    const sources = other ? `${profile.name}'s Sources` : "Sources";
    const missed = rows.filter((r) => NOT_ADDED.includes(r.state));
    const toRead = missed.length || rows.some((r) => r.keep) || (rows.length > 1 && rows.some((r) => r.state === "same"));
    if (!toRead) {
      const [only] = rows;
      if (rows.length > 1 || (other && only.state !== "same")) toast(`${rows.length > 1 ? plural(rows.length, "file") : only.name} added${to}.`, "good");
      else toast(other ? `${only.name} was already in ${profile.name}'s records.` : only.say, only.state === "same" ? "" : "good");
      rows = [];
    } else if (!page || other) {
      const cutOff = rows.find((r) => r.head);
      if (missed.length) toast(`${missed.length > 1 ? `${missed.length} files weren't` : `${missed[0].name} wasn't`} added${to}. ${sources} says why.`, "bad");
      else if (cutOff) toast(`${cutOff.head}. ${sources} says more.`, "bad");
      else toast(`${rows.length > 1 ? plural(rows.length, "file") : rows[0].name} added${to}. ${sources} says more.`, "good");
    } else unseen = !page.visible();
    page?.draw();
  };

  /** An Apple Health export or a scan takes the server a while: how far it is, then how it went. */
  const watch = async (row) => {
    let misses = 0;
    for (;;) {
      await wait(page ? 800 : 3000);
      let job;
      try { job = await get(`/api/imports/${row.job}`, undefined, { fresh: true }); misses = 0; }
      catch (err) {
        // The server carries on without us, and the page finds the import again after signing in.
        if (err.status === 401) { rows = rows.filter((r) => r !== row); stop(); return; }
        // A moment without an answer (the server busy with a big import) isn't a failure; a lasting one is.
        if (err.status || ++misses > 10) { set(row, { state: "stopped", keep: true, head: "Lost touch with an import", say: `It may still be running. ${err.message}` }); return; }
        continue;
      }
      if (job.status === "error" || job.status === "interrupted") {
        if (job.processed) set(row, { state: "stopped", keep: true, head: "An import stopped partway", say: job.error });
        else set(row, { state: "failed", say: job.error });
        return;
      }
      const scans = job.kind === "imaging";
      if (job.status === "completed") { set(row, { ...(scans ? scansOutcome : outcome)(job.result || {}), keep: true }); return; }
      set(row, { say: !scans ? `Importing… ${plural(job.processed, "sample")} processed`
        : job.result?.total ? `Reading ${job.processed.toLocaleString()} of ${plural(job.result.total, "image")}` : "Looking through the files…" });
    }
  };

  const sendOne = async (row) => {
    set(row, { state: "sending", say: "Adding…" });
    const form = new FormData();
    form.append("file", row.file);
    form.append("profile_id", profile.id);
    const r = await api(row.scan ? "/api/imports/imaging" : "/api/imports/file", { method: "POST", form });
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
        if (signedOut()) throw Object.assign(new Error(SIGNED_OUT_FIRST), { status: 401 });
        await sendOne(row);
      } catch (err) {
        if (err.status === 401) stop();
        else set(row, { state: "failed", say: err.message, file: null });
      }
      if (["added", "warned", "same", "stopped"].includes(row.state)) page?.refresh();
    }
    sending = false;
    settle();
  };

  return {
    rows: () => rows,
    /** Takes files in. `problemWith` says what's wrong with one that can't be sent, or "". `scan`: they're pictures of one. */
    add(files, problemWith, { scan = false } = {}) {
      add(files.map((file) => {
        const problem = problemWith(file);
        return problem ? { name: file.name, state: "failed", say: problem } : { name: file.name, file, scan };
      }));
      tellApp();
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
    stop,
    tell() {
      if (signedInAs() !== owner) return;
      ended = false;
      if (unseen && !page) { unseen = false; settle(); }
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
        const untold = unseen;
        unseen = false;
        if (untold) settle(); else if (!location.hash.startsWith("#/sources")) rows = [];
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

/** What a zip of scans brought in. Looking at them, and saying what they're of, is in Scans. */
function scansOutcome(r) {
  const added = (r.studies || []).filter((s) => s.series_added).length;
  return { state: added ? "added" : "same", say: added ? `Added ${plural(added, "scan")}.` : "These scans are already here, so nothing changed.",
    notes: [html`<a href="#/scans">Open Scans</a>`] };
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
  // In the phone apps a page opened from the menu ends when it's closed, and what it hasn't sent goes with it.
  const stay = embedded && !appCan("unsent") && rows.some((r) => ["waiting", "sending"].includes(r.state));
  return html`<section class="src-group"><header><h2>${filesHeading(rows)}</h2>
      ${working ? "" : html`<button type="button" class="btn btn-ghost btn-icon btn-sm" data-action="files-seen" aria-label="Dismiss" title="Dismiss">${icon("x")}</button>`}</header>
    ${stay ? html`<p class="src-stay">Stay on Sources until they've been sent.</p>` : ""}
    <div class="src-rows">${rows.map((r) => html`<div class="src-row src-file" data-file="${r.id}">${sourceMark({ iconName: "records" })}
      <div class="src-main"><div class="src-title"><span class="src-name">${r.name}</span></div>
        <div class="${{ failed: "src-problem bad", stopped: "src-problem" }[r.state] || "src-line"}" data-say>${r.say || (r.state === "waiting" ? "Waiting" : "")}</div>
        ${r.notes.map((note) => html`<div class="${r.state === "warned" ? "src-problem" : "src-notes"}">${note}</div>`)}
        ${["sending", "importing"].includes(r.state) ? html`<div class="progress working"><div></div></div>` : ""}</div></div>`)}</div></section>`;
}
