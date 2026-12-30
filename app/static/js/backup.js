// Backups in Settings, and restoring one, in Settings and on the first-run screen.
import { api, get } from "./api.js";
import { startAgain } from "./incoming.js";
import { $, fmtDateTime, html, icon, info as infoTip, modal, mount, plural, toast, hold, busy } from "./ui.js";

const fmtSize = (bytes) => (bytes >= 1024 ** 3 ? `${(bytes / 1024 ** 3).toFixed(1)} GB` : `${Math.max(1, Math.round((bytes || 0) / 1024 ** 2))} MB`);

function passphraseFields(min, { optional = false } = {}) {
  return html`
    <div class="field"><label class="label" for="bk-pass">${optional ? "New passphrase (leave empty to keep the one you chose)" : "Passphrase"}</label>
      <input class="input" id="bk-pass" type="password" autocomplete="new-password" minlength="${min}" placeholder="At least ${min} characters"></div>
    <div class="field"><label class="label" for="bk-pass2">Passphrase again</label>
      <input class="input" id="bk-pass2" type="password" autocomplete="new-password"></div>`;
}

function readPassphrase(root, min, { optional = false } = {}) {
  const value = $("#bk-pass", root).value;
  if (!value && optional) return null;
  if (value.length < min) throw new Error(`Choose a passphrase of at least ${min} characters.`);
  if (value !== $("#bk-pass2", root).value) throw new Error("The passphrases don't match.");
  return value;
}

/** On a phone's screens, which open without the password, what reaches everyone's records takes it. */
function passwordField(id) {
  return html`<div class="field"><label class="label" for="${id}">Your password</label>
    <input class="input" type="password" id="${id}" autocomplete="current-password" required></div>`;
}

// ------------------------------------------------------------------ a backup to download
export function openBackupDialog(info, onDone) {
  let finished = false;
  const m = modal({
    title: "Download a backup",
    dirty: true,
    onClose: () => { if (finished) onDone?.(); },      // redrawing the page closes dialogs, and this one has a link in it
    body: html`
      <p class="muted" style="margin-bottom:14px">Everything here, for everyone, in one file that restores on any computer.
        <b>Keep the passphrase somewhere other than the backup</b>: without it, nobody can open the file.</p>
      <div id="bk-fields">${passphraseFields(info.min_passphrase)}</div>
      ${info.needs_password ? passwordField("bk-password") : ""}
      <label class="checkbox small field"><input type="checkbox" id="bk-plain"><span>Don't encrypt it.</span></label>
      <div class="banner warn" id="bk-warn" hidden>${icon("shield")}<div class="grow"><p><b>Anyone who gets an unencrypted backup can read every record and use every saved sign-in.</b></p></div></div>
      <div id="bk-result"></div>`,
    footer: html`<button class="btn" data-cancel>Cancel</button><button class="btn btn-primary" data-make>Make the backup</button>`,
  });
  const plain = $("#bk-plain", m.el);
  plain.addEventListener("change", () => {
    $("#bk-warn", m.el).hidden = !plain.checked;
    $("#bk-fields", m.el).hidden = plain.checked;
    $("[data-make]", m.el).textContent = plain.checked ? "Make it without encryption" : "Make the backup";
  });
  $("[data-cancel]", m.el).addEventListener("click", m.close);
  $("[data-make]", m.el).addEventListener("click", async (e) => {
    let done;
    try {
      const body = plain.checked ? { unencrypted: true } : { passphrase: readPassphrase(m.el, info.min_passphrase) };
      const password = $("#bk-password", m.el);
      if (password) body.password = password.value;
      done = hold(e.currentTarget, "Making it…");
      const made = await api("/api/backups", { method: "POST", body, keepCache: true });
      m.setBody(html`<div class="bk-done">${icon("check")}<div class="grow"><p><b>Your backup is ready.</b> ${fmtSize(made.size_bytes)}, holding ${made.holds}.</p></div></div>
        ${made.left_out ? html`<div class="banner warn">${icon("alert")}<div class="grow"><p>${made.left_out}</p></div></div>` : ""}
        ${made.key === "setting" ? html`<p class="small" style="margin-top:12px">The key for saved sign-ins isn't in it. Keep your SYNTROPY_SECRET_KEY value with your backups. Records in it can be read without one, by anyone who has the file.</p>` : ""}
        <p class="small" style="margin-top:12px;overflow-wrap:anywhere">The file is called ${made.filename}.</p>
        <p class="small muted" style="margin-top:12px">Store it somewhere other than this computer. It still holds anything you delete later.</p>`);
      mount($(".modal-foot", m.el), html`<button class="btn" data-cancel>Close</button>
        <a class="btn btn-primary" href="${made.download}" download="${made.filename}">${icon("download")} Download</a>`);
      $("[data-cancel]", m.el).addEventListener("click", m.close);
      finished = true;
    } catch (err) { toast(err.message, "bad"); done?.(); }
  });
}

// ------------------------------------------------------------------ scheduled backups
export function scheduleText(s) {
  if (!s.enabled) return "Off";
  const when = s.every_hours === 24 ? "Every day" : "Every week";
  const last = s.state.last_success_at ? `Last: ${fmtDateTime(s.state.last_success_at)}, ${fmtSize(s.state.last_size_bytes)}.` : "None made yet.";
  return `${when} to ${s.folder}, keeping the last ${s.keep}. ${last}`;
}

export function openScheduleDialog(info, onDone) {
  const tip = infoTip;
  const s = info.schedule;
  const m = modal({
    title: "Scheduled backups",
    dirty: true,
    body: html`
      <div class="field"><label class="label" for="sc-folder">Folder</label>
        <input class="input" id="sc-folder" value="${s.folder || ""}" placeholder="${info.folder_example}" autocapitalize="off" spellcheck="false">
        <div class="hint">On the server's computer. Another drive is best.
          ${info.in_container ? html`<br><b>In a container, use a folder mounted from outside it, such as ${info.folder_example}.</b>` : ""}</div></div>
      <div class="row wrap" style="gap:12px">
        <div class="field grow"><label class="label" for="sc-every">How often</label><select class="input" id="sc-every">
          <option value="24" ${s.every_hours === 24 ? "selected" : ""}>Every day</option>
          <option value="168" ${s.every_hours === 168 ? "selected" : ""}>Every week</option></select></div>
        <div class="field grow"><label class="label" for="sc-keep">Keep the last</label>
          <input class="input" id="sc-keep" type="number" min="1" max="100" value="${s.keep}"></div></div>
      <div class="hint field" id="sc-room" role="status"></div>
      ${passphraseFields(info.min_passphrase, { optional: s.enabled })}
      ${info.needs_password ? passwordField("sc-password") : ""}
      <div class="hint">You'll need the passphrase to restore, so keep it somewhere else.${tip("The passphrase isn't saved. A key made from it is kept in the database, so backups can run with nobody here. That protects a lost drive or folder, not a backup from someone who can use this computer as you.", "the passphrase")}</div>`,
    footer: html`${s.enabled ? html`<button class="btn btn-danger" data-off>Turn off</button><span class="grow"></span>` : ""}
      <button class="btn" data-cancel>Cancel</button><button class="btn btn-primary" data-save>Save and back up now</button>`,
  });
  const keep = $("#sc-keep", m.el);
  const sayRoom = () => {         // a new one is made before the oldest goes
    $("#sc-room", m.el).textContent = keep.value >= 1 ? `Needs about ${fmtSize(info.about_bytes * (Number(keep.value) + 1))} of room: ${fmtSize(info.about_bytes)} each, and one more while it's made.` : "";
  };
  keep.addEventListener("input", sayRoom);
  sayRoom();
  $("[data-cancel]", m.el).addEventListener("click", m.close);
  $("[data-off]", m.el)?.addEventListener("click", (e) => busy(e.currentTarget, async () => {
    try {
      await api("/api/backups/schedule", { method: "DELETE", keepCache: true });
      m.close(); toast("Scheduled backups are off"); onDone();
    } catch (err) { toast(err.message, "bad"); }
  }));
  $("[data-save]", m.el).addEventListener("click", async (e) => {
    let done;
    try {
      const body = { folder: $("#sc-folder", m.el).value.trim(), every_hours: Number($("#sc-every", m.el).value), keep: Number($("#sc-keep", m.el).value),
                     passphrase: readPassphrase(m.el, info.min_passphrase, { optional: s.enabled }) };
      const password = $("#sc-password", m.el)?.value;
      if (info.needs_password && !password) throw new Error("Enter your password.");
      if (password) body.password = password;
      done = hold(e.currentTarget, "Backing up…");
      await api("/api/backups/schedule", { method: "PUT", body, keepCache: true });
      const after = await api("/api/backups/schedule/run", { method: "POST", body: password ? { password } : {}, keepCache: true });
      m.close();
      const { last_error: failed, left_out: leftOut } = after.schedule.state;
      toast(failed ? `Saved, but the backup failed: ${failed}` : leftOut ? `Saved, and a backup was made. ${leftOut}` : "Saved, and a backup was made", failed || leftOut ? "bad" : "good");
      onDone();
    } catch (err) { toast(err.message, "bad"); done?.(); }
  });
}

// ------------------------------------------------------------------ restoring
const KIND_TEXT = { "older-zip": "It's from an older version of Syntropy Health.", "database-only": "It's an older backup, holding only the database." };

/** Draws the steps inside ``root``. ``needsPassword``: a phone's screens, where restoring takes the password. */
export function restoreSteps(root, { onCancel, onRestored, needsPassword = false }) {
  let file = null;
  let keyFile = null;
  let passphrase = "";

  const start = (message) => {
    mount(root, html`
      ${message ? html`<div class="banner bad" style="margin-bottom:12px"><div class="grow"><p>${message}</p></div></div>` : ""}
      <div class="field"><label class="label" for="rs-file">Backup file</label>
        <input class="input" id="rs-file" type="file">
        <div class="hint">A .syntropy file, or a .zip or .db from an older version.</div></div>
      <div class="field"><label class="label" for="rs-pass">Passphrase, if it has one</label>
        <input class="input" id="rs-pass" type="password" autocomplete="off" value=""></div>
      <div class="row" style="gap:8px;justify-content:flex-end"><button class="btn" data-cancel type="button">Cancel</button>
        <button class="btn btn-primary" data-check type="button">Check this backup</button></div>`);
    if (file) {             // after a wrong passphrase, say: the file is still the one they chose
      const kept = new DataTransfer();
      kept.items.add(file);
      $("#rs-file", root).files = kept.files;
    }
    $("[data-cancel]", root).addEventListener("click", onCancel);
    $("[data-check]", root).addEventListener("click", () => {
      file = $("#rs-file", root).files[0];
      passphrase = $("#rs-pass", root).value;
      keyFile = null;
      if (!file) return toast("Choose the backup file first.", "bad");
      check();
    });
  };

  const check = async () => {
    mount(root, html`<p class="small"><span class="spinner"></span> Checking ${file.name}. A large backup can take a few minutes.</p>`);
    const form = new FormData();
    form.append("file", file);
    if (passphrase) form.append("passphrase", passphrase);
    if (keyFile) form.append("key_file", keyFile);
    try {
      report(await api("/api/restore/check", { method: "POST", form, keepCache: true }));
    } catch (err) { start(err.message); }
  };

  const report = (r) => {
    const made = r.created_at ? fmtDateTime(r.created_at) : "an unknown date";
    mount(root, html`
      <div class="bk-done">${icon("check")}<div class="grow"><p><b>This backup is complete and undamaged.</b> Made ${made}${r.app_version ? ` by version ${r.app_version}` : ""}.
        It holds ${r.holds}${r.counts.workouts ? `, ${plural(r.counts.workouts, "workout")}` : ""}${r.counts.journal ? `, ${plural(r.counts.journal, "journal entry", "journal entries")}` : ""}.</p>
        ${r.people.length ? html`<p class="small" style="margin-top:6px">People: ${r.people.join(", ")}</p>` : ""}
        ${r.connects ? html`<p class="small" style="margin-top:6px">Will be able to connect${r.connects.again ? " again" : ""}: ${r.connects.who}</p>` : ""}
        ${KIND_TEXT[r.kind] ? html`<p class="small" style="margin-top:6px">${KIND_TEXT[r.kind]}</p>` : ""}
        ${r.upgrade_needed ? html`<p class="small" style="margin-top:6px">It's upgraded to this version when restored.</p>` : ""}</div></div>
      ${r.left_out ? html`<div class="banner warn">${icon("alert")}<div class="grow"><p>${r.left_out}</p></div></div>` : ""}
      <div class="${r.key.ok ? "bk-done" : "banner warn"}">${icon("shield")}<div class="grow"><p>${r.key.message}</p>
        ${r.key.ok ? "" : html`<div class="field" style="margin-top:10px"><label class="label" for="rs-key">The secret.key file</label>
          <input class="input" id="rs-key" type="file"><button class="btn btn-sm" data-recheck type="button" style="margin-top:8px">Check again with this key</button></div>
          <label class="checkbox small field"><input type="checkbox" id="rs-nokey"><span>Restore anyway. Nobody can sign in until the key is fixed from this computer's command line.</span></label>`}</div></div>
      ${r.replaces ? html`<div class="banner warn" style="margin-bottom:12px"><div class="grow"><p><b>This replaces everything here now</b>: ${r.replaces.holds}, for everyone.
        Anything added since this backup is lost. What's here now is kept in a folder beside the data.</p></div></div>
        <div class="field"><label class="label" for="rs-type">Type RESTORE to go ahead</label><input class="input" id="rs-type" autocomplete="off"></div>` : ""}
      ${needsPassword ? passwordField("rs-password") : ""}
      <p class="small" style="margin-bottom:12px">${r.sign_in}</p>
      <div id="rs-failed" role="alert"></div>
      <div class="row" style="gap:8px;justify-content:flex-end"><button class="btn" data-cancel type="button">Cancel</button>
        <button class="btn ${r.replaces ? "btn-danger" : "btn-primary"}" data-apply type="button">Restore this backup</button></div>`);
    $("[data-cancel]", root).addEventListener("click", () => {
      api(`/api/restore/${encodeURIComponent(r.id)}`, { method: "DELETE", keepCache: true }).catch(() => {});
      onCancel();
    });
    $("[data-recheck]", root)?.addEventListener("click", () => {
      keyFile = $("#rs-key", root).files[0];
      if (!keyFile) return toast("Choose the secret.key file first.", "bad");
      api(`/api/restore/${encodeURIComponent(r.id)}`, { method: "DELETE", keepCache: true }).catch(() => {});
      check();
    });
    $("[data-apply]", root).addEventListener("click", async (e) => {
      const accept = !r.key.ok && $("#rs-nokey", root).checked;
      if (!r.key.ok && !accept) return toast("Add the key file, or choose to restore anyway.", "bad");
      if (r.replaces && $("#rs-type", root).value.trim() !== "RESTORE") return toast("Type RESTORE to go ahead.", "bad");
      const password = $("#rs-password", root)?.value;
      if (needsPassword && !password) return toast("Enter your password.", "bad");
      const done = hold(e.currentTarget, "Restoring…");
      try {
        const out = await api("/api/restore/apply", { method: "POST", body: { id: r.id, accept_key_problem: accept, ...(password ? { password } : {}) }, keepCache: true });
        mount(root, html`<div class="bk-done">${icon("check")}<div class="grow"><p><b>Restored: ${out.holds}.</b></p></div></div>
          <p style="margin-bottom:10px"><b>${out.sign_in}</b></p>
          ${out.connects ? html`<p style="margin-bottom:10px">Able to connect${out.connects.again ? " again" : ""}: ${out.connects.who}.</p>` : ""}
          <p class="small muted" style="margin-bottom:10px">Some sources may ask you to sign in again, and phones paired since the backup need pairing again.</p>
          ${out.safety_copy ? html`<p class="small muted" style="margin-bottom:12px">What was here before is kept in <code>${out.safety_copy}</code>.</p>` : ""}
          ${out.put_back_first ? html`<p class="small muted" style="margin-bottom:12px">${out.put_back_first}</p>` : ""}
          <div class="row" style="justify-content:flex-end"><button class="btn btn-primary" data-finish type="button">Continue to sign in</button></div>`);
        $("[data-finish]", root).addEventListener("click", onRestored);
      } catch (err) {
        if (err.status === 404) return start(err.message);
        // Not a toast: it can say where the only copy of someone's records is. So signing in again leaves it there too.
        if (err.status !== 401) mount($("#rs-failed", root), html`<div class="banner bad" style="margin-bottom:12px"><div class="grow"><p>${err.message}</p></div></div>`);
        done();
      }
    });
  };

  start();
}

export function openRestoreDialog({ needsPassword = false } = {}) {
  const m = modal({ title: "Restore from a backup", body: html`<div id="rs-steps"></div>` });
  restoreSteps($("#rs-steps", m.el), { onCancel: m.close, onRestored: startAgain, needsPassword });
}

// ------------------------------------------------------------------ what a download couldn't hold
/** A download says nothing to the page it's started from, so the page asks once it's made, and says which scan had files
    too damaged to go in, or that it stopped partway. */
export function tellLeftOut(link) {
  link.addEventListener("click", async () => {
    const ask = Array.from(crypto.getRandomValues(new Uint8Array(12)), (b) => b.toString(16).padStart(2, "0")).join("");
    const address = new URL(link.href);
    address.searchParams.set("ask", ask);
    link.href = address.href;
    for (let tries = 0; tries < 900 && link.isConnected; tries++) {
      await new Promise((r) => setTimeout(r, 2000));
      const r = await get(`/api/export/left-out/${ask}`, undefined, { fresh: true }).catch(() => null);
      if (!r?.made && !r?.stopped) continue;
      if (r.left_out || r.stopped) {
        const m = modal({ title: r.stopped ? "The download didn't finish" : "The download isn't complete",
          body: html`<p>${r.left_out || "Something went wrong on the server, so there's no file, or one that can't be opened. Try again; the server's log has the details."}</p>`, footer: html`<button class="btn" data-ok>Close</button>` });
        $("[data-ok]", m.el).addEventListener("click", m.close);
      }
      return;
    }
  });
}

// ------------------------------------------------------------------ an archive coming in
let comingIn = null;           // { profileId, name, status }: it goes on by itself while another page is open

/** Your data was opened again while an archive for this person is coming in: it's followed there. */
export function followArchive(profileId, status) {
  if (comingIn?.profileId !== profileId) return;
  comingIn.status = status;
  mount(status, sayComing(comingIn.name));
}
const sayComing = (name) => html`<p class="small" style="margin-top:8px"><span class="spinner"></span> Importing ${name}…</p>`;

export async function importArchive(file, profileId, status, onDone) {
  const mine = comingIn = { profileId, name: file.name, status };
  // Whoever left the page it was started on is told where they are.
  const here = () => mine.status.isConnected;
  const form = new FormData();
  form.append("file", file);
  form.append("profile_id", profileId);
  mount(status, sayComing(file.name));
  try {
    const { job_id: job } = await api("/api/imports/archive", { method: "POST", form });
    for (let missed = 0; ;) {
      await new Promise((r) => setTimeout(r, missed ? 3000 : 800));
      let state;
      // One look that got no answer says nothing about the import.
      try { state = await get(`/api/imports/${job}`, undefined, { fresh: true }); missed = 0; } catch (err) {
        if (err.status || (missed += 1) > 20) throw err;
        continue;
      }
      if (state.status === "error") throw new Error(state.error);
      if (state.status === "completed") {
        const r = state.result;
        const records = r.clinical?.inserted || 0;
        const kept = (r.clinical?.kept_both || 0);
        const missing = r.unread || r.warning;
        if (!here()) toast(missing ? `${file.name} was imported. ${r.unread ? `Couldn't be read: ${r.unread}.` : ""} ${r.warning || ""}`.trim() : `${file.name} was imported`, missing ? "bad" : "good");
        mount(mine.status, html`<div class="banner ${missing ? "warn" : "info"}" style="margin-top:8px">${icon(missing ? "alert" : "check")}<div class="grow"><p>Added ${plural(records, "record")}, ${plural(r.samples, "sample")},
          ${plural(r.workouts, "workout")}, ${plural(r.journal, "journal entry", "journal entries")}, ${plural(r.goals, "goal")} and ${plural(r.chats, "conversation")}.
          ${r.updated ? `Updated ${r.updated.toLocaleString()} with newer ones from the archive.` : ""}${r.newer_here ? ` Left out ${r.newer_here.toLocaleString()} older than what's here.` : ""}${kept ? ` ${plural(kept, "record")} differed from what's here, so both were kept.` : ""}${r.unread ? ` Couldn't be read: ${r.unread}.` : ""}${r.warning ? ` ${r.warning}` : ""}
          ${r.chats_skipped ? ` ${plural(r.chats_skipped, "older conversation")} didn't come in, because this person already has as many as can be kept. Delete some and import again to bring those in too.` : ""}</p></div></div>`);
        onDone?.();
        return;
      }
    }
  } catch (err) {
    if (!here()) toast(`${file.name} wasn't imported. ${err.message}`, "bad");
    mount(mine.status, html`<div class="banner bad" style="margin-top:8px"><div class="grow"><p>${err.message}</p></div></div>`);
  } finally { if (comingIn === mine) comingIn = null; }
}
