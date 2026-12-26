// The body on the Scans page, and its small copy in the viewer's corner: a see-through figure with its skeleton,
// rendered offline (scripts/body_figure), lit over the part of the body a scan is of. The dim picture is always there;
// the lit one shows through a soft-edged mask over the area. Two lit layers take turns, so one area fades into the next.
//
// It's an illustration of which part of the body a scan is of, as the person confirmed it: a scan's coordinates have no
// fixed place on a body, so nothing here is drawn from them.

import { FIGURES } from "./scan-body-areas.js";
import { html, mount } from "./ui.js";

const [W, H] = FIGURES.size;
const SOFT = 20;              // how soft the lit area's edge is, in the pictures' pixels
const LABEL_GAP = 26;         // the least room between two labels' middles, in CSS pixels
const OVER = 3;               // how much worse a pixel over the body is than one away from the area's height
let made = 0;

/** The shapes an area is drawn with: one side's, or both sides' when the side isn't known. */
export function shapesOf(figure, area, side) {
  const entry = FIGURES[figure]?.[area];
  if (!entry) return [];
  if (entry.shapes) return entry.shapes;
  return (side ? [side] : ["right", "left"]).flatMap((s) => entry.sides?.[s] || []);
}

function shapeMarkup(s) {
  if (s.rect) {
    const [x, y, w, h] = s.rect;
    return html`<rect x="${x}" y="${y}" width="${w}" height="${h}" rx="${s.r || 0}"/>`;
  }
  if (s.ellipse) {
    const [cx, cy, rx, ry] = s.ellipse;
    return html`<ellipse cx="${cx}" cy="${cy}" rx="${rx}" ry="${ry}"/>`;
  }
  const [x1, y1, x2, y2] = s.capsule;
  return html`<line x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}" stroke-width="${2 * s.r}" stroke-linecap="round"/>`;
}

const lineTwice = (x1, y1, x2, y2) => ["under", ""].map((c) => html`<line class="${c}" x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}"/>`);

function boundsOf(shapes) {
  let [x0, y0, x1, y1] = [Infinity, Infinity, -Infinity, -Infinity];
  for (const s of shapes) {
    const [a, b, c, d] = s.rect ? [s.rect[0], s.rect[1], s.rect[0] + s.rect[2], s.rect[1] + s.rect[3]]
      : s.ellipse ? [s.ellipse[0] - s.ellipse[2], s.ellipse[1] - s.ellipse[3], s.ellipse[0] + s.ellipse[2], s.ellipse[1] + s.ellipse[3]]
        : [Math.min(s.capsule[0], s.capsule[2]) - s.r, Math.min(s.capsule[1], s.capsule[3]) - s.r,
          Math.max(s.capsule[0], s.capsule[2]) + s.r, Math.max(s.capsule[1], s.capsule[3]) + s.r];
    x0 = Math.min(x0, a); y0 = Math.min(y0, b); x1 = Math.max(x1, c); y1 = Math.max(y1, d);
  }
  return { x0: Math.max(0, x0), y0: Math.max(0, y0), x1: Math.min(W, x1), y1: Math.min(H, y1) };
}

function inside(s, x, y) {
  if (s.rect) { const [rx, ry, w, h] = s.rect; return x >= rx && x <= rx + w && y >= ry && y <= ry + h; }
  if (s.ellipse) { const [cx, cy, rx, ry] = s.ellipse; return ((x - cx) / rx) ** 2 + ((y - cy) / ry) ** 2 <= 1; }
  const [ax, ay, bx, by] = s.capsule;
  const [dx, dy] = [bx - ax, by - ay];
  const t = Math.max(0, Math.min(1, ((x - ax) * dx + (y - ay) * dy) / (dx * dx + dy * dy || 1)));
  return Math.hypot(x - ax - t * dx, y - ay - t * dy) <= s.r;
}

/** Where a row of the picture meets the area, from the outside on one side (`fromRight`): null if it doesn't. */
function edgeAt(shapes, y, fromRight, box) {
  for (let i = 0; i <= 200; i++) {
    const x = fromRight ? box.x1 - (i * (box.x1 - box.x0)) / 200 : box.x0 + (i * (box.x1 - box.x0)) / 200;
    if (shapes.some((s) => inside(s, x, y))) return x;
  }
  return null;
}

/**
 * Draws the figure into `host`. `figure` is "male" or "female". With `labels`, the areas given to setLabels() get a
 * label beside the body, with a thin line to the area; `onHover(area, side)` and `onChoose(area, side)` hear about the
 * labels and the areas themselves. `oneSide` puts the body at the left and every label to its right, for a narrow screen.
 */
export function createFigure(host, { figure = "male", labels = false, oneSide = false, onHover, onChoose } = {}) {
  const id = `figure${++made}`;
  const art = (name) => `/static/img/body/${figure}-${name}.webp`;
  mount(host, html`
    <svg class="figure-art" viewBox="0 0 ${W} ${H}" preserveAspectRatio="${oneSide ? "xMinYMid" : "xMidYMid"} meet" aria-hidden="true" focusable="false">
      <defs>
        <filter id="${id}-soft" filterUnits="userSpaceOnUse" x="-200" y="-200" width="${W + 400}" height="${H + 400}">
          <feGaussianBlur stdDeviation="${SOFT}"/></filter>
        ${["a", "b"].map((k) => html`<mask id="${id}-${k}" maskUnits="userSpaceOnUse" x="0" y="0" width="${W}" height="${H}">
          <g filter="url(#${id}-soft)" fill="#fff" stroke="#fff"></g></mask>`)}
      </defs>
      <image href="${art("base")}" width="${W}" height="${H}"/>
      ${["a", "b"].map((k) => html`<g class="figure-lit" data-layer="${k}" mask="url(#${id}-${k})"><image href="${art("lit")}" width="${W}" height="${H}"/></g>`)}
      <g class="figure-hits"></g>
      <g class="figure-slice"></g>
    </svg>
    ${labels ? html`<svg class="figure-lines" aria-hidden="true" focusable="false"></svg><div class="figure-labels"></div>` : ""}`);
  const svg = host.querySelector(".figure-art");
  const layers = [...host.querySelectorAll(".figure-lit")];
  const hits = host.querySelector(".figure-hits");
  const sliceMark = host.querySelector(".figure-slice");
  const lines = host.querySelector(".figure-lines");
  const labelBox = host.querySelector(".figure-labels");
  let lit = { key: null, layer: 0 };
  let items = [];

  // ---------------------------------------------------------------- lighting

  function light(area, side) {
    const key = area ? `${area}:${side || ""}` : null;
    if (key === lit.key) return;
    const shapes = area ? shapesOf(figure, area, side) : [];
    const next = lit.key ? 1 - lit.layer : lit.layer;
    if (shapes.length) {
      mount(host.querySelector(`#${id}-${layers[next].dataset.layer} g`), shapes.map(shapeMarkup));
      layers[next].classList.add("on");
    }
    if (lit.key && (next !== lit.layer || !shapes.length)) layers[lit.layer].classList.remove("on");
    lit = { key: shapes.length ? key : null, layer: next };
    for (const label of labelBox?.children || []) label.classList.toggle("lit", label.dataset.key === key);
  }

  /** The line where a slice lies within the area, in proportion: across for a cross-section, upright for a side view.
   * `toward` is the way the slices go as they're counted: H(ead) or F(eet), the body's R(ight) or L(eft). */
  function slice(area, side, { plane, fraction, toward } = {}) {
    const shapes = area && area !== "whole_body" ? shapesOf(figure, area, side) : [];
    if (!shapes.length || fraction == null || !["axial", "sagittal"].includes(plane)) { mount(sliceMark, ""); return; }
    const box = boundsOf(shapes);
    const f = Math.max(0, Math.min(1, fraction));
    if (plane === "axial") {
      const y = toward === "F" ? box.y0 + f * (box.y1 - box.y0) : box.y1 - f * (box.y1 - box.y0);
      const pad = (box.x1 - box.x0) * 0.3;
      mount(sliceMark, lineTwice(box.x0 - pad, y, box.x1 + pad, y));
    } else {
      // The body's right is on the picture's left: the figure faces us.
      const x = toward === "R" ? box.x1 - f * (box.x1 - box.x0) : box.x0 + f * (box.x1 - box.x0);
      const pad = (box.y1 - box.y0) * 0.15;
      mount(sliceMark, lineTwice(x, box.y0 - pad, x, box.y1 + pad));
    }
  }

  // ---------------------------------------------------------------- labels

  /** The areas with scans: [{ area, side, name, count }]. Each gets a label beside the body and a place to point at. */
  function setLabels(list) {
    items = list.map((item) => ({ ...item, key: `${item.area}:${item.side || ""}`, shapes: shapesOf(figure, item.area, item.side) }))
      .filter((item) => item.shapes.length);
    mount(hits, items.filter((item) => item.area !== "whole_body")
      .map((item) => html`<g data-key="${item.key}">${item.shapes.map(shapeMarkup)}</g>`));
    if (!labelBox) return;
    labelBox.replaceChildren(...items.map((item) => {
      const button = document.createElement("button");
      button.type = "button";
      button.className = "figure-label";
      button.dataset.key = item.key;
      button.setAttribute("aria-pressed", "false");
      const name = document.createElement("span");
      name.textContent = item.name;
      const n = document.createElement("span");
      n.className = "figure-label-n";
      n.textContent = String(item.count);
      button.append(name, n);
      button.setAttribute("aria-label", `${item.name}, ${item.count} ${item.count === 1 ? "scan" : "scans"}`);
      return button;
    }));
    layout();
    for (const label of labelBox.children) label.classList.toggle("lit", label.dataset.key === lit.key);
  }

  let chosen = null;
  function choose(key) {
    chosen = key;
    for (const label of labelBox?.children || []) label.setAttribute("aria-pressed", String(label.dataset.key === key));
    lines?.querySelectorAll("line").forEach((line) => line.classList.toggle("on", line.dataset.key === key));
  }

  /** Labels go beside the body at their area's height, the body's right on the left, its left and its middle on the right.
   * The body moves over to the left as far as those there leave it room, for the ones on the right. One that would still sit over an arm moves
   * up or down clear of it, and they stay in the order of what they name, so no two lines cross. */
  function layout() {
    if (!labelBox || !items.length) { mount(lines, ""); return; }
    const { width, height } = host.getBoundingClientRect();
    if (!width || !height) return;
    const scale = Math.min(width / W, height / H);
    const centred = (width - W * scale) / 2;
    const oy = (height - H * scale) / 2;
    const outline = FIGURES[figure].outline;
    const edge = 2;                                     // the labels' distance from the card's own edges
    const rowAt = (y) => outline[Math.max(0, Math.min(99, Math.floor(((y - oy) / scale / H) * 100)))];
    const buttons = new Map([...labelBox.children].map((b) => [b.dataset.key, b]));
    const columns = { left: [], right: [] };
    for (const item of items) {
      const box = boundsOf(item.shapes);
      const middle = item.area === "whole_body" ? H * 0.06 : (box.y0 + box.y1) / 2;
      const column = item.side === "right" && !oneSide ? "left" : "right";
      columns[column].push({ item, box, y: oy + middle * scale, w: buttons.get(item.key).offsetWidth });
    }
    let ox = oneSide ? 0 : centred;
    if (!oneSide) {
      const beside = columns.left.map(({ y, w }) => (rowAt(y) ? centred + rowAt(y)[0] * scale - 12 - edge - w : Infinity));
      const spare = Math.max(0, Math.min(centred + Math.min(...outline.filter(Boolean).map((row) => row[0])) * scale - 4, ...beside));
      const short = Math.max(0, ...columns.right.map(({ y, w }) => (rowAt(y) ? centred + rowAt(y)[1] * scale + 14 + w + edge - width : 0)));
      ox -= Math.min(spare, short);
    }
    svg.style.transform = ox === centred || oneSide ? "" : `translateX(${ox - centred}px)`;
    host.parentElement?.style.setProperty("--figure-shift", `${oneSide ? 0 : ox - centred}px`);
    const over = (column, y, w) => {     // how far a label would lie over the body at this height
      const row = rowAt(y);
      if (!row) return 0;
      return Math.max(0, column === "right" ? ox + row[1] * scale + 12 - (width - edge - w) : edge + w - (ox + row[0] * scale - 12));
    };
    /** Heights for a column's labels, from the top down: near their areas', beside the body where there's room, in the areas'
     * order. In a narrow window a label lies a little over an arm sooner than beside some other part of the body. */
    const settle = (column, list) => {
      const spots = [];
      for (let y = 14; y <= height - 14; y += 3) spots.push(y);
      // Closer together when there are more than fit: labels with no place at all would lie on top of each other.
      const apart = Math.max(1, Math.min(Math.ceil(LABEL_GAP / 3), Math.floor((spots.length - 1) / Math.max(1, list.length - 1))));
      let best = null;                      // for each height, the cheapest way to have placed the labels so far at or above it
      for (const { y: wanted, w } of list) {
        const here = [];
        spots.forEach((y, i) => {
          const above = best ? best[i - apart] : { cost: 0 };
          const cost = above ? above.cost + (y - wanted) ** 2 + (OVER * over(column, y, w)) ** 2 : Infinity;
          const last = here[i - 1];
          here.push(last && last.cost <= cost ? last : { cost, y, above });
        });
        best = here;
      }
      for (let i = list.length - 1, at = best[best.length - 1]; i >= 0 && at; i--, at = at.above) list[i].y = at.y;
    };
    const drawn = [];
    for (const [column, list] of Object.entries(columns)) {
      if (!list.length) continue;
      list.sort((a, b) => a.y - b.y);
      settle(column, list);
      for (const { item, box, y, w } of list) {
        const button = buttons.get(item.key);
        button.style.top = `${y}px`;
        button.style.left = column === "right" ? "" : `${edge}px`;
        button.style.right = column === "right" ? `${edge}px` : "";
        button.classList.toggle("figure-label-left", column === "left");
        if (item.area === "whole_body") continue;
        // The line runs from the label to the area's edge, level where that's about its middle: at its very top or bottom it
        // would point at the shoulder for a chest, or at the hip for a lower back.
        const [middle, around] = [(box.y0 + box.y1) / 2, (box.y1 - box.y0) * 0.1];
        const at = Math.max(middle - around, Math.min(middle + around, (y - oy) / scale));
        const meet = edgeAt(item.shapes, at, column === "right", box) ?? (column === "right" ? box.x1 : box.x0);
        const [fromX, toX] = column === "right" ? [width - edge - w - 8, ox + meet * scale + 4] : [edge + w + 8, ox + meet * scale - 4];
        if (column === "right" ? fromX - toX < 6 : toX - fromX < 6) continue;
        drawn.push(html`<line data-key="${item.key}" class="${item.key === chosen ? "on" : ""}" x1="${fromX}" y1="${y}" x2="${toX}" y2="${oy + at * scale}"/>`);
      }
    }
    lines.setAttribute("viewBox", `0 0 ${width} ${height}`);
    mount(lines, drawn);
  }

  // ---------------------------------------------------------------- pointing and choosing

  const keyOf = (target) => target.closest?.("[data-key]")?.dataset.key;
  const split = (key) => { const [area, side] = key.split(":"); return [area, side || null]; };
  let hovered = null;
  const hover = (key) => {
    if (key === hovered) return;
    hovered = key;
    lines?.querySelectorAll("line").forEach((line) => line.classList.toggle("lit", line.dataset.key === key));
    onHover?.(...(key ? split(key) : [null, null]));
  };
  const over = (ev) => hover(keyOf(ev.target) || null);
  const leave = () => hover(null);
  const click = (ev) => { const key = keyOf(ev.target); if (key) onChoose?.(...split(key)); };
  if (labels) {
    for (const target of [labelBox, hits]) {
      target.addEventListener("pointerover", over);
      target.addEventListener("pointerleave", leave);
      target.addEventListener("click", click);
    }
    labelBox.addEventListener("focusin", over);
    labelBox.addEventListener("focusout", leave);
  }
  const watcher = labels ? new ResizeObserver(() => layout()) : null;
  watcher?.observe(host);

  return {
    light, slice, setLabels, choose, svg,
    destroy() { watcher?.disconnect(); },              // what's drawn goes with the page, not before it
  };
}
