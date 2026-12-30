// The viewer for scans: a stack of slices to move through, one way or three at once; pictures (an X-ray, a page of
// paperwork) and clips (an ultrasound run) to page through; a 3D model to turn; a video. A whole volume can also be
// turned in 3D (scan-3d.js).
//
// Slices are drawn as the scanner stored them, never resampled: each pixel on screen comes from one number in the
// file, at a brightness range the person can change. A true volume can also be cut the other two ways. Nothing here
// measures, marks or interprets: the controls around it (views/scans.js) say what to show, and hear what's shown.

import { createSolid, hideWorker, onDrag, ownWheel, showWorker } from "./scan-3d.js";
import { reachable, unreachableMessage, whenBack, whileThere } from "./api.js";
import { html, icon, mount } from "./ui.js";

const KINDS = { 2: Uint8Array, 4: Int16Array, 512: Uint16Array, 16: Float32Array };
// Brightness ranges radiology uses for CT, in the scanner's own units (centre, width), named by what they show.
const CT_WIDEST = 4096;       // all a CT's numbers: some exports ask for a range several times that, which draws it nearly black
export const CT_RANGES = [["Brain", 40, 80], ["Soft tissue", 40, 400], ["Bone", 500, 2000], ["Lungs", -600, 1500]];
// Each is offered only where it shows something of its own (or where the part isn't known). In a head that's the brain and
// the bone: the soft tissue range draws the brain as one flat grey.
const RANGE_PARTS = { Brain: (area) => ["head", "whole_body"].includes(area), "Soft tissue": (area) => area !== "head",
  Lungs: (area) => ["chest", "abdomen", "whole_body"].includes(area) };
const rangesFor = ({ area, sharp }) => CT_RANGES.filter(([name]) => (!area || !RANGE_PARTS[name] || RANGE_PARTS[name](area)) && !(sharp && name === "Brain"));
export const PLANE_NAMES = { axial: "Cross-section", coronal: "Front", sagittal: "Side" };
// Where the body's directions go on screen, as radiology draws each view: [toward the right of the screen, toward the bottom].
const SCREEN = { axial: [[-1, 0, 0], [0, -1, 0]], coronal: [[-1, 0, 0], [0, 0, -1]], sagittal: [[0, -1, 0], [0, 0, -1]] };
const LETTERS = [["R", "L"], ["A", "P"], ["H", "F"]];
// What the edges of a picture are called, in plain words: the body's own right and left, front and back, head and feet.
const WORDS = { R: "Right", L: "Left", A: "Front", P: "Back", H: "Head", F: "Feet" };
/** What to say of a download that failed. A browser's own words for a server that can't be reached ("Load failed") help nobody. */
const wentWrong = (err, otherwise) => (err instanceof TypeError ? unreachableMessage() : err?.message || otherwise);
const MAX_ZOOM = 12;
const ZOOM_STEP = 1.3;
const STALLED_MS = 30000;    // a download with nothing new for this long has lost its connection, whatever the server says to others
const WAIT_MS = 700;         // a download shorter than this says nothing: a bar that comes and goes at once is only a flicker
const TICKS_APART = 7;       // the least room between two of the slice rail's ticks, in CSS pixels
const SWIPE = 30;            // this far across is a swipe
const RAIL_ROOM = 48;        // what the slice rail takes of the right edge
// Set once someone has moved through slices, or turned one in 3D, here: they need no telling.
const HINT_KEY = "syntropy-scan-moved";
const TURN_KEY = "syntropy-scan-turned";
const touchy = () => window.matchMedia("(hover: none)").matches;

let webgl2Here = null;
/** Whether this browser draws 3D the way NiiVue needs: asked once, of a canvas that's then let go. */
export function webgl2() {
  if (webgl2Here === null) {
    try {
      const gl = document.createElement("canvas").getContext("webgl2");
      webgl2Here = Boolean(gl);
      gl?.getExtension("WEBGL_lose_context")?.loseContext();
    } catch { webgl2Here = false; }
  }
  return webgl2Here;
}

const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
const cross = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
const length = (a) => Math.hypot(a[0], a[1], a[2]);
const main = (a) => a.map(Math.abs).indexOf(Math.max(...a.map(Math.abs)));
const clamp = (v, low, high) => Math.min(high, Math.max(low, v));

/** A NIfTI-1 file as the server writes it: numbers in [slice][row][column] order, and where the block sits in the body. */
function readVolume(buffer) {
  const view = new DataView(buffer);
  if (buffer.byteLength < 352 || view.getInt32(0, true) !== 348) throw new Error("This series couldn't be read.");
  const size = [view.getInt16(42, true), view.getInt16(44, true), view.getInt16(46, true)];
  const Kind = KINDS[view.getInt16(70, true)];
  const offset = view.getFloat32(108, true);
  if (!Kind || size.some((n) => n < 1) || offset + size[0] * size[1] * size[2] * Kind.BYTES_PER_ELEMENT > buffer.byteLength) {
    throw new Error("This series couldn't be read.");
  }
  const rows = [0, 1, 2].map((r) => [0, 1, 2, 3].map((c) => view.getFloat32(280 + 16 * r + 4 * c, true)));
  const steps = [0, 1, 2].map((axis) => rows.map((row) => row[axis]));       // each axis' step through the body, in millimetres
  const [calMax, calMin] = [view.getFloat32(124, true), view.getFloat32(128, true)];
  return { size, steps, origin: rows.map((row) => row[3]), data: new Kind(buffer, offset, size[0] * size[1] * size[2]),
    suggested: calMax > calMin ? [calMin, calMax] : null, buffer };
}

/** The range that shows most of what's there, for a series whose files suggested none: between the 1st and 99th numbers in a hundred. */
function spread(data) {
  const step = Math.max(1, Math.floor(data.length / 200000));
  const sample = new Float32Array(Math.ceil(data.length / step));
  for (let i = 0, k = 0; i < data.length; i += step) sample[k++] = data[i];
  sample.sort();
  const [low, high] = [sample[Math.floor(sample.length * 0.01)], sample[Math.floor(sample.length * 0.99)]];
  return high > low ? [low, high] : [low, low + 1];
}

/** The three ways to cut the block. The first is always the way it was scanned, drawn exactly as stored. */
function planesOf(volume, wholeVolume) {
  const { steps } = volume;
  const named = (h, v) => ["sagittal", "coronal", "axial"][main(cross(steps[h], steps[v]))];
  const planes = [{ through: 2, h: 0, v: 1, flipH: false, flipV: false, name: named(0, 1) }];
  if (!wholeVolume) return planes;
  for (const through of [1, 0]) {
    const [a, b] = [0, 1, 2].filter((axis) => axis !== through);
    const name = named(a, b);
    if (planes.some((p) => p.name === name)) continue;         // a block scanned at a steep angle doesn't cut three clean ways
    const [right, down] = SCREEN[name];
    const [h, v] = Math.abs(dot(steps[a], right)) >= Math.abs(dot(steps[b], right)) ? [a, b] : [b, a];
    planes.push({ through, h, v, flipH: dot(steps[h], right) < 0, flipV: dot(steps[v], down) < 0, name });
  }
  const order = ["axial", "coronal", "sagittal"];
  return [...planes].sort((p, q) => order.indexOf(p.name) - order.indexOf(q.name));
}

/** The way an axis runs through the body: the letter of the direction its numbers count toward. */
function towardOf(volume, axis) {
  const step = volume.steps[axis];
  const k = main(step);
  return step[k] > 0 ? LETTERS[k][0] : LETTERS[k][1];
}

function edgeLetters(volume, plane) {
  const toward = (axis, flipped) => {
    const direction = volume.steps[axis].map((n) => (flipped ? -n : n));
    const k = main(direction);
    return direction[k] > 0 ? LETTERS[k] : [LETTERS[k][1], LETTERS[k][0]];
  };
  const [right, left] = toward(plane.h, plane.flipH);
  const [bottom, top] = toward(plane.v, plane.flipV);
  return { right: WORDS[right], left: WORDS[left], bottom: WORDS[bottom], top: WORDS[top] };
}

const modelIn = (library) => new library.NiiVue({
  backgroundColor: [0, 0, 0, 1], sliceType: library.SLICE_TYPE.RENDER, isOrientCubeVisible: false, is3DCrosshairVisible: false,
  isOrientationTextVisible: false, isColorbarVisible: false, isLegendVisible: false, isDragDropEnabled: false, isThumbnailVisible: false,
  placeholderText: "" });
const modelFile = (buffer, name) => ({ url: new File([buffer], name), rgba255: [226, 218, 204, 255] });

/** The model alone, square, with a little room round it: what's drawn is the whole stage, mostly black. */
function framed(drawn) {
  if (!drawn?.width) return null;
  const { width, height } = drawn;
  const pixels = drawn.getContext("2d").getImageData(0, 0, width, height).data;
  let [left, top, right, bottom] = [width, height, -1, -1];
  for (let y = 0; y < height; y += 2) {
    for (let x = 0; x < width; x += 2) {
      const at = (y * width + x) * 4;
      if (pixels[at] + pixels[at + 1] + pixels[at + 2] > 24) { left = Math.min(left, x); right = Math.max(right, x); top = Math.min(top, y); bottom = Math.max(bottom, y); }
    }
  }
  if (right < 0) return null;
  const side = Math.min(Math.max(right - left, bottom - top) * 1.24 + 8, Math.max(width, height));
  const [cx, cy] = [(left + right) / 2, (top + bottom) / 2];
  const out = document.createElement("canvas");
  out.width = out.height = Math.min(512, Math.round(side));
  const pen = out.getContext("2d");
  pen.fillStyle = "#000";
  pen.fillRect(0, 0, out.width, out.height);
  pen.imageSmoothingQuality = "high";
  pen.drawImage(drawn, cx - side / 2, cy - side / 2, side, side, 0, 0, out.width, out.height);
  return out;
}

/** A video's frame a little way in, as a picture: null when this browser can't play it. */
function stillOf(movie) {
  if (!movie.videoWidth) return null;
  const still = document.createElement("canvas");
  [still.width, still.height] = [movie.videoWidth, movie.videoHeight];
  still.getContext("2d").drawImage(movie, 0, 0);
  return still;
}

/** The picture the list shows for a model or a video that hasn't been opened yet, drawn out of sight. Null if it can't be. */
export async function pictureOf({ model, video }) {
  const box = document.createElement("div");
  box.className = "scan-unseen";
  box.setAttribute("aria-hidden", "true");
  document.body.append(box);
  let viewer = null;
  try {
    if (video) {
      const movie = Object.assign(document.createElement("video"), { muted: true, playsInline: true, preload: "auto" });
      box.append(movie);
      const reached = (event, act) => new Promise((resolve, reject) => {
        const late = setTimeout(() => reject(new Error("took too long")), 12000);
        movie.addEventListener(event, () => { clearTimeout(late); resolve(); }, { once: true });
        movie.addEventListener("error", () => { clearTimeout(late); reject(new Error("can't be played")); }, { once: true });
        act();
      });
      await reached("loadeddata", () => { movie.src = video.url; });
      const at = Math.min((movie.duration || 0) * 0.1, 2);
      if (at > 0.05) await reached("seeked", () => { movie.currentTime = at; });
      const still = stillOf(movie);
      movie.removeAttribute("src");
      movie.load();
      return still && new Promise((resolve) => still.toBlob(resolve, "image/jpeg", 0.88));
    }
    if (!webgl2()) return null;
    const [response, library] = await Promise.all([fetch(model.url, { credentials: "same-origin", headers: { "X-Requested-With": "syntropy" } }), import("../vendor/niivue/niivue.js")]);
    if (!response.ok) return null;
    const surface = document.createElement("canvas");
    box.append(surface);
    viewer = modelIn(library);
    await viewer.attachToCanvas(surface);
    await viewer.loadMeshes([modelFile(await response.arrayBuffer(), model.name)]);
    await new Promise((resolve) => setTimeout(resolve, 250));
    const still = framed(viewer._captureCanvas?.()?.canvas);
    return still && new Promise((resolve) => still.toBlob(resolve, "image/png"));
  } catch { return null; }
  finally { try { viewer?.destroy?.(); } catch { /* gone already */ } box.remove(); }
}

/**
 * The viewer, drawn into `host`. `onState(state)` hears whenever what's shown changes (the series, the view, the slice,
 * the brightness), `onSlice(index, total)` each time a new slice comes up, and `onLight(open)` as the brightness panel
 * opens and closes.
 */
export function createViewer(host, { onState, onSlice, onLight } = {}) {
  mount(host, html`
    <div class="scan-stage" tabindex="-1" role="application" aria-label="Scan viewer">
      <canvas class="scan-canvas"></canvas>
      <img class="scan-held" alt="" hidden>
      <video class="scan-movie" playsinline controls controlslist="nodownload noremoteplayback" disablepictureinpicture preload="metadata" hidden></video>
      <div class="scan-edges"><span class="scan-edge scan-edge-top"></span><span class="scan-edge scan-edge-bottom"></span>
        <span class="scan-edge scan-edge-left"></span><span class="scan-edge scan-edge-right"></span></div>
      <div class="scan-panes" hidden></div>
      <div class="scan-wait" hidden><div class="progress"><div></div></div><span role="status"></span></div>
      <div class="scan-line" role="progressbar" aria-label="Loading" aria-valuemin="0" aria-valuemax="100" hidden><div></div></div>
      <div class="scan-message" hidden></div>
      <div class="scan-rail" role="slider" tabindex="0" aria-label="Slice" aria-orientation="vertical" hidden>
        <span class="scan-cut-mark" aria-hidden="true">Cut away</span><div class="scan-ticks"></div><div class="scan-rail-marks" aria-hidden="true"></div>
        <div class="scan-thumb-mark"></div></div>
      <span class="scan-count" aria-hidden="true"></span>
      <p class="scan-hint" hidden></p>
      <div class="scan-light" hidden></div>
      <div class="scan-clipbar" hidden>
        <button class="scan-tool" type="button" data-clip="play" aria-label="Pause">${icon("pause")}</button>
        <input type="range" min="1" max="1" value="1" step="1" aria-label="Frame">
      </div>
    </div>`);
  const stage = host.querySelector(".scan-stage");
  const canvas = stage.querySelector("canvas");
  const context = canvas.getContext("2d");
  const wait = stage.querySelector(".scan-wait");
  const held = stage.querySelector(".scan-held");
  const line = stage.querySelector(".scan-line");
  const message = stage.querySelector(".scan-message");
  const light = stage.querySelector(".scan-light");
  const movie = stage.querySelector(".scan-movie");
  if (!document.fullscreenEnabled && !movie.webkitSupportsFullscreen) movie.setAttribute("controlslist", "nodownload noremoteplayback nofullscreen");   // the Android app
  const clipBar = stage.querySelector(".scan-clipbar");
  const clipSlider = clipBar.querySelector("input");
  const playButton = clipBar.querySelector("button");
  const rail = stage.querySelector(".scan-rail");
  const ticks = rail.querySelector(".scan-ticks");
  const thumb = rail.querySelector(".scan-thumb-mark");
  const railMarks = rail.querySelector(".scan-rail-marks");
  const count = stage.querySelector(".scan-count");
  const hint = stage.querySelector(".scan-hint");
  let hintGone = 0;
  const panesBox = stage.querySelector(".scan-panes");
  const edgesBox = stage.querySelector(".scan-edges");
  const edges = Object.fromEntries(["top", "bottom", "left", "right"].map((side) => [side, stage.querySelector(`.scan-edge-${side}`)]));

  const slice = document.createElement("canvas");       // the current picture at its own size, before it's fitted to the stage
  const sliceContext = slice.getContext("2d");
  const paneSlices = [0, 1, 2].map(() => document.createElement("canvas"));     // each plane's, in the three-way view
  let request = null;                                   // the download under way
  let shown = null;                                     // { kind: "stack" | "pictures" | "model" | "video", ... }
  let model = null;                                     // the 3D viewer and its canvas, while a model is shown
  let solid = null;                                     // the 3D view of a volume, once there's been one
  let view = { zoom: 1, x: 0, y: 0 };
  let range = [0, 1];
  let tone = { brightness: 1, contrast: 1, invert: false };
  let table = null;
  let frame = 0;
  let closed = false;
  let changing = false;                                 // another series is on its way: what's on screen isn't it, and stays only till then
  let panes = [];                                       // in the three-way view: each plane's place on the canvas
  let paneShifts = [[0, 0], [0, 0], [0, 0]];            // and how far each is moved, zoomed in
  let marks = [];                                       // the marked slices of what's shown: { plane, position }

  /** Words in the picture's place. `again` gets what failed once more: with a button, and by itself once the server is back. */
  let stopAsking = null;
  const say = (text, again = null) => {
    stopAsking?.();
    stopAsking = null;
    message.hidden = !text;
    mount(message, text ? html`<div role="alert"><p>${text}</p>${again ? html`<button class="scan-room-btn" type="button">Try again</button>` : ""}</div>` : "");
    if (!text || !again) return;
    const retry = () => { say(""); again(); };
    message.querySelector("button").addEventListener("click", retry);
    if (text === unreachableMessage()) stopAsking = whenBack(retry);
  };
  // Over a picture that can already be looked at, how far the rest has come is a thin line along the top edge.
  let lineDue = 0;
  const lining = (fraction) => {
    if (fraction == null) { clearTimeout(lineDue); lineDue = 0; line.hidden = true; return; }
    if (line.hidden && !lineDue) lineDue = setTimeout(() => { lineDue = 0; line.hidden = false; }, WAIT_MS);
    line.firstElementChild.style.width = `${Math.round(fraction * 1000) / 10}%`;
    line.setAttribute("aria-valuenow", String(Math.round(fraction * 100)));
  };
  /** Shows a series' small picture where its slice will be, until that's drawn: nothing turns black in between. */
  const hold = (src) => {
    if (shown || !src) return;
    if (changing) { waiting(null); lining(0); }              // told by the line from here on
    held.src = src;
    held.hidden = false;
  };
  const letGo = (now) => {
    if (held.hidden) return;
    const gone = () => { held.hidden = true; held.removeAttribute("src"); };
    if (now || !held.animate) { gone(); return; }
    const fade = held.animate([{ opacity: 1 }, { opacity: 0 }], { duration: 160, easing: "ease-out" });
    fade.finished.then(gone, gone);
  };

  let waitDue = 0;
  // What's on screen stays, dimmed once it's a wait worth showing, until what comes next is here to take its place.
  const waiting = (fraction, text = "") => {
    if (fraction != null && !held.hidden) { lining(fraction); return; }
    if (fraction == null) {
      clearTimeout(waitDue);
      waitDue = 0;
      wait.hidden = true;
      stage.classList.remove("scan-busy");
    } else if (wait.hidden && !waitDue) waitDue = setTimeout(() => { waitDue = 0; wait.hidden = false; stage.classList.add("scan-busy"); }, WAIT_MS);
    wait.lastElementChild.textContent = text;
    // In 3D there's a picture behind it already (the slice, then the object): it's out of the way, at the bottom.
    wait.classList.toggle("low", shown?.mode === "3d");
    wait.firstElementChild.classList.toggle("working", fraction === 0);
    wait.firstElementChild.firstElementChild.style.width = fraction ? `${Math.round(fraction * 100)}%` : "";
  };

  // A phone is sent every second slice or so of a large scan. Slices are counted as they are in the whole of it everywhere
  // outside: on the rail, in marks, and in what AI is told. Each one sent stands for itself and those left out after it.
  const stepOf = (axis) => Math.max(1, Math.ceil(shown.whole[axis] / shown.volume.size[axis]));
  const inWhole = (index, axis = shown.plane.through) => index * stepOf(axis);
  const asLoaded = (position, axis = shown.plane.through) => Math.floor(position / stepOf(axis));

  // ---------------------------------------------------------------- what the controls around it hear

  function state() {
    if (!shown) return { kind: null };
    if (shown.kind === "stack") {
      const { volume, plane, mode, planes, modality } = shown;
      const now = { kind: "stack", mode, planes: planes.map((p) => p.name), plane: plane.name, index: inWhole(shown.index), total: shown.whole[plane.through], modality,
        toward: towardOf(volume, plane.through), range: [...range], preset: modality === "CT" ? tissueOf() : null,
        presets: modality === "CT" ? rangesFor(shown).map(([n]) => n) : [], can3d: Boolean(shown.three), moved: view.zoom > 1.001 || relit() };
      if (mode !== "3d") return now;
      // In 3D the looks are the 3D ones, and there's the cut and the light.
      const { look, looks, ...more } = solid.state();
      return { ...now, preset: look, presets: looks, ...more };
    }
    if (shown.kind === "pictures") return { kind: "pictures", index: shown.index, total: shown.pictures.length, mode: "slices", planes: [], moved: view.zoom > 1.001 || relit() };
    return { kind: shown.kind, moved: Boolean(model?.moved) };
  }
  /** The CT range the brightness is at, or near enough: a scanner's own is often a shade off the usual one. */
  function presetOf([low, high] = range) {
    const [centre, width] = [(low + high) / 2, high - low];
    const off = ([, c, w]) => Math.abs(centre - c) / w + Math.abs(Math.log(width / w));
    const nearest = rangesFor(shown).sort((a, b) => off(a) - off(b))[0];
    return nearest && off(nearest) < 0.3 ? nearest[0] : null;
  }
  let told = "";
  const tell = () => {
    const now = state();
    const said = JSON.stringify(now);
    if (said !== told) { told = said; onState?.(now); }
  };

  // ---------------------------------------------------------------- drawing

  function sized() {
    const ratio = Math.min(window.devicePixelRatio || 1, 2);
    const [w, h] = [Math.round(stage.clientWidth * ratio), Math.round(stage.clientHeight * ratio)];
    if (canvas.width !== w || canvas.height !== h) { canvas.width = w; canvas.height = h; }
    return ratio;
  }

  function lookup() {
    // Every number the file can hold, already turned into a shade: drawing a slice is then one lookup per pixel.
    const { data } = shown.volume;
    if (data instanceof Float32Array) { table = null; return; }
    const [first, entries] = data instanceof Int16Array ? [-32768, 65536] : [0, data instanceof Uint16Array ? 65536 : 256];
    table = { first, shades: new Uint8Array(entries) };
    const scale = 255 / Math.max(range[1] - range[0], 1e-6);
    for (let i = 0; i < entries; i++) table.shades[i] = clamp(Math.round((i + first - range[0]) * scale), 0, 255);
  }

  function paint(target, plane, index) {
    const { size, data } = shown.volume;
    const pen = target.getContext("2d");
    const strides = [1, size[0], size[0] * size[1]];
    const [w, h] = [size[plane.h], size[plane.v]];
    if (target.width !== w || target.height !== h) { target.width = w; target.height = h; }
    const image = pen.createImageData(w, h);
    const pixels = new Uint32Array(image.data.buffer);
    const base = index * strides[plane.through];
    const [stepH, stepV] = [strides[plane.h] * (plane.flipH ? -1 : 1), strides[plane.v] * (plane.flipV ? -1 : 1)];
    const start = base + (plane.flipH ? (w - 1) * strides[plane.h] : 0) + (plane.flipV ? (h - 1) * strides[plane.v] : 0);
    const scale = 255 / Math.max(range[1] - range[0], 1e-6);
    let p = 0;
    for (let y = 0; y < h; y++) {
      let at = start + y * stepV;
      for (let x = 0; x < w; x++, at += stepH) {
        const shade = table ? table.shades[data[at] - table.first] : clamp(Math.round((data[at] - range[0]) * scale), 0, 255);
        pixels[p++] = 0xff000000 | (shade << 16) | (shade << 8) | shade;
      }
    }
    pen.putImageData(image, 0, 0);
  }

  function paintSlice() {
    if (shown.mode === "planes") { shown.planes.forEach((plane, k) => paint(paneSlices[k], plane, shown.indices[plane.through])); return; }
    paint(slice, shown.plane, shown.index);
  }

  /**
   * How a plane lies on screen: the size of one of its pixels each way, and how far each row down is shifted along.
   * A scanner tilted while it worked (common for a head CT) stacks its slices on a lean, so a cut through the stack is
   * drawn leaning the same way instead of being squared up into something the body never was.
   */
  function lie(plane) {
    if (shown.kind === "pictures") return { across: 1, down: 1, lean: 0 };
    const { volume } = shown;
    const [h, v] = [volume.steps[plane.h], volume.steps[plane.v]];
    const across = length(h);
    const along = dot(v, h) / across;
    return { across, down: Math.sqrt(Math.max(dot(v, v) - along * along, 1e-9)), lean: along * (plane.flipH ? -1 : 1) * (plane.flipV ? -1 : 1) };
  }

  // A smaller copy keeps every second number (or third...) of the whole: its picture is as large as the whole's, and each
  // of its pixels lies about the one it kept, so nothing moves when the whole takes its place. In the copy's own pixels:
  // how wide the whole is along an axis, and where the copy's picture starts in it.
  const wideOf = (axis, n) => (axis === undefined ? n : shown.whole[axis] / stepOf(axis));
  const startOf = (axis, flipped, n) => {
    if (axis === undefined) return 0;
    const half = (1 / stepOf(axis) - 1) / 2;
    return flipped ? wideOf(axis, n) - n - half : half;
  };

  /** Where a picture of `w` by `h` pixels goes in a box, and the transform that puts it there. */
  function placing(plane, w, h, box, zoom = 1, x = 0, y = 0) {
    const { across, down, lean } = lie(plane);
    const [px, py] = [w, h];
    const [ox, oy] = [startOf(plane.h, plane.flipH, px), startOf(plane.v, plane.flipV, py)];
    [w, h] = [wideOf(plane.h, px), wideOf(plane.v, py)];
    const [width, height] = [w * across + Math.abs(lean) * h, h * down];
    const fit = Math.min(box.w / width, box.h / height) * zoom;
    const [dw, dh] = [width * fit, height * fit];
    const middle = (w * across + lean * h) / 2;
    const tx = box.x + box.w / 2 + x - fit * middle + fit * (across * ox + lean * oy);
    const ty = box.y + (box.h - dh) / 2 + y + fit * down * oy;
    return { fit, dw, dh, matrix: [fit * across, 0, fit * lean, fit * down, tx, ty],
      // the canvas point of a pixel of the picture, and back
      to: (px, py) => [fit * across * px + fit * lean * py + tx, fit * down * py + ty],
      from: (cx, cy) => { const py = (cy - ty) / (fit * down); return [(cx - tx - fit * lean * py) / (fit * across), py]; } };
  }

  function draw() {
    frame = 0;
    if (closed || !shown || (shown.kind !== "stack" && shown.kind !== "pictures") || canvas.hidden) return;
    const ratio = sized();
    context.setTransform(1, 0, 0, 1, 0, 0);
    context.clearRect(0, 0, canvas.width, canvas.height);
    if (shown.kind === "stack" && shown.mode === "planes") { drawPanes(ratio); return; }
    if (!slice.width) return;
    const plane = shown.plane || {};
    const box = { x: 0, y: 0, w: canvas.width, h: canvas.height };
    const first = placing(plane, slice.width, slice.height, box, view.zoom);
    // Zoomed in, the picture can be moved until its edge reaches the middle, no further.
    view.x = clamp(view.x, -first.dw / 2, first.dw / 2);
    view.y = clamp(view.y, -first.dh / 2, first.dh / 2);
    const { matrix, to } = placing(plane, slice.width, slice.height, box, view.zoom, view.x, view.y);
    placeEdges([to(0, 0), to(slice.width, 0), to(0, slice.height), to(slice.width, slice.height)], ratio);
    // Smoothed between pixels, as scans are usually read, until one is so large on screen that its own edges are the point.
    context.imageSmoothingEnabled = matrix[0] < 8 * ratio;
    context.imageSmoothingQuality = "high";
    context.setTransform(...matrix);
    context.drawImage(slice, 0, 0);
    canvas.style.filter = shown.kind === "pictures"
      ? `brightness(${tone.brightness}) contrast(${tone.contrast})${tone.invert ? " invert(1)" : ""}` : "";
  }

  let corner = { right: 0, bottom: 0 };                      // what the page draws over the stage's top left, in its pixels
  /** The words at the picture's edges: just outside it where there's room, else just inside, and never off the stage. */
  function placeEdges(corners, ratio) {
    if (shown.kind !== "stack") return;
    const [xs, ys] = [corners.map((c) => c[0] / ratio), corners.map((c) => c[1] / ratio)];
    const [W, H] = [stage.clientWidth, stage.clientHeight];
    const [left, right] = [clamp(Math.min(...xs), 0, W), clamp(Math.max(...xs), 0, W - RAIL_ROOM)];
    const [top, bottom] = [clamp(Math.min(...ys), 0, H), clamp(Math.max(...ys), 0, H)];
    const across = (left + clamp(Math.max(...xs), 0, W)) / 2;          // the picture's own middle, whether or not it runs under the rail
    const [cx, cy] = [clamp(across, 30, W - 30), clamp((top + bottom) / 2, 30, H - 30)];
    const GAP = 6;
    const put = (el, x, y) => { el.style.transform = `translate(${Math.round(x)}px, ${Math.round(y)}px)`; };
    const size = (el) => [el.offsetWidth, el.offsetHeight];
    let [w, h] = size(edges.left);
    put(edges.left, left - GAP - w >= GAP ? left - GAP - w : left + GAP, cy - h / 2);
    [w, h] = size(edges.right);
    put(edges.right, right + GAP + w <= W - RAIL_ROOM ? right + GAP : right - GAP - w, cy - h / 2);
    [w, h] = size(edges.top);
    const above = top - GAP - h >= GAP ? top - GAP - h : top + GAP;
    // Under what the page has in that corner (the series' name, a note), rather than across it.
    put(edges.top, cx - w / 2, cx - w / 2 < corner.right + GAP && above < corner.bottom ? corner.bottom + GAP : above);
    [w, h] = size(edges.bottom);                              // the slice's number is in the corner, at the same height
    put(edges.bottom, Math.min(cx - w / 2, W - count.offsetWidth - GAP * 3 - w), bottom + GAP + h <= H - GAP ? bottom + GAP : bottom - GAP - h);
  }

  /** The three planes side by side (or one above another on a tall screen), each with lines where the other two cut it. */
  function drawPanes(ratio) {
    const { planes, volume, indices } = shown;
    const [W, H] = [canvas.width, canvas.height];
    const gap = 2 * ratio;
    const across = W >= H;
    const n = planes.length;
    const size = across ? (W - gap * (n - 1)) / n : (H - gap * (n - 1)) / n;
    panes = planes.map((plane, k) => {
      const box = across ? { x: k * (size + gap), y: 0, w: size, h: H } : { x: 0, y: k * (size + gap), w: W, h: size };
      const picture = paneSlices[k];
      const room = { x: box.x + 6 * ratio, y: box.y + 26 * ratio, w: box.w - 12 * ratio, h: box.h - 34 * ratio };
      return { plane, box, room, place: placing(plane, picture.width, picture.height, room, view.zoom, ...paneShifts[k]), picture };
    });
    context.fillStyle = "#000";
    context.fillRect(0, 0, W, H);
    context.fillStyle = "rgb(255 255 255 / .07)";
    for (const { box } of panes.slice(1)) {
      if (across) context.fillRect(box.x - gap, 0, gap, H); else context.fillRect(0, box.y - gap, W, gap);
    }
    for (const { plane, box, place, picture } of panes) {
      context.save();
      context.beginPath();
      context.rect(box.x, box.y, box.w, box.h);
      context.clip();
      context.imageSmoothingEnabled = true;
      context.imageSmoothingQuality = "high";
      context.setTransform(...place.matrix);
      context.drawImage(picture, 0, 0);
      context.setTransform(1, 0, 0, 1, 0, 0);
      // Where the other two planes cut this one: a line across the picture at each one's slice, white over a dark edge so
      // it shows on bone and air alike.
      for (const other of planes) {
        if (other === plane) continue;
        const at = indices[other.through] + 0.5;
        const [w, h] = [picture.width, picture.height];
        let ends = null;
        if (other.through === plane.h) { const x = plane.flipH ? w - at : at; ends = [place.to(x, 0), place.to(x, h)]; }
        if (other.through === plane.v) { const y = plane.flipV ? h - at : at; ends = [place.to(0, y), place.to(w, y)]; }
        if (!ends) continue;
        for (const [colour, width] of [["rgb(0 0 0 / .45)", 3], ["rgb(255 255 255 / .75)", 1]]) {
          context.strokeStyle = colour;
          context.lineWidth = width * ratio;
          context.beginPath();
          context.moveTo(...ends[0]);
          context.lineTo(...ends[1]);
          context.stroke();
        }
      }
      context.restore();
    }
    drawPaneWords(ratio);
  }

  const PANE_WORD = 54;                                      // the widest of the words, with a little air
  function drawPaneWords(ratio) {
    const words = panes.map(({ plane, box, place, picture }) => {
      const letters = edgeLetters(shown.volume, plane);
      const [x0, y0] = place.to(0, 0);
      const [x1, y1] = place.to(picture.width, picture.height);
      const px = (v) => `${v / ratio}px`;
      const middle = (Math.max(y0, box.y) + Math.min(y1, box.y + box.h)) / 2 - box.y;
      // Beside the picture where there's room for a word there, as on a phone; else just inside it.
      const [left, right] = [Math.max(x0, box.x) - box.x, box.x + box.w - Math.min(x1, box.x + box.w)].map((v) => v / ratio);
      const word = (side, space) => html`<span class="scan-pane-edge ${space >= PANE_WORD ? "out" : ""}" data-side="${side}" style="${side}:${space >= PANE_WORD ? space - 6 : space + 6}px;top:${px(middle)}">${letters[side]}</span>`;
      return html`<div class="scan-pane" style="left:${px(box.x)};top:${px(box.y)};width:${px(box.w)};height:${px(box.h)}">
        <span class="scan-pane-name">${PLANE_NAMES[plane.name]}</span>
        ${word("left", left)}${word("right", right)}</div>`;
    });
    mount(panesBox, words);
  }

  const fitted = () => { view = { zoom: 1, x: 0, y: 0 }; paneShifts = [[0, 0], [0, 0], [0, 0]]; };
  const redraw = () => { if (!frame) frame = requestAnimationFrame(draw); };

  // ---------------------------------------------------------------- the slice rail

  /** Up the rail is up the body for cross-sections, whichever way the scanner counted them. */
  const railUp = () => shown?.kind === "stack" && shown.mode === "slices" && towardOf(shown.volume, shown.plane.through) === "H";

  function drawRail() {
    const cutting = shown?.kind === "stack" && shown.mode === "3d";
    rail.classList.toggle("cutting", cutting);
    rail.setAttribute("aria-label", cutting ? "Cut" : "Slice");
    if (cutting) {
      // In 3D the rail cuts into the volume from the side facing the person: at the top nothing's cut.
      const { cut, ready } = solid.state();
      rail.hidden = !ready;
      count.textContent = "";
      railMarks.textContent = "";
      ticks.dataset.total = "";
      ticks.textContent = "";
      thumb.style.top = `${(cut * 100).toFixed(3)}%`;
      rail.setAttribute("aria-valuemin", "0");
      rail.setAttribute("aria-valuemax", "100");
      rail.setAttribute("aria-valuenow", String(Math.round(cut * 100)));
      rail.setAttribute("aria-valuetext", cut > 0 ? `${Math.round(cut * 100)}% of the way in` : "Nothing cut");
      return;
    }
    const { total, index } = railNumbers();
    rail.hidden = !(total > 1);
    if (rail.hidden) { count.textContent = ""; return; }
    const height = rail.clientHeight || 300;
    const every = Math.max(1, Math.ceil(total / Math.max(2, Math.floor(height / TICKS_APART))));
    const at = (k) => (total === 1 ? 0.5 : (railUp() ? total - 1 - k : k) / (total - 1));
    if (ticks.dataset.total !== `${total}:${every}:${height}:${railUp()}`) {
      ticks.dataset.total = `${total}:${every}:${height}:${railUp()}`;
      const marks = [];
      for (let k = 0; k < total; k += every) marks.push(html`<i style="top:${(at(k) * 100).toFixed(3)}%"></i>`);
      mount(ticks, marks);
    }
    const stack = shown.kind === "stack";
    const plane = stack ? shown.plane.name : null;
    mount(railMarks, marks.filter((m) => (m.plane || null) === plane).map((m) => (stack ? asLoaded(m.position) : m.position)).filter((k) => k < total)
      .map((k) => html`<i style="top:${(at(k) * 100).toFixed(3)}%"></i>`));
    thumb.style.top = `${(at(index) * 100).toFixed(3)}%`;
    rail.setAttribute("aria-valuemin", "1");
    const [number, all] = stack ? [inWhole(index) + 1, shown.whole[shown.plane.through]] : [index + 1, total];
    rail.setAttribute("aria-valuemax", String(all));
    rail.setAttribute("aria-valuenow", String(number));
    rail.setAttribute("aria-valuetext", `${number} of ${all}`);
    count.textContent = `${number} / ${all}`;
  }

  function railNumbers() {
    if (!shown) return { total: 0, index: 0 };
    if (shown.kind === "pictures") return { total: shown.pictures.length, index: Math.max(0, shown.index) };
    if (shown.kind === "stack" && shown.mode === "slices") return { total: shown.volume.size[shown.plane.through], index: shown.index };
    return { total: 0, index: 0 };
  }

  function railTo(ev) {
    if (changing) return;
    const box = rail.getBoundingClientRect();
    if (shown?.mode === "3d") { solid.setCut(clamp((ev.clientY - box.top) / Math.max(box.height, 1), 0, 1)); return; }
    const { total } = railNumbers();
    const f = clamp((ev.clientY - box.top) / Math.max(box.height, 1), 0, 1);
    const k = Math.round(f * (total - 1));
    moveTo(railUp() ? total - 1 - k : k);
  }

  // ---------------------------------------------------------------- moving through

  function showIndex(index) {
    if (!shown || (shown.kind !== "stack" && shown.kind !== "pictures")) return;
    const last = shown.kind === "pictures" ? shown.pictures.length - 1 : shown.volume.size[shown.plane.through] - 1;
    index = clamp(Math.round(index), 0, last);
    const moved = index !== shown.index;
    if (shown.kind === "pictures") { if (moved || !slice.width) { shown.index = index; loadPicture(); } }
    else {
      shown.index = index;
      shown.indices[shown.plane.through] = index;
      paintSlice();
      redraw();
    }
    drawRail();
    if (moved) onSlice?.(index, last + 1);
    tell();
  }

  /** Moving through by hand, which is all the hint was for, whether or not it was up. */
  function moveTo(index) {
    const was = shown?.index;
    showIndex(index);
    if (shown?.kind === "stack" && shown.index !== was) learned(HINT_KEY);
  }

  /** How to move through a stack, or turn it in 3D, until someone has. */
  function drawHint() {
    const solidly = shown?.kind === "stack" && shown.mode === "3d";
    let known = false;
    try { known = Boolean(localStorage.getItem(solidly ? TURN_KEY : HINT_KEY)); } catch { /* storage is off */ }
    hint.hidden = known || (solidly ? !solid?.state().ready : shown?.kind !== "stack" || shown.mode !== "slices" || railNumbers().total < 2);
    clearTimeout(hintGone);
    if (!hint.hidden) hintGone = setTimeout(() => { hint.hidden = true; }, 7000);         // said again next time, until they've moved
    hint.textContent = solidly ? (touchy() ? "Drag to turn, pinch to zoom" : "Drag to turn, scroll to zoom")
      : touchy() ? "Drag up or down for more slices" : "Scroll or drag to move through the slices";
  }
  const learnt = new Set();
  const learned = (key) => {
    hint.hidden = true;
    if (learnt.has(key)) return;
    learnt.add(key);
    try { localStorage.setItem(key, "1"); } catch { /* told again next time */ }
  };

  function showPlane(plane, index) {
    shown.plane = plane;
    const letters = edgeLetters(shown.volume, plane);
    for (const side of Object.keys(edges)) edges[side].textContent = letters[side];
    view = { zoom: 1, x: 0, y: 0 };
    shown.index = -1;
    showIndex(index ?? shown.indices[plane.through]);
    drawHint();
  }

  let covered = 0;
  let wasReady = false;
  const shownAgain = () => { canvas.hidden = false; canvas.classList.remove("going"); };
  const solidView = () => (solid ||= createSolid(stage, { before: edgesBox, download, waiting, say, onChange: () => {
    drawRail();
    tell();
    if (solid.state().ready !== wasReady) { wasReady = !wasReady; drawHint(); }
    if (solid.state().moved && !hint.hidden) learned(TURN_KEY);
    // Drawn in 3D: the slice behind it goes once the 3D picture has come in over it.
    if (shown?.mode === "3d" && solid.state().ready && !canvas.hidden) { canvas.classList.add("going"); clearTimeout(covered); covered = setTimeout(() => { if (shown?.mode === "3d") canvas.hidden = true; }, 320); }
  } }));

  /** "slices" (one plane, filling the stage), "planes" (all three at once, for a whole volume) or "3d" (the volume turned). */
  function setMode(mode) {
    if (shown?.kind !== "stack" || mode === shown.mode || (mode === "planes" && shown.planes.length < 2) || (mode === "3d" && !shown.three)) return;
    const was = shown.mode;
    shown.mode = mode;
    clearTimeout(covered);
    let look = null;
    if (was === "3d") { look = solid.chosen; solid.close(); wasReady = false; shownAgain(); say(""); }
    edgesBox.hidden = mode !== "slices";
    panesBox.hidden = mode !== "planes";
    if (mode !== "planes") mount(panesBox, "");
    toggleLight(false);
    fitted();
    drawHint();
    if (mode === "3d") {
      // The slice stays until the volume is ready to take its place. What it was showing, brain or bone, is what 3D shows.
      if (was === "planes") { paintSlice(); redraw(); }
      const stack = shown;
      solidView().open({ ...shown.three, level: shown.level, whole: () => stack.coming || (stack.level === "full" ? stack.volume.buffer : null), modality: shown.modality, volume: shown.volume, range: [...range], look: shown.modality === "CT" ? tissueOf() : null });
    } else {
      // And the other way about, when another was picked in 3D.
      if (look && rangesFor(shown).some(([name]) => name === look) && look !== tissueOf()) setPreset(look);
      paintSlice();
      redraw();
    }
    drawRail();
    tell();
  }

  // ---------------------------------------------------------------- what's shown

  async function download(url, signal, told = waiting) {
    // Ends when the person goes on to something else, or when nothing comes any more: a browser alone would wait for good.
    const over = new AbortController(), stop = () => over.abort();
    signal.addEventListener("abort", stop);
    try { return await arriving(url, over.signal, told, stop); } finally { signal.removeEventListener("abort", stop); }
  }
  async function arriving(url, signal, told, stop) {
    const res = await whileThere(fetch(url, { credentials: "same-origin", signal }), stop);
    if (!res.ok) {
      const why = res.status === 503 && (await res.json().catch(() => null))?.detail;      // too little memory for 3D, say
      throw new Error(why || (res.status === 404 ? "This series isn't on this computer any more." : "This series couldn't be loaded."));
    }
    // A volume arrives packed and the browser unpacks it, so its length on the wire isn't its size: the server says that beside it.
    const total = Number(res.headers.get("x-full-length")) || (res.headers.get("content-encoding") ? 0 : Number(res.headers.get("content-length")) || 0);
    if (!total || !res.body) return whileThere(res.arrayBuffer(), stop);
    const bytes = new Uint8Array(total);
    const reader = res.body.getReader();
    for (let got = 0; ;) {
      const { done, value } = await soon(reader.read(), stop);
      if (done) break;
      bytes.set(value.subarray(0, Math.max(0, total - got)), got);
      got += value.length;
      told(Math.min(got / total, 1));
    }
    return bytes.buffer;
  }

  const soon = (read, stop) => {
    let late = 0;
    return Promise.race([read, new Promise((_, fail) => { late = setTimeout(() => { fail(new TypeError("Nothing more came")); stop(); }, STALLED_MS); })]).finally(() => clearTimeout(late));
  };

  /** Takes away what's shown. `quietly` when something else is shown in the same breath: nothing is drawn or said in between. */
  function clear(quietly = false) {
    request?.abort();
    request = null;
    changing = false;
    wasReady = false;
    stopClip();
    solid?.forget();
    if (model) {
      try { model.viewer?.destroy(); } catch { /* a viewer that never finished starting */ }
      model.surface.remove();
      model = null;
      showWorker();
    }
    movie.onloadeddata = movie.onseeked = movie.onerror = movie.ontimeupdate = null;
    movie.removeAttribute("poster");
    if (movie.getAttribute("src")) { movie.pause(); movie.removeAttribute("src"); movie.load(); }
    movie.hidden = true;
    clearTimeout(covered);
    shownAgain();
    shown = null;
    panes = [];
    hint.hidden = true;
    slice.width = slice.height = 0;
    if (!quietly) {                          // else both are what comes next's to set
      marks = [];
      context.setTransform(1, 0, 0, 1, 0, 0);
      context.clearRect(0, 0, canvas.width, canvas.height);
    }
    canvas.style.filter = "";
    for (const side of Object.keys(edges)) edges[side].textContent = "";
    edgesBox.hidden = false;
    panesBox.hidden = true;
    mount(panesBox, "");
    toggleLight(false);
    rail.hidden = true;
    count.textContent = "";
    say("");
    waiting(null);
    lining(null);
    letGo(!quietly);
    if (!quietly) tell();
  }

  /**
   * Gets what's to be shown next while what's on screen stays there, then has `put` take its place, all before the screen
   * is next drawn: from one series to another there's never an empty picture between. False when something else was asked
   * for meanwhile, or when it couldn't be got (said on screen, with `again` to ask once more).
   */
  async function change(got, put, sorry, again) {
    request?.abort();
    const mine = request = new AbortController();
    changing = true;
    toggleLight(false);
    pointers.clear();
    gesture = null;
    waiting(0);
    try {
      const what = await got(mine.signal);
      if (mine !== request || closed) return;
      request = null;                             // not aborted by clear(): it's here
      clear(true);
      request = mine;
      await put(what, () => mine === request && !closed);
      tell();
    } catch (err) {
      if (err?.name === "AbortError" || mine !== request) return;
      clear();
      say(sorry(err), again);
    }
  }

  /** A stack of slices: `url` is its volume file. `wholeVolume` says it can be cut the other two ways as well. `at`
   * opens it at a plane, slice and brightness ({ plane, index, range }), or in 3D ({ mode: "3d" }). `area` is the part of
   * the body, which decides the CT ranges offered, with `sharp` (made to show bone: the brain is lost in its grain). `shape` is the whole scan's [slices, rows, columns], when what's at
   * `url` may be a smaller copy (`level` says which: "full" or "phone"). `quick` is that smaller copy, shown while the
   * whole of it comes. `three` is what a whole volume needs to be
   * turned in 3D ({ base, plan, area, small, level, onTurntable }: see scan-3d.js), when it can be. */
  const brightnessOf = (volume, modality) => {
    const asked = volume.suggested;
    if (modality === "CT" && asked && asked[1] - asked[0] > CT_WIDEST) return [-160, 240];        // as soft tissue is read
    return asked || spread(volume.data);
  };

  const showStack = (asked) => {
    const { url, quick, level = "full", modality, area, sharp, wholeVolume, at, three, shape } = asked;
    // How much of what's to come the small copy is: every direction at most 256 numbers, as the server makes it.
    const share = quick && shape ? 1 / (1 + shape.reduce((n, side) => n * Math.ceil(side / 256), 1)) : 1;
    return change(
    async (signal) => readVolume(await download(quick || url, signal, (f) => waiting(held.hidden ? f : f * share))),
    (volume) => {
      const planes = planesOf(volume, wholeVolume);
      const scanned = planes.find((p) => p.through === 2 && !p.flipH && !p.flipV && p.h === 0);
      const plane = planes.find((p) => p.name === at?.plane) || scanned;
      const whole = shape?.length === 3 ? [...shape].reverse() : volume.size;
      shown = { kind: "stack", mode: "slices", volume, whole, planes, plane, index: -1, modality, area, sharp, suggested: brightnessOf(volume, modality),
        indices: volume.size.map((n) => Math.floor(n / 2)), three: wholeVolume && three && webgl2() ? three : null, level: quick ? "phone" : level };
      range = [...shown.suggested];
      if (at?.range?.length === 2 && at.range[1] > at.range[0]) { range = [...at.range]; shown.look = markLook(); }
      lookup();
      const marked = at?.index ?? null;
      showPlane(plane, marked === null ? undefined : asLoaded(marked, plane.through));
      if (quick) sharpen(shown, url, marked === null ? null : { plane, index: marked, opened: shown.index }, share);
      if (at?.mode) setMode(at.mode);
    },
    (err) => wentWrong(err, "This series couldn't be loaded."), () => showStack(asked));
  };

  /** Brings in the whole of a series whose small copy is on screen, and puts it in that one's place: the same slice at the
   * same size and brightness, wherever the person has got to meanwhile. `asked` is the slice it was opened at, which the
   * small copy may not have. It's tried again a few times; without it, the small copy stays. */
  async function sharpen(stack, url, asked, share) {
    const { signal } = request;
    for (const pause of [0, 3000, 12000]) {
      if (pause) await new Promise((resolve) => setTimeout(resolve, pause));
      if (shown !== stack || closed) return;
      lining(share);
      stack.coming = download(url, signal, (f) => { if (shown === stack) lining(share + f * (1 - share)); });
      let volume;
      try { volume = readVolume(await stack.coming); } catch { /* cut off: again in a while */ }
      if (shown !== stack || closed) return;
      lining(null);
      if (!volume) continue;
      const steps = [0, 1, 2].map(stepOf);
      const still = asked && stack.plane === asked.plane && stack.index === asked.opened;
      stack.indices = stack.indices.map((i, axis) => Math.min(i * steps[axis], volume.size[axis] - 1));
      if (still) stack.indices[stack.plane.through] = asked.index;
      stack.index = stack.indices[stack.plane.through];
      Object.assign(stack, { volume, level: "full", coming: null });
      const [finger] = pointers.values();
      if (gesture?.kind === "slices" && finger) Object.assign(gesture, { from: stack.index, y: finger.y });
      lookup();
      if (stack.mode !== "3d") { paintSlice(); redraw(); }
      drawRail();
      tell();
      return;
    }
  }

  /** Pictures to page through: `pictures` is [{ url }], or [{ clip: { url, lengths, fps, width, height } }] for a clip. */
  const showPictures = (pictures, { index = 0 } = {}) => change(
    // The first is here before what's on screen goes. A clip's frames come after: its first is quick to.
    () => (pictures[index].clip ? null : imageOf(pictures[index].url).catch(() => null)),
    (first) => {
      shown = { kind: "pictures", pictures, index: -1, first: first ? { index, image: first } : null };
      tone = { brightness: 1, contrast: 1, invert: false };
      view = { zoom: 1, x: 0, y: 0 };
      showIndex(index);
    },
    (err) => wentWrong(err, "This series couldn't be loaded."), () => showPictures(pictures, { index }));

  const imageOf = (url) => new Promise((resolve, reject) => {
    const image = new Image();
    image.onload = () => resolve(image);
    image.onerror = async () => reject(new Error(await reachable() ? "This picture couldn't be loaded." : unreachableMessage()));
    image.src = url;
  });

  function drawPicture(image) {
    // Zoomed in, the next image of the same size is shown at the same place, to compare.
    if (slice.width !== image.naturalWidth || slice.height !== image.naturalHeight) fitted();
    slice.width = image.naturalWidth;
    slice.height = image.naturalHeight;
    sliceContext.drawImage(image, 0, 0);
    waiting(null);
    redraw();
  }

  function loadPicture() {
    const mine = shown;
    const index = shown.index;
    stopClip();
    if (mine.pictures[index].clip) { loadClip(mine, index, mine.pictures[index].clip); return; }
    if (mine.first?.index === index) { drawPicture(mine.first.image); mine.first = null; return; }
    waiting(0);
    pictureAt(mine, index).then((image) => {
      if (shown !== mine || mine.index !== index) return;
      say("");
      drawPicture(image);
      if (mine.pictures[index + 1]?.url) pictureAt(mine, index + 1).catch(() => {});       // the next is likely wanted next
    }, (err) => { if (shown === mine && mine.index === index) { waiting(null); say(err.message, loadPicture); } });
  }

  /** One of the pictures, the last few of which are kept: back to one that was just on screen is at once. */
  function pictureAt(mine, index) {
    const kept = mine.loaded ||= new Map();
    const got = kept.get(index) || imageOf(mine.pictures[index].url);
    kept.delete(index);
    kept.set(index, got);
    got.catch(() => kept.delete(index));
    if (kept.size > 6) kept.delete(kept.keys().next().value);
    return got;
  }

  // ---------------------------------------------------------------- clips

  // A clip arrives as its frames' JPEGs one after another, with each one's length: a frame is drawn when it's due, a
  // few ahead are got ready, and only so many are held at once.
  async function loadClip(mine, index, clip) {
    waiting(0);
    try {
      const bytes = new Uint8Array(await download(clip.url, request.signal));
      if (shown !== mine || mine.index !== index) return;
      const starts = [];
      let at = 0;
      for (const n of clip.lengths) { starts.push(at); at += n; }
      const room = Math.max(4, Math.floor(96e6 / Math.max(clip.width * clip.height * 4, 1)));
      mine.clip = { bytes, starts, lengths: clip.lengths, fps: clip.fps || 15, frame: -1, playing: false, cache: new Map(), room, timer: 0 };
      slice.width = clip.width;
      slice.height = clip.height;
      view = { zoom: 1, x: 0, y: 0 };
      clipSlider.max = String(clip.lengths.length);
      clipBar.hidden = clip.lengths.length < 2;
      waiting(null);
      await showFrame(0);
      if (clip.lengths.length > 1) play(true);
    } catch (err) {
      if (err?.name === "AbortError" || shown !== mine || mine.index !== index) return;
      waiting(null);
      say(wentWrong(err, "This clip couldn't be loaded."), loadPicture);
    }
  }

  function frameOf(clip, k) {
    let made = clip.cache.get(k);
    if (made) clip.cache.delete(k);                  // the most recently wanted stay longest
    else {
      const part = clip.bytes.subarray(clip.starts[k], clip.starts[k] + clip.lengths[k]);
      made = createImageBitmap(new Blob([part], { type: "image/jpeg" }));
    }
    clip.cache.set(k, made);
    while (clip.cache.size > clip.room) {
      const [oldest, bitmap] = clip.cache.entries().next().value;
      clip.cache.delete(oldest);
      bitmap.then((b) => b.close(), () => {});
    }
    return made;
  }

  async function showFrame(k) {
    const clip = shown?.clip;
    if (!clip) return;
    clip.frame = k;
    clipSlider.value = String(k + 1);
    let bitmap;
    try { bitmap = await frameOf(clip, k); } catch { return; }
    if (shown?.clip !== clip || clip.frame !== k) return;
    try { sliceContext.drawImage(bitmap, 0, 0); } catch { return; }
    redraw();
    for (let ahead = 1; ahead <= 2 && ahead < clip.lengths.length; ahead++) frameOf(clip, (k + ahead) % clip.lengths.length).catch(() => {});
  }

  function play(on) {
    const clip = shown?.clip;
    if (!clip) return;
    clip.playing = on;
    clearTimeout(clip.timer);
    mount(playButton, icon(on ? "pause" : "play"));
    playButton.setAttribute("aria-label", on ? "Pause" : "Play");
    if (on) tick(clip);
  }

  function tick(clip) {
    if (shown?.clip !== clip || !clip.playing || closed) return;
    const started = performance.now();
    showFrame((clip.frame + 1) % clip.lengths.length).then(() => {
      if (shown?.clip !== clip || !clip.playing) return;
      clip.timer = setTimeout(() => tick(clip), Math.max(0, 1000 / clip.fps - (performance.now() - started)));
    });
  }

  function stopClip() {
    clipBar.hidden = true;
    const clip = shown?.clip;
    if (!clip) return;
    clip.playing = false;
    clearTimeout(clip.timer);
    for (const bitmap of clip.cache.values()) bitmap.then((b) => b.close(), () => {});
    clip.cache.clear();
    shown.clip = null;
  }

  function stepFrame(by) {
    const clip = shown.clip;
    play(false);
    showFrame((clip.frame + by + clip.lengths.length) % clip.lengths.length);
  }

  // ---------------------------------------------------------------- models and videos

  /** A 3D model (STL, OBJ, PLY and the like) to turn by dragging. `name` ends in its format, which the reader goes by. */
  const showModel = (asked, { url, name, onPoster } = asked) => change(
    (signal) => Promise.all([download(url, signal), import("../vendor/niivue/niivue.js")]),
    async ([buffer, library], wanted) => {
      hideWorker();         // shown again when the model is cleared away
      const surface = document.createElement("canvas");
      surface.className = "scan-solid";
      canvas.after(surface);
      canvas.hidden = true;
      const mine = model = { viewer: null, surface, home: null, moved: false };
      const viewer = modelIn(library);
      model.viewer = viewer;
      const moved = () => { if (!mine.moved && shown?.kind === "model") { mine.moved = true; tell(); } };
      ownWheel(surface, (factor) => zoom(factor));
      onDrag(surface, moved);
      await viewer.attachToCanvas(surface);
      await viewer.loadMeshes([modelFile(buffer, name)]);
      if (!wanted()) return;
      viewer.scaleMultiplier *= 0.9;                  // a little room round it: as it comes, it touches the stage's edges
      model.home = { azimuth: viewer.azimuth, elevation: viewer.elevation, scaleMultiplier: viewer.scaleMultiplier };
      shown = { kind: "model" };
      // Drawn once it's on screen: what the list and the rail show for this model from then on.
      if (onPoster) setTimeout(() => { if (model?.viewer === viewer) framed(viewer._captureCanvas?.()?.canvas)?.toBlob((blob) => blob && onPoster(blob), "image/png"); }, 250);
    },
    (err) => (!(err instanceof TypeError) && err.message && !/fetch|NiiVue|WebGL/i.test(err.message) ? err.message : err instanceof TypeError && !/NiiVue|WebGL|undefined|null/i.test(err.message) ? unreachableMessage() : "This model can't be shown here. Its original file is kept."), () => showModel(asked));

  /** A video, in the player the system has. Its poster is taken from a frame a little way in, the first time it loads. */
  // ``poster`` is the frame kept from an earlier showing, drawn before it plays (iOS draws nothing until then).
  function showVideo({ url, poster, onPoster }) {
    clear(true);
    const mine = shown = { kind: "video" };
    canvas.hidden = true;
    movie.hidden = false;
    if (poster) movie.poster = poster;
    movie.onerror = async () => {
      const there = await reachable();
      if (shown !== mine) return;
      movie.hidden = true;
      if (there) say("This video can't be played here. Its original file is kept."); else say(unreachableMessage(), () => showVideo({ url, poster, onPoster }));
    };
    if (onPoster) {
      const draw = () => stillOf(movie)?.toBlob((blob) => blob && onPoster(blob), "image/jpeg", 0.88);
      movie.onloadeddata = () => {
        movie.onloadeddata = null;
        const at = Math.min((movie.duration || 0) * 0.1, 2);
        if (!movie.paused) {
          // iOS loads a video only once it plays: the frame is taken as it goes by, not by seeking under the person.
          movie.ontimeupdate = () => { if (movie.currentTime >= at) { movie.ontimeupdate = null; draw(); } };
        } else if (at > 0.05) {
          movie.onseeked = () => { movie.onseeked = null; draw(); movie.currentTime = 0; };
          movie.currentTime = at;
        } else draw();
      };
    }
    movie.src = url;
    tell();
  }

  // ---------------------------------------------------------------- brightness

  function setRange(low, high) {
    range = [low, Math.max(high, low + 1e-3)];
    lookup();
    if (shown?.mode === "3d") solid.setRange(...range);
    else { paintSlice(); redraw(); }
    tell();
  }

  /** One of the CT ranges, by name. */
  /** The tissue it's drawn for: still that one when its brightness has been changed since. */
  const tissueOf = () => presetOf(lookOf());

  function setPreset(name) {
    if (shown?.kind === "stack" && shown.mode === "3d") { solid.setLook(name); return; }
    const found = CT_RANGES.find(([n]) => n === name);
    if (!found || shown?.kind !== "stack") return;
    const [, centre, width] = found;
    shown.look = [centre - width / 2, centre + width / 2];
    setRange(...shown.look);
    if (!light.hidden) drawLight();
  }

  // Each slider starts in the middle, at the look that's showing (a tissue's, else the scan's own), and right is always more.
  const [BRIGHTEST, SHARPEST] = [1, 5];                      // as far as each goes: a whole range's width; five times the contrast
  const lookOf = () => shown.look || shown.suggested;
  /** The look a mark's own brightness counts as: that tissue's, or else a change from the scan's, for Reset to undo. */
  const markLook = () => (shown.modality === "CT" && presetOf() ? [...range] : null);
  /** Whether the brightness or contrast has been moved from there. */
  function relit() {
    if (shown.kind === "pictures") return tone.brightness !== 1 || tone.contrast !== 1 || tone.invert;
    const [low, high] = lookOf();
    return Math.max(Math.abs(range[0] - low), Math.abs(range[1] - high)) > (high - low) / 1000;
  }
  function unlight() {
    if (shown.kind === "stack") setRange(...lookOf());
    else { tone = { brightness: 1, contrast: 1, invert: false }; redraw(); tell(); }
    if (!light.hidden) drawLight();
  }
  const dial = (name, label) => html`<label class="scan-dial"><span>${label}</span><input type="range" data-dial="${name}" min="-100" max="100" step="1"></label>`;
  /** Where the two sliders are, from -1 to 1. */
  function dials() {
    const zoom = Math.log(view.zoom) / Math.log(MAX_ZOOM) * 2 - 1;
    if (shown.kind === "pictures") return { brightness: Math.log(tone.brightness) / Math.log(2.5), contrast: Math.log(tone.contrast) / Math.log(3), zoom };
    const [low, high] = lookOf();
    return { zoom, brightness: ((low + high) / 2 - (range[0] + range[1]) / 2) / (high - low) / BRIGHTEST, contrast: Math.log((high - low) / (range[1] - range[0])) / Math.log(SHARPEST) };
  }

  let moving = null;                                         // the slider being moved, which says where it is itself
  function drawLight() {
    if (shown?.kind !== "stack" && shown?.kind !== "pictures") return;
    // The sliders are moved, not drawn anew: the Mac app would go on showing the ones that were there.
    // In 3D the wheel or a pinch comes closer, and there's no zoom to set here.
    const kind = shown.mode === "3d" ? "3d" : shown.kind;
    if (light.dataset.kind !== kind) {
      light.dataset.kind = kind;
      mount(light, html`${kind === "3d" ? "" : dial("zoom", "Zoom")}${dial("brightness", "Brightness")}${dial("contrast", "Contrast")}
        ${kind === "pictures" ? html`<div class="scan-presets"><button type="button" class="scan-preset" data-invert>Invert</button></div>` : ""}`);
    }
    for (const [name, value] of Object.entries(dials())) {
      const input = light.querySelector(`[data-dial="${name}"]`);
      if (input && input !== moving) input.value = Math.round(clamp(value, -1, 1) * 100);
    }
    const invert = light.querySelector("[data-invert]");
    invert?.classList.toggle("active", tone.invert);
    invert?.setAttribute("aria-pressed", String(tone.invert));
  }

  function onLightInput(ev) {
    const { dial: which } = ev.target.dataset;
    if (!which) return;
    const by = Number(ev.target.value) / 100;
    if (which === "zoom") {
      moving = ev.target;
      zoomAt(Math.pow(MAX_ZOOM, (by + 1) / 2) / view.zoom);
      moving = null;
      return;
    }
    if (shown?.kind === "pictures") { tone[which] = Math.pow(which === "brightness" ? 2.5 : 3, by); redraw(); tell(); return; }
    if (shown?.kind !== "stack") return;
    const [low, high] = lookOf();
    let [centre, width] = [(range[0] + range[1]) / 2, range[1] - range[0]];
    if (which === "brightness") centre = (low + high) / 2 - by * (high - low) * BRIGHTEST;         // brighter is a lower middle
    else width = (high - low) / Math.pow(SHARPEST, by);                                            // and more contrast a narrower range
    setRange(centre - width / 2, centre + width / 2);
  }

  function onLightClick(ev) {
    const button = ev.target.closest("button");
    if (!button) return;
    if ("invert" in button.dataset) {
      tone.invert = !tone.invert;
      redraw();
      tell();
      drawLight();
    }
  }

  function toggleLight(open = light.hidden) {
    light.hidden = !open || !shown || (shown.kind !== "stack" && shown.kind !== "pictures");
    if (!light.hidden) drawLight();
    onLight?.(!light.hidden);
  }

  // ---------------------------------------------------------------- moving through and around

  const pointers = new Map();
  let gesture = null;

  /** Closer or further, about a point on the screen (about the middle without one), which stays where it is. */
  function zoomAt(factor, clientX, clientY) {
    const zoom = clamp(view.zoom * factor, 1, MAX_ZOOM);
    const change = zoom / view.zoom;
    if (change === 1) return;
    if (zoom === 1) { fitted(); redraw(); tell(); if (!light.hidden) drawLight(); return; }
    const box = canvas.getBoundingClientRect();
    const ratio = canvas.width / box.width;
    const [cx, cy] = clientX == null ? [canvas.width / 2, canvas.height / 2] : [(clientX - box.left) * ratio, (clientY - box.top) * ratio];
    if (shown.mode === "planes") {
      // All three come closer together: the one pointed at about that point, the others about where the lines cross.
      const hit = clientX == null ? null : paneAt(clientX, clientY)?.pane;
      panes.forEach((pane, k) => {
        const [ax, ay] = pane === hit ? [cx, cy] : pane.place.to(...crossing(pane));
        const [px, py] = [ax - pane.room.x - pane.room.w / 2, ay - pane.room.y - pane.room.h / 2];
        paneShifts[k] = [px - (px - paneShifts[k][0]) * change, py - (py - paneShifts[k][1]) * change];
      });
      view.zoom = zoom;
    } else {
      const [px, py] = [cx - canvas.width / 2, cy - canvas.height / 2];
      view = { zoom, x: px - (px - view.x) * change, y: py - (py - view.y) * change };
    }
    redraw();
    tell();
    if (!light.hidden) drawLight();
  }

  /** Where the other two planes cross one, in its own pixels. */
  const crossing = ({ plane, picture }) => {
    const [h, v] = [shown.indices[plane.h] + 0.5, shown.indices[plane.v] + 0.5];
    return [plane.flipH ? picture.width - h : h, plane.flipV ? picture.height - v : v];
  };

  /** Zoomed in, a plane whose crossing has gone out of its own part of the screen is moved to bring it back. */
  function keepCrossing(but) {
    if (view.zoom <= 1.001) return;
    panes.forEach((pane, k) => {
      if (pane.plane === but) return;
      const { box, room } = pane;
      const [x, y] = placing(pane.plane, pane.picture.width, pane.picture.height, room, view.zoom, ...paneShifts[k]).to(...crossing(pane));
      const [mx, my] = [box.w * 0.12, box.h * 0.12];
      paneShifts[k][0] += clamp(x, box.x + mx, box.x + box.w - mx) - x;
      paneShifts[k][1] += clamp(y, box.y + my, box.y + box.h - my) - y;
    });
  }

  /** In the three-way view: the plane under a point, and the point in that plane's own pixels. */
  function paneAt(clientX, clientY) {
    const box = canvas.getBoundingClientRect();
    const ratio = canvas.width / box.width;
    const [cx, cy] = [(clientX - box.left) * ratio, (clientY - box.top) * ratio];
    const pane = panes.find((p) => cx >= p.box.x && cx <= p.box.x + p.box.w && cy >= p.box.y && cy <= p.box.y + p.box.h);
    return pane ? { pane, at: pane.place.from(cx, cy) } : null;
  }

  /** Moves the other two planes to the point pointed at in one. */
  function aimAt({ pane, at }) {
    const { plane, picture } = pane;
    const [x, y] = [clamp(at[0], 0, picture.width - 1), clamp(at[1], 0, picture.height - 1)];
    shown.indices[plane.h] = Math.floor(plane.flipH ? picture.width - 1 - x : x);
    shown.indices[plane.v] = Math.floor(plane.flipV ? picture.height - 1 - y : y);
    shown.active = plane;
    keepCrossing(plane);
    paintSlice();
    redraw();
    tell();
  }

  function stepPane(plane, by) {
    const n = shown.volume.size[plane.through];
    shown.indices[plane.through] = clamp(shown.indices[plane.through] + by, 0, n - 1);
    shown.active = plane;
    keepCrossing(plane);
    paintSlice();
    redraw();
    tell();
  }

  let wheeled = 0, wheeledAt = 0, wheeledTo = 0;
  function onWheel(ev) {
    if (!shown) return;
    ev.preventDefault();
    if (changing) return;
    if (shown.mode === "3d") {
      solid.setCut(solid.state().cut + clamp(ev.deltaMode ? ev.deltaY * 40 : ev.deltaY, -40, 40) / 800);
      return;
    }
    if (ev.ctrlKey || ev.metaKey) { zoomAt(Math.exp(-ev.deltaY * (ev.deltaMode ? 0.05 : 0.01)), ev.clientX, ev.clientY); return; }
    if (shown.mode === "planes") {
      const hit = paneAt(ev.clientX, ev.clientY);
      wheeled += clamp(ev.deltaMode ? ev.deltaY * 40 : ev.deltaY, -40, 40);
      const steps = Math.trunc(wheeled / 40);
      if (hit && steps) { wheeled -= steps * 40; stepPane(hit.pane.plane, steps); }
      return;
    }
    // A notch of a mouse wheel is one slice, however far the system says it turned; a trackpad adds up as it goes. Turned
    // down, it goes the way the rail's mark goes down: down the body, in a cross-section. The first notch after a pause or
    // the other way is one too: a Mac says it was a tenth of what the next ones are.
    const by = clamp(ev.deltaMode ? ev.deltaY * 40 : ev.deltaY, -40, 40);
    const first = Math.abs(by) >= 3 && (ev.timeStamp - wheeledAt > 150 || by * wheeledTo < 0);
    wheeledAt = ev.timeStamp;
    if (by) wheeledTo = by;
    wheeled = first ? 40 * Math.sign(by) : wheeled + by;
    const steps = Math.trunc(wheeled / 40);
    if (steps) { wheeled -= steps * 40; moveTo(shown.index + steps * (railUp() ? -1 : 1)); }
  }

  // A pinch on a Mac's trackpad, which Safari and the Mac app tell of in their own way (others turn it into a wheel with
  // the control key down).
  let pinched = 1;
  function onPinch(ev) {
    ev.preventDefault();
    if (pointers.size || !shown) return;                    // fingers on a screen are followed as pointers
    if (ev.type === "gesturestart") { pinched = 1; return; }
    const factor = ev.scale / pinched;
    pinched = ev.scale;
    if (shown.mode === "3d") solid.zoom(factor);
    else if (shown.kind === "stack" || shown.kind === "pictures") zoomAt(factor, ev.clientX, ev.clientY);
  }

  // Two quick taps: an iPhone's web view tells of them as taps only, never as a double click.
  let tap = null, tapped = null, twiceAt = -Infinity;
  const near = (a, ev, by) => Math.hypot(ev.clientX - a.x, ev.clientY - a.y) < by;
  function onTap(ev) {
    const quick = tap && ev.type === "pointerup" && ev.timeStamp - tap.at < 300 && near(tap, ev, 10);
    const second = quick && tapped && ev.timeStamp - tapped.at < 400 && near(tapped, ev, 30);
    tapped = quick && !second ? { x: ev.clientX, y: ev.clientY, at: ev.timeStamp } : null;
    tap = null;
    if (second) { twiceAt = ev.timeStamp; onDouble(ev); }
  }
  const onDoubleClick = (ev) => { if (ev.timeStamp - twiceAt > 500) onDouble(ev); };       // an Android phone says both

  function onDown(ev) {
    if (!shown || changing || ev.button > 1 || shown.mode === "3d") return;
    canvas.setPointerCapture(ev.pointerId);
    pointers.set(ev.pointerId, { x: ev.clientX, y: ev.clientY });
    tap = ev.pointerType === "touch" && pointers.size === 1 ? { x: ev.clientX, y: ev.clientY, at: ev.timeStamp } : null;
    toggleLight(false);
    const points = [...pointers.values()];
    if (shown.mode === "planes" && points.length < 2) {
      const hit = paneAt(ev.clientX, ev.clientY);
      if (!hit) return;
      if (ev.button === 1 || ev.shiftKey) { gesture = { kind: "move", pane: panes.indexOf(hit.pane), x: ev.clientX, y: ev.clientY }; return; }
      gesture = { kind: "aim", pane: panes.indexOf(hit.pane) };
      aimAt(hit);
      return;
    }
    gesture = points.length === 2
      ? { kind: "pinch", gap: Math.hypot(points[0].x - points[1].x, points[0].y - points[1].y), x: (points[0].x + points[1].x) / 2, y: (points[0].y + points[1].y) / 2 }
      // Zoomed in, a drag moves the picture; otherwise it moves through the slices.
      : { kind: view.zoom > 1.001 || ev.button === 1 || ev.shiftKey ? "move" : "slices", x: ev.clientX, y: ev.clientY, left: ev.clientX, from: shown.index };
  }

  /** Moves the picture, or one of the three, under a hand. */
  function shift(dx, dy, pane) {
    if (view.zoom <= 1.001) return;
    if (shown.mode === "planes") { if (pane >= 0) { paneShifts[pane][0] += dx; paneShifts[pane][1] += dy; } }
    else { view.x += dx; view.y += dy; }
    redraw();
  }

  function onMove(ev) {
    if (!pointers.has(ev.pointerId) || !gesture || !shown) return;
    pointers.set(ev.pointerId, { x: ev.clientX, y: ev.clientY });
    if (gesture.kind === "aim") {
      const box = canvas.getBoundingClientRect();
      const ratio = canvas.width / box.width;
      const pane = panes[gesture.pane];
      if (pane) aimAt({ pane, at: pane.place.from((ev.clientX - box.left) * ratio, (ev.clientY - box.top) * ratio) });
      return;
    }
    const points = [...pointers.values()];
    const ratio = canvas.width / canvas.getBoundingClientRect().width;
    if (gesture.kind === "pinch" && points.length === 2) {
      const gap = Math.hypot(points[0].x - points[1].x, points[0].y - points[1].y);
      const [x, y] = [(points[0].x + points[1].x) / 2, (points[0].y + points[1].y) / 2];
      shift((x - gesture.x) * ratio, (y - gesture.y) * ratio, panes.indexOf(paneAt(x, y)?.pane));
      zoomAt(gap / Math.max(gesture.gap, 1), x, y);
      Object.assign(gesture, { gap, x, y });
    } else if (gesture.kind === "move") {
      shift((ev.clientX - gesture.x) * ratio, (ev.clientY - gesture.y) * ratio, gesture.pane);
      Object.assign(gesture, { x: ev.clientX, y: ev.clientY });
    } else if (gesture.kind === "slices") {
      const { total } = railNumbers();
      // The whole stack in a drag of about the stage's height, but never faster than a slice every few pixels.
      const perSlice = Math.max(4, stage.clientHeight / Math.max(total, 1));
      gesture.across = ev.clientX - gesture.left;
      if (shown.kind === "pictures" && Math.abs(gesture.across) > Math.abs(ev.clientY - gesture.y)) return;       // a swipe, which counts once it's let go
      gesture.across = 0;
      moveTo(gesture.from + Math.round((ev.clientY - gesture.y) / perSlice) * (railUp() ? -1 : 1));
    }
  }

  function onUp(ev) {
    pointers.delete(ev.pointerId);
    // Swiped across, pictures go on to the next one or back, as they do anywhere else.
    if (gesture?.kind === "slices" && ev.type === "pointerup" && Math.abs(gesture.across || 0) > SWIPE) moveTo(gesture.from + (gesture.across < 0 ? 1 : -1));
    // One finger lifted after a pinch: the other goes on moving the picture, from where it is.
    const [left] = pointers.values();
    gesture = left && shown?.mode !== "planes" && view.zoom > 1.001 ? { kind: "move", x: left.x, y: left.y } : null;
    onTap(ev);
  }

  function onDouble(ev) {
    if (changing) return;
    if (shown?.mode === "planes") {
      const hit = paneAt(ev.clientX, ev.clientY);
      if (hit) { setMode("slices"); showPlane(hit.pane.plane); }
      return;
    }
    // Closer about that point, or back to all of it.
    if (view.zoom > 1.001) unzoom(); else zoomAt(2.5, ev.clientX, ev.clientY);
  }

  /** The keys, from anywhere on the page that isn't using them itself (views/scans.js listens there). */
  function onKey(ev) {
    if (!shown || changing || ev.defaultPrevented || ev.altKey || ev.ctrlKey || ev.metaKey) return;
    if (ev.target.closest?.("input, textarea, select, video, [contenteditable], [role=menu], .overlay, .scan-room-panel, .scan-sheet")) return;
    if (ev.key === " " && ev.target.closest?.("button, a")) return;
    if (shown.kind === "model" || shown.kind === "video") return;
    if (shown.mode === "3d") { onSolidKey(ev); return; }
    // A clip: the space bar plays and pauses it, left and right step a frame; up and down still go through the series.
    if (shown.clip && [" ", "ArrowLeft", "ArrowRight"].includes(ev.key)) {
      ev.preventDefault();
      if (ev.key === " ") play(!shown.clip.playing);
      else stepFrame(ev.key === "ArrowRight" ? 1 : -1);
      return;
    }
    if (ev.key === "+" || ev.key === "=") { zoomAt(ZOOM_STEP); return; }
    if (ev.key === "-") { zoomAt(1 / ZOOM_STEP); return; }
    const by = { ArrowUp: -1, ArrowLeft: -1, ArrowDown: 1, ArrowRight: 1, PageUp: -10, PageDown: 10 }[ev.key];
    if (shown.mode === "planes") {
      if (by === undefined) return;
      ev.preventDefault();
      stepPane(shown.active || shown.planes[0], by);
      return;
    }
    const { total } = railNumbers();
    // Up goes up the body in a cross-section, as the rail does.
    const flip = railUp() && ["ArrowUp", "ArrowDown", "PageUp", "PageDown"].includes(ev.key) ? -1 : 1;
    const to = by !== undefined ? shown.index + by * flip : ev.key === "Home" ? 0 : ev.key === "End" ? total - 1 : undefined;
    if (to === undefined) return;
    ev.preventDefault();
    moveTo(to);
  }

  // In 3D: the arrows turn it, plus and minus come closer and go back, Page Down and Page Up cut further in and less.
  function onSolidKey(ev) {
    const turn = { ArrowLeft: [-15, 0], ArrowRight: [15, 0], ArrowUp: [0, 15], ArrowDown: [0, -15] }[ev.key];
    const cut = { PageDown: 0.05, PageUp: -0.05 }[ev.key];
    if (turn) solid.turn(...turn);
    else if (cut) solid.setCut(solid.state().cut + cut);
    else if (ev.key === "+" || ev.key === "=") solid.zoom(ZOOM_STEP);
    else if (ev.key === "-") solid.zoom(1 / ZOOM_STEP);
    else if (ev.key === "Home") solid.fit();
    else return;
    ev.preventDefault();
  }

  function unzoom() {
    fitted();
    redraw();
    tell();
    if (!light.hidden) drawLight();
  }

  /** Everything back as it was when the scan opened, but for the slice. */
  function fit() {
    if ((shown?.kind === "stack" || shown?.kind === "pictures") && relit()) unlight();
    if (shown?.kind === "stack" && shown.mode === "3d") { solid.fit(); return; }
    if (model?.home) { Object.assign(model.viewer, model.home); model.viewer.drawScene?.(); model.moved = false; tell(); return; }
    unzoom();
  }

  /** Closer (above 1) or further, from the buttons. */
  function zoom(factor) {
    if (shown?.kind === "stack" && shown.mode === "3d") solid.zoom(factor);
    else if (model?.viewer) { model.viewer.scaleMultiplier = clamp(model.viewer.scaleMultiplier * factor, 0.4, 8); model.viewer.drawScene?.(); model.moved = true; tell(); }
    else if (shown?.kind === "stack" || shown?.kind === "pictures") zoomAt(factor);
  }

  /** Where the slice is on the screen, for the picture that flies in from the list to land on. */
  function pictureRect() {
    if (!slice.width || (shown?.kind !== "stack" && shown?.kind !== "pictures") || shown.mode === "3d") return null;
    const box = stage.getBoundingClientRect();
    const ratio = Math.min(window.devicePixelRatio || 1, 2);
    const { fit: scale, dw, dh } = placing(shown.plane || {}, slice.width, slice.height, { x: 0, y: 0, w: box.width * ratio, h: box.height * ratio });
    if (!scale) return null;
    const [w, h] = [dw / ratio, dh / ratio];
    return { left: box.left + (box.width - w) / 2, top: box.top + (box.height - h) / 2, width: w, height: h };
  }

  /** What's on screen as a picture, for Ask: the slice (or the three planes) with the letters at its edges. */
  function capture(side = 1280) {
    if (changing) return null;
    if (shown?.kind === "stack" && shown.mode === "3d") return solid.capture(side);
    if (!shown || (shown.kind !== "stack" && shown.kind !== "pictures") || !canvas.width) return null;
    draw();
    const scale = Math.min(1, side / Math.max(canvas.width, canvas.height));
    const out = document.createElement("canvas");
    [out.width, out.height] = [Math.round(canvas.width * scale), Math.round(canvas.height * scale)];
    const pen = out.getContext("2d");
    pen.fillStyle = "#000";
    pen.fillRect(0, 0, out.width, out.height);
    pen.filter = canvas.style.filter || "none";
    pen.drawImage(canvas, 0, 0, out.width, out.height);
    pen.filter = "none";
    if (shown.kind === "stack" && shown.mode !== "planes") {
      const letters = edgeLetters(shown.volume, shown.plane);
      pen.fillStyle = "rgb(255 255 255 / .85)";
      pen.font = `600 ${Math.round(14 * Math.max(1, out.width / 900))}px system-ui, sans-serif`;
      pen.textBaseline = "middle";
      const m = 14;
      pen.textAlign = "center";
      pen.fillText(letters.top, out.width / 2, m);
      pen.fillText(letters.bottom, out.width / 2, out.height - m);
      pen.textAlign = "left";
      pen.fillText(letters.left, m, out.height / 2);
      pen.textAlign = "right";
      pen.fillText(letters.right, out.width - m, out.height / 2);
    }
    return out;
  }

  const onClipSlider = () => { if (shown?.clip) { play(false); showFrame(Number(clipSlider.value) - 1); } };
  const onPlay = () => { if (shown?.clip) play(!shown.clip.playing); };
  const railDown = (ev) => {
    if (ev.button > 0) return;
    ev.preventDefault();
    rail.setPointerCapture(ev.pointerId);
    rail.classList.add("dragging");
    railTo(ev);
  };
  const railMove = (ev) => { if (rail.hasPointerCapture(ev.pointerId)) railTo(ev); };
  const railUpEnd = (ev) => { rail.classList.remove("dragging"); if (rail.hasPointerCapture(ev.pointerId)) rail.releasePointerCapture(ev.pointerId); };

  canvas.addEventListener("wheel", onWheel, { passive: false });
  canvas.addEventListener("pointerdown", onDown);
  canvas.addEventListener("pointermove", onMove);
  canvas.addEventListener("pointerup", onUp);
  canvas.addEventListener("pointercancel", onUp);
  canvas.addEventListener("dblclick", onDoubleClick);
  for (const kind of ["gesturestart", "gesturechange", "gestureend"]) stage.addEventListener(kind, onPinch, { passive: false });
  rail.addEventListener("pointerdown", railDown);
  rail.addEventListener("pointermove", railMove);
  rail.addEventListener("pointerup", railUpEnd);
  rail.addEventListener("pointercancel", railUpEnd);
  rail.addEventListener("wheel", onWheel, { passive: false });
  clipSlider.addEventListener("input", onClipSlider);
  playButton.addEventListener("click", onPlay);
  light.addEventListener("input", onLightInput);
  light.addEventListener("click", onLightClick);
  const watcher = new ResizeObserver(() => { redraw(); drawRail(); });
  watcher.observe(stage);

  return {
    hold, say(text) { clear(); say(text); }, showStack, showPictures, showModel, showVideo, clear, state, setMode, setPreset, toggleLight, fit, zoom, capture, pictureRect,
    stage, onKey,
    /** A plane by name, at a slice. */
    setPlane(name, index) { const plane = shown?.planes?.find((p) => p.name === name); if (plane) { if (shown.mode !== "slices") setMode("slices"); showPlane(plane, index === undefined ? undefined : asLoaded(index, plane.through)); } },
    /** The slices marked in what's shown, drawn on the rail: [{ plane, position }]. */
    setMarks(list) { marks = list || []; if (!changing) drawRail(); },
    /** Whether what's on screen is where that mark is: on a phone, the slice sent for it may be the one just before. */
    at(mark) {
      const here = this.here();
      if (!here || (mark.plane || null) !== (here.plane || null)) return false;
      if (shown.kind !== "stack") return mark.position === here.position;
      const axis = shown.planes.find((p) => p.name === here.plane).through;
      return asLoaded(mark.position, axis) === asLoaded(here.position, axis);
    },
    goTo(index) { showIndex(index); },
    /** How far the page's own words reach from the stage's top left corner. */
    keepClear(right, bottom) { if (right !== corner.right || bottom !== corner.bottom) { corner = { right, bottom }; if (shown) redraw(); } },
    setRange(low, high) {
      if (shown?.kind !== "stack") return;
      setRange(low, high);
      shown.look = markLook();
      tell();
      if (!light.hidden) drawLight();
    },
    /** What a mark keeps: the plane, the slice and the brightness range. */
    here() {
      if (changing) return null;
      if (shown?.kind === "stack" && shown.mode === "3d") return null;      // a mark is of a slice
      if (shown?.kind === "stack") return { plane: shown.mode === "planes" ? (shown.active || shown.plane).name : shown.plane.name,
        position: shown.mode === "planes" ? inWhole(shown.indices[(shown.active || shown.plane).through], (shown.active || shown.plane).through) : inWhole(shown.index),
        range: [...range] };
      if (shown?.kind === "pictures") return { plane: null, position: shown.index, range: null };
      return null;
    },
    destroy() {
      closed = true;
      clear(true);
      watcher.disconnect();
      cancelAnimationFrame(frame);
    },
  };
}
