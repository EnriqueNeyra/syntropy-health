// Settings → General → Updates (for the server's owner): whether a newer release is out, how this installation gets
// it, and the choices to check for updates and to install them automatically. See app/services/updates.py.

import { get, post, put, whenBack } from "./api.js";
import { reload } from "./incoming.js";
import { busy as working, fmtSince, html, icon, mount, toast, askAgain } from "./ui.js";

const PROGRESS = {
  downloading: "Downloading the update…",
  waiting: "Downloaded. It installs when you close the window.",
  installing: "Installing… Syntropy Health reopens in a moment.",
};

const HOW = {
  app: "Download the new version and open it.",
  docker: "Run this where your docker-compose.yml is:",
  linux: "Run this on the server:",
  package: "Run this on the server:",
  source: "In your clone of the repository:",
};

function statusLine(u) {
  if (u.available) return `Syntropy Health ${u.latest.version} is available`;
  if (u.error && !u.checked_at) return html`Couldn't check for updates: ${u.error}`;
  if (!u.checked_at) return u.check ? "Not checked yet" : "Checking for updates is off";
  return `Version ${u.current} is the latest`;
}

function switchRow(id, title, hint, on, disabled = false) {
  return html`<label class="set-row"><div class="set-label"><div class="set-title">${title}</div><div class="set-hint">${hint}</div></div>
    <div class="set-control"><span class="switch"><input type="checkbox" id="${id}" ${on ? "checked" : ""} ${disabled ? "disabled" : ""}><span></span></span></div></label>`;
}

/** `askPassword()`, on a phone's screens, resolves to the password installing takes there (null: don't install). */
export async function renderUpdates(el, { askPassword } = {}) {
  let u;
  try { u = await get("/api/system/updates", {}, { fresh: true }); }
  catch (err) { askAgain(el, err, () => renderUpdates(el, { askPassword })); return; }
  el._askPassword = askPassword;
  draw(el, u);
}

function draw(el, u) {
  const m = u.method;
  const busy = u.progress && !["failed", "waiting"].includes(u.progress.state);
  const checked = [u.available ? `You have ${u.current}.` : "", u.checked_at ? `Checked ${fmtSince(u.checked_at)}.` : ""].filter(Boolean).join(" ");
  const failed = u.error && u.checked_at ? ` The last check failed: ${u.error}` : "";
  const notes = u.available && u.latest.url ? html` <a href="${u.latest.url}" target="_blank" rel="noopener">What's new</a>` : "";
  // Beside a version that's been found too: a newer one may have come out since.
  const check = html`<button class="btn btn-sm" data-upd="check" ${busy || !u.check_allowed ? "disabled" : ""}>Check now</button>`;
  let action = "";
  if (u.available && m.installs) {
    action = html`<button class="btn btn-sm btn-primary" data-upd="install" ${busy ? "disabled" : ""}>Install and restart</button>`;
  } else if (u.available && m.kind === "app") {
    action = html`<a class="btn btn-sm btn-primary" href="${u.latest.url}" target="_blank" rel="noopener">Download</a>`;
  }
  const autoHint = m.kind === "linux"
    ? "Overnight, by the installer's daily timer."
    : "Installed while the window is closed.";
  mount(el, html`
    <div class="set-row"><div class="set-label"><div class="set-title">${statusLine(u)}</div>
      <div class="set-hint">${checked}${failed}${notes}</div></div><div class="set-control">${check}${action}</div></div>
    ${u.progress ? html`<div class="banner upd-note ${u.progress.state === "failed" ? "bad" : "info"}">${icon(u.progress.state === "failed" ? "alert" : "download")}<div class="grow">
      ${u.progress.state === "failed" ? html`Couldn't install the update: ${u.progress.detail}` : PROGRESS[u.progress.state] || u.progress.state}</div></div>` : ""}
    ${u.available && m.command ? html`<div class="upd-how"><p class="small muted">${HOW[m.kind]}</p><pre class="raw upd-cmd">${m.command}</pre></div>` : ""}
    ${u.check_allowed ? switchRow("upd-check", "Check for updates", "Once a day, from GitHub. Nothing about you is sent.", u.check)
      : html`<p class="small muted upd-how">Update checks are off where this server is started (SYNTROPY_UPDATE_CHECK).</p>`}
    ${m.automatic && u.check_allowed ? switchRow("upd-auto", "Install updates automatically", autoHint, u.auto, !u.check) : ""}`);

  el.onclick = async (e) => {
    const b = e.target.closest("[data-upd]");
    if (!b) return;
    try {
      if (b.dataset.upd === "check") {
        const next = await working(b, () => post("/api/system/updates/check"));
        toast(next.available ? `Syntropy Health ${next.latest.version} is available` : next.error ? next.error : "You have the latest version", next.error && !next.available ? "bad" : undefined);
        draw(el, next);
        el.querySelector("[data-upd=check]")?.focus({ preventScroll: true });      // the one pressed has been drawn again
      } else {
        const password = el._askPassword ? await el._askPassword() : undefined;
        if (password === null) return;
        draw(el, await working(b, () => post("/api/system/updates/install", password ? { password } : {})));      // it asks GitHub first
        follow(el);
      }
    } catch (err) {
      // What's out may have changed since the page opened. If this can't be asked either, the card stays as it was.
      const now = b.dataset.upd === "install" ? await get("/api/system/updates", {}, { fresh: true }).catch(() => null) : null;
      if (now) draw(el, now);
      toast(err.message, now && !now.available ? undefined : "bad");
    }
  };
  el.onchange = async (e) => {
    const box = e.target;
    const key = box.id === "upd-check" ? "check" : box.id === "upd-auto" ? "auto" : null;
    if (!key) return;
    try {
      const next = await put("/api/system/updates", { [key]: box.checked });
      toast(key === "check" ? (box.checked ? "Checking for updates daily" : "Update checks are off")
        : (box.checked ? "Updates install automatically" : "Updates wait for you"));
      draw(el, next);
    } catch (err) { toast(err.message, "bad"); box.checked = !box.checked; }
  };
}

/** While the app downloads and installs: show its progress until it closes to install. */
function follow(el) {
  const poll = async () => {
    if (!el.isConnected) return;
    let u;
    try { u = await get("/api/system/updates", {}, { fresh: true }); }
    catch { whenBack(() => { if (el.isConnected) reload(); }); return; }     // the app is closing to install; it opens again with the new version
    draw(el, u);
    if (u.progress && u.progress.state !== "failed") setTimeout(poll, 1500);
  };
  setTimeout(poll, 1500);
}
