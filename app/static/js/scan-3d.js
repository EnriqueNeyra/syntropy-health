// A whole volume in 3D, to turn, and to cut into from the side facing the person. A computer draws a CT from the volume
// itself, in NiiVue's cinematic light: coarser while it moves, then finer once it's still. A phone, or a computer whose
// graphics can't keep up with that, draws the skin and bone surfaces the server made, and the volume once it's cut into.
// It draws in a canvas of its own over the slices' (scan-viewer.js shows it and hides it).
//
// Nothing here measures or interprets: what's drawn is the scan's own numbers, in looks named by what they show.

import { reachable, unreachableMessage } from "./api.js";

const HOME = { azimuth: 210, elevation: 15 };      // from the front, a little to the person's right and from above
const TURNTABLE = { frames: 36, side: 360 };
const TOP = { azimuth: 0, elevation: 90, name: "top" };          // a cut from above
const LID_MM = 66;                                              // how far below the top of the head it's opened to show the brain
const MIN_ZOOM = 0.4;
const MAX_ZOOM = 6;

// The light, the same on a surface and on the volume, so when a cut begins nothing changes but what's cut away. It's
// NiiVue's for a surface: from above and a little in front, giving up to half the colour (`diffuse`, fixed in NiiVue)
// on top of `ambient` everywhere, which is a little more than NiiVue's own 0.35.
const LIGHT = { ambient: 0.45, diffuse: 0.5, specular: 0.2, shininess: 10, from: [0, 10, 5] };
let lightPicture = null;

/** The light for the volume, as NiiVue takes it: a picture of a ball lit by LIGHT, each point of it the shade a surface
 * facing that way gets, which NiiVue multiplies the volume's colour by (and by a third more again, at full strength).
 * NiiVue's own ball is pink, made for the brain's surface, and tints everything. */
function volumeLight() {
  if (lightPicture) return lightPicture;
  const size = 128;
  const canvas = document.createElement("canvas");
  canvas.width = canvas.height = size;
  const pen = canvas.getContext("2d");
  const picture = pen.createImageData(size, size);
  const length = Math.hypot(...LIGHT.from);
  const light = LIGHT.from.map((v) => v / length);
  for (let py = 0; py < size; py++) {
    for (let px = 0; px < size; px++) {
      let x = ((px + 0.5) / size) * 2 - 1;
      let y = 1 - ((py + 0.5) / size) * 2;
      const r = Math.hypot(x, y);
      if (r > 1) { x /= r; y /= r; }
      const z = Math.sqrt(Math.max(0, 1 - x * x - y * y));
      const facing = x * light[0] + y * light[1] + z * light[2];
      const shine = LIGHT.specular * Math.max(0, 2 * facing * z - light[2]) ** LIGHT.shininess;
      const lit = LIGHT.ambient + LIGHT.diffuse * Math.max(0, facing) + shine;
      const shade = Math.round(255 * Math.min(1, lit * 0.75));
      picture.data.set([shade, shade, shade, 255], (py * size + px) * 4);
    }
  }
  pen.putImageData(picture, 0, 0);
  lightPicture = canvas.toDataURL("image/png");
  return lightPicture;
}

/** A colour map for NiiVue from points across a range of a CT's own units: [units, [r, g, b], opacity]. */
function colours([low, high], points) {
  const at = (units) => Math.round(((units - low) / (high - low)) * 255);
  return { I: points.map(([u]) => at(u)), R: points.map((p) => p[1][0]), G: points.map((p) => p[1][1]), B: points.map((p) => p[1][2]), A: points.map((p) => p[2]) };
}

// Cut into, a CT is drawn from the volume, in colours of its own for what's inside. Each is solid from the edge of what
// the look shows, in the colour of its surface, so it keeps its shape and colour: the bone, or the skin with the scan's
// own greys inside it, at the range radiology reads the soft tissue at (the brain's, in a head), and bone white. Every
// edge is blurred over a few voxels, and made solid more sharply than that, each layer of voxels shows as a ring.
const SKIN = [228, 196, 176];
const BONE = [238, 226, 204];
const DENSE = [248, 242, 230];
const INSIDE = {
  syn_bone: { range: [0, 1500], points: [[0, BONE, 0], [150, BONE, 0], [500, BONE, 255], [1000, DENSE, 255], [1500, DENSE, 255]] },
  // A map has 256 steps for its whole range, so the head's is no longer than it has to be: the brain's own greys are
  // within 80 units of each other, as its slices are drawn.
  syn_skin_head: { range: [-420, 110], points: [[-420, SKIN, 0], [-400, SKIN, 30], [-180, SKIN, 255], [-110, [214, 184, 168], 255],
    [-12, [40, 36, 35], 255], [6, [48, 45, 44], 255], [66, [222, 218, 214], 255], [84, [238, 233, 224], 255], [110, [246, 242, 234], 255]] },
};
const inside = (colormap) => ({ colormap, range: INSIDE[colormap].range });

// What a CT is drawn as. `volume` is how the volume is drawn; `mesh` is the surface drawn in its place while nothing is
// cut (a surface can't be cut). The colours of "cr_" are NiiVue's own for its cinematic light.
const SKIN_LOOK = { name: "Skin", mesh: "skin", color: SKIN, volume: inside("syn_skin_head"), turntable: "skin" };
const BONE_VOLUME = { name: "Bone", volume: { colormap: "cr_bone", range: [0, 2000] }, turntable: "bone" };
const BONE_SURFACE = { name: "Bone", mesh: "bone", color: BONE, volume: inside("syn_bone"), turntable: "bone" };
// A body seen through its skin, to the bones and the organs that show.
const SOFT_TISSUE = { name: "Soft tissue", volume: { colormap: "cr_skin_bone", range: [-1000, 1500] }, turntable: "soft" };
// A head can't be seen through like that: under the skin is the skull. It's opened from above instead, down to the brain.
const BRAIN = { name: "Brain", volume: inside("syn_skin_head"), lid: true, home: { azimuth: 205, elevation: 40 }, turntable: "brain" };

/** The looks for a CT of a part of the body, the first being where it starts: only those that show something there, and
 * that this device can draw. Skin is for a head's face: of a body it's an outline that shows nothing the others don't. */
function looksFor(area, rich) {
  const bone = rich ? BONE_VOLUME : BONE_SURFACE;
  if (area === "head") return [BRAIN, bone, SKIN_LOOK];
  return rich ? [SOFT_TISSUE, bone] : [bone];
}

/** How far down a cut from above takes the top off a head: LID_MM below where the head itself begins, in the part of the
 * box that holds it. Found from the slices' own numbers, a hundred thousand of them. */
function lidOf({ size, steps, origin, data }, [low, high]) {
  const [nx, ny, nz] = size;
  const every = Math.max(1, Math.round(Math.cbrt((nx * ny * nz) / 100_000)));
  const bins = new Uint32Array(200);
  let all = 0;
  for (let k = 0; k < nz; k += Math.min(every, Math.max(1, Math.floor(nz / 40)))) {
    for (let j = 0; j < ny; j += every) {
      for (let i = 0; i < nx; i += every) {
        if (data[(k * ny + j) * nx + i] < -300) continue;
        const z = origin[2] + i * steps[0][2] + j * steps[1][2] + k * steps[2][2];
        bins[Math.min(199, Math.max(0, Math.floor(((high[2] - z) / (high[2] - low[2])) * 200)))]++;
        all++;
      }
    }
  }
  let above = 0;
  let top = 0;
  while (top < 199 && above < all * 0.004) above += bins[top++];
  return Math.min(0.7, Math.max(0.12, top / 200 + LID_MM / (high[2] - low[2])));
}

/** Tells when what NiiVue draws is dragged. From where it was pressed: WebKit's events don't say how far each moved. */
export function onDrag(canvas, dragged) {
  let from = null;
  canvas.addEventListener("pointerdown", (ev) => { from = [ev.clientX, ev.clientY]; });
  canvas.addEventListener("pointermove", (ev) => {
    if (!from || Math.hypot(ev.clientX - from[0], ev.clientY - from[1]) < 2) return;
    from = null;
    dragged();
  });
  for (const end of ["pointerup", "pointercancel", "lostpointercapture", "pointerleave"]) canvas.addEventListener(end, () => { from = null; });
}

/** The wheel, a trackpad and the mouse's other buttons, over anything NiiVue draws: up is closer, and nothing else.
 * NiiVue's own wheel moves its cut once there is one, without the slider knowing. Added before NiiVue's, so it's first. */
export function ownWheel(canvas, zoom) {
  canvas.addEventListener("wheel", (ev) => {
    ev.preventDefault();
    ev.stopImmediatePropagation();
    const by = ev.deltaMode ? ev.deltaY * 40 : ev.deltaY;
    zoom(Math.exp(-(ev.ctrlKey ? by * 0.01 : clamp(by, -60, 60) * 0.003)));
  }, { passive: false });
  canvas.addEventListener("contextmenu", (ev) => { ev.preventDefault(); ev.stopImmediatePropagation(); });
  canvas.addEventListener("dblclick", (ev) => ev.stopImmediatePropagation());
  canvas.addEventListener("pointerdown", (ev) => { if (ev.button) ev.stopImmediatePropagation(); });
}

// The cinematic light, still and moving: how far apart it samples the volume (in voxels), how many screen pixels to a
// CSS one, and how many times over it goes to settle. Moving, it's as fine as keeps up, tried from the first down.
const STILL = { stepVoxels: 0.6, ratio: 1.5, maxFrames: 48 };
const MOVING = [{ stepVoxels: 1.4, ratio: 1 }, { stepVoxels: 1.6, ratio: 0.7 }, { stepVoxels: 2, ratio: 0.5 }];
const SETTLE_MS = 220;            // still for this long, it's drawn finely again
const KEEPS_UP_MS = 45;           // a moving frame slower than this is drawn coarser
const TOO_SLOW_MS = 260;          // one frame at the coarsest slower than this: surfaces from then on

let surfacesOnly = null;
/** Whether this computer's graphics are drawn by its processor, which is far too slow for the cinematic light. */
function drawnBySoftware() {
  if (surfacesOnly === null) {
    surfacesOnly = false;
    try {
      const gl = document.createElement("canvas").getContext("webgl2");
      const info = gl?.getExtension("WEBGL_debug_renderer_info");
      const name = gl ? String(gl.getParameter(info ? info.UNMASKED_RENDERER_WEBGL : gl.RENDERER)) : "";
      surfacesOnly = /swiftshader|llvmpipe|softpipe|basic render|software/i.test(name);
      gl?.getExtension("WEBGL_lose_context")?.loseContext();
    } catch { /* asked again by drawing */ }
  }
  return surfacesOnly;
}

const clamp = (v, low, high) => Math.min(high, Math.max(low, v));

// NiiVue reads files in a worker it starts from a blob: address, which the app's content policy refuses; without
// Worker it reads them on the page. Nothing else in the app uses workers, so it's hidden while NiiVue is drawing.
let hidden = 0;
let kept = null;
export function hideWorker() {
  if (hidden++ === 0 && typeof window.Worker !== "undefined") { kept = window.Worker; window.Worker = undefined; }
}
export function showWorker() {
  if (hidden > 0 && --hidden === 0 && kept) { window.Worker = kept; kept = null; }
}

/** The box the scan covers, in the body's millimetres: every corner of the block, through its placing. */
function boxOf(volume) {
  const low = [Infinity, Infinity, Infinity];
  const high = [-Infinity, -Infinity, -Infinity];
  for (const i of [0, volume.size[0] - 1]) {
    for (const j of [0, volume.size[1] - 1]) {
      for (const k of [0, volume.size[2] - 1]) {
        for (let a = 0; a < 3; a++) {
          const v = volume.origin[a] + i * volume.steps[0][a] + j * volume.steps[1][a] + k * volume.steps[2][a];
          low[a] = Math.min(low[a], v);
          high[a] = Math.max(high[a], v);
        }
      }
    }
  }
  return [low, high];
}

const NIFTI_KINDS = { 2: Uint8Array, 4: Int16Array, 8: Int32Array, 16: Float32Array, 256: Int8Array, 512: Uint16Array, 768: Uint32Array };

/**
 * Where a volume's dark background ends (Otsu's split of its values in two), in its own units, from the NIfTI file it's
 * drawn from: an MRI's noise there, each voxel faint but all of them together, fills the box with grey fog in 3D. Null
 * for a file it can't read that way.
 */
export function noiseFloor(buffer) {
  if (!buffer || buffer.byteLength < 352) return null;
  const view = new DataView(buffer);
  if (view.getInt32(0, true) !== 348) return null;              // read as written on this side of the world only
  const count = [1, 2, 3].reduce((n, i) => n * Math.max(1, view.getInt16(40 + 2 * i, true)), 1);
  const Kind = NIFTI_KINDS[view.getInt16(70, true)];
  const start = Math.round(view.getFloat32(108, true));
  if (!Kind || start + count * Kind.BYTES_PER_ELEMENT > buffer.byteLength) return null;
  const slope = view.getFloat32(112, true) || 1;
  const inter = view.getFloat32(116, true) || 0;
  const values = start % Kind.BYTES_PER_ELEMENT ? new Kind(buffer.slice(start, start + count * Kind.BYTES_PER_ELEMENT)) : new Kind(buffer, start, count);
  const every = Math.max(1, Math.floor(count / 1_000_000));
  let low = Infinity;
  let high = -Infinity;
  for (let i = 0; i < count; i += every) {
    const v = values[i];
    if (v < low) low = v;
    if (v > high) high = v;
  }
  if (!(high > low)) return null;
  const bins = new Float64Array(256);
  const width = (high - low) / 255;
  for (let i = 0; i < count; i += every) bins[Math.round((values[i] - low) / width)]++;
  let total = 0;
  let sum = 0;
  for (let b = 0; b < 256; b++) { total += bins[b]; sum += b * bins[b]; }
  let below = 0;
  let belowSum = 0;
  let best = 0;
  let split = 0;
  for (let b = 0; b < 255; b++) {
    below += bins[b];
    belowSum += b * bins[b];
    const above = total - below;
    if (!below || !above) continue;
    const between = below * above * (belowSum / below - (sum - belowSum) / above) ** 2;
    if (between > best) { best = between; split = b; }
  }
  return (low + (split + 0.5) * width) * slope + inter;
}

/**
 * The 3D view, drawn into `stage` (its canvas goes before `before`). `download(url, signal)` fetches a file and shows
 * how far it has got, `waiting` and `say` show that it's busy or why it can't draw, and `onChange` hears whenever what
 * it shows changes.
 */
export function createSolid(stage, { before, download, waiting, say, onChange }) {
  let spec = null;          // what's shown: { base, plan, modality, area, small, volume, level, whole, range, onTurntable }
  let nv = null;
  let library = null;
  let surface = null;
  let looks = [];
  let look = null;
  let cut = 0;
  let side = null;          // where the cut comes from, fixed when it starts: { azimuth, elevation, name }
  let rich = false;         // whether a CT is drawn from its volume, in the cinematic light
  let pace = 0;             // which of MOVING keeps up here
  let moving = false;
  let settling = 0;
  let held = false;         // a finger or the mouse button is down on it
  let turntableDue = 0;
  let drawn = null;         // what NiiVue holds: "mesh:bone", "volume" or null
  let ready = false;
  let request = null;
  let swapping = Promise.resolve();
  let turn = 0;             // each change of what's drawn: a slower one that finishes late is dropped
  let lid = 0;              // how far down a head is opened for its brain, for this scan
  let opened = false;       // the cut is a look's own, where it opened, and nobody has moved it
  let turned = false;       // it's been turned or zoomed by hand
  let chosen = false;       // a look was picked here, in 3D
  let still = null;         // what was drawn before, over the canvas while what comes next is put in
  let box = null;
  let floor = null;         // an MRI's: where its background's noise ends, left clear in 3D
  const cache = { meshes: new Map(), volume: null };

  const state = () => ({
    look: look?.name || null, looks: looks.map((l) => l.name), cut, cutFrom: side?.name || null, ready, moved: turned || (cut > 0 && !opened),
  });
  const home = () => look?.home || HOME;

  // The camera is pointed at the middle of the scan's box, at a distance that fits all of it, whatever is drawn: a
  // look's surface and the volume are framed alike, so nothing jumps when one is swapped for the other.
  function frame() {
    const model = nv?.model;
    if (!model || !box) return;
    for (let a = 0; a < 3; a++) model.pivot3D[a] = (box[0][a] + box[1][a]) / 2;
    model.furthestFromPivot = Math.hypot(...[0, 1, 2].map((a) => (box[1][a] - box[0][a]) / 2));
  }

  function volumeLook() {
    if (spec.modality !== "CT") {
      // The slices' brightness range, but never showing the background's noise: the person's own range still decides
      // the rest, and where it starts above the noise, that's where it starts.
      const [low, high] = spec.range;
      return { colormap: "gray", range: floor !== null && floor > low && floor < high ? [floor, high] : [low, high] };
    }
    return look.volume;
  }

  // ---------------------------------------------------------------- moving and still

  const cinematic = () => rich && drawn === "volume";

  /** Sets how finely the cinematic light draws, for moving or for still. The canvas changes size with it, which clears
   * it, so it's drawn again at once. */
  function fineness() {
    if (!nv) return;
    const { stepVoxels, ratio, maxFrames } = cinematic() ? (moving ? MOVING[pace] : STILL) : { ratio: 2 };
    const wanted = Math.min(window.devicePixelRatio || 1, ratio);
    if (cinematic()) nv.volumeCinematic = { ...nv.volumeCinematic, stepVoxels, maxFrames: maxFrames || 4 };
    if (nv.devicePixelRatio !== wanted) nv.devicePixelRatio = wanted;
    nv.drawScene();
  }

  let frames = [];
  let lastFrame = 0;
  function watchPace(now) {
    if (!moving || !nv) { lastFrame = 0; frames = []; return; }
    if (lastFrame && now - lastFrame < 700) frames.push(now - lastFrame);        // longer than that, the window was hidden
    lastFrame = now;
    if (frames.length >= 6) {
      const middle = [...frames].sort((a, b) => a - b)[3];
      frames = [];
      if (middle > KEEPS_UP_MS && pace < MOVING.length - 1) { pace++; fineness(); }
    }
    requestAnimationFrame(watchPace);
  }

  /** Says the picture is being moved: it's drawn coarsely until it has been still a moment. */
  function stir() {
    clearTimeout(settling);
    if (still && drawn) letHeldGo(80);                  // what's kept over it doesn't move with it
    settling = setTimeout(() => {
      if (held) { stir(); return; }
      moving = false;
      if (cinematic()) fineness();
    }, SETTLE_MS);
    if (moving) return;
    moving = true;
    if (cinematic()) { fineness(); requestAnimationFrame(watchPace); }
  }

  /** Whether one frame at the coarsest is quick enough to turn it: a computer that can't do that draws surfaces instead. */
  async function keepsUp() {
    const was = { pace, moving };
    pace = MOVING.length - 1;
    moving = true;
    fineness();
    let took = 0;
    // NiiVue draws nothing while it's still putting the volume on the graphics card, so it's tried until it has.
    for (let drew = 0, tries = 0; drew < 3 && tries < 60 && nv; tries++) {
      const from = performance.now();
      const shot = nv._captureCanvas?.()?.canvas;
      if (shot) {
        shot.getContext("2d").getImageData(0, 0, 1, 1);
        took = performance.now() - from;              // the last counts: the first also sets the light up
        drew++;
      }
      await new Promise((resolve) => setTimeout(resolve, 16));
    }
    ({ pace, moving } = was);
    return took < TOO_SLOW_MS;
  }

  async function meshOf(tissue) {
    if (!cache.meshes.has(tissue)) {
      const level = spec.small ? "phone" : "desktop";
      const got = download(`${spec.base}/mesh?tissue=${tissue}&level=${level}`, request.signal);
      cache.meshes.set(tissue, got);
      got.catch(() => cache.meshes.delete(tissue));
    }
    return cache.meshes.get(tissue);
  }

  async function volumeOf() {
    if (!cache.volume) {
      const planned = spec.plan[spec.small ? "phone" : "desktop"];
      // The volume the slices came from does, when the server says it will and it's the one already here.
      const whole = planned === "full" ? spec.whole() : null;               // here, or on its way for the slices
      if (whole || (planned === "small" && spec.level === "phone")) {
        cache.volume = Promise.resolve(whole || spec.volume.buffer);
        cache.volume.catch(() => { cache.volume = null; });
      } else {
        const level = planned === "full" ? "full" : planned === "small" ? "phone" : spec.small ? "3d-phone" : "3d";
        cache.volume = download(`${spec.base}/volume?level=${level}`, request.signal);
        cache.volume.catch(() => { cache.volume = null; });
      }
    }
    return cache.volume;
  }

  /** Keeps what's drawn on screen, as a picture over the canvas: NiiVue draws nothing between one thing and the next. */
  function hold() {
    if (still || !ready) return;
    const shot = nv?._captureCanvas?.()?.canvas;
    if (!shot?.width) return;
    still = shot;
    still.className = "scan-solid scan-still";
    surface.after(still);
  }

  /** Lets it go again, fading into what's there now. */
  function letHeldGo(fade = 180) {
    const was = still;
    still = null;
    if (!was) return;
    if (!fade || !was.animate) { was.remove(); return; }
    const gone = () => was.remove();
    was.animate([{ opacity: 1 }, { opacity: 0 }], { duration: fade, easing: "ease-out", fill: "forwards" }).finished.then(gone, gone);
  }

  /** Waits until NiiVue has really drawn: for a moment after it says a volume is in, it's still putting it on the graphics card. */
  async function untilDrawn(mine) {
    for (let tries = 0; tries < 60 && mine === turn && nv; tries++) {
      const shot = nv._captureCanvas?.()?.canvas;
      if (shot?.width && boundsOf(shot)) return;
      await new Promise((resolve) => setTimeout(resolve, 25));
    }
  }

  /** Opens a look that has a cut of its own there, and closes it again for one that hasn't, unless the cut or the view
   * has been moved by hand since. */
  function openLook(was) {
    if (look?.lid && cut === 0) { cut = lid; side = TOP; opened = true; }
    else if (!look?.lid && opened) { cut = 0; side = null; opened = false; }
    if (nv && !turned && home() !== (was?.home || HOME)) ({ azimuth: nv.azimuth, elevation: nv.elevation } = home());
  }

  /** Draws what the look and the cut call for, loading what isn't here yet. */
  async function show() {
    const mine = ++turn;
    const wantsVolume = !look?.mesh || cut > 0;
    const want = wantsVolume ? "volume" : `mesh:${look.mesh}`;
    try {
      let buffer = null;
      if (want !== drawn) {
        waiting(0);
        // Made the first time by the server, which takes a while for a large scan: said, once it has.
        const slow = setTimeout(() => { if (mine === turn) waiting(0, "Building the 3D view…"); }, 900);
        buffer = await (wantsVolume ? volumeOf() : meshOf(look.mesh)).finally(() => clearTimeout(slow));
        if (mine !== turn || !nv) return;
      }
      // One change of what NiiVue holds at a time, each seen through: a look picked while another was still going in left both.
      const before = swapping;
      let done;
      swapping = new Promise((resolve) => { done = resolve; });
      await before;
      let quick = true;
      try {
        if (mine !== turn || !nv) return;
        quick = await put(mine, want, buffer);
      } finally { done(); }
      if (mine !== turn || !nv) return;
      if (!quick) {
        surfacesOnly = true;
        rich = false;
        looks = looksFor(spec.area, false);
        const was = look;
        look = looks.find((l) => l.name === was.name) || looks[0];
        openLook(was);
        await show();
        return;
      }
      fineness();
      if (still || !ready) await untilDrawn(mine);
      if (mine !== turn || !nv) return;
      waiting(null);
      letHeldGo();
      if (!ready) {
        ready = true;
        surface.classList.remove("coming");
        surface.animate?.([{ opacity: 0 }, { opacity: 1 }], { duration: 300, easing: "ease-out" });
        turntableDue = setTimeout(turntable, 1500);
      }
      onChange();
    } catch (err) {
      if (err?.name === "AbortError" || mine !== turn) return;
      waiting(null);
      letHeldGo(0);
      const there = await reachable();
      if (mine !== turn) return;
      say(!there ? unreachableMessage() : err.message && !/NiiVue|WebGL|undefined|null/i.test(err.message) ? err.message : "This series can't be shown in 3D here.", show);
    }
  }

  /** Puts a surface or the volume into NiiVue in place of what's there. False when this computer is too slow to turn it. */
  async function put(mine, want, buffer) {
    const viewer = nv;
    if (want !== drawn && buffer) {
      hold();
      if (drawn === "volume") await viewer.removeAllVolumes();
      else if (drawn) for (let i = viewer.meshes.length - 1; i >= 0; i--) await viewer.removeMesh(i);
      if (nv !== viewer) return true;
      drawn = null;
      if (want === "volume") {
        if (spec.modality !== "CT" && floor === null) floor = noiseFloor(buffer);
        const { colormap, range } = volumeLook();
        await viewer.loadVolumes([{ url: new File([buffer], "volume.nii"), colormap, calMin: range[0], calMax: range[1] }]);
      } else {
        const { ambient, specular, shininess } = LIGHT;
        await viewer.loadMeshes([{ url: new File([buffer], `${want.slice(5)}.mz3`), rgba255: [...look.color, 255], ambient, specular, shininess }]);
      }
      if (nv !== viewer) return true;
      drawn = want;
    }
    if (mine !== turn) return true;
    if (drawn === "volume") {
      const { colormap, range } = volumeLook();
      await viewer.setVolume(0, { colormap, calMin: range[0], calMax: range[1] });
      if (mine !== turn || nv !== viewer) return true;
      viewer.volumeIllumination = !rich && spec.modality === "CT" ? 1 : 0;
      viewer.volumeRenderMode = rich ? library.VOLUME_RENDER_MODE.CINEMATIC : library.VOLUME_RENDER_MODE.COMPOSITE;
    }
    applyCut();
    frame();
    return ready || !cinematic() || keepsUp();
  }

  function applyCut() {
    if (!nv) return;
    nv.setClipPlane(cut > 0 && side ? [0.5 - cut, side.azimuth, side.elevation] : [2, 0, 0]);
  }

  /** The side the camera mostly faces: a cut from it lies in one of the body's own planes, as a slice does. */
  function facing() {
    const elevation = nv.elevation;
    if (Math.abs(elevation) > 45) return { azimuth: 0, elevation: elevation > 0 ? 90 : -90, name: elevation > 0 ? "top" : "bottom" };
    const k = Math.round((((nv.azimuth % 360) + 360) % 360) / 90) % 4;
    // NiiVue turns a cut the other way round from the camera.
    return { azimuth: (360 - k * 90) % 360, elevation: 0, name: ["back", "left", "front", "right"][k] };
  }

  /** Where in a picture something other than the black background is: [left, top, right, bottom], or null. */
  function boundsOf(shot) {
    const probe = document.createElement("canvas");
    const scale = Math.min(1, 240 / Math.max(shot.width, shot.height));
    [probe.width, probe.height] = [Math.max(1, Math.round(shot.width * scale)), Math.max(1, Math.round(shot.height * scale))];
    const pen = probe.getContext("2d", { willReadFrequently: true });
    pen.drawImage(shot, 0, 0, probe.width, probe.height);
    const { data } = pen.getImageData(0, 0, probe.width, probe.height);
    let [left, top, right, bottom] = [Infinity, Infinity, -1, -1];
    for (let y = 0; y < probe.height; y++) {
      for (let x = 0; x < probe.width; x++) {
        const at = (y * probe.width + x) * 4;
        if (data[at] + data[at + 1] + data[at + 2] > 30) { left = Math.min(left, x); right = Math.max(right, x); top = Math.min(top, y); bottom = Math.max(bottom, y); }
      }
    }
    return right < 0 ? null : [left / scale, top / scale, (right + 1) / scale, (bottom + 1) / scale];
  }

  /** The turning picture, once nobody is moving it: drawing it takes the screen a moment. */
  function turntable() {
    if (!nv || !ready || !spec?.onTurntable) return;
    if (moving || held || still || (cut > 0 && !opened)) { turntableDue = setTimeout(turntable, 1500); return; }
    if (!cinematic()) { makeTurntable(); return; }
    // Drawn coarsely, behind the fine picture that's on screen, which stays there until it's as fine again.
    hold();
    moving = true;
    fineness();
    makeTurntable();
    moving = false;
    fineness();
    setTimeout(() => letHeldGo(), 900);
  }

  /** The picture going round once, for the scan's tile in the list: made here, the first time, and kept by the server. */
  function makeTurntable() {
    const keep = spec.onTurntable;
    if (!keep || !nv?.canvas) return;
    spec.onTurntable = null;
    const { frames, side: size } = TURNTABLE;
    const was = { azimuth: nv.azimuth, elevation: nv.elevation, scaleMultiplier: nv.scaleMultiplier };
    [nv.elevation, nv.scaleMultiplier] = [home().elevation, 1];
    const at = (k) => { nv.azimuth = home().azimuth + (k * 360) / frames; return nv._captureCanvas?.()?.canvas || null; };
    const strip = document.createElement("canvas");
    try {
      // Every turn drawn and copied at once, all before the screen is next drawn: the person never sees it go round.
      // First a few, to find the square it all turns within; then each, cut to that square.
      let box = null;
      for (let k = 0; k < frames; k += 3) {
        const shot = at(k);
        const b = shot && boundsOf(shot);
        if (b) box = box ? [Math.min(box[0], b[0]), Math.min(box[1], b[1]), Math.max(box[2], b[2]), Math.max(box[3], b[3])] : b;
      }
      if (!box) return;
      const side = Math.max(box[2] - box[0], box[3] - box[1]) * 1.12;
      const [cx, cy] = [(box[0] + box[2]) / 2, (box[1] + box[3]) / 2];
      strip.width = size;
      strip.height = size * frames;
      const pen = strip.getContext("2d");
      pen.fillStyle = "#000";
      pen.fillRect(0, 0, strip.width, strip.height);
      pen.imageSmoothingQuality = "high";
      for (let k = 0; k < frames; k++) {
        const shot = at(k);
        if (!shot) return;
        pen.drawImage(shot, cx - side / 2, cy - side / 2, side, side, 0, k * size, size, size);
      }
    } finally {
      Object.assign(nv, was);
    }
    // Safari, and so the Mac app, makes no WebP: asked for one it gives a PNG, too large to send. There it's a JPEG.
    const name = look?.turntable || "grey";
    const send = (blob) => blob && keep(blob, { frames, look: name });
    strip.toBlob((blob) => (blob?.type === "image/webp" ? send(blob) : strip.toBlob(send, "image/jpeg", 0.86)), "image/webp", 0.82);
  }

  async function open(next) {
    close();
    spec = next;
    request = new AbortController();
    rich = spec.modality === "CT" && !spec.small && !drawnBySoftware();
    looks = spec.modality !== "CT" ? [] : looksFor(spec.area, rich);
    look = looks.find((l) => l.name === spec.look) || looks[0] || null;
    cut = 0;
    side = null;
    floor = null;
    opened = turned = chosen = false;
    swapping = Promise.resolve();
    box = boxOf(spec.volume);
    lid = looks.some((l) => l.lid) ? lidOf(spec.volume, box) : 0;
    openLook();
    const mine = request;
    waiting(0);
    try {
      library = await import("../vendor/niivue/niivue.js");
      if (mine !== request) return;
      hideWorker();
      surface = document.createElement("canvas");
      surface.className = "scan-solid coming";
      surface.addEventListener("pointerdown", () => { held = true; stir(); });
      surface.addEventListener("pointermove", () => { if (held) stir(); });
      onDrag(surface, () => { if (!turned) { turned = true; onChange(); } });
      ownWheel(surface, (factor) => api.zoom(factor));
      for (const end of ["pointerup", "pointercancel", "lostpointercapture"]) surface.addEventListener(end, () => { held = false; });
      window.addEventListener("pointerup", letGo);
      stage.insertBefore(surface, before);
      // Drawn at no more than twice the screen's own pixels: a phone's three times would cost twice as much again to
      // turn, for detail a volume a millimetre to the voxel doesn't have.
      nv = new library.NiiVue({
        backgroundColor: [0, 0, 0, 1], sliceType: library.SLICE_TYPE.RENDER, isOrientCubeVisible: false, is3DCrosshairVisible: false,
        isOrientationTextVisible: false, isColorbarVisible: false, isLegendVisible: false, isDragDropEnabled: false, isThumbnailVisible: false,
        placeholderText: "", forceDevicePixelRatio: Math.min(window.devicePixelRatio || 1, 2), matcaps: { even: volumeLight() } });
      await nv.attachToCanvas(surface);
      if (mine !== request) return;
      // The cinematic light's colours for a CT, which NiiVue has but doesn't keep with its others, and those for inside.
      for (const [name, map] of Object.entries(library.CINEMATIC_CT_PRESETS || {})) nv.addColormap(name, map);
      for (const [name, { range, points }] of Object.entries(INSIDE)) nv.addColormap(name, colours(range, points));
      nv.volumeCinematic = { maxFrames: STILL.maxFrames, stepVoxels: STILL.stepVoxels };
      nv.clipPlaneColor = [0, 0, 0, 0];      // a cut shows what's behind it, not a coloured sheet where it is
      nv.volumeIllumination = 0;
      // Smoothed between voxels, not straight lines: with straight lines a surface shows each layer of voxels as a ring.
      nv.volumeIsCubicInterpolation = true;
      ({ azimuth: nv.azimuth, elevation: nv.elevation } = home());
      await show();
    } catch (err) {
      if (err?.name === "AbortError" || mine !== request) return;
      waiting(null);
      const there = await reachable();
      if (mine === request) say(there ? "This series can't be shown in 3D here." : unreachableMessage(), () => open(next));
    }
  }

  const letGo = () => { held = false; };

  function close() {
    request?.abort();
    request = null;
    turn++;
    clearTimeout(settling);
    clearTimeout(turntableDue);
    window.removeEventListener("pointerup", letGo);
    moving = held = false;
    if (nv) {
      try { nv.destroy?.(); } catch { /* a viewer that never finished starting */ }
      nv = null;
    }
    letHeldGo(0);
    if (surface) {
      surface.remove();
      surface = null;
      showWorker();
    }
    drawn = null;
    ready = false;
    waiting(null);
  }

  const api = {
    open,
    /** Leaves the 3D view; what it downloaded is kept for coming back, until `forget`. */
    close() { close(); spec = null; },
    forget() { close(); spec = null; cache.meshes.clear(); cache.volume = null; },
    state,
    get canvas() { return surface; },
    /** The look picked here, for the slices to go on with. */
    get chosen() { return chosen ? look?.name : null; },
    setLook(name) {
      const found = looks.find((l) => l.name === name);
      if (!found || found === look || !nv) return;
      const was = look;
      chosen = true;
      hold();
      look = found;
      openLook(was);
      show();
    },
    /** How far in to cut, 0 (not at all) to 1 (all the way through), from the side facing the person. */
    setCut(fraction) {
      if (!nv) return;
      const next = fraction < 0.015 ? 0 : clamp(fraction, 0, 1);
      if (next === cut) return;
      if (next > 0 && !side) side = facing();
      if (next === 0) side = null;
      const swaps = (cut === 0) !== (next === 0) && look?.mesh;
      cut = next;
      opened = false;
      stir();
      if (swaps) show();
      else { applyCut(); onChange(); }
    },
    /** For an MRI, whose volume is drawn at the brightness range the slices were. */
    setRange(low, high) {
      if (!spec || spec.modality === "CT") return;
      spec.range = [low, high];
      if (drawn === "volume") { const { range } = volumeLook(); nv.setVolume(0, { calMin: range[0], calMax: range[1] }); }
    },
    turn(azimuth, elevation) {
      if (!nv) return;
      stir();
      nv.azimuth = (nv.azimuth + azimuth + 360) % 360;
      nv.elevation = clamp(nv.elevation + elevation, -90, 90);
      if (!turned) { turned = true; onChange(); }
    },
    zoom(factor) {
      if (!nv) return;
      stir();
      nv.scaleMultiplier = clamp(nv.scaleMultiplier * factor, MIN_ZOOM, MAX_ZOOM);
      if (!turned) { turned = true; onChange(); }
    },
    /** Back to how the look opened. */
    fit() {
      if (!nv) return;
      stir();
      ({ azimuth: nv.azimuth, elevation: nv.elevation } = home());
      nv.scaleMultiplier = 1;
      nv.renderPan = [0, 0];
      turned = false;
      const swaps = look?.mesh && cut > 0;
      if (swaps) hold();
      cut = 0;
      side = null;
      opened = false;
      openLook(look);
      if (swaps) show();
      else { applyCut(); onChange(); }
    },
    /** What's on screen as a picture, for Ask. */
    capture(size = 1280) {
      const shot = ready ? nv?._captureCanvas?.()?.canvas : null;
      if (!shot?.width) return null;
      const scale = Math.min(1, size / Math.max(shot.width, shot.height));
      const out = document.createElement("canvas");
      [out.width, out.height] = [Math.round(shot.width * scale), Math.round(shot.height * scale)];
      const pen = out.getContext("2d");
      pen.fillStyle = "#000";
      pen.fillRect(0, 0, out.width, out.height);
      pen.imageSmoothingQuality = "high";
      pen.drawImage(shot, 0, 0, out.width, out.height);
      return out;
    },
  };
  return api;
}
