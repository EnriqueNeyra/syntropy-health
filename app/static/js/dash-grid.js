// The Overview's grid: how its cards are packed, and how they move. Kept apart from what the cards show (views/overview.js).
import { $, $$, EASE_OUT, edgeSpeed, pageScroller, prefersStill, SPRING } from "./ui.js";

export const SIZES = ["s", "m", "l", "xl"];
export const MAX_ROWS = 6;
const GAP = 16;       // between cards, both ways (px)
const ROW = 2;        // the grid's own rows, which a card spans as many of as it's tall (px)
const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v));

/**
 * Packs the items like a masonry wall: each spans as many small grid rows as its content is tall, so a number tile sits
 * next to a tall card without stretching, and the dense flow fills the gaps. Items given a number of rows are that tall.
 */
export function masonry(grid) {
  const layout = () => {
    // Everything is read before anything is written: one after the other, every card would have the whole page laid out again.
    const items = $$(".dash-item", grid);
    // The number tiles share one height, so they line up in rows: a tile with a goal line is a little taller, and on
    // its own it pushed the next row's first tile over a column.
    const tiles = items.filter((i) => i.classList.contains("is-tile") && !i.dataset.rows).map((i) => $(".tile", i)).filter(Boolean);
    tiles.forEach((t) => { t.style.minHeight = ""; });
    const tallest = Math.max(0, ...tiles.map((t) => t.getBoundingClientRect().height));
    tiles.forEach((t) => { t.style.minHeight = `${tallest}px`; });
    const rows = items.map((i) => Math.max(1, Math.ceil((i.firstElementChild.offsetHeight + GAP) / ROW)));
    const cols = getComputedStyle(grid).gridTemplateColumns.split(" ").length;
    items.forEach((item, i) => { item.style.gridRowEnd = `span ${rows[i]}`; });
    joinTiles(items, pack(items.map((item, i) => ({ cols: spanOf(SIZES.find((s) => item.classList.contains(`size-${s}`)) || "m", cols), rows: rows[i] })), cols));
  };
  // The page is built before it's on screen, when nothing has a height yet: measured then, every item would span a
  // sliver and the first frame shown would be a pile of collapsed cards. So the first layout runs the moment it arrives,
  // later ones once per frame.
  if (grid.isConnected) layout();
  else grid.parentElement?.addEventListener("page-shown", layout, { once: true });
  let queued = false;
  let held = false;
  const ro = new ResizeObserver(() => {
    if (queued || held) return;
    queued = true;
    requestAnimationFrame(() => { queued = false; if (!held) layout(); });
  });
  $$(".dash-item", grid).forEach((item) => ro.observe(item.firstElementChild));
  return { layout, stop: () => ro.disconnect(), hold: (on) => { held = on; if (!on) layout(); } };
}

/**
 * Numbers side by side are one panel rather than a box each: every tile says which of its neighbours it touches, and the
 * styles close the gap to them (app.css, data-join). Only tiles that line up exactly, so a panel's edges stay straight.
 */
function joinTiles(items, places) {
  const tiles = items.map((item, i) => ({ item, p: places[i] })).filter(({ item }) => item.classList.contains("is-tile"));
  const touches = (a, b, side) => (side === "l" ? b.col + b.cols === a.col : side === "r" ? a.col + a.cols === b.col : side === "t" ? b.row + b.rows === a.row : a.row + a.rows === b.row)
    && (side === "l" || side === "r" ? a.row === b.row && a.rows === b.rows : a.col === b.col && a.cols === b.cols);
  for (const { item, p } of tiles) item.dataset.join = ["l", "r", "t", "b"].filter((side) => tiles.some((o) => o.item !== item && touches(p, o.p, side))).join(" ");
}

/**
 * Returns glide(change): runs `change` (a card moved or resized, or the whole grid drawn again), and everything travels from
 * where it was to where it now belongs. `current` gives the grid's masonry, which a change may have replaced. `held` is the
 * card that was let go of, as { id, rect }: where it really was, without the lift it's drawn with.
 */
export function glider(root, current) {
  return (change, held = null) => {
    const measure = () => new Map($$(".dash-item", root).map((i) => [i.dataset.id, i.firstElementChild.getBoundingClientRect()]));
    if (prefersStill() || !$("#dash", root)) { change(); return []; }
    const before = measure();       // what's still moving carries on from where it has got to
    if (held) before.set(held.id, held.rect);
    $$(".dash-inner", root).forEach((i) => i.getAnimations().forEach((a) => a.cancel()));
    change();
    if (!held) current()?.layout();
    const after = measure();
    const running = [];
    for (const item of $$(".dash-item", root)) {
      const inner = item.firstElementChild;
      const id = item.dataset.id;
      const from = before.get(id);
      const to = after.get(id);
      if (!from) {
        running.push(inner.animate([{ opacity: 0, transform: "scale(.94)" }, { opacity: 1, transform: "none" }], { duration: 220, easing: EASE_OUT }));
        continue;
      }
      const dx = from.left - to.left, dy = from.top - to.top;
      const resized = id !== held?.id && (Math.abs(from.width - to.width) > 1 || Math.abs(from.height - to.height) > 1);
      if (Math.abs(dx) < 1 && Math.abs(dy) < 1 && !resized) continue;
      const size = (r) => (resized ? { width: `${r.width}px`, height: `${r.height}px` } : {});
      if (resized) inner.classList.add("morphing");
      const run = inner.animate([{ transform: `translate(${dx}px, ${dy}px)`, ...size(from) }, { transform: "none", ...size(to) }],
        id === held?.id ? { duration: 240, easing: EASE_OUT } : { duration: 320, easing: SPRING });
      const finish = () => inner.classList.remove("morphing");
      run.finished.then(finish, finish);
      running.push(run);
    }
    const packing = current();
    if (!running.length || !packing) return running;
    // The cards' sizes are changing frame by frame: packing the grid to them meanwhile would make everything shake.
    packing.hold(true);
    Promise.allSettled(running.map((r) => r.finished)).then(() => {
      if (!$$(".dash-inner", root).some((i) => i.getAnimations().length)) packing.hold(false);
    });
    return running;
  };
}

/**
 * Where the browser would put each of `items` ({ cols, rows }) in a grid `width` columns wide: grid-auto-flow: row dense,
 * worked out without touching the page. Each goes in the first gap it fits, looking from the top left.
 */
export function pack(items, width) {
  const placed = [];
  for (const { cols, rows } of items) {
    // The first row with room is the top, or just under something.
    const tries = [0, ...new Set(placed.map((p) => p.row + p.rows))].sort((a, b) => a - b);
    let at = null;
    for (const row of tries) {
      for (let col = 0; col + cols <= width && !at; col++) {
        if (!placed.some((p) => col < p.col + p.cols && p.col < col + cols && row < p.row + p.rows && p.row < row + rows)) at = { col, row, cols, rows };
      }
      if (at) break;
    }
    placed.push(at);
  }
  return placed;
}

/** How many of the grid's columns a size covers, and the other way round (a phone's grid has two). */
function spanOf(size, cols) {
  if (cols >= 4) return SIZES.indexOf(size) + 1;
  return size === "s" ? 1 : cols;
}
function sizeFor(span, cols, current) {
  if (cols >= 4) return SIZES[span - 1];
  return span === 1 ? "s" : current === "s" ? "m" : current;
}

/**
 * Editing the Overview: pick a card up and the others make way for it, or drag a corner and it snaps through the sizes the
 * grid has while everything around it moves. A mouse can take a card anywhere; a finger on a card scrolls the page, so a
 * finger uses its grip. The keyboard moves a card with the arrow keys on its grip, and resizes it with them on its corner.
 */
export function arrange(root, { isEditing, glide, haptic, item, moved, resized, saved }) {
  const gridOf = () => $("#dash", root);
  const itemsOf = (grid) => $$(".dash-item", grid);
  const ids = () => itemsOf(gridOf()).map((x) => x.dataset.id);
  const columns = (grid) => getComputedStyle(grid).gridTemplateColumns.split(" ").length;
  const rowHeight = (grid) => parseFloat(getComputedStyle(grid).getPropertyValue("--dash-row")) || 150;
  let drop = null;       // lets go of what's being dragged (leaving the page)

  /**
   * Moving a card. The card itself is what moves, so it looks as it did and its chart isn't drawn again, and until it's let
   * go of the page isn't laid out at all: every place it could go is worked out when it's picked up, and from then on cards
   * only slide (transforms, which the browser moves without drawing them again).
   */
  const moveCard = (e, node) => {
    const grid = gridOf();
    const pointer = e.pointerId;
    const start = { x: e.clientX, y: e.clientY };
    const scroller = pageScroller();
    const inner = node.firstElementChild;
    let last = start, held = null, raf = null;

    const lift = () => {
      const nodes = itemsOf(grid);
      const origin = grid.getBoundingClientRect();
      const boxes = nodes.map((n) => n.getBoundingClientRect());
      const now = nodes.map((n) => n.firstElementChild.getBoundingClientRect());     // still settling from the last move, perhaps
      const style = getComputedStyle(grid);
      const left = parseFloat(style.paddingLeft) || 0;
      const cols = style.gridTemplateColumns.split(" ").length;
      const step = (grid.clientWidth - left - (parseFloat(style.paddingRight) || 0) + GAP) / cols;
      const at = nodes.indexOf(node);
      const sizes = nodes.map((n, i) => ({ cols: clamp(Math.round((boxes[i].width + GAP) / step), 1, cols), rows: parseInt(n.style.gridRowEnd.replace("span", ""), 10) || 1 }));
      const others = sizes.map((_, i) => i).filter((i) => i !== at);
      // One layout for each place in the order the card could have.
      const layouts = nodes.map((_, k) => {
        const order = [...others.slice(0, k), at, ...others.slice(k)];
        const places = [];
        pack(order.map((i) => sizes[i]), cols).forEach((p, j) => { places[order[j]] = { x: left + p.col * step, y: p.row * ROW }; });
        return places;
      });
      // How far everything else has to go for each: of two that put the card in the same place, the calmer one is right.
      const stir = layouts.map((l) => others.reduce((sum, i) => sum + Math.hypot(l[i].x - layouts[at][i].x, l[i].y - layouts[at][i].y), 0));
      const home = boxes.map((b) => ({ x: b.left - origin.left, y: b.top - origin.top }));
      const bottom = Math.max(...layouts.map((l) => Math.max(...l.map((p, i) => p.y + sizes[i].rows * ROW))));
      held = { nodes, at, layouts, stir, home, others, k: at, time: performance.now(),
        grab: { x: start.x - now[at].left, y: start.y - now[at].top }, width: boxes[at].width, height: now[at].height, x: 0, y: 0,
        // A card held below the last one makes the page longer: scrolling stops where the cards do.
        lastScroll: Math.max(scroller.scrollTop, scroller.scrollHeight - scroller.clientHeight + Math.max(0, bottom - origin.height)) };
      held.slot = document.createElement("div");
      held.slot.className = "dash-slot";
      Object.assign(held.slot.style, { width: `${held.width}px`, height: `${held.height}px` });
      grid.append(held.slot);
      inner.style.transformOrigin = `${start.x - now[at].left}px ${start.y - now[at].top}px`;
      // Whatever was still moving is taken from where it has got to.
      nodes.forEach((n, i) => {
        const el = n.firstElementChild;
        el.getAnimations().forEach((a) => a.cancel());
        if (i !== at) el.style.transform = `translate3d(${now[i].left - boxes[i].left}px, ${now[i].top - boxes[i].top}px, 0)`;
      });
      slide(held.slot, layouts[at][at]);
      grid.getBoundingClientRect();
      document.documentElement.classList.add("dash-arranging");
      grid.classList.add("arranging");
      node.classList.add("dragging");
      show();
      haptic("medium");
      raf = requestAnimationFrame(frame);
    };
    const slide = (el, p) => { el.style.transform = `translate3d(${p.x}px, ${p.y}px, 0)`; };
    /** Sends every other card, and the outline of where this one will land, to where the chosen place puts them. */
    const show = () => {
      const { layouts, k, home, nodes, others, at, slot } = held;
      for (const i of others) slide(nodes[i].firstElementChild, { x: layouts[k][i].x - home[i].x, y: layouts[k][i].y - home[i].y });
      slide(slot, layouts[k][at]);
    };
    const frame = (time) => {
      if (!grid.isConnected) { finish(false); return; }
      const speed = edgeSpeed(last.y);
      if (speed) {
        const to = scroller.scrollTop + speed * Math.min(0.05, (time - held.time) / 1000);
        scroller.scrollTop = speed > 0 ? Math.max(scroller.scrollTop, Math.min(to, held.lastScroll)) : to;
      }
      held.time = time;
      follow();
      raf = requestAnimationFrame(frame);
    };
    const follow = () => {
      const { layouts, stir, home, at, grab } = held;
      // Where the grid is now: the page may have scrolled under the card, or something above the grid changed height.
      const origin = grid.getBoundingClientRect();
      held.x = last.x - grab.x - origin.left;
      held.y = last.y - grab.y - origin.top;
      // Not a transform: the held card is drawn slightly larger (scale), and that would take it further than the pointer went.
      inner.style.translate = `${held.x - home[at].x}px ${held.y - home[at].y}px`;
      // The place nearest to where the card is held. It has to be clearly nearer than the one it has, or a card held
      // between two would have everything going back and forth.
      const far = layouts.map((l) => Math.hypot(l[at].x - held.x, l[at].y - held.y));
      const nearest = Math.min(...far);
      if (far[held.k] <= nearest + 24) return;
      let best = -1;
      far.forEach((d, k) => { if (d <= nearest + 4 && (best < 0 || stir[k] < stir[best])) best = k; });
      held.k = best;
      show();
      haptic("selection");
    };
    const finish = (keep) => {
      cancelAnimationFrame(raf);
      document.removeEventListener("pointermove", move);
      document.removeEventListener("pointerup", up);
      document.removeEventListener("pointercancel", up);
      document.removeEventListener("keydown", cancel, true);
      drop = null;
      if (!held) return;
      const { nodes, others, at, k, slot } = held;
      const changed = keep && k !== at;
      const origin = grid.getBoundingClientRect();
      // Lists inside a card go back to their top when the card changes place in the page.
      const scrolled = $$("*", inner).filter((n) => n.scrollTop).map((n) => [n, n.scrollTop]);
      const running = glide(() => {
        grid.classList.remove("arranging");
        document.documentElement.classList.remove("dash-arranging");
        slot.remove();
        nodes.forEach((n) => { n.firstElementChild.style.transform = ""; });
        inner.style.translate = "";
        if (changed) {
          grid.insertBefore(node, k < others.length ? nodes[others[k]] : null);
          scrolled.forEach(([n, y]) => { n.scrollTop = y; });
        }
        node.classList.remove("dragging");
        node.classList.add("landing");
      }, { id: node.dataset.id, rect: new DOMRect(origin.left + held.x, origin.top + held.y, held.width, held.height) });
      Promise.allSettled(running.map((r) => r.finished)).then(() => {
        node.classList.remove("landing");
        if (!node.classList.contains("dragging")) inner.style.transformOrigin = "";      // not if it's been picked up again
      });
      if (changed) moved(ids(), node.dataset.id);
    };
    const move = (ev) => {
      if (ev.pointerId !== pointer) return;
      last = { x: ev.clientX, y: ev.clientY };
      if (!held && Math.hypot(last.x - start.x, last.y - start.y) >= 4) lift();
      if (held) ev.preventDefault();
    };
    const up = (ev) => {
      if (ev.pointerId !== pointer) return;
      if (held && ev.type === "pointerup") { last = { x: ev.clientX, y: ev.clientY }; follow(); }
      finish(true);
    };
    const cancel = (ev) => {
      if (ev.key !== "Escape") return;
      ev.stopPropagation();
      ev.preventDefault();
      finish(false);
    };
    document.addEventListener("pointermove", move, { passive: false });
    document.addEventListener("pointerup", up);
    document.addEventListener("pointercancel", up);
    document.addEventListener("keydown", cancel, true);
    drop = () => finish(true);
  };

  /** Applies a size if it's different, and lets the grid settle around it. */
  const setSize = (node, w, span, rows) => {
    const cols = columns(gridOf());
    const size = sizeFor(span, cols, w.size);
    if (size === w.size && (rows || undefined) === w.rows) return false;
    glide(() => resized(w, node, { size, rows }));
    return true;
  };

  const resizeCard = (e, corner) => {
    const grid = gridOf();
    const node = corner.closest(".dash-item");
    const w = item(node.dataset.id);
    if (!w) return;
    const box = node.firstElementChild.getBoundingClientRect();
    const cols = columns(grid);
    const colWidth = (grid.clientWidth - GAP * (cols - 1)) / cols;
    const unit = rowHeight(grid);
    const side = corner.dataset.corner;
    const wasRows = w.rows;
    const was = { size: w.size, rows: w.rows };
    const pointer = e.pointerId;
    let span = spanOf(w.size, cols), rows = w.rows;
    const outline = document.createElement("div");
    outline.className = "dash-sizer";
    const label = document.createElement("span");
    outline.append(label);
    document.body.append(outline);
    const describe = () => { label.textContent = `${span} wide${rows ? `, ${rows} tall` : ""}`; };
    const scroller = pageScroller();
    const scrollStart = scroller.scrollTop;
    const scrolled = () => scroller.scrollTop - scrollStart;
    let drawnAt = 0;
    const draw = (width, height) => {
      drawnAt = scrolled();
      Object.assign(outline.style, { width: `${width}px`, height: `${height}px`,
        left: `${side[1] === "r" ? box.left : box.right - width}px`, top: `${(side[0] === "b" ? box.top : box.bottom - height) - scrolled()}px` });
    };
    draw(box.width, box.height);
    describe();
    document.documentElement.classList.add("dash-resizing");
    let last = e, raf = null;
    const apply = () => {
      const width = Math.max(colWidth * 0.6, box.width + (side[1] === "r" ? 1 : -1) * (last.clientX - e.clientX));
      const height = Math.max(unit * 0.6, box.height + (side[0] === "b" ? 1 : -1) * (last.clientY + scrolled() - e.clientY));
      draw(width, height);
      // A size is taken when the corner is well past the halfway mark, so it doesn't flicker between two at the boundary.
      const nearSpan = (width + GAP) / (colWidth + GAP);
      const nextSpan = Math.abs(nearSpan - span) > 0.6 ? clamp(Math.round(nearSpan), 1, cols) : span;
      const nearRows = (height + GAP) / (unit + GAP);
      // Sideways alone leaves a card as tall as its content needs. Its height becomes a number of rows once it's dragged to one.
      const changedHeight = wasRows != null || Math.abs(height - box.height) > unit / 2;
      const nextRows = !changedHeight ? undefined : rows && Math.abs(nearRows - rows) <= 0.6 ? rows : clamp(Math.round(nearRows), 1, MAX_ROWS);
      if (nextSpan === span && nextRows === rows) return;
      span = nextSpan;
      rows = nextRows;
      describe();
      if (setSize(node, w, span, rows)) haptic("selection");
    };
    const move = (ev) => {
      if (ev.pointerId !== pointer) return;
      ev.preventDefault();
      last = ev;
      apply();
    };
    // The page follows a corner held near the top or bottom of what's visible, as it does a card being moved.
    let time = performance.now();
    const edgeScroll = (now) => {
      const speed = edgeSpeed(last.clientY);
      if (speed) scroller.scrollTop += speed * Math.min(0.05, (now - time) / 1000);
      // A card made smaller can leave the page too short for where it was scrolled to: the outline goes with it then too.
      if (speed || scrolled() !== drawnAt) apply();
      time = now;
      raf = requestAnimationFrame(edgeScroll);
    };
    raf = requestAnimationFrame(edgeScroll);
    const end = (ev) => {
      if (ev.pointerId !== pointer) return;
      cancelAnimationFrame(raf);
      document.removeEventListener("pointermove", move);
      document.removeEventListener("pointerup", end);
      document.removeEventListener("pointercancel", end);
      document.removeEventListener("keydown", cancel, true);
      document.documentElement.classList.remove("dash-resizing");
      outline.remove();
      if (w.size !== was.size || w.rows !== was.rows) saved();
    };
    const cancel = (ev) => {
      if (ev.key !== "Escape") return;
      ev.stopPropagation();
      glide(() => resized(w, node, was));
      end({ pointerId: pointer });
    };
    document.addEventListener("pointermove", move, { passive: false });
    document.addEventListener("pointerup", end);
    document.addEventListener("pointercancel", end);
    document.addEventListener("keydown", cancel, true);
  };

  const pressed = (e) => {
    if (!isEditing() || e.button > 0 || !gridOf()?.contains(e.target)) return;
    const corner = e.target.closest("[data-corner]");
    if (corner) { e.preventDefault(); resizeCard(e, corner); return; }
    if (e.target.closest(".dash-remove")) return;
    const handle = e.target.closest("[data-handle]");
    if (e.pointerType === "touch" && !handle) return;
    const node = e.target.closest(".dash-item");
    if (!node) return;
    e.preventDefault();
    moveCard(e, node);
  };
  const keys = (e) => {
    if (!isEditing() || !["ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight"].includes(e.key)) return;
    const grid = gridOf();
    const handle = e.target.closest?.("[data-handle]");
    const corner = e.target.closest?.("[data-corner]");
    if (handle) {
      e.preventDefault();
      const node = handle.closest(".dash-item");
      const back = e.key === "ArrowUp" || e.key === "ArrowLeft";
      const sibling = back ? node.previousElementSibling : node.nextElementSibling;
      if (!sibling) return;
      glide(() => grid.insertBefore(node, back ? sibling : sibling.nextElementSibling));
      handle.focus();
      moved(ids(), node.dataset.id);
    } else if (corner) {
      e.preventDefault();
      const node = corner.closest(".dash-item");
      const w = item(node.dataset.id);
      const cols = columns(grid);
      const unit = rowHeight(grid);
      const rows = w.rows || clamp(Math.round((node.firstElementChild.offsetHeight + GAP) / (unit + GAP)), 1, MAX_ROWS);
      const span = spanOf(w.size, cols);
      const next = { ArrowLeft: [span - 1, w.rows], ArrowRight: [span + 1, w.rows], ArrowUp: [span, rows - 1], ArrowDown: [span, rows + 1] }[e.key];
      if (setSize(node, w, clamp(next[0], 1, cols), next[1] == null ? undefined : clamp(next[1], 1, MAX_ROWS))) saved();
      corner.focus();
    }
  };
  root.addEventListener("pointerdown", pressed);
  root.addEventListener("keydown", keys);
  return () => { drop?.(); root.removeEventListener("pointerdown", pressed); root.removeEventListener("keydown", keys); };
}
