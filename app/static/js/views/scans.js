// Scans: medical images a person has brought in from a patient portal's download or an imaging disc.
// #/scans is the body and every study as a tile, newest first; #/scans/<id> opens one, full-bleed on black, with
// its series, the viewer, the radiologist's report and the person's own bookmarks.

import { api, del, get, patch, post, put, signedOut, streamed, unreachableMessage, whileThere, UPLOAD_GONE_AFTER } from "../api.js";
import { busy, confirmDialog, dialogOpen, dropdown, EASE_OUT, emptyState, facts, fmtDate, html, icon, info, loadInto, markdown, modal, mount, onAction, plural, prefersStill, sourceName, toast, isoDay, askAgain, hasWords, searchField } from "../ui.js";
import { tellLeftOut } from "../backup.js";
import { appBridge, haptic, nativeNav, setToolbar, sayAddress } from "../app.js";
import { createViewer, pictureOf, PLANE_NAMES } from "../scan-viewer.js";
import { createFigure } from "../scan-figure.js";
import { confirmAiProvider, confirmAiSummary, sentTo } from "../consent.js";
import { filesFromDrop, packFiles } from "../zip-store.js";
import { scansUnsent, signedInAs } from "../incoming.js";
import { noteHtml } from "../note-text.js";
import { cannotPickFiles } from "./lab-entry.js";
import { openRecord } from "./record-detail.js";

const NOTES = {
  missing: (n) => `${plural(n, "slice")} ${n === 1 ? "is" : "are"} missing from this series. Nothing was filled in.`,
  repeats: (n) => `${plural(n, "image")} taken at the same place ${n === 1 ? "is" : "are"} kept with the originals.`,
};
const NOT_DRAWN = "This series can't be shown here. Its original files are kept.";

const areaName = (study, areas) => {
  const area = areas.find((a) => a.id === study.body_area);
  if (!area) return "";
  return study.side && area.sided ? `${study.side === "left" ? "Left" : "Right"} ${area.name.toLowerCase()}` : area.name;
};
const titleOf = (study, areas) => {
  // Files that don't say what kind of scan they are go by their folder's name until the person says.
  if (study.from_files && !study.modalities.length && study.description) return study.description;
  const area = areaName(study, areas);
  const kind = area && study.kind === "Scan" ? "scan" : study.kind;       // "Left knee scan" until the person says what kind
  return area ? `${area} ${kind}` : kind;
};
const kindName = (kind) => (kind === "Scan" ? "Other" : kind);       // in the list of types: the ones whose kind isn't known
const posterOf = (study, seriesId) => `/api/scans/${study.id}/series/${seriesId}/poster`;
const megabytes = (bytes) => (bytes >= 1e9 ? `${(bytes / 1e9).toFixed(1)} GB` : `${Math.max(1, Math.round(bytes / 1e6))} MB`);
/** What a study holds, in words and as a fact: its images, or for one without any, its videos and models. */
const holds = (study) => [[study.images, "image", "Images"], [study.videos, "video", "Videos"], [study.models, "3D model", "3D models"]]
  .filter(([n], i, all) => n || (!i && !all.some(([m]) => m)));
const holdsWords = (study) => holds(study).map(([n, one]) => (n === 1 && one === "3D model" ? one : plural(n, one)));
const keyOf = (study) => (study.body_area ? `${study.body_area}:${study.side || ""}` : null);
const year = (study) => (study.date ? String(study.date).slice(0, 4) : "");
// A computer can choose a folder as well as files. Files aren't limited by kind: a disc's DICOM files often have no
// extension at all, and a phone's photo library can hold a scan's pictures and videos.
const canPickFolders = "webkitdirectory" in HTMLInputElement.prototype && !document.documentElement.hasAttribute("data-embedded")
  && window.matchMedia("(hover: hover)").matches;
const PHONE = window.matchMedia("(max-width: 820px)");
const SEARCH_FROM = 9;          // this many scans get a box to find one in
const FILTERS_FROM = 5;         // and this many, the filters: fewer are all in view anyway

// The picture a study was opened from, which grows into the viewer as it opens.
let flight = null;

export async function render(context) {
  if (!context.parts[0]) return renderList(context);
  const dark = goDark();
  try { return await renderStudy(context, decodeURIComponent(context.parts[0])); }
  finally {
    await dark.whole;
    if (context.el.isConnected) dark.lift(); else context.el.addEventListener("page-shown", dark.lift, { once: true });
  }
}

// ------------------------------------------------------------------ from a page to a scan's dark room, and back

const DARK_MS = 160;
const noMotion = () => prefersStill() || nativeNav || document.hidden;       // a phone app moves its own screens
const curtain = () => document.body.appendChild(Object.assign(document.createElement("div"), { className: "scan-dark" }));
const SLOW_TO_OPEN_MS = 700;
const working = (words) => html`<div class="scan-wait"><div class="progress working"><div></div></div><span role="status">${words}</span></div>`;

/** The page a scan is opened from goes dark, all but the picture that was pressed, and the scan comes up in that dark:
 * without it a light window turned black from one frame to the next. */
function goDark() {
  if (noMotion() || document.querySelector("#view.scan-room-page")) return { whole: null, lift() {} };
  const el = curtain();
  const whole = el.animate([{ opacity: 0 }, { opacity: 1 }], { duration: DARK_MS, easing: "ease-out", fill: "forwards" }).finished.catch(() => {});
  // On a slow server, dark alone looks like nothing is coming.
  const slow = setTimeout(() => mount(el, working("Opening the scan…")), SLOW_TO_OPEN_MS);
  const lift = () => {
    clearTimeout(slow);
    window.removeEventListener("hashchange", lift);
    if (!el.isConnected || el.dataset.lifting) return;
    if (document.querySelector("#view .scan-room")) { el.remove(); return; }       // as dark as this is
    fadeAway(el);
  };
  window.addEventListener("hashchange", lift);                                     // somewhere else was opened meanwhile
  return { whole, lift };
}
function fadeAway(el) {
  el.dataset.lifting = "1";
  const gone = () => el.remove();
  el.animate([{ opacity: 1 }, { opacity: 0 }], { duration: 200, easing: "ease-out", fill: "forwards" }).finished.then(gone, gone);
}
/** Leaving it: the room goes dark, and the next page comes up out of that once it's there. */
function leaveDark(room) {
  if (noMotion() || !room.isConnected) return 0;
  const el = curtain();
  el.animate([{ opacity: 0 }, { opacity: 1 }], { duration: DARK_MS, easing: "ease-out", fill: "forwards" });
  const watch = new MutationObserver(() => { if (!room.isConnected) end(); });
  const end = () => { watch.disconnect(); clearTimeout(late); fadeAway(el); };
  const late = setTimeout(end, 4000);
  watch.observe(document.body, { childList: true, subtree: true });
  return DARK_MS;
}

// ------------------------------------------------------------------ a moving preview

/**
 * A scan's preview, playing in `box` while it's on screen: a loop through its slices (made by the server when it came in)
 * or a turning 3D picture, both kept as one tall picture of frames. Still for people who ask for less motion, and while
 * the page is hidden. Without either, the poster.
 */
function playPreview(box, preview) {
  let player = preview.url ? playFrames(box, preview) : showPoster(box, preview.poster);
  let stopped = false;
  // A stack brought in before previews were made gets its loop now: the server makes it when it's first asked for.
  if (preview.make) {
    loopFrom(preview.make).then((loop) => {
      if (stopped || !loop) return;
      preview.onMade?.(loop);
      player.stop();
      player = playFrames(box, { ...preview, ...loop });
    });
  }
  return { stop() { stopped = true; player.stop(); }, still: () => player.still() };
}

function showPoster(box, poster) {
  mount(box, poster ? html`<img src="${poster}" alt="" decoding="async">` : "");
  return { stop() {}, still: () => box.querySelector("img") };
}

/** A loop the server makes on asking: read once, with how its frames are laid out, then shown from memory (the page's
 * rules allow pictures from data: addresses, not blob: ones). */
async function loopFrom(url) {
  try {
    const response = await fetch(url, { credentials: "same-origin", headers: { "X-Requested-With": "syntropy" } });
    if (!response.ok) return null;
    const [frames, width, height] = ["X-Frames", "X-Frame-Width", "X-Frame-Height"].map((h) => Number(response.headers.get(h)));
    if (!(frames > 0 && width > 0 && height > 0)) return null;
    const blob = await response.blob();
    const data = await new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(reader.result);
      reader.onerror = () => reject(reader.error);
      reader.readAsDataURL(blob);
    });
    return { url: data, frames, width, height };
  } catch { return null; }
}

function playFrames(box, { url, frames, width, height, bounce, fps, fill }) {
  const canvas = document.createElement("canvas");
  box.replaceChildren(canvas);
  const pen = canvas.getContext("2d");
  const image = new Image();
  image.decoding = "async";
  let k = 0, step = 1, timer = 0, seen = false, stopped = false;
  const still = prefersStill();
  const paint = () => {
    if (stopped || !image.naturalWidth) return;
    const ratio = Math.min(window.devicePixelRatio || 1, 2);
    const [w, h] = [Math.round(box.clientWidth * ratio), Math.round(box.clientHeight * ratio)];
    if (!w || !h) return;
    if (canvas.width !== w || canvas.height !== h) { canvas.width = w; canvas.height = h; }
    const fit = (fill ? Math.max : Math.min)(w / width, h / height);
    const [dw, dh] = [width * fit, height * fit];
    pen.clearRect(0, 0, w, h);
    pen.imageSmoothingQuality = "high";
    pen.drawImage(image, 0, k * height, width, height, (w - dw) / 2, (h - dh) / 2, dw, dh);
  };
  const next = () => {
    if (bounce) { if (k + step >= frames || k + step < 0) step = -step; k += step; }
    else k = (k + 1) % frames;
    paint();
  };
  const run = () => {
    clearInterval(timer);
    timer = 0;
    if (!stopped && !still && seen && !document.hidden && image.naturalWidth) timer = setInterval(next, 1000 / fps);
  };
  image.onload = () => { k = still ? Math.floor(frames / 2) : 0; paint(); run(); };
  image.src = url;
  const watcher = new IntersectionObserver(([entry]) => { seen = entry.isIntersecting; run(); });
  watcher.observe(box);
  const sizes = new ResizeObserver(paint);
  sizes.observe(box);
  document.addEventListener("visibilitychange", run);
  return {
    stop() { stopped = true; clearInterval(timer); watcher.disconnect(); sizes.disconnect(); document.removeEventListener("visibilitychange", run); },
    still: () => canvas,
  };
}

/** What a series plays in a preview: its turning picture, else its slice loop, else its poster. */
function previewOf(study, series) {
  const base = `/api/scans/${study.id}/series/${series.id}`;
  const poster = series.poster ? posterOf(study, series.id) : null;
  if (series.turntable) return { url: `${base}/turntable`, frames: series.turntable.frames, width: series.turntable.width, height: series.turntable.height, bounce: false, fps: 12, poster };
  if (series.loop) return { url: `${base}/loop`, frames: series.loop.frames, width: series.loop.width, height: series.loop.height, bounce: true, fps: 10, poster };
  if (series.volume) return { make: `${base}/loop`, bounce: true, fps: 10, poster, onMade: ({ frames, width, height }) => { series.loop = { frames, width, height }; } };
  return { poster };
}

// ------------------------------------------------------------------ bringing scans in

/** What's coming in, by person. It carries on while another page is open, and Scans shows how far it is on the way back. */
const arrivals = new Map();

function arrivalsOf(profile) {
  const key = `${signedInAs()} ${profile.id}`;
  if (!arrivals.has(key)) arrivals.set(key, arrival(profile, signedInAs()));
  return arrivals.get(key);
}

function arrival(profile, owner) {
  let page = null;            // { show, finished } of Scans, while it's open on this person
  let now = "";               // what it's showing: how far it is
  const jobs = new Set();     // the server's imports already followed here
  let far = ["", null];       // the same in words, and how far
  let waiting = 0;            // how many more were added meanwhile
  let cutOff = [];            // the ones a restart cut off, while the page says so
  let said = [];              // how earlier ones went, [words, tone]: there until it's put away, whatever else is coming in
  let underWay = 0;
  const show = (content) => { now = content; page?.show(now, said); };
  const tell = (text, fraction) => { far = [text, fraction]; show(progress(text, fraction, waiting)); };
  const say = (words, tone = "bad") => {
    now = "";
    if (signedInAs() !== owner) return;         // how it went is only for the one who added them
    if (!page) { toast(words, tone === "bad" ? "bad" : ""); return; }
    if (!said.some(([before]) => before === words)) said.push([words, tone]);
    show("");
  };
  const finished = async (result, leftOut) => {
    now = "";
    if (signedInAs() !== owner) return;
    const fresh = result.studies.filter((s) => s.series_added).length;
    if (page) await page.finished(result, leftOut, (words, tone) => { if (words) say(words, tone); else show(""); });
    else toast(fresh ? `${plural(fresh, "scan")} added.` : "These scans are already here.", fresh ? "good" : "");
  };

  const watch = async (jobId, leftOut = 0) => {
    jobs.add(jobId);
    let misses = 0;
    for (;;) {
      await new Promise((resolve) => setTimeout(resolve, page ? 700 : 3000));
      let job;
      try { job = await get(`/api/imports/${jobId}`, undefined, { fresh: true }); misses = 0; }
      catch (err) {
        if (err.status) throw err;
        // Until it answers again: what's coming in carries on there.
        if (++misses === 10) { if (page) show(outcome(err.message)); else say(err.message); }
        continue;
      }
      if (job.status === "error" || job.status === "interrupted") { say(job.error); return; }
      if (job.status === "completed") { await finished(job.result, leftOut); return; }
      const total = job.result?.total;
      tell(total ? `Reading ${job.processed.toLocaleString()} of ${plural(total, "image")}` : "Looking through the files…", total ? job.processed / total : null);
    }
  };

  // Signed out meanwhile, there's nobody to tell: the server carries on, and Scans finds it again.
  const follow = (jobId, leftOut) => watch(jobId, leftOut).catch((err) => { now = ""; if (err.status !== 401) say(err.message || String(err)); });

  const bringIn = async (entries, sending) => {
    if (!sending.wanted()) return;
    let problem = "";
    let job;
    try {
      const upload = await packed(entries, tell);
      if (!sending.wanted()) { now = ""; return; }
      if (!upload) { problem = "No scans were found. Add the zip from your patient portal, or the whole folder or disc you were given."; return; }
      const form = new FormData();
      form.append("file", upload.file, upload.name);
      form.append("profile_id", profile.id);
      tell("Uploading…", 0);
      job = { id: (await send("/api/imports/imaging", form, (fraction) => tell("Uploading…", fraction))).job_id, leftOut: upload.skipped || 0 };
      tell("Looking through the files…", null);
    } catch (err) {
      problem = err.message || String(err);
      if (err.status === 401) sending.lost();        // they're told once they're back
    } finally {
      const wanted = sending.wanted();
      if (job || problem) sending.done(problem);
      if (problem && wanted) say(problem); else if (problem) now = "";
    }
    if (job) await follow(job.id, job.leftOut);
  };
  // One at a time: more chosen or dropped while some are coming in wait their turn.
  let turn = Promise.resolve();
  const inTurn = (work) => {
    if (underWay++) { waiting++; if (now) tell(...far); }
    turn = turn.then(() => { waiting = Math.max(0, underWay - 1); return work(); }).catch(() => {}).then(() => { underWay--; });
  };

  return {
    add(entries) {
      if (!entries.length) return;
      const sending = scansUnsent();
      if (!underWay) said = [];
      inTurn(() => bringIn(entries, sending));
    },
    /** An import started in another window, or before this page was loaded: it carries on at the server. One a restart cut
     * off in the last day is said until it's put away. */
    async resume() {
      const { imports = [] } = await get("/api/imports", { profile: profile.id }, { fresh: true }).catch(() => ({}));
      const scans = imports.filter((job) => job.kind === "imaging");           // the newest first
      const last = scans[0];
      if (last && !now && !jobs.has(last.id) && ["queued", "running"].includes(last.status)) inTurn(() => follow(last.id));
      const cut = scans.filter((job, n) => job.status === "interrupted" && job.finished_at > Date.now() / 1000 - 86400 && !jobs.has(job.id)
        && !scans.slice(0, n).some((later) => later.status === "completed" && later.filename === job.filename));
      if (cut.length && page) {
        cutOff = cut.map((job) => job.id);
        const still = now;
        say(cut[0].error);
        if (still) show(still);
      }
    },
    /** What was said is put away. */
    seen() { cutOff.forEach((id) => jobs.add(id)); cutOff = []; said = []; show(now); },
    /** Scans is open: it shows what's here, until the function this returns is called. */
    show(shown) {
      page = shown;
      if (now || said.length) page.show(now, said);
      return () => {
        if (page === shown) page = null;
        if (!underWay) said = [];
      };
    },
  };
}

// ------------------------------------------------------------------ the list: the body, and every scan

async function renderList({ el, state, params }) {
  const profile = state.profile;
  const manages = profile.access === "manage";
  const canAdd = manages && !cannotPickFiles();
  let left = false;
  let data = { studies: [], areas: [] };
  let figure = null;
  const full = new Map();                  // studies read in full, for what they play, by id
  // Kept in the address: Back from a scan is to the ones it was found among.
  const chosen = { area: params?.get("part") || null, kinds: params?.getAll("kind") || [], year: params?.get("year") || "", sort: params?.get("sort") === "oldest" ? "oldest" : "newest", q: params?.get("q") || "" };
  const syncAddress = () => {
    const p = new URLSearchParams();
    if (chosen.q.trim()) p.set("q", chosen.q.trim());
    if (chosen.area) p.set("part", chosen.area);
    for (const kind of chosen.kinds) p.append("kind", kind);
    if (chosen.year) p.set("year", chosen.year);
    if (chosen.sort !== "newest") p.set("sort", chosen.sort);
    if (!left && !/^#\/scans\/./.test(location.hash)) sayAddress(`#/scans${p.size ? `?${p}` : ""}`);
  };

  mount(el, html`
    <div class="page-head"><div><h1>Scans</h1></div>
      ${canAdd ? html`<button class="btn btn-primary" type="button" data-action="add" id="scan-add">${icon("plus")}<span>Add scans</span></button>` : ""}</div>
    <input type="file" id="scan-files" multiple hidden>
    <input type="file" id="scan-folder" webkitdirectory hidden>
    <div id="scan-import" role="status"></div>
    <div id="scan-list"><div class="scan-home" aria-hidden="true"><section class="scan-body"></section>
      <div class="scan-right"></div></div></div>`);
  const list = el.querySelector("#scan-list");
  const box = el.querySelector("#scan-import");
  const show = (content, said = []) => { if (!left) mount(box, html`${content}${said.map(([words, tone]) => outcome(words, tone))}`); };

  const visible = () => {
    const found = data.studies.filter((s) => (!chosen.area || keyOf(s) === chosen.area) && (!chosen.kinds.length || chosen.kinds.includes(s.kind))
      && (!chosen.year || year(s) === chosen.year)
      && hasWords(`${titleOf(s, data.areas)} ${areaName(s, data.areas)} ${s.kind} ${s.place || ""} ${s.description || ""} ${s.date ? fmtDate(s.date) : ""}`, chosen.q.trim()));
    // A scan with no date comes last, whichever way they go.
    const way = chosen.sort === "oldest" ? 1 : -1;
    return found.sort((a, b) => !a.date - !b.date || way * String(a.date || "").localeCompare(String(b.date || "")));
  };

  /** Each part of the body with scans: the labels beside the figure. */
  const labelsOf = (studies) => {
    const groups = new Map();
    for (const s of studies) {
      const key = keyOf(s);
      if (!key) continue;
      const g = groups.get(key) || { area: s.body_area, side: s.side || null, name: areaName(s, data.areas), count: 0 };
      g.count++;
      groups.set(key, g);
    }
    return [...groups.values()];
  };

  /** What the figure is lit over while nothing is pointed at: the part that was chosen. */
  const lightUp = () => {
    const [area, side] = chosen.area ? chosen.area.split(":") : [];
    figure?.light(area || null, side || null);
  };

  const draw = async () => {
    data = await get("/api/scans", { profile: profile.id }, { fresh: true });
    if (left) return;
    figure?.destroy();
    figure = null;
    playIn(null);
    const any = data.studies.length > 0;
    const labels = labelsOf(data.studies);
    const addAbove = el.querySelector("#scan-add");
    if (addAbove) addAbove.hidden = !any;             // with none yet, the button is in the middle of the page
    mount(list, html`<div class="scan-home">
      <section class="scan-body ${labels.length ? "" : "scan-body-bare"}" aria-label="Your body">
        <div class="scan-figure"></div>
        <span class="scan-body-side">Right</span><span class="scan-body-side">Left</span>
      </section>
      <div class="scan-right">${any ? html`
        <div id="scan-unchecked"></div>
        <div class="scan-bar-list" id="scan-filters"></div>
        <div class="scan-grid" id="scan-tiles"></div>` : html`
        <div class="card">${emptyState("No scans yet", !manages ? "CTs, MRIs, X-rays and other scans show up here." : cannotPickFiles()
          ? html`The Android app can't open files yet. To add scans, open <b>${location.origin}</b> in a browser.`
          : "A zip from your patient portal, an imaging disc, or the scan's own files.",
        canAdd ? html`<button class="btn btn-primary" type="button" data-action="add">${icon("plus")}<span>Add scans</span></button>` : "")}</div>`}</div>
    </div>`);
    figure = createFigure(list.querySelector(".scan-figure"), {
      figure: data.figure, labels: true, oneSide: PHONE.matches && labels.length > 0,
      onHover: (area, side) => { if (area) figure.light(area, side); else lightUp(); },
      onChoose: (area, side) => {
        const key = `${area}:${side || ""}`;
        chosen.area = chosen.area === key ? null : key;
        refresh();
      },
    });
    figure.setLabels(labels);
    if (any) { drawUnchecked(); refresh(); drawPictures(); }
  };

  /** A model or a video comes in without a picture, which only a browser can draw: they're drawn here, one after another. */
  let drawing = false;
  const drawPictures = async () => {
    if (drawing || profile.access !== "manage") return;
    drawing = true;
    for (const study of data.studies.filter((s) => !s.cover_series_id && (s.videos || s.models))) {
      let blob = null, series = null;
      try {
        series = coverOf(study, await wholeOf(study));
        const base = `/api/scans/${study.id}/series/${series.id}`;
        if (left) break;
        blob = await pictureOf(series.video ? { video: { url: `${base}/video` } } : { model: { url: `${base}/model`, name: `model.${series.model.format || "stl"}` } });
        if (blob) await api(`${base}/poster`, { method: "POST", form: blob, keepCache: true });
      } catch { blob = null; }
      if (left) break;
      if (!blob) continue;
      full.delete(study.id);
      study.cover_series_id = series.id;
      const well = list.querySelector(`.scan-tile[data-study="${study.id}"] .scan-well`);
      well?.querySelector("svg")?.replaceWith(Object.assign(new Image(), { src: posterOf(study, series.id), alt: "", decoding: "async" }));
    }
    drawing = false;
  };

  /** The scans whose part of the body nobody has confirmed: asked about once, above them all. */
  const unchecked = () => (profile.access === "manage" ? data.studies.filter((s) => !s.confirmed) : []);
  const drawUnchecked = () => {
    const n = unchecked().length;
    mount(list.querySelector("#scan-unchecked"), n ? html`<div class="banner scan-ask-check"><div class="grow">Confirm the details of ${n === 1 ? "one scan" : `${n} scans`}</div>
      <button class="btn btn-sm" type="button" data-action="check">Review</button></div>` : "");
  };

  /** The filters and the tiles, for what's chosen. */
  const refresh = () => {
    const shown = visible();
    syncAddress();
    figure?.choose(chosen.area);
    lightUp();
    drawFilters(shown);
    drawTiles(shown);
  };

  const drawFilters = (shown) => {
    const bar = list.querySelector("#scan-filters");
    if (!bar) return;
    // What's chosen always shows, however few scans there are: the address keeps it, and scans can have been deleted since.
    bar.hidden = data.studies.length < FILTERS_FROM && !(chosen.area || chosen.kinds.length || chosen.year || chosen.q);
    if (bar.hidden) { mount(bar, ""); return; }
    const areaLabel = chosen.area && labelsOf(data.studies).find((l) => `${l.area}:${l.side || ""}` === chosen.area)?.name;
    const kinds = [...new Set(data.studies.filter((s) => !chosen.area || keyOf(s) === chosen.area || chosen.kinds.includes(s.kind)).map((s) => s.kind))];
    const years = [...new Set(data.studies.map(year).filter(Boolean))].sort().reverse();
    const many = data.studies.length >= FILTERS_FROM;
    // The field stays as it is while it's typed in: put in anew at each letter, a phone's keyboard lost some of them.
    if (!bar.querySelector(".filters-row")) {
      mount(bar, html`${data.studies.length >= SEARCH_FROM || chosen.q ? searchField({ id: "scan-find", says: "Find a scan", value: chosen.q, look: "scan-search", more: html`autocorrect="off" data-find` }) : ""}<div class="filters-row"></div>`);
      const find = bar.querySelector("[data-find]");
      find?.addEventListener("input", () => { chosen.q = find.value; refresh(); });
      find?.addEventListener("keydown", (ev) => { if (ev.key === "Enter") find.blur(); });       // the results are there already: the keyboard goes
      // On a phone the figure makes way while looking for a scan, so what's found shows above the keyboard.
      const home = list.querySelector(".scan-home");
      const looking = () => home.classList.toggle("scan-home-finding", document.activeElement === find || Boolean(chosen.q));
      for (const event of ["focus", "input"]) find?.addEventListener(event, looking);
      find?.addEventListener("blur", () => setTimeout(looking, 300));            // after a tap on what was found has landed
      if (find) looking();
    }
    mount(bar.querySelector(".filters-row"), html`
        ${areaLabel ? html`<button class="filter-btn on" type="button" data-action="clear-area" aria-label="${areaLabel}: show every part of the body">
          <span class="truncate">${areaLabel}</span>${icon("x")}</button>` : ""}
        ${(many && kinds.length > 1) || chosen.kinds.length ? html`<button class="filter-btn ${chosen.kinds.length ? "on" : ""}" type="button" data-action="filter-kind" aria-haspopup="menu">
          <span class="truncate">${chosen.kinds.length === 1 ? kindName(chosen.kinds[0]) : "Type"}</span>${chosen.kinds.length > 1 ? html`<span class="filter-n">${chosen.kinds.length}</span>` : ""}${icon("chevronDown")}</button>` : ""}
        ${many || chosen.year ? html`<button class="filter-btn ${chosen.year || chosen.sort === "oldest" ? "on" : ""}" type="button" data-action="filter-year"
          aria-haspopup="menu" aria-label="Date and order"><span class="truncate">${chosen.year || (chosen.sort === "oldest" ? "Oldest first" : years.length ? "Date" : "Order")}</span>${icon("chevronDown")}</button>` : ""}
        <span class="filters-end"><span class="filters-count" role="status">${plural(shown.length, "scan")}</span></span>`);
  };

  // data-screen: in the iPhone app, a scan opens as a screen of its own, with Back to the list.
  const tile = (s) => html`<a class="card scan-tile" href="#/scans/${s.id}" data-study="${s.id}" data-screen>
      <span class="scan-well">${s.cover_series_id ? html`<img src="${posterOf(s, s.cover_series_id)}" alt="" loading="lazy" decoding="async">` : icon("layers")}<span class="scan-well-play"></span></span>
      <div class="scan-tile-text">
        <b>${titleOf(s, data.areas)}</b>
        ${facts(...(s.date ? [fmtDate(s.date)] : holdsWords(s)), s.three_d && "3D", s.marks && plural(s.marks, "bookmark"))}
        ${s.place ? html`<div class="meta scan-tile-place">${s.place}</div>` : ""}</div></a>`;

  const drawTiles = (shown) => {
    const grid = list.querySelector("#scan-tiles");
    if (!grid) return;
    playIn(null);
    mount(grid, shown.length ? shown.map(tile) : html`<div class="scan-none">${emptyState("No scans match", "", html`<button class="btn" type="button" data-action="clear-all">Clear filters</button>`)}</div>`);
  };

  /** A study with its series, which say what it plays. */
  const wholeOf = async (study) => {
    if (!full.has(study.id)) full.set(study.id, get(`/api/scans/${study.id}`).catch((err) => { full.delete(study.id); throw err; }));
    return full.get(study.id);
  };
  const coverOf = (study, whole) => {
    const series = whole.series_list.filter((s) => s.shown && (s.volume || s.pictures.length || s.model || s.video));
    return series.find((s) => s.id === study.cover_series_id) || series[0] || null;
  };

  // Pointing at a tile lights its part of the body, and resting on it a moment plays it, there in the tile.
  let dwell = 0;
  let pointed = null;
  let playing = null;                      // the tile's own preview, while it's pointed at
  const playIn = (tileEl) => {
    clearTimeout(dwell);
    playing?.stop();
    playing?.box.replaceChildren();
    playing = null;
    const study = tileEl && data.studies.find((s) => s.id === tileEl.dataset.study);
    if (!study || PHONE.matches || prefersStill() || !window.matchMedia("(hover: hover)").matches) return;
    dwell = setTimeout(async () => {
      let whole;
      try { whole = await wholeOf(study); } catch { return; }
      const cover = coverOf(study, whole);
      if (left || pointed !== tileEl || !cover || !tileEl.isConnected) return;
      const box = tileEl.querySelector(".scan-well-play");
      const what = previewOf(study, cover);
      if (what.url || what.make) playing = { box, ...playPreview(box, { ...what, poster: null, fill: true }) };
    }, 140);
  };
  const pointAt = (tileEl) => {
    if (tileEl === pointed) return;
    pointed = tileEl;
    const study = tileEl && data.studies.find((s) => s.id === tileEl.dataset.study);
    if (study) figure?.light(study.body_area || null, study.side || null); else lightUp();
    playIn(tileEl);
  };
  list.addEventListener("pointerover", (ev) => pointAt(ev.target.closest?.(".scan-tile") || null));
  list.addEventListener("pointerleave", () => pointAt(null));
  list.addEventListener("focusin", (ev) => pointAt(ev.target.closest?.(".scan-tile") || null));
  list.addEventListener("focusout", (ev) => { if (!ev.relatedTarget) pointAt(null); });
  // Opening a study: its picture grows into the viewer. That's its poster, the slice the viewer opens at, even while the
  // picture is playing.
  list.addEventListener("click", (ev) => {
    const link = ev.target.closest?.(".scan-tile");
    if (!link || ev.defaultPrevented || ev.button || ev.metaKey || ev.ctrlKey || ev.shiftKey || ev.altKey) return;
    const study = data.studies.find((s) => s.id === link.dataset.study);
    const rect = link.querySelector(".scan-well").getBoundingClientRect();
    flight = study?.cover_series_id && rect.width ? { rect, src: posterOf(study, study.cover_series_id), at: performance.now() } : null;
  });

  const coming = arrivalsOf(profile);
  const letGo = coming.show({ show, finished: async (result, leftOut, tell) => {
    tell(...howItWent(result, profile, state));
    full.clear();
    await draw();
    const toCheck = result.studies.filter((s) => !s.confirmed);
    // Not over a dialog that's open, as when two lots were brought in: the banner has them.
    if (toCheck.length && !left && !dialogOpen()) openCheck(toCheck, data, state, { others: result.not_images + result.unreadable + leftOut, after: draw });
  } });

  const chooseFrom = (button, options, current, pick) => dropdown(button, options.map(([value, label]) => ({
    label, icon: current(value) ? "check" : "", run: () => { pick(value); refresh(); } })));
  const stop = onAction(el, {
    add: (_, button) => {
      // A phone has no folders to choose, and its file picker only opens straight from a tap.
      if (!canPickFolders) { el.querySelector("#scan-files").click(); return; }
      dropdown(button, [
        { label: "Files", icon: "upload", run: () => el.querySelector("#scan-files").click() },
        { label: "A folder or a disc", icon: "list", run: () => el.querySelector("#scan-folder").click() },
      ]);
    },
    "clear-area": () => { chosen.area = null; refresh(); },
    "clear-all": () => {
      Object.assign(chosen, { area: null, kinds: [], year: "", q: "" });
      const find = list.querySelector("[data-find]");
      if (find) { find.value = ""; find.dispatchEvent(new Event("input", { bubbles: true })); } else refresh();
    },
    "filter-kind": (_, button) => chooseFrom(button, [["", "Any type"], ...[...new Set([...data.studies.filter((s) => !chosen.area || keyOf(s) === chosen.area).map((s) => s.kind), ...chosen.kinds])].sort((a, b) => (a === "Scan") - (b === "Scan")).map((k) => [k, kindName(k)])],
      (v) => (v ? chosen.kinds.includes(v) : !chosen.kinds.length), (v) => { chosen.kinds = v ? [v] : []; }),
    // The order first, then the years, when there's more than one.
    "filter-year": (_, button) => {
      const years = [...new Set(data.studies.map(year).filter(Boolean))].sort().reverse();
      const pickOne = (label, on, run) => ({ label, icon: on ? "check" : "", run: () => { run(); refresh(); } });
      dropdown(button, [pickOne("Newest first", chosen.sort !== "oldest", () => { chosen.sort = "newest"; }),
        pickOne("Oldest first", chosen.sort === "oldest", () => { chosen.sort = "oldest"; }),
        ...(years.length > 1 ? ["-", pickOne("Any time", !chosen.year, () => { chosen.year = ""; }),
          ...years.map((y) => pickOne(y, chosen.year === y, () => { chosen.year = y; }))] : [])]);
    },
    said: () => coming.seen(),
    check: () => openCheck(unchecked(), data, state, { asked: true, after: () => { full.clear(); return draw(); } }),
  });
  for (const input of el.querySelectorAll("#scan-files, #scan-folder")) {
    input.addEventListener("change", () => {
      const entries = [...input.files].map((file) => ({ name: file.webkitRelativePath || file.name, file }));
      input.value = "";
      coming.add(entries);
    });
  }
  // Anything dropped on the page: a zip, loose files, or a whole folder.
  let dropGone = 0;
  const over = (ev) => {
    if (!canAdd || !ev.dataTransfer?.types?.includes("Files")) return;
    ev.preventDefault();
    clearTimeout(dropGone);
    el.classList.add("scan-dropping");
  };
  const out = () => { clearTimeout(dropGone); el.classList.remove("scan-dropping"); };
  // Leaving is also said at the edge of everything on the page it's dragged across: it has left once it isn't over it again.
  const leaving = () => { clearTimeout(dropGone); dropGone = setTimeout(out, 150); };
  const drop = async (ev) => {
    if (!canAdd || !ev.dataTransfer?.types?.includes("Files")) return;
    ev.preventDefault();
    out();
    coming.add(await filesFromDrop(ev.dataTransfer));
  };
  el.addEventListener("dragover", over);
  el.addEventListener("dragleave", leaving);
  el.addEventListener("drop", drop);
  // The figure's labels go to one side on a phone.
  const relayout = () => { if (!left) draw().catch(() => {}); };
  PHONE.addEventListener("change", relayout);

  await loadInto(list, draw);
  coming.resume();

  return () => {
    left = true;
    letGo();
    stop();
    out();
    // What's drawn stays as it is until the next page takes its place.
    clearTimeout(dwell);
    playing?.stop();
    figure?.destroy();
    PHONE.removeEventListener("change", relayout);
    el.removeEventListener("dragover", over);
    el.removeEventListener("dragleave", leaving);
    el.removeEventListener("drop", drop);
  };
}

/** What there is to say of scans that came in: nothing when they're there to see. Another person's, by the name in the files,
 * who had them already are theirs still. */
function howItWent(result, profile, state) {
  const fresh = result.studies.filter((s) => s.series_added && s.profile_id === profile.id);
  const theirs = result.studies.filter((s) => s.profile_id !== profile.id);
  const name = theirs.length && state.profiles.find((p) => p.id === theirs[0].profile_id)?.name;
  if (name) {
    const which = theirs.length === result.studies.length ? theirs.length === 1 ? "this scan" : "these scans" : theirs.length === 1 ? "one of these scans" : `${theirs.length} of these scans`;
    return theirs.some((s) => s.series_added) ? [`Added to ${which === "this scan" ? "the scan" : which} ${name} already has.`, "good"] : [`${name} already has ${which}.`, "info"];
  }
  if (result.unreadable) return [`${plural(result.unreadable, "file")} couldn't be read: damaged or cut short. ${fresh.length ? "The rest was added." : "The rest is already here."}`, "warn"];
  return fresh.length ? ["", ""] : ["These scans are already here.", "info"];
}

/** How bringing scans in went, on the page until it's put away. */
function outcome(words, tone = "bad") {
  return html`<div class="banner ${tone} scan-said">${tone === "bad" ? "" : icon("check")}<div class="grow">${words}</div>
    <button class="btn btn-ghost btn-icon btn-sm" type="button" data-action="said" aria-label="Dismiss">${icon("x")}</button></div>`;
}

function progress(text, fraction, waiting = 0) {
  return html`<div class="card card-pad scan-progress"><div class="small">${facts(text, waiting && `${waiting} more waiting`)}</div>
    <div class="progress ${fraction == null ? "working" : ""}"><div style="${fraction == null ? "" : `width:${Math.round(fraction * 100)}%`}"></div></div></div>`;
}

/** What to upload: a zip as it is, or the scan files among the chosen ones packed into one. */
async function packed(entries, say) {
  if (entries.length === 1 && /\.zip$/i.test(entries[0].name)) return { file: entries[0].file, name: entries[0].name };
  say("Looking through the files…", null);
  const sorted = [];
  for (const entry of entries) sorted.push({ entry, kind: await kindOf(entry) });
  // A disc's viewer program brings its own pictures and films (buttons, a splash screen): beside DICOM files they aren't the scan.
  const dicom = sorted.some((s) => s.kind === "dicom");
  const wanted = new Set(sorted.filter((s) => s.kind && !(dicom && (s.kind === "picture" || s.kind === "video"))).map((s) => s.entry));
  // The numbers of a volume whose header is a file of its own (.mhd, .nhdr, .hdr) are in the file that header names.
  const byName = new Map(entries.map((e) => [e.name.toLowerCase(), e]));
  for (const { entry, kind } of sorted) {
    if (kind !== "volume") continue;
    for (const name of await dataFilesOf(entry)) { const data = byName.get(name.toLowerCase()); if (data) wanted.add(data); }
  }
  const files = entries.filter((e) => wanted.has(e));
  if (!files.length) return null;
  try {
    const file = await packFiles(files, (fraction) => say(`Getting ${plural(files.length, "file")} ready…`, fraction));
    return { file, name: "scans.zip", skipped: entries.length - files.length };
  } catch (err) {
    if (err.message !== "too large to pack") throw err;
    throw new Error("That's more than can be added from a folder at once (4 GB). Zip the folder on your computer, then add the zip.");
  }
}

const VOLUME_NAMES = /\.(nii|nii\.gz|hdr|nrrd|nhdr|mha|mhd)$/i;
const MODEL_NAMES = /\.(stl|obj|ply|off|vtk|gii|x3d|wrl)$/i;

/** What a chosen file is, from how it starts: the server reads each one again and settles it. */
async function kindOf(entry) {
  const { file, name } = entry;
  const head = new Uint8Array(await file.slice(0, 512).arrayBuffer());
  const text = (from, to) => String.fromCharCode(...head.subarray(from, to));
  const word = (at, little = true) => new DataView(head.buffer).getUint32(at, little);
  if (head.length >= 132 && text(128, 132) === "DICM") return "dicom";            // every DICOM file says so at byte 128
  // ...or, written by older discs without that start, opens straight with a tag of the first groups
  if (head.length >= 8 && [2, 8].includes(head[0] | (head[1] << 8)) && (head[2] | (head[3] << 8)) <= 0x20) return "dicom";
  if (text(0, 4) === "PK\x03\x04") return "zip";
  if (VOLUME_NAMES.test(name) && head.length >= 4
    && ([348, 540].includes(word(0)) || [348, 540].includes(word(0, false)) || (head[0] === 0x1f && head[1] === 0x8b)
      || text(0, 4) === "NRRD" || /ObjectType\s*=\s*Image/i.test(text(0, 512)))) return "volume";
  if (MODEL_NAMES.test(name)) return "model";
  if (file.size < 1024) return null;
  if ((head[0] === 0xff && head[1] === 0xd8) || text(1, 4) === "PNG" || text(0, 4) === "GIF8" || ["II*\0", "MM\0*"].includes(text(0, 4))
    || (text(0, 4) === "RIFF" && text(8, 12) === "WEBP") || (text(0, 2) === "BM" && /\.bmp$/i.test(name))) return "picture";
  if (text(4, 8) === "ftyp") return /^(heic|heix|hevc|mif1|msf1|avif)$/.test(text(8, 12)) ? "picture" : "video";
  if (head[0] === 0x1a && head[1] === 0x45 && head[2] === 0xdf && head[3] === 0xa3) return "video";
  return null;
}

/** The files a volume's header names for its numbers, by their names beside it. */
async function dataFilesOf({ file, name }) {
  const folder = name.includes("/") ? name.slice(0, name.lastIndexOf("/") + 1) : "";
  if (/\.hdr$/i.test(name)) return [name.replace(/\.hdr$/i, ".img"), name.replace(/\.hdr$/i, ".img.gz")];
  if (!/\.(mhd|nhdr)$/i.test(name) || file.size > 65536) return [];
  const header = await file.text();
  const named = header.match(/^\s*(?:ElementDataFile\s*=|data ?file:)\s*(.+?)\s*$/im)?.[1];
  return named && !/^(LOCAL|LIST)/i.test(named) ? [folder + named.replace(/^\.\//, "")] : [];
}

const NOT_REACHED = "The upload didn't reach Syntropy Health. Check the connection and try again.";
/** An upload that reports how far along it is, which fetch can't. */
function send(path, form, onProgress) {
  const request = new XMLHttpRequest();
  return whileThere(new Promise((resolve, reject) => {
    request.open("POST", path);
    request.setRequestHeader("X-Requested-With", "syntropy");
    request.upload.onprogress = (ev) => { if (ev.lengthComputable) onProgress(ev.loaded / ev.total); };
    request.onload = () => {
      let data = null;
      try { data = JSON.parse(request.responseText); } catch { /* an answer that isn't JSON is an error below */ }
      if (request.status === 401) signedOut();
      if (request.status >= 200 && request.status < 300 && data) resolve(data);
      else reject(Object.assign(new Error(data?.detail || (request.status === 413 ? "That file is too large to add." : `The upload didn't go through (${request.status}).`)), { status: request.status }));
    };
    request.onerror = request.onabort = () => reject(new Error(NOT_REACHED));
    request.send(form);
  }), () => request.abort(), UPLOAD_GONE_AFTER).catch((err) => { throw err instanceof TypeError ? new Error(NOT_REACHED) : err; });
}

// ------------------------------------------------------------------ checking what came in

/** Whose each study is, the part of the body and the side: suggested from the files, confirmed by the person. Files that
 * aren't DICOM don't say what kind of scan they are or when it was, so for those the person says. */
function openCheck(studies, { areas, kinds }, state, { others = 0, after, asked = false, title = "Confirm the details", reports = [] } = {}) {
  const today = isoDay();
  const people = state.profiles.filter((p) => p.access === "manage");
  // The name in the files, when it isn't the person's these are filed under: said once if it's the same for all of them.
  const shared = studies.length > 1 && studies[0].other_name && studies.every((s) => s.other_name === studies[0].other_name) ? studies[0].other_name : "";
  // Someone here has that name and birth date: they're chosen, and there's nothing more to say about it.
  const whose = (s) => (s.named && people.some((p) => p.id === s.named.id) ? s.named.id : s.profile_id);
  const wordsOf = (name) => new Set((name || "").toLowerCase().match(/\p{L}{2,}/gu) || []);
  const isTheirs = (s, id) => (s.named ? s.named.id === id : id !== s.profile_id && [...wordsOf(people.find((p) => p.id === id)?.name)].some((w) => wordsOf(s.other_name).has(w)));
  const m = modal({
    title, wide: studies.length > 1,
    body: html`${shared ? html`<div class="banner warn small" data-named><div class="grow">The files are in the name of ${shared}.</div></div>` : ""}
    <div class="scan-check-list">${studies.map((s) => {
      const area = areas.find((a) => a.id === s.body_area);
      const named = shared ? "" : s.other_name;
      return html`<div class="scan-check-row" data-study="${s.id}">
        <span class="scan-thumb">${s.cover_series_id ? html`<img src="${posterOf(s, s.cover_series_id)}" alt="">` : icon("layers")}</span>
        <div class="grow">
          <div><b>${s.from_files ? s.description || s.kind : s.kind}</b> <span class="muted">${s.date && !s.from_files ? fmtDate(s.date) : ""}</span></div>
          ${s.description && !s.from_files ? html`<div class="small muted">${s.description}</div>` : ""}
          <div class="scan-check-fields">
            ${s.from_files ? html`<label><span class="label">Kind of scan</span>
              <select class="input" data-field="kind"><option value="">Not sure</option>
                ${kinds.map((k) => html`<option value="${k.code}" ${s.modalities.includes(k.code) ? "selected" : ""}>${k.name}</option>`)}</select></label>
            <label><span class="label">Date</span><span class="date-field"><input class="input" type="date" data-field="date" max="${today}" value="${s.date || ""}">
              <span class="date-unset" aria-hidden="true">Not sure</span></span></label>` : ""}
            <label><span class="label">Part of the body</span>
              <select class="input" data-field="area"><option value="">Not sure</option>
                ${areas.map((a) => html`<option value="${a.id}" ${a.id === s.body_area ? "selected" : ""}>${a.name}</option>`)}</select></label>
            <label data-side ${area?.sided ? "" : "hidden"}><span class="label">Side</span>
              <select class="input" data-field="side"><option value="">Not sure</option>
                <option value="left" ${s.side === "left" ? "selected" : ""}>Left</option><option value="right" ${s.side === "right" ? "selected" : ""}>Right</option></select></label>
            ${people.length > 1 ? html`<label><span class="label">Whose</span>
              <select class="input" data-field="person">${people.map((p) => html`<option value="${p.id}" ${p.id === whose(s) ? "selected" : ""}>${p.name}</option>`)}</select></label>` : ""}
            ${reports.length ? html`<label data-report><span class="label">Report</span>
              <select class="input" data-field="report"><option value="none">None</option>${reports.map((r) => html`<option value="${r.id}" ${r.id === s.report_record_id ? "selected" : ""}>${[r.title, r.date && fmtDate(r.date)].filter(Boolean).join(", ")}</option>`)}</select></label>` : ""}
          </div>
          ${named ? html`<div class="small scan-check-name" data-named>The files are in the name of ${named}.</div>` : ""}
        </div></div>`;
    })}</div>
    ${others ? html`<p class="small muted scan-check-others">${plural(others, "other file")} ${others === 1 ? "wasn't a scan and was" : "weren't scans and were"} left out.</p>` : ""}`,
    footer: html`<button class="btn" type="button" data-later>${asked ? "Cancel" : "Later"}</button><button class="btn btn-primary" type="button" data-save>Save</button>`,
  });
  // An empty date field shows today's date in grey on a Mac, which reads as a date already chosen (see .date-field).
  for (const input of m.el.querySelectorAll('input[type="date"]')) {
    const mark = () => input.toggleAttribute("data-empty", !input.value);
    mark();
    input.addEventListener("input", mark);
    input.addEventListener("change", mark);
  }
  // Whose name is on the files is said until that person is the one chosen. A report belongs to whoever has it now.
  const personOf = (row, study) => row.querySelector('[data-field="person"]')?.value || study.profile_id;
  const rows = [...m.el.querySelectorAll("[data-study]")].map((row) => [row, studies.find((s) => s.id === row.dataset.study)]);
  const namesOff = () => {
    const settled = rows.map(([row, study]) => {
      const right = isTheirs(study, personOf(row, study));
      const line = row.querySelector("[data-named]");
      if (line) line.hidden = right;
      const report = row.querySelector("[data-report]");
      if (report) report.hidden = personOf(row, study) !== study.profile_id;
      return right;
    });
    const all = m.el.querySelector(".banner[data-named]");
    if (all) all.hidden = settled.every(Boolean);
  };
  namesOff();
  for (const [row] of rows) row.querySelector('[data-field="person"]')?.addEventListener("change", namesOff);
  for (const [row] of rows) {
    row.querySelector('[data-field="area"]').addEventListener("change", (ev) => {
      row.querySelector("[data-side]").hidden = !areas.find((a) => a.id === ev.target.value)?.sided;
    });
  }
  m.el.querySelector("[data-later]").addEventListener("click", () => m.close());
  m.el.querySelector("[data-save]").addEventListener("click", (ev) => busy(ev.currentTarget, async () => {
    try {
      let saved = null, moved = null;
      for (const [row, study] of rows) {
        const person = row.querySelector('[data-field="person"]')?.value;
        const sided = !row.querySelector("[data-side]").hidden;
        const change = {
          body_area: row.querySelector('[data-field="area"]').value || null, side: sided ? row.querySelector('[data-field="side"]').value || null : null,
          confirmed: true, ...(person && person !== study.profile_id ? { profile_id: person } : {}) };
        // A scan made from files: its kind and day as chosen here, "Not sure" included (sent only when changed).
        const kind = row.querySelector('[data-field="kind"]');
        if (kind && (kind.value ? !study.modalities.includes(kind.value) : study.modalities.length)) change.kind = kind.value || null;
        const date = row.querySelector('[data-field="date"]');
        if (date && (date.value || null) !== (study.date || null)) change.date = date.value || null;
        const report = row.querySelector('[data-field="report"]');
        if (report && !change.profile_id && report.value !== (study.report_record_id || "none")) change.report = report.value;
        saved = await patch(`/api/scans/${study.id}`, change);
        if (change.profile_id) moved = saved;
      }
      m.close();
      if (moved) toast(`Moved to ${people.find((p) => p.id === moved.profile_id)?.name}'s scans.`, "good");
      await after?.(saved);
    } catch (err) { toast(err.message, "bad"); }
  }));
}

// ------------------------------------------------------------------ one study

const PANEL_KEY = "syntropy-scan-panel";          // the side panel left open on a wide screen: "report", or none
const keepReportOpen = (on) => { try { if (on) localStorage.setItem(PANEL_KEY, "report"); else localStorage.removeItem(PANEL_KEY); } catch { /* storage is off */ } };
const reportKeptOpen = () => { try { return localStorage.getItem(PANEL_KEY) === "report"; } catch { return false; } };
const HAPTIC_EVERY_MS = 32;                       // a phone's tick for each slice, no faster than this

/** The keys that pick a CT look, in the order the bar has them. */
const LOOK_KEYS = ["1", "2", "3", "4", "5"];
const TIGHT = window.matchMedia("(max-width: 920px)");       // too narrow for the looks as well as the views, each a button

async function renderStudy({ el, state, params, navigate }, id) {
  let study;
  try { study = await get(`/api/scans/${encodeURIComponent(id)}`, undefined, { fresh: true }); }
  catch (err) {
    if (err.status !== 404) throw err;
    // Deleted, from another device or window.
    mount(el, html`<div class="banner"><div class="grow"><b>This scan has been deleted.</b><p><a href="#/scans" data-action="leave">Back to Scans</a></p></div></div>`);
    // In the iPhone app this scan is a screen of its own, over the list: back is the list, and the list is read again.
    el.querySelector('[data-action="leave"]').addEventListener("click", (e) => {
      if (nativeNav && appBridge({ type: "changed" }) && appBridge({ type: "back" })) e.preventDefault();
    });
    return undefined;
  }
  // Its bookmarks are compared apart, and what's made of it the first time it's opened isn't news either.
  const MADE = ["marks", "meshes", "poster", "turntable"];
  const without = (s) => JSON.stringify(s, (k, v) => (MADE.includes(k) ? undefined : v)), came = without(study);
  const owner = state.profiles.find((p) => p.id === study.profile_id);
  const canChange = owner?.access === "manage";
  const shown = study.series_list.filter((s) => s.shown && (s.volume || s.pictures.length || s.model || s.video));
  // What else came with the scan: paperwork, a dose page, the report as the scanner kept it.
  const filed = study.series_list.filter((s) => !shown.includes(s) && (s.pictures.length || s.texts.length || s.document));
  // What nothing here can draw is still in the list, and says so when it's opened.
  const undrawn = study.series_list.filter((s) => !shown.includes(s) && !filed.includes(s) && (s.notes || []).some((n) => n.kind === "not_drawn"));
  // The same scan drawn another way (a CT's other planes and sharper copies, which the viewer makes from the first one
  // itself) comes after what there is to see, with the paperwork.
  const copies = shown.filter((s) => isCopy(s, shown));
  const primary = shown.filter((s) => !copies.includes(s));
  const also = [...copies, ...filed, ...undrawn];
  const names = namesIn(study, primary);
  const nameOf = (s) => names.get(s.id) || s.name;
  const title = titleOf(study, study.areas);
  // An X-ray's pictures are each a series of its own: they're gone through one after another, as if they were one.
  const run = primary.filter((s) => !s.volume && !s.model && !s.video && s.pictures.length && !s.pictures.some((p) => p.clip));
  const inRun = (s) => run.length > 1 && run.includes(s);
  const placeInRun = (s) => (inRun(s) ? run.slice(0, run.indexOf(s)).reduce((n, x) => n + x.pictures.length, 0) : 0);
  let marks = study.marks || [];
  let aiOn = Boolean(study.ai);
  let left = false;
  let stopWaiting = () => {};
  let picture = null, ghost = null;   // the picture it was opened from, growing into the viewer; and while it's still over it
  let current = null;                 // the series on screen
  let vstate = { kind: null };        // what the viewer last said it shows
  let alsoOpen = false;               // the rest of the scan's series, under the ones to look at first
  let panel = "";                     // the side panel (or, on a phone, the sheet) that's open: report, ask, series
  const wide = () => !PHONE.matches;

  el.dataset.appTitle = title;
  el.classList.add("scan-room-page");
  mount(el, html`<div class="scan-room">
    <header class="scan-room-top">
      <a class="scan-room-btn scan-room-icon scan-room-back" href="#/scans" aria-label="Back" title="Back" data-back>${icon("chevronLeft")}</a>
      <div class="scan-room-name"><h1>${title}</h1>${facts(study.date && fmtDate(study.date), study.place)}</div>
      <div class="scan-room-actions">
        <button class="scan-room-btn" type="button" data-action="ask" aria-label="Ask" aria-pressed="false">${icon("sparkles")}<span>Ask</span></button>
        ${study.report ? html`<button class="scan-room-btn" type="button" data-action="report" aria-label="Report" aria-pressed="false">${icon("records")}<span>Report</span></button>` : ""}
        <button class="scan-room-btn scan-room-icon" type="button" data-action="more" aria-label="More">${icon("more")}</button>
      </div>
    </header>
    <div class="scan-room-body">
      <aside class="scan-room-rail" id="scan-rail" aria-label="Series"></aside>
      <div class="scan-room-center">
        <div class="scan-room-viewer" id="scan-viewer"></div>
        <div class="scan-room-text" id="scan-text" hidden></div>
        <div class="scan-corner" aria-hidden="true"></div>
        <button class="scan-room-btn scan-current" type="button" data-action="series-sheet" id="scan-current" hidden></button>
        <div class="scan-notes" id="scan-notes"></div>
        <span class="scan-disclaimer">For viewing, not diagnosis</span>
      </div>
      <aside class="scan-room-panel" id="scan-panel" hidden></aside>
    </div>
    <footer class="scan-room-bar" id="scan-bar"></footer>
    <div class="scan-sheet-scrim" hidden></div>
    <section class="scan-sheet" id="scan-sheet" role="dialog" aria-modal="false" hidden></section>
    <a class="btn btn-sm" href="/api/scans/${study.id}/export" download data-originals hidden>Original files</a>
  </div>`);
  const room = el.querySelector(".scan-room");
  const host = el.querySelector("#scan-viewer");
  const textBox = el.querySelector("#scan-text");
  const notes = el.querySelector("#scan-notes");
  const currentButton = el.querySelector("#scan-current");
  const rail = el.querySelector("#scan-rail");
  const bar = el.querySelector("#scan-bar");
  const side = el.querySelector("#scan-panel");
  const sheet = el.querySelector("#scan-sheet");
  const scrim = el.querySelector(".scan-sheet-scrim");

  // ---------------------------------------------------------------- the viewer, the corner figure and the bar

  let ticked = 0, lit = false;
  const viewer = createViewer(host, {
    onState: (s) => { vstate = s; along(); drawBar(); drawCorner(); drawHere(); landed(); },
    onSlice: () => {
      const now = performance.now();
      if (now - ticked > HAPTIC_EVERY_MS) { ticked = now; haptic("selection"); }
    },
    onLight: (open) => { lit = open; room.classList.toggle("scan-room-lit", open); bar.querySelector('[data-action="light"]')?.setAttribute("aria-expanded", String(open)); },
  });
  const corner = createFigure(el.querySelector(".scan-corner"), { figure: study.figure });
  corner.light(study.body_area, study.side);
  const drawCorner = () => {
    const s = vstate;
    // Three planes, each with its lines across the others, need no figure; on a phone it would cover the side view.
    room.classList.toggle("scan-room-planes", s.kind === "stack" && s.mode === "planes");
    room.classList.toggle("scan-room-video", s.kind === "video");
    // In 3D the figure shows only where the scan is: the slice line would say nothing there.
    if (s.kind === "stack" && s.mode === "slices") {
      corner.slice(study.body_area, study.side, { plane: s.plane, fraction: s.total > 1 ? s.index / (s.total - 1) : 0.5, toward: s.toward });
    } else corner.slice(null);
  };

  // One choice of view: each plane, or the volume in 3D.
  const VIEW_NAMES = { ...PLANE_NAMES, "3d": "3D" };
  const viewsOf = (s) => (s.kind !== "stack" ? [] : [...Object.keys(PLANE_NAMES).filter((p) => s.planes.includes(p)), ...(s.can3d ? ["3d"] : [])]);
  const setView = (view) => (view === "3d" ? viewer.setMode(view) : viewer.setPlane(view));
  // All three planes at once is for a careful look, and in the menu.
  const canSplit = () => vstate.kind === "stack" && vstate.planes.length > 1 && !PHONE.matches;
  const splitView = () => { if (vstate.mode === "planes") viewer.setPlane(vstate.plane); else viewer.setMode("planes"); };

  // The bar is drawn again only when what it offers changes, not at every slice.
  let barKey = "";
  let splitChanged = () => {};             // the phone app's own menu, once it's there
  const drawBar = () => {
    const s = vstate;
    splitChanged();
    const viewing = s.kind === "stack" || s.kind === "pictures";
    const marked = markHere();
    const key = JSON.stringify([s.kind, s.mode, s.planes, s.plane, s.presets, s.preset, s.can3d, s.moved, current?.id,
      PHONE.matches, TIGHT.matches, canChange, marked?.id]);
    if (key === barKey) return;
    barKey = key;
    const had = bar.contains(document.activeElement) ? focusKey(document.activeElement) : null;
    const solid = s.mode === "3d";
    const views = viewsOf(s);
    const view = s.mode === "slices" ? s.plane : s.mode;
    const looks = s.presets || [];
    const flat = s.kind === "stack" && !s.can3d && !filed.includes(current) && whyFlat(current);
    // A phone has room for the looks in a row of their own with the buttons, unless there are more than three.
    const packed = PHONE.matches ? looks.length > 3 : TIGHT.matches;
    const adjusts = viewing && !(solid && s.modality === "CT");
    // Paperwork and a dose page that came with the scan are for reading: there's nothing in them to mark.
    const canMark = viewing && canChange && !solid && (marked || !filed.includes(current));
    mount(bar, html`
      ${views.length > 1 ? html`<div class="seg scan-seg scan-views" role="group" aria-label="View">${views.map((v) => html`
          <button type="button" class="${v === view ? "active" : ""}" data-action="view" data-view="${v}" aria-pressed="${v === view}">${VIEW_NAMES[v]}</button>`)}</div>`
        : ""}
      ${flat ? html`<span class="scan-flat">Not in 3D${info(flat, "3D")}</span>` : ""}
      ${looks.length > 1 ? packed ? html`<button class="scan-room-btn scan-pick" type="button" data-action="look-menu" aria-label="Show: ${s.preset || "as scanned"}">${s.preset || "Tissue"}${icon("chevronDown")}</button>`
        : html`<div class="seg scan-seg" role="group" aria-label="Show">${looks.map((n) => html`
          <button type="button" class="${n === s.preset ? "active" : ""}" data-action="look" data-look="${n}" aria-pressed="${n === s.preset}">${n}</button>`)}</div>` : ""}
      <span class="grow"></span>
      ${s.moved ? html`<button class="scan-room-btn scan-reset" type="button" data-action="fit">Reset</button>` : ""}
      ${adjusts ? html`<button class="scan-room-btn" type="button" data-action="light" aria-label="Adjust" aria-expanded="${String(lit)}">${icon("sliders")}<span>Adjust</span></button>` : ""}
      ${canMark ? html`<button class="scan-room-btn" type="button" data-action="mark" aria-pressed="${Boolean(marked)}"
        aria-label="${marked ? "Bookmarked: change or delete the bookmark" : "Bookmark this"}">${icon(marked ? "bookmarkOn" : "bookmark")}<span>${marked ? "Bookmarked" : "Bookmark"}</span></button>` : ""}`);
    if (had) bar.querySelector(had)?.focus();
  };

  // ---------------------------------------------------------------- the series rail and the marks

  const seriesButton = (s) => html`<button type="button" class="scan-series" data-action="series" data-id="${s.id}" aria-pressed="${s === current}"
      ${s.scanner_name && s.scanner_name !== s.name ? html`title="${s.scanner_name}"` : ""}>
    <span class="scan-series-thumb">${s.poster ? html`<img src="${posterOf(study, s.id)}" alt="" loading="lazy" decoding="async">` : icon(s.texts.length || s.document ? "note" : "layers")}</span>
    <span class="scan-series-text"><b>${nameOf(s)}</b>${facts(countOf(s), turns(s) && primary.some((x) => !turns(x)) && "3D")}</span></button>`;
  const turns = (s) => s.kind === "volume" && Object.keys(s.three_d || {}).length > 0;
  // The slice, and its plane when that isn't the series' own (a side view made from a cross-section series).
  const whereOf = (m, s) => (!m.plane ? `Image ${m.position + 1}` : m.plane === s?.plane ? `Slice ${m.position + 1}` : `${PLANE_NAMES[m.plane]}, slice ${m.position + 1}`);
  const markRow = (m) => {
    const s = study.series_list.find((x) => x.id === m.series_id);
    return html`<div class="scan-mark" data-mark="${m.id}">
      <button type="button" class="scan-mark-go" data-action="jump" data-id="${m.id}">
        <span class="scan-mark-note">${m.note || whereOf(m, s)}</span>
        ${facts(s && nameOf(s), m.note && whereOf(m, s), fmtDate(m.created_at))}</button>
      ${canChange ? html`<button type="button" class="scan-room-btn scan-room-icon scan-mark-more" data-action="mark-more" data-id="${m.id}"
        aria-label="Change or delete this bookmark">${icon("more")}</button>` : ""}</div>`;
  };
  const railContent = () => html`
    <div class="scan-rail-list">${(primary.length ? primary : also).map(seriesButton)}</div>
    ${marks.length ? html`<div class="scan-rail-head">Bookmarks</div><div class="scan-marks">${marks.map(markRow)}</div>` : ""}
    ${primary.length && also.length ? html`<button type="button" class="scan-rail-head scan-also" data-action="also" aria-expanded="${String(alsoOpen)}">Also in this scan${icon("chevronDown")}</button>
      ${alsoOpen ? html`<div class="scan-rail-list">${also.map(seriesButton)}</div>` : ""}` : ""}`;
  const drawRail = () => {
    room.classList.toggle("scan-room-single", primary.length + also.length <= 1 && !marks.length);
    mount(rail, railContent());
    if (panel === "series") mount(sheet, sheetFrame("Series", railContent()));
    drawCurrent();
  };
  // On a phone the series on screen is named over the picture, and pressing its name shows the others and the marks.
  const drawCurrent = () => {
    currentButton.hidden = !PHONE.matches || primary.length + also.length + marks.length < 2;
    if (!currentButton.hidden) mount(currentButton, html`<span class="truncate">${current ? nameOf(current) : "Series"}</span>${icon("chevronDown")}`);
  };
  // How much of the viewer's top left corner the series' name and the notes take, for its own words to keep out of.
  const corners = new ResizeObserver(() => {
    const from = viewer.stage.getBoundingClientRect();
    const boxes = [currentButton, notes].map((e) => e.getBoundingClientRect()).filter((r) => r.width && r.height);
    viewer.keepClear(Math.max(0, ...boxes.map((r) => r.right - from.left)), Math.max(0, ...boxes.map((r) => r.bottom - from.top)));
  });
  corners.observe(currentButton);
  corners.observe(notes);
  const showMarks = () => viewer.setMarks(marks.filter((m) => m.series_id === current?.id || (inRun(current) && run.some((s) => s.id === m.series_id)))
    .map((m) => ({ ...m, position: m.position + placeInRun(study.series_list.find((s) => s.id === m.series_id)) })));
  /** Gone on to a picture of another series: that's the one that's open now, in the list and for a bookmark. */
  const along = () => {
    if (vstate.kind !== "pictures" || !inRun(current)) return;
    const now = run.findLast((s) => placeInRun(s) <= vstate.index);
    if (now === current) return;
    current = now;
    for (const button of el.querySelectorAll(".scan-series")) {
      button.setAttribute("aria-pressed", String(button.dataset.id === now.id));
      if (button.dataset.id === now.id) button.scrollIntoView({ block: "nearest" });
    }
    drawCurrent();
    hereKey = null;
    drawNotes();
  };

  // ---------------------------------------------------------------- opening a series

  // A phone gets the half-size copy of a large volume: a slice still fills its screen, and the full one could take all its memory.
  const small = PHONE.matches || document.documentElement.hasAttribute("data-embedded");
  // A video's or a model's poster can only be drawn here, the first time one is shown: it's sent back to be kept.
  const keepPoster = (series) => (series.poster || !canChange ? undefined : (blob) => {
    series.poster = true;
    api(`/api/scans/${study.id}/series/${series.id}/poster`, { method: "POST", form: blob, keepCache: true }).catch(() => { series.poster = false; });
  });
  // A volume's turn in 3D, for its tile in the list: made on a computer the first time it's shown in 3D, and sent back.
  const keepTurntable = (series) => (series.turntable || !canChange || small ? undefined : (blob, { frames, look }) => {
    if (series.turntable) return;
    series.turntable = { frames, look };
    api(`/api/scans/${study.id}/series/${series.id}/turntable`, { method: "POST", query: { frames, look }, form: blob, keepCache: true })
      .catch(() => { series.turntable = null; });
  });
  // The series' notes, and the note of a mark on the slice shown.
  let hereKey = null;
  const drawNotes = () => {
    const series = current;
    if (!series) return;
    const m = markHere();
    const base = `/api/scans/${study.id}/series/${series.id}`;
    mount(notes, html`${(series.notes || []).map((n) => NOTES[n.kind] && html`<div>${NOTES[n.kind](n.count)}</div>`)}
      ${series.document ? html`<div><a class="scan-room-btn" href="${base}/document?download=true" download>${icon("download")}<span>Download PDF</span></a></div>` : ""}
      ${m?.note ? html`<div class="scan-here">${icon("bookmarkOn")}<span>${m.note}</span></div>` : ""}`);
  };
  const drawHere = () => {
    const m = markHere();
    const key = m ? `${m.id}:${m.note || ""}` : "";
    if (key === hereKey) return;
    hereKey = key;
    drawNotes();
  };
  // Opened straight from its address, with no picture coming in from the list, the small one is there while the rest comes.
  const still = (series) => { if (!picture && series.poster && !vstate.kind) viewer.hold(posterOf(study, series.id)); };
  let opened = 0;
  const open = (series, at) => {
    const mine = ++opened;
    const running = inRun(series) && inRun(current) && vstate.kind === "pictures";
    current = series;
    room.classList.toggle("scan-room-filed", filed.includes(series));
    if (!alsoOpen && also.includes(series)) { alsoOpen = true; drawRail(); }
    drawCurrent();
    for (const button of el.querySelectorAll(".scan-series")) button.setAttribute("aria-pressed", String(button.dataset.id === series.id));
    const base = `/api/scans/${study.id}/series/${series.id}`;
    hereKey = null;
    drawNotes();
    const reading = !series.volume && !series.pictures.length && !series.model && !series.video && series.texts.length;
    host.hidden = Boolean(reading);
    textBox.hidden = !reading;
    room.classList.toggle("scan-room-reading", Boolean(reading));
    if (inRun(series) && running) viewer.goTo(placeInRun(series) + (at?.index || 0));
    else if (reading) {
      viewer.clear();
      mount(textBox, html`<div class="scan-text"><div class="progress working"><div></div></div></div>`);
      Promise.all(series.texts.map((position) => get(`${base}/texts/${position}`))).then((outlines) => {
        if (mine === opened) mount(textBox, outlines.map(outlineCard));
      }).catch((err) => { if (mine === opened) askAgain(textBox, err, () => open(series), "scan-text"); });
    } else if (series.volume) {
      still(series);
      const level = small && series.volume_small && series.volume_bytes > 96e6 ? "phone" : "full";
      const plan = series.three_d || {};
      const three = turns(series)
        ? { base, plan, area: study.body_area, small, level, onTurntable: keepTurntable(series) } : null;
      // What 3D is drawn from takes the server a while to make the first time: it's begun now, not when 3D is asked for.
      if (three && plan[small ? "phone" : "desktop"] === "own") api(`${base}/prepare`, { method: "POST", query: { level: small ? "phone" : "desktop" }, keepCache: true }).catch(() => {});
      // The small copy of a large one is here in a moment, and then the whole of it takes its place.
      const quick = level === "full" && series.volume_small ? `${base}/volume?level=phone` : null;
      viewer.showStack({ url: `${base}/volume?level=${level}`, quick, level, modality: series.modality, area: study.body_area, sharp: /Bone detail|Lung detail/.test(series.name), wholeVolume: series.kind === "volume", at, three, shape: series.shape });
    } else if (series.model) {
      viewer.showModel({ url: `${base}/model`, name: `model.${series.model.format || "stl"}`, onPoster: keepPoster(series) });
    } else if (series.video) {
      viewer.showVideo({ url: `${base}/video`, poster: series.poster ? posterOf(study, series.id) : undefined, onPoster: keepPoster(series) });
    } else if (series.pictures.length) {
      still(series);
      viewer.showPictures((inRun(series) ? run : [series]).flatMap((s) => s.pictures.map((p) => (p.clip
        ? { clip: { url: `/api/scans/${study.id}/series/${s.id}/clips/${p.position}`, lengths: p.lengths, fps: p.fps, width: p.width, height: p.height } }
        : { url: `/api/scans/${study.id}/series/${s.id}/pictures/${p.position}` }))), { index: placeInRun(series) + (at?.index || 0) });
    } else viewer.say(NOT_DRAWN);
    showMarks();
    drawBar();
    if (panel === "series" && PHONE.matches) closePanel();
  };

  const jump = (m) => {
    const s = study.series_list.find((x) => x.id === m.series_id);
    if (!s) { toast("That series is no longer in this scan."); return; }
    const at = { plane: m.plane, index: m.position, range: m.range };
    if (s === current && vstate.kind === "stack") {
      viewer.setPlane(m.plane, m.position);
      if (m.range) viewer.setRange(...m.range);
    } else if (s === current && vstate.kind === "pictures") viewer.goTo(placeInRun(s) + m.position);
    else open(s, at);
    if (panel === "series" && PHONE.matches) closePanel();
    viewer.stage.focus({ preventScroll: true });
  };

  // ---------------------------------------------------------------- marks

  /** The note for a mark, asked for in a small dialog, which is there until `keep` has kept it. */
  const askNote = (heading, note, saveLabel, keep) => {
    const m = modal({
      title: heading,
      dirty: true,
      body: html`<label class="field"><span class="label">Note</span>
        <textarea class="input" rows="3" maxlength="2000" placeholder="Optional" data-note>${note}</textarea></label>`,
      footer: html`<button class="btn" type="button" data-cancel>Cancel</button><button class="btn btn-primary" type="button" data-save>${saveLabel}</button>`,
    });
    const field = m.el.querySelector("[data-note]");
    field.focus();
    const button = m.el.querySelector("[data-save]");
    const save = () => busy(button, async () => {
      try { await keep(field.value.trim()); } catch (err) { toast(err.message, "bad"); return; }
      m.close();
      marksChanged();
    });
    m.el.querySelector("[data-cancel]").addEventListener("click", () => m.close());
    button.addEventListener("click", save);
    field.addEventListener("keydown", (ev) => { if (ev.key === "Enter" && !ev.shiftKey && !ev.isComposing) { ev.preventDefault(); save(); } });
  };
  /** The mark on the slice (or image) on screen, if there is one. */
  const markHere = () => {
    if (!current || !marks.length) return null;
    const before = placeInRun(current);
    return marks.find((m) => m.series_id === current.id && viewer.at({ ...m, position: m.position + before })) || null;
  };
  // Someone signed out while a note was being typed is back with it, over this scan drawn afresh: that one reads its bookmarks again.
  const marksChanged = () => {
    if (left) { if (location.hash.startsWith(`#/scans/${study.id}`)) navigate(`#/scans/${study.id}`); return; }
    drawRail(); drawBar(); drawHere(); showMarks();
  };
  const addMark = () => {
    const here = viewer.here();
    const series = current;
    if (!here || !series) return;
    const position = here.position - placeInRun(series);
    askNote(here.plane ? "Bookmark this slice" : "Bookmark this image", "", "Bookmark", async (note) => {
      marks = [...marks, await post(`/api/scans/${study.id}/marks`, { series_id: series.id, plane: here.plane, position, range: here.range, note })];
    });
  };
  const markMenu = (markId, button) => {
    const m = marks.find((x) => x.id === markId);
    if (!m) return;
    dropdown(button, [
      { label: m.note ? "Change the note" : "Add a note", icon: "pencil", run: () => askNote(m.note ? "Change the note" : "Add a note", m.note || "", "Save", async (note) => {
        const changed = await patch(`/api/scans/${study.id}/marks/${m.id}`, { note });
        marks = marks.map((x) => (x.id === m.id ? changed : x));
      }) },
      "-",
      { label: "Delete this bookmark", icon: "trash", danger: true, run: async () => {
        if (!(await confirmDialog("Delete this bookmark?", m.note ? "Its note goes with it. This can't be undone." : "This can't be undone.", { confirmLabel: "Delete", danger: true }))) return;
        try {
          await del(`/api/scans/${study.id}/marks/${m.id}`);
          marks = marks.filter((x) => x.id !== m.id);
          marksChanged();
        } catch (err) { toast(err.message, "bad"); }
      } },
    ]);
  };

  // ---------------------------------------------------------------- the side panel, or a phone's sheet

  const sheetFrame = (heading, content) => html`<div class="scan-sheet-grip" aria-hidden="true"></div>
    <header class="scan-panel-head"><h2>${heading}</h2>
      <button class="scan-room-btn scan-room-icon" type="button" data-action="close-panel" aria-label="Close">${icon("x")}</button></header>
    <div class="scan-panel-body">${content}</div>`;

  const reportContent = () => {
    const r = study.report;
    return html`<article class="scan-report">
      ${r.title ? html`<h2>${r.title}</h2>` : ""}
      ${facts(sourceName(r.source), (r.issued || r.date) && fmtDate(r.issued || r.date))}
      ${r.impression ? html`<section><h3>Impression</h3><div class="scan-report-impression">${noteHtml(unwrapped(r.impression))}</div></section>` : ""}
      ${r.text ? html`<section>${r.impression ? html`<h3>Full report</h3>` : ""}${noteHtml(unwrapped(r.text))}</section>` : ""}
      ${r.signed_by && !(r.text || "").includes(r.signed_by) ? html`<p class="meta">Signed by ${r.signed_by}</p>` : ""}
      <button class="scan-room-btn" type="button" data-action="open-record">${icon("records")}<span>Open in Records</span></button>
    </article>`;
  };

  const openPanel = (kind) => {
    land();
    panel = kind;
    for (const b of el.querySelectorAll('.scan-room-top [data-action="ask"], .scan-room-top [data-action="report"]')) b.setAttribute("aria-pressed", String(b.dataset.action === kind));
    const heading = kind === "report" ? "Report" : kind === "ask" ? "Ask about this image" : "Series";
    const content = kind === "report" ? reportContent() : kind === "ask" ? html`<div class="scan-ask" id="scan-ask"></div>` : railContent();
    // Whichever of the two isn't used is emptied: Ask finds its box by id, and a window that changed width (wide to phone,
    // or back) would otherwise draw it into the hidden one.
    if (wide() && kind !== "series") {
      sheet.hidden = scrim.hidden = true;
      mount(sheet, "");
      mount(side, sheetFrame(heading, content));
      side.hidden = false;
      room.classList.add("scan-room-paneled");
      if (kind === "report") keepReportOpen(true);
    } else {
      side.hidden = true;
      mount(side, "");
      room.classList.remove("scan-room-paneled");
      mount(sheet, sheetFrame(heading, content));
      sheet.setAttribute("aria-label", heading);
      sheet.hidden = scrim.hidden = false;
      if (!prefersStill()) sheet.animate([{ transform: "translateY(100%)" }, { transform: "none" }], { duration: 260, easing: EASE_OUT });
    }
    if (kind === "ask") drawAsk();
  };
  /** `from`: how far down a phone's sheet has been pulled already. */
  const closePanel = (from = 0) => {
    const was = panel, inside = side.contains(document.activeElement) || sheet.contains(document.activeElement);
    panel = "";
    for (const b of el.querySelectorAll('.scan-room-top [aria-pressed="true"]')) b.setAttribute("aria-pressed", "false");
    if (!side.hidden) {
      side.hidden = true;
      room.classList.remove("scan-room-paneled");
      if (was === "report") keepReportOpen(false);
    }
    if (!sheet.hidden) {
      scrim.hidden = true;                              // at once: the next touch is the picture's, not the leaving sheet's
      const done = () => { if (!panel) { sheet.hidden = true; mount(sheet, ""); } };   // unless opened again meanwhile
      if (prefersStill()) done();
      else sheet.animate([{ transform: `translateY(${from}px)` }, { transform: "translateY(100%)" }], { duration: 200, easing: from ? "ease-out" : "ease-in" }).finished.then(done, done);
    }
    // The keyboard goes back to what opened it.
    if (inside) (was === "series" ? currentButton : el.querySelector(`.scan-room-top [data-action="${was}"]`))?.focus({ preventScroll: true });
    // An answer still coming keeps coming: closed to look at the picture and opened again, Ask shows it.
  };
  const togglePanel = (kind) => (panel === kind ? closePanel() : openPanel(kind));

  // Pulled down by its top, a phone's sheet closes. Let go of before that, it goes back up.
  let pull = null;
  sheet.addEventListener("pointerdown", (ev) => {
    if (ev.button > 0 || pull || document.documentElement.classList.contains("keyboard-up")) return;
    if (!ev.target.closest(".scan-sheet-grip, .scan-panel-head") || ev.target.closest("button")) return;
    pull = { id: ev.pointerId, y: ev.clientY, at: ev.timeStamp, by: 0 };
    sheet.setPointerCapture(ev.pointerId);
  });
  sheet.addEventListener("pointermove", (ev) => {
    if (pull?.id !== ev.pointerId) return;
    pull.by = Math.max(0, ev.clientY - pull.y);
    sheet.style.transform = pull.by ? `translateY(${pull.by}px)` : "";
  });
  const letGo = (ev) => {
    if (pull?.id !== ev.pointerId) return;
    const { by, at } = pull;
    pull = null;
    sheet.style.transform = "";
    const flicked = by > 24 && by / (ev.timeStamp - at) > 0.6;
    if (ev.type === "pointerup" && (flicked || by > Math.min(140, sheet.offsetHeight / 3))) closePanel(by);
    else if (by && !prefersStill()) sheet.animate([{ transform: `translateY(${by}px)` }, { transform: "none" }], { duration: 160, easing: EASE_OUT });
  };
  sheet.addEventListener("pointerup", letGo);
  sheet.addEventListener("pointercancel", letGo);

  // ---------------------------------------------------------------- asking about the picture on screen

  const ask = { cfg: null, turns: [], controller: null, chatId: null, draft: "" };
  const captionOf = () => {
    const s = vstate;
    const where = s.kind === "stack" ? (s.mode === "3d" ? `3D view${s.cut > 0 && s.cutFrom ? `, cut into from the ${s.cutFrom}` : ""}`
      : s.mode === "planes" ? "three planes" : `${PLANE_NAMES[s.plane]}, slice ${s.index + 1} of ${s.total}`)
      : s.kind === "pictures" ? `image ${s.index + 1} of ${s.total}` : "";
    return [title, study.date ? fmtDate(study.date) : "", current ? nameOf(current) : "", s.preset || "", where].filter(Boolean).join(" · ").slice(0, 300);
  };
  const drawAsk = async () => {
    const box = el.querySelector("#scan-ask");
    if (!box) return;
    if (!ask.cfg) {
      mount(box, html`<div class="scan-ask-wait"><div class="progress working"><div></div></div></div>`);
      try { ask.cfg = await get("/api/ai/config", { chat: true }, { fresh: true }); }
      catch (err) { askAgain(box, err, drawAsk, "scan-ask-note"); return; }
      if (!box.isConnected) return;
    }
    const cfg = ask.cfg;
    const who = owner?.is_self ? "your" : `${owner?.name || "this person"}'s`;
    if (!cfg.configured) {
      mount(box, html`<div class="scan-ask-start"><p>Connect an AI to ask about this image.</p>
        <a class="scan-room-btn" href="#/settings/ai">${icon("sparkles")}<span>Connect an AI</span></a></div>`);
      return;
    }
    if (!aiOn) {
      mount(box, canChange ? html`<div class="scan-ask-start">
          <p>Ask sends the picture on screen to ${sentTo(cfg)} with your question.${info("AI apps that read the records can then see a few key images too. Never the original files.", "AI and scans")}</p>
          <button class="scan-room-btn scan-room-primary" type="button" data-action="ai-on">Let AI see ${who} scans</button></div>`
        : html`<div class="scan-ask-start"><p>Only someone who manages ${who} records can let AI see these scans.</p></div>`);
      return;
    }
    mount(box, html`<div class="scan-ask-log" id="scan-ask-log" aria-live="polite">${ask.turns.map(turnHtml)}</div>
      <form class="scan-ask-form" id="scan-ask-form">
        <textarea class="input" rows="1" maxlength="4000" placeholder="Ask about what's on screen" aria-label="Your question" data-question></textarea>
        <button class="scan-room-btn scan-room-icon scan-room-primary" type="submit" aria-label="${ask.controller ? "Stop" : "Send"}">${icon(ask.controller ? "stop" : "send")}</button>
      </form>
      <p class="scan-ask-foot">${cfg.sends_elsewhere ? `The picture on screen goes to ${sentTo(cfg)} with your question. ` : ""}<a href="#/settings/ai">Change what AI sees</a></p>
      <p class="scan-ask-foot">Answers come from an AI and can be wrong. Syntropy Health doesn't give medical advice.</p>`);
    const form = box.querySelector("#scan-ask-form");
    const field = form.querySelector("[data-question]");
    const fit = () => { field.style.height = "auto"; field.style.height = `${Math.min(field.scrollHeight, 140)}px`; };
    // What's been typed stays, closed to look at another slice and opened again.
    field.value = ask.draft;
    fit();
    field.addEventListener("input", () => { ask.draft = field.value; fit(); });
    field.addEventListener("keydown", (ev) => { if (ev.key === "Enter" && !ev.shiftKey && !ev.isComposing) { ev.preventDefault(); form.requestSubmit(); } });
    form.addEventListener("submit", (ev) => {
      ev.preventDefault();
      if (ask.controller) { ask.controller.abort(); return; }
      const question = field.value.trim();
      if (question) { field.value = ask.draft = ""; fit(); sendQuestion(question); }
    });
    if (wide()) field.focus({ preventScroll: true });
    const log = box.querySelector("#scan-ask-log");
    log.scrollTop = log.scrollHeight;
  };
  const turnHtml = (t) => html`<div class="scan-ask-turn">
    <div class="scan-ask-q">${t.picture ? html`<img src="${t.picture}" alt="">` : ""}<span>${t.question}</span></div>${answerHtml(t)}</div>`;
  const answerHtml = (t) => html`<div class="scan-ask-a ${t.error ? "bad" : ""}">${t.error ? t.error : t.answer ? markdown(t.answer) : html`<span class="scan-ask-dots" aria-label="Waiting for the answer"></span>`}</div>
    ${t.by && !t.error ? html`<div class="scan-ask-by">${t.by}</div>` : ""}`;
  // As an answer comes in, only that answer is drawn, once a frame: each question holds the whole picture it was about.
  let logDue = 0;
  const redrawLog = () => { logDue ||= requestAnimationFrame(() => {
    logDue = 0;
    const log = el.querySelector("#scan-ask-log"), asked = log?.lastElementChild?.querySelector(".scan-ask-q"), turn = ask.turns.at(-1);
    if (!asked || !turn) return;
    const follow = log.scrollHeight - log.scrollTop - log.clientHeight < 60;
    while (asked.nextSibling) asked.nextSibling.remove();
    asked.after(...mount(document.createElement("div"), answerHtml(turn)).childNodes);
    if (follow) log.scrollTop = log.scrollHeight;
  }); };
  const consented = async () => {
    const cfg = ask.cfg;
    if (!cfg.sends_elsewhere) return true;
    if (!cfg.cloud_ack) {
      if (!(await confirmAiProvider(cfg.vendor_name, cfg.vendor_key, "now"))) return false;
      ask.cfg = { ...cfg, cloud_ack: true };
    }
    if (ask.cfg.tools === false && !ask.cfg.summary_ack) {
      if (!(await confirmAiSummary(ask.cfg.vendor_name, ask.cfg.vendor_key))) return false;
      ask.cfg = { ...ask.cfg, summary_ack: true };
    }
    return true;
  };
  const sendQuestion = async (question) => {
    const unsent = () => { ask.draft = question; drawAsk(); };
    if (!(await consented())) { if (!left) unsent(); return; }
    if (left) return;
    const shot = viewer.capture(1280);
    if (!shot) { toast("There's no picture on screen to ask about."); unsent(); return; }
    const picture = shot.toDataURL("image/jpeg", 0.88);
    const caption = captionOf();
    const turn = { question, picture, caption, answer: "", by: "" };
    const earlier = ask.turns.filter((t) => t.answer && !t.error).flatMap((t) => [
      { role: "user", content: `[About a picture: ${t.caption}] ${t.question}` }, { role: "assistant", content: t.answer }]);
    ask.turns.push(turn);
    const cfg = ask.cfg;
    const expect = cfg.kind === "agent" ? { provider: "agent", agent: cfg.agent_id, model: cfg.agent_model || "", vendor: cfg.vendor_key }
      : { provider: cfg.provider, model: cfg.model, vendor: cfg.vendor_key };
    ask.controller = new AbortController();
    drawAsk();
    try {
      let off = false;
      await streamed("/api/ai/chat", { profile_id: study.profile_id, messages: [...earlier, { role: "user", content: question }], expect,
        picture: { study_id: study.id, data: picture.slice(picture.indexOf(",") + 1), caption } }, (ev) => {
        if (ev.type === "delta") turn.answer += ev.text;
        else if (ev.type === "reset") turn.answer = "";
        else if (ev.type === "answer") turn.answer = ev.text;
        else if (ev.type === "error") {
          turn.error = ev.message;
          if (ev.config) ask.cfg = ev.config;
          if (ev.code === "cloud_ack") ask.cfg = { ...ask.cfg, cloud_ack: false };
          if (ev.code === "summary_ack") ask.cfg = { ...ask.cfg, tools: false, summary_ack: false };
        } else if (ev.type === "done") turn.by = ev.by || "";
        redrawLog();
      }, { signal: ask.controller.signal, look: (res) => { off = res.headers.get("X-Scans-AI") === "off"; return !off; } });
      if (off) {
        // Turned off somewhere else since this opened: back to the start, which offers it again to whoever can.
        ask.turns.splice(ask.turns.indexOf(turn), 1);
        aiOn = false;
        return;
      }
      if (!turn.answer && !turn.error) turn.error = "No answer came back. Try again.";
    } catch (err) {
      turn.error = err.name === "AbortError" ? (turn.answer ? "" : "Stopped before an answer.") : err instanceof TypeError ? unreachableMessage() : (err.message || String(err));
    } finally {
      ask.controller = null;
      if (!left) { drawAsk(); saveAsked(); }
    }
  };
  // Kept with the person's other conversations in Ask, the picture said in words (the picture itself isn't kept).
  const saveAsked = () => {
    const done = ask.turns.filter((t) => t.answer);
    if (!done.length) return;
    ask.chatId ||= `c_${Array.from(crypto.getRandomValues(new Uint8Array(12)), (b) => b.toString(16).padStart(2, "0")).join("")}`;
    const messages = done.flatMap((t) => [{ role: "user", content: `${t.question}\n\n(About a picture: ${t.caption})` },
      { role: "assistant", content: t.answer.slice(0, 60000), ...(t.by ? { by: t.by.slice(0, 300) } : {}) }]);
    const first = done[0].question;
    put(`/api/ai/chats/${ask.chatId}?profile=${encodeURIComponent(study.profile_id)}`,
      { title: first.length > 70 ? `${first.slice(0, 67).trim()}…` : first, messages }).catch(() => {});
  };
  const stopAsking = () => { ask.controller?.abort(); };
  const turnAiOn = async (button) => busy(button, async () => {
    try {
      await put("/api/scans/ai", { profile_id: study.profile_id, on: true });
      aiOn = true;
      drawAsk();
    } catch (err) { toast(err.message, "bad"); }
  });

  // ---------------------------------------------------------------- the menus

  const edit = async () => {
    let reports;
    try { ({ reports = [] } = await get(`/api/scans/${study.id}/reports`, undefined, { fresh: true })); } catch (err) { toast(err.message, "bad"); return; }
    if (left) return;
    openCheck([study], study, state, { asked: true, title: "Edit details", reports, after: (saved) => navigate(`#/scans/${saved.id}`) });
  };
  const remove = async () => {
    const sure = await confirmDialog("Delete this scan?", study.files === 1 ? "Its file will be deleted. This can't be undone." : `Its ${study.files} files will be deleted. This can't be undone.`,
      { confirmLabel: "Delete", danger: true });
    if (!sure) return;
    el.inert = true;            // thousands of files take a while to go
    el.classList.add("refreshing");
    const wait = curtain();
    wait.classList.add("clear");
    const slow = setTimeout(() => mount(wait, working("Deleting the scan…")), SLOW_TO_OPEN_MS);
    stopWaiting = () => { clearTimeout(slow); wait.remove(); };         // also when the page is left meanwhile
    try { await del(`/api/scans/${study.id}`); } catch (err) { el.inert = false; el.classList.remove("refreshing"); throw err; } finally { stopWaiting(); }
    if (left) { toast("Scan deleted"); return; }
    // In the iPhone app this scan is a screen of its own, over the list: deleting it goes back to the list, read again.
    if (!(nativeNav && appBridge({ type: "changed" }) && appBridge({ type: "back" }))) location.replace("#/scans");       // Back isn't to a scan that's gone
  };
  const originals = () => el.querySelector("[data-originals]").click();
  tellLeftOut(el.querySelector("[data-originals]"));
  // The whole page, so the menus and messages over it come too.
  let filled = false;
  const fullScreen = () => {
    const leaving = Boolean(document.fullscreenElement);
    (leaving ? document.exitFullscreen() : document.documentElement.requestFullscreen()).then(() => { filled = !leaving; }).catch(() => {});
  };
  const lookMenu = (button) => dropdown(button, vstate.presets.map((n) => ({ label: n, icon: n === vstate.preset ? "check" : "", run: () => viewer.setPreset(n) })));
  // In the iPhone app the buttons are the phone's own, in its bar (a menu there points from its button).
  let split = canSplit();
  const setAppBar = () => setToolbar([
    { id: "ask", title: "Ask", symbol: "sparkles", run: () => togglePanel("ask") },
    ...(study.report ? [{ id: "report", title: "Report", symbol: "doc.text", run: () => togglePanel("report") }] : []),
    { id: "more", title: "More", symbol: "ellipsis", menu: [
      ...(split ? [{ items: [{ id: "split", title: "All Three Views", symbol: "square.grid.2x2", run: splitView }] }] : []),
      { items: [{ id: "files", title: `Original Files (${megabytes(study.bytes)})`, symbol: "square.and.arrow.down", run: originals }] },
      ...(canChange ? [{ items: [{ id: "edit", title: "Edit Details", symbol: "pencil", run: edit }] },
        { items: [{ id: "delete", title: "Delete Scan", symbol: "trash", destructive: true, run: () => remove().catch((err) => toast(err.message, "bad")) }] }] : []),
    ] },
  ]);
  const inApp = Boolean(setAppBar());
  room.classList.toggle("scan-room-app", inApp);
  splitChanged = () => { if (inApp && split !== canSplit()) { split = !split; setAppBar(); } };

  const stop = onAction(el, {
    series: ({ id: seriesId }) => open(study.series_list.find((s) => s.id === seriesId)),
    jump: ({ id: markId }) => { const m = marks.find((x) => x.id === markId); if (m) jump(m); },
    "mark-more": ({ id: markId }, button) => markMenu(markId, button),
    mark: (_, button) => { const m = markHere(); if (m) markMenu(m.id, button); else addMark(); },
    view: ({ view }) => setView(view),
    look: ({ look }) => viewer.setPreset(look),
    also: () => { alsoOpen = !alsoOpen; drawRail(); el.querySelector(PHONE.matches ? "#scan-sheet .scan-also" : "#scan-rail .scan-also")?.focus(); },
    "look-menu": (_, button) => lookMenu(button),
    light: () => viewer.toggleLight(),
    fit: () => viewer.fit(),
    report: () => togglePanel("report"),
    ask: () => togglePanel("ask"),
    "series-sheet": () => togglePanel("series"),
    "close-panel": () => closePanel(),
    "open-record": () => openRecord(study.report.id),
    "ai-on": (_, button) => turnAiOn(button),
    more: (_, button) => dropdown(button, [
      ...(canSplit() ? [{ label: vstate.mode === "planes" ? "One view at a time" : "All three views", icon: "layers", run: splitView }] : []),
      ...(document.fullscreenEnabled && !PHONE.matches ? [{ label: document.fullscreenElement ? "Leave full screen" : "Full screen", icon: document.fullscreenElement ? "shrink" : "expand", run: fullScreen }] : []),
      { label: `Original files (${megabytes(study.bytes)})`, icon: "download", run: originals },
      ...(canChange ? ["-", { label: "Edit details", icon: "pencil", run: edit }, { label: "Delete this scan", icon: "trash", danger: true, run: () => remove().catch((err) => toast(err.message, "bad")) }] : []),
    ]),
  });
  scrim.addEventListener("click", () => closePanel());
  // Opened from another page of the app, back is the browser's Back: to that page, at the place it was left.
  el.querySelector("[data-back]").addEventListener("click", (ev) => {
    if (ev.button || ev.metaKey || ev.ctrlKey || ev.shiftKey) return;
    // In a phone app the scan is a screen of its own over the list (with this bar on Android): back closes it.
    if (nativeNav && appBridge({ type: "back" })) { ev.preventDefault(); return; }
    if (!history.state?.within) return;
    ev.preventDefault();
    history.back();
  });
  // The arrows move through the slices from the moment a scan opens, wherever the keyboard is on the page.
  const keys = (ev) => {
    const field = ev.target.closest?.("input, textarea, select, [contenteditable]");
    if (ev.defaultPrevented || (field && ev.key !== "Escape") || ev.isComposing) return;
    // Escape closes what's on top, and then the scan. A dialog, a menu and the browser's full screen each close themselves.
    if (ev.key === "Escape") {
      if (dialogOpen() || document.fullscreenElement) return;
      ev.preventDefault();
      if (panel) closePanel();
      else if (lit) viewer.toggleLight(false);
      else el.querySelector("[data-back]").click();
      return;
    }
    const k = LOOK_KEYS.indexOf(ev.key);
    if (k >= 0 && vstate.presets?.[k] && !ev.metaKey && !ev.ctrlKey && !ev.altKey) { ev.preventDefault(); viewer.setPreset(vstate.presets[k]); return; }
    viewer.onKey(ev);
  };
  document.addEventListener("keydown", keys);
  const relayout = () => {
    land();
    if (PHONE.matches && vstate.mode === "planes") splitView();
    barKey = "";
    drawBar();
    drawCurrent();
    if (panel) { const kind = panel; panel = ""; side.hidden = sheet.hidden = scrim.hidden = true; room.classList.remove("scan-room-paneled"); openPanel(kind); }
  };
  PHONE.addEventListener("change", relayout);
  TIGHT.addEventListener("change", drawBar);

  // ---------------------------------------------------------------- the picture it was opened from, growing into place

  const place = (r) => ({ left: `${r.left}px`, top: `${r.top}px`, width: `${r.width}px`, height: `${r.height}px` });
  // The viewer's own picture stays out of sight until the one in flight has landed exactly on it; then the one gives way
  // to the other.
  const settle = (g) => {
    room.classList.remove("scan-room-landing");                // there at once, under the one that fades
    g.box.animate([{ opacity: 1 }, { opacity: 0 }], { duration: 160, easing: "ease-out", fill: "forwards" }).finished.then(() => g.box.remove(), () => g.box.remove());
  };
  // It stays on screen, there, until the viewer has drawn: held by the viewer itself, so what's opened over it is over it.
  const hold = (g) => {
    if (ghost !== g || left) return;
    ghost = null;
    viewer.hold(g.src);
    room.classList.remove("scan-room-landing");
    setTimeout(() => g.box.remove(), 60);                      // the viewer's has been drawn by then
  };
  /** At once, when what's around it changes and it would be left lying across that. */
  const land = () => {
    if (!picture?.box.isConnected) return;
    ghost = null;
    if (!vstate.kind) viewer.hold(picture.image.src);
    picture.box.remove();
    room.classList.remove("scan-room-landing");
  };
  const landed = () => {
    if (!ghost || !vstate.kind) return;
    const g = ghost;
    ghost = null;
    g.flown.then(async () => {
      // Where the slice really is, once it's drawn, if that isn't quite where the picture was sent.
      const at = viewer.pictureRect();
      if (at && !left && g.box.isConnected && ["left", "top", "width", "height"].some((k) => Math.abs(at[k] - g.end[k]) > 1)) {
        await g.box.animate([place(g.end), place(at)], { duration: 140, easing: "ease-out", fill: "forwards" }).finished.catch(() => {});
      }
      settle(g);
    });
  };
  // The picture that was pressed stays where it is while the page around it goes dark...
  const f = flight;
  flight = null;
  if (f && performance.now() - f.at < 3000 && !noMotion()) {
    const image = new Image();
    image.src = f.src;
    const box = document.createElement("div");
    box.className = "scan-flight";
    box.append(image);
    Object.assign(box.style, place(f.rect), { borderRadius: "10px" });
    picture = { box, image, from: f.rect, ready: image.decode().then(() => {
      if (left) return;
      document.body.append(box);
      box.animate([{ opacity: 0 }, { opacity: 1 }], { duration: 90 });       // over whatever was playing in its tile
    }) };
  }
  // ...and grows from there into the viewer.
  const fly = () => {
    const target = host.getBoundingClientRect();
    if (!picture || !target.width || !target.height) { picture?.box.remove(); return; }
    room.classList.add("scan-room-landing");
    const { box, image, from, ready } = picture;
    ready.then(() => {
      if (left) return;
      const ratio = image.naturalWidth / image.naturalHeight;
      const scale = Math.min(target.width / ratio, target.height);
      const [w, h] = [scale * ratio, scale];
      // From where it was, cropped as it was there (the picture always fills the box), to all of it, as the viewer draws it.
      const end = { left: target.left + (target.width - w) / 2, top: target.top + (target.height - h) / 2, width: w, height: h };
      Object.assign(box.style, place(end), { borderRadius: "0" });
      const flying = box.animate([{ ...place(from), borderRadius: "10px" }, { ...place(end), borderRadius: "0px" }], { duration: 420, easing: EASE_OUT });
      const g = ghost = { box, end, src: image.src, flown: flying.finished.catch(() => {}) };
      landed();
      g.flown.then(() => hold(g));
    }, () => { box.remove(); room.classList.remove("scan-room-landing"); });
  };
  el.addEventListener("page-shown", fly, { once: true });
  // In the iPhone app: dark bars around the pictures, and the tab bar out of the way while a scan is open.
  if (nativeNav) appBridge({ type: "immersive", on: true });
  if (!prefersStill() && !nativeNav) room.classList.add("scan-room-enter");

  // ---------------------------------------------------------------- first view

  drawRail();
  drawBar();
  const markAsked = params?.get("mark") && marks.find((m) => m.id === params.get("mark"));
  const seriesAsked = params?.get("series") && study.series_list.find((s) => s.id === params.get("series"));
  const first = primary.find((s) => s.id === study.cover_series_id) || primary[0] || also[0];
  if (markAsked) jump(markAsked);
  else if (seriesAsked || first) open(seriesAsked || first, params?.get("view") === "3d" ? { mode: "3d" } : undefined);
  if (study.report && wide() && reportKeptOpen()) openPanel("report");

  // `first`: there's one dark room, and a phone hasn't the memory for two sets of pictures. This one goes before it's drawn again, which
  // is only when this says that there's something else to show.
  const unchanged = async () => {
    const now = await get(`/api/scans/${encodeURIComponent(id)}`, undefined, { fresh: true });
    return without(now) === came && JSON.stringify(now.marks || []) === JSON.stringify(marks);       // a bookmark just made here is no news
  };
  return Object.assign(() => {
    left = true;
    stopWaiting();
    stop();
    stopAsking();
    corners.disconnect();
    const dark = leaveDark(room);
    if (dark) setTimeout(() => viewer.destroy(), dark); else viewer.destroy();
    corner.destroy();
    if (nativeNav) appBridge({ type: "immersive", on: false });
    ghost?.box.remove();
    document.querySelectorAll(".scan-flight").forEach((b) => b.remove());
    document.removeEventListener("keydown", keys);
    PHONE.removeEventListener("change", relayout);
    TIGHT.removeEventListener("change", drawBar);
    if (filled && document.fullscreenElement) document.exitFullscreen().catch(() => {});
  }, { first: unchanged });
}

/** A report's text with the lines it was wrapped at joined up again, so it fits the panel. A blank line, a heading
 * ("FINDINGS:"), a numbered or bulleted line and the line after the end of a sentence still start a new line. */
function unwrapped(text) {
  const out = [];
  for (const line of String(text).replace(/\r\n?/g, "\n").split("\n").map((l) => l.trim())) {
    const last = out[out.length - 1];
    if (last && line && !/[:.]$/.test(last) && !/^([-*•]|\d+[.)]|[A-Z][A-Z /&-]{2,}:)/.test(line)) out[out.length - 1] = `${last} ${line}`;
    else out.push(line);
  }
  return out.join("\n");
}

/** A selector that finds a button again after the bar is drawn anew, so the keyboard stays where it was. */
function focusKey(button) {
  const data = Object.entries(button.dataset).map(([k, v]) => `[data-${k.replace(/[A-Z]/g, (c) => `-${c.toLowerCase()}`)}="${CSS.escape(v)}"]`).join("");
  return data || null;
}

/**
 * What each series is called in its scan, by id. One that can be looked at from every side isn't named after the side it
 * was taken from ("Cross-section" over a front view), and a CT's soft tissue copy is the scan itself.
 */
function namesIn(study, primary) {
  const plain = (s) => (s.modality === "CT" ? s.name.replace(" · Soft tissue", "") : s.name);
  const short = (s) => {
    if (s.kind !== "volume") return plain(s);
    const rest = s.name.split(" · ").slice(1).filter((word) => s.modality !== "CT" || !/^(Soft tissue|Bone detail|Lung detail)$/.test(word)).join(" · ");
    return rest ? rest[0].toUpperCase() + rest.slice(1) : study.kind;
  };
  const shorts = primary.map(short);
  const twice = (name) => shorts.filter((n) => n === name).length > 1;
  return new Map(study.series_list.map((s) => [s.id, primary.includes(s) && !twice(short(s)) ? short(s) : plain(s)]));
}

/** Whether a CT series is another drawing of one that's in the list: cut in another plane, or the same slices sharpened. */
function isCopy(series, all) {
  const whole = (s) => s.modality === "CT" && s.kind === "volume";
  if (!whole(series)) return false;
  const contrast = (s) => s.name.includes("with contrast");
  const sharp = (s) => /Bone detail|Lung detail/.test(s.name);
  return all.some((s) => s !== series && whole(s) && contrast(s) === contrast(series) && (
    (s.plane === "axial" && series.plane !== "axial")
    || (s.plane === series.plane && sharp(series) && !sharp(s) && String(s.shape) === String(series.shape) && Math.abs(s.slice_mm - series.slice_mm) < 0.05)));
}

/** Why a stack of slices isn't drawn in 3D. */
function whyFlat(series) {
  if (series.kind === "volume") {
    if (Object.keys(series.three_d || {}).length) return "This browser can't draw in 3D.";
    return `3D shows little of a scan this thin. These slices cover ${Math.round(((series.shape?.[0] || series.images) * series.slice_mm) / 10)} cm.`;
  }
  const apart = series.slice_mm ? Math.round(series.slice_mm * 10) / 10 : 0;
  if (series.slice_mm > 3.05) return `3D needs slices 3 mm apart or less. These are ${apart} mm apart.`;
  if ((series.notes || []).some((n) => n.kind === "missing")) return "3D needs every slice, and some of these are missing.";
  if (series.images < 30) return `3D needs at least 30 slices. This series has ${series.images}.`;
  return "3D needs to know exactly where each slice is, and these files don't say.";
}

/** What a series in the rail holds, in a few words. */
function countOf(series) {
  if (series.volume) return plural(series.images, "image");
  if (series.document) return plural(series.document.pages || series.pictures.length, "page");
  if (series.model) return "3D model";
  if (series.video) return "Video";
  const clips = series.pictures.filter((p) => p.clip).length;
  const stills = series.pictures.length - clips;
  if (clips) return [clips ? plural(clips, "clip") : "", stills ? plural(stills, "image") : ""].filter(Boolean).join(" · ");
  if (series.pictures.length !== 1) return series.pictures.length ? plural(series.pictures.length, "image") : "";
  // One picture: nothing to count. What the scanner called it tells two of the same view apart.
  return / \d+$/.test(series.name) && series.scanner_name ? series.scanner_name : "";
}

/** A report the scanner kept as structured text: its headings and what's under each, as written. */
function outlineCard(outline) {
  const items = (list) => list.map((item) => (item.items?.length
    ? html`<section><h4>${item.label}</h4>${item.text ? html`<p>${item.text}</p>` : ""}${items(item.items)}</section>`
    : html`<p>${item.label && item.label !== item.text ? html`<span class="scan-text-label">${item.label}</span> ` : ""}${item.text}</p>`));
  return html`<article class="scan-text"><h3>${outline.title}</h3>${items(outline.items || [])}
    ${outline.signed ? html`<p class="small">${[outline.signed.by ? `Signed by ${outline.signed.by}` : "Signed", outline.signed.on ? fmtDate(outline.signed.on.slice(0, 10)) : ""].filter(Boolean).join(", ")}</p>` : ""}</article>`;
}
