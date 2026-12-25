// The sections as someone arranged them: which are in the sidebar and in what order, what that makes of the phone's bottom
// bar, and the editor for it. Which sections there are is app.js's (NAV); `nav` here is that list: [group id, its label, keys].
import { $, $$, EASE_OUT, dropdown, edgeSpeed, html, icon, mount, onAction, prefersStill, SPRING } from "./ui.js";

// Overview is where the app opens, and Settings is the way back to everything else: they can move, but not go.
const ALWAYS = new Set(["overview", "settings"]);
export const canHide = (key) => !ALWAYS.has(key);

/**
 * The sections in this person's order: { groups: [{ id, label, keys }], hidden: Set }. `saved` is what they chose, perhaps
 * with another version of the app: a section that's gone is passed over, one renamed since (`moved`: old name → new) keeps
 * its place, and a new one shows up next to the section it follows by default.
 */
export function arranged(nav, saved = null, moved = {}) {
  const known = new Set(nav.flatMap(([, , keys]) => keys));
  const placed = new Set();
  const current = (keys) => (Array.isArray(keys) ? keys : []).map((k) => (known.has(k) ? k : moved[k])).filter((k) => known.has(k));
  const groups = nav.map(([id, label]) => ({ id, label, keys: current(saved?.groups?.[id]).filter((k) => !placed.has(k) && placed.add(k)) }));
  nav.forEach(([, , usual], g) => usual.forEach((key, i) => {
    if (placed.has(key)) return;
    placed.add(key);
    const { keys } = groups[g];
    const before = usual.slice(0, i).reverse().find((k) => keys.includes(k));
    keys.splice(before ? keys.indexOf(before) + 1 : 0, 0, key);
  }));
  return { groups, hidden: new Set(current(saved?.hidden).filter(canHide)) };
}

/** What to keep of an arrangement. An order that's the usual one isn't kept: it goes on following the app's own. */
export function packed(nav, layout) {
  const moved = layout.groups.some((g, i) => g.keys.join() !== nav[i][2].join());
  return { groups: moved ? Object.fromEntries(layout.groups.map((g) => [g.id, g.keys])) : {}, hidden: [...layout.hidden] };
}

/**
 * A phone's bottom bar, { bar, more }: `everyday` first, then `rest` under More, without what's hidden (the next one takes
 * its place). Someone who put other sections at the top of their list has those in the bar instead.
 */
export function phoneBar(nav, layout, everyday, rest, room = everyday.length) {
  const shown = (keys) => keys.filter((k) => !layout.hidden.has(k));
  const theirs = shown(layout.groups.flatMap((g) => g.keys));
  const usual = shown(nav.flatMap(([, , keys]) => keys));
  const byDefault = shown([...new Set([...everyday, ...rest, ...usual])]);
  const first = (keys) => keys.slice(0, room);
  const bar = first(first(theirs).join() === first(usual).join() ? byDefault : theirs);
  return { bar, more: (theirs.join() === usual.join() ? byDefault : theirs).filter((k) => !bar.includes(k)) };
}

/** Runs `change`, and everything in `list` with a data-key travels from where it was to where it now is. */
export function glide(list, change, landing = null) {
  if (prefersStill() || !list.isConnected) { change(); return; }
  const all = () => new Map($$("[data-key]", list).map((el) => [el.dataset.key, el]));
  const before = new Map([...all()].map(([key, el]) => [key, el.getBoundingClientRect().top]));
  for (const el of all().values()) el.getAnimations().forEach((a) => a.cancel());
  change();
  for (const [key, el] of all()) {
    const from = before.get(key);
    if (from === undefined) { el.animate([{ opacity: 0 }, { opacity: 1 }], { duration: 180, easing: EASE_OUT }); continue; }
    const by = from - el.getBoundingClientRect().top;
    if (Math.abs(by) < 1) continue;
    const held = key === landing;
    if (held) el.classList.add("landing");
    const run = el.animate([{ transform: `translateY(${by}px)` }, { transform: "none" }], held ? { duration: 200, easing: EASE_OUT } : { duration: 260, easing: SPRING });
    const done = () => el.classList.remove("landing");
    run.finished.then(done, done);
  }
}

/**
 * Editing the arrangement: draws every section into `list`, hidden ones too, to drag, show and hide, and Reset and Done into
 * `foot`. A mouse can take a row anywhere; a finger on a row scrolls, so a finger uses its grip. The arrow keys move the row
 * whose grip has the focus, and pressing the grip offers the same moves as a menu, for whoever can't drag or press arrows.
 * `changed(layout)` runs after every change. Returns { set(layout), stop() }.
 */
export function editSections({ list, foot, nav, layout, routes, changed, done }) {
  let { groups, hidden } = copy(layout);
  let undo = null;         // the arrangement before Reset, until something else changes
  let drop = null;         // lets go of what's being dragged
  let dragged = false;     // the click that ends a drag isn't a press of the grip
  const label = (key) => routes[key].label;
  const now = () => copy({ groups, hidden });
  const isUsual = () => { const p = packed(nav, now()); return !p.hidden.length && !Object.keys(p.groups).length; };
  const live = document.createElement("div");
  live.className = "sr-only";
  live.setAttribute("aria-live", "polite");
  foot.before(live);

  const eye = (key) => {
    const on = !hidden.has(key);
    return html`<button class="nav-tool nav-eye" type="button" role="switch" aria-checked="${on}" aria-label="Show ${label(key)}"
      title="${on ? "Hide" : "Show"}" data-action="nav-eye" data-id="${key}">${icon(on ? "eye" : "eyeOff")}</button>`;
  };
  const row = (key) => html`<li class="nav-row ${hidden.has(key) ? "off" : ""}" data-key="${key}">${icon(routes[key].icon)}<span class="grow truncate">${label(key)}</span>
    ${canHide(key) ? eye(key) : ""}<button class="nav-tool nav-grip" type="button" aria-label="Move ${label(key)}" data-action="nav-move" data-id="${key}">${icon("grip")}</button></li>`;
  const draw = () => {
    mount(list, groups.map((g) => html`<div class="nav-group">${g.label ? html`<div class="nav-label" data-key="#${g.id}">${g.label}</div>` : ""}
      <ul class="nav-rows" aria-label="${g.label || "Top"}">${g.keys.map(row)}</ul></div>`));
  };
  const drawFoot = () => mount(foot, html`<button class="btn btn-sm btn-ghost" type="button" data-action="nav-reset" data-id="reset" ${undo || !isUsual() ? "" : "disabled"}>${undo ? "Undo reset" : "Reset"}</button>
    <button class="btn btn-sm btn-primary" type="button" data-action="nav-done">Done</button>`);
  const say = (words) => { live.textContent = words; };
  const rowOf = (key) => $(`.nav-row[data-key="${key}"]`, list);

  const saveChange = () => { undo = null; drawFoot(); changed(now()); };

  const where = (key) => { const g = groups.findIndex((x) => x.keys.includes(key)); return { g, i: groups[g].keys.indexOf(key) }; };
  const put = (key, g, i) => {
    groups = groups.map((x) => ({ ...x, keys: x.keys.filter((k) => k !== key) }));
    groups[g].keys.splice(i, 0, key);
  };
  /** Where a step up or down takes a row: past the end of its group, into the next one. */
  const step = (key, by) => {
    const { g, i } = where(key);
    if (by < 0) return i ? { g, i: i - 1 } : g ? { g: g - 1, i: groups[g - 1].keys.length } : null;
    return i < groups[g].keys.length - 1 ? { g, i: i + 1 } : g < groups.length - 1 ? { g: g + 1, i: 0 } : null;
  };
  const moveTo = (key, to) => {
    if (!to) return;
    glide(list, () => { put(key, to.g, to.i); draw(); }, key);
    $(".nav-grip", rowOf(key)).focus({ preventScroll: true });
    rowOf(key).scrollIntoView({ block: "nearest" });
    const { g, i } = where(key);
    say(`${label(key)}, ${i + 1} of ${groups[g].keys.length}${groups[g].label ? ` in ${groups[g].label}` : ""}`);
    saveChange();
  };

  const off = [onAction(list, {
    "nav-eye": ({ id }) => {
      if (hidden.has(id)) hidden.delete(id); else hidden.add(id);
      const node = rowOf(id), button = $(".nav-eye", node), on = !hidden.has(id);
      node.classList.toggle("off", !on);
      button.setAttribute("aria-checked", String(on));
      button.title = on ? "Hide" : "Show";
      mount(button, icon(on ? "eye" : "eyeOff"));
      saveChange();
    },
    "nav-move": ({ id }, button) => {
      if (dragged) return;
      const up = step(id, -1), down = step(id, 1), last = groups.length - 1;
      dropdown(button, [
        ...(up ? [{ label: "Move to top", run: () => moveTo(id, { g: 0, i: 0 }) }, { label: "Move up", run: () => moveTo(id, up) }] : []),
        ...(down ? [{ label: "Move down", run: () => moveTo(id, down) },
          { label: "Move to bottom", run: () => moveTo(id, { g: last, i: groups[last].keys.filter((k) => k !== id).length }) }] : []),
      ]);
    },
  }), onAction(foot, {
    "nav-reset": () => {
      const was = undo ? null : now();
      glide(list, () => { ({ groups, hidden } = undo || copy(arranged(nav))); draw(); });
      undo = was;
      drawFoot();
      say(was ? "Back to the usual sections" : "Reset undone");
      changed(now());
    },
    "nav-done": () => done(),
  })];

  const keys = (e) => {
    const grip = e.target.closest?.(".nav-grip");
    if (!grip || !["ArrowUp", "ArrowDown"].includes(e.key) || e.altKey || e.ctrlKey || e.metaKey) return;
    e.preventDefault();
    moveTo(grip.dataset.id, step(grip.dataset.id, e.key === "ArrowUp" ? -1 : 1));
  };

  /**
   * Dragging a row. Every place it could go is worked out when it's picked up, and until it's let go of the rows only slide
   * (transforms), so nothing is laid out again meanwhile.
   */
  const dragRow = (e, node) => {
    const key = node.dataset.key;
    const pointer = e.pointerId;
    const start = e.clientY;
    let last = start, held = null, raf = null;
    const yOf = (el) => el.getBoundingClientRect().top - list.getBoundingClientRect().top + list.scrollTop;
    const slide = (el, y) => { el.style.transform = `translate3d(0, ${y}px, 0)`; };

    const lift = () => {
      const rows = $$(".nav-row", list), labels = $$(".nav-label", list), lists = $$(".nav-rows", list);
      // Whatever was still settling from the last move is taken from where it has got to.
      const seen = new Map([...rows, ...labels].map((el) => [el, yOf(el)]));
      seen.forEach((_, el) => el.getAnimations().forEach((a) => a.cancel()));
      const home = new Map([...rows, ...labels].map((el) => [el, yOf(el)]));
      const height = node.getBoundingClientRect().height;
      const gap = parseFloat(getComputedStyle(lists[0]).rowGap) || 0;
      const tall = (n) => Math.max(1, n) * (height + gap) - gap;
      const boxes = lists.map((l) => ({ top: yOf(l), height: l.getBoundingClientRect().height }));
      const above = boxes.map((b, g) => b.top - (g ? boxes[g - 1].top + boxes[g - 1].height : 0));      // a group's label, and the room around it
      const others = lists.map((l) => $$(".nav-row", l).filter((r) => r !== node));
      const places = [];
      others.forEach((_, g) => {
        for (let i = 0; i <= others[g].length; i++) {
          const at = new Map();
          let edge = 0;
          others.forEach((mine, h) => {
            const order = h === g ? [...mine.slice(0, i), node, ...mine.slice(i)] : mine;
            const top = edge + above[h];
            const heading = $(".nav-label", lists[h].parentElement);
            if (heading) at.set(heading, home.get(heading) + top - boxes[h].top);
            order.forEach((r, n) => at.set(r, top + n * (height + gap)));
            edge = top + tall(order.length);
          });
          places.push({ g, i, at, end: edge - height });
        }
      });
      const from = where(key);
      const place = places.find((p) => p.g === from.g && p.i === from.i);
      const slot = document.createElement("div");
      slot.className = "nav-slot";
      Object.assign(slot.style, { height: `${height}px`, width: `${node.offsetWidth}px`, left: `${node.getBoundingClientRect().left - list.getBoundingClientRect().left}px` });
      list.append(slot);
      held = { home, height, places, place, from: place, slot, grab: start - node.getBoundingClientRect().top - (seen.get(node) - home.get(node)), time: performance.now() };
      seen.forEach((y, el) => { if (el !== node) slide(el, y - home.get(el)); });
      slide(slot, place.at.get(node));
      list.getBoundingClientRect();
      document.documentElement.classList.add("nav-dragging");
      list.classList.add("arranging");
      node.classList.add("dragging");
      dragged = true;
      show();
      raf = requestAnimationFrame(frame);
    };
    const show = () => {
      for (const [el, y] of held.place.at) if (el !== node) slide(el, y - held.home.get(el));
      slide(held.slot, held.place.at.get(node));
    };
    const frame = (time) => {
      if (!list.isConnected) { finish(false); return; }
      const speed = list.scrollHeight > list.clientHeight ? edgeSpeed(last, { box: list.getBoundingClientRect(), margin: 40, fastest: 600 }) : 0;
      if (speed) list.scrollTop += speed * Math.min(0.05, (time - held.time) / 1000);
      held.time = time;
      follow();
      raf = requestAnimationFrame(frame);
    };
    const follow = () => {
      const { places, home, height, grab } = held;
      const y = Math.max(-height / 3, Math.min(last - grab - list.getBoundingClientRect().top + list.scrollTop, held.place.end + height / 3));
      slide(node, y - home.get(node));
      // The nearest place, once it's clearly nearer than the one it has: held between two, the rows would go back and forth.
      const far = (p) => Math.abs(p.at.get(node) - y);
      const best = places.reduce((a, b) => (far(b) < far(a) ? b : a));
      if (best === held.place || far(best) > far(held.place) - height / 6) return;
      held.place = best;
      show();
    };
    const finish = (keep) => {
      cancelAnimationFrame(raf);
      document.removeEventListener("pointermove", move);
      document.removeEventListener("pointerup", up);
      document.removeEventListener("pointercancel", up);
      document.removeEventListener("keydown", cancel, true);
      drop = null;
      if (!held) return;
      const { place, from, slot, home } = held;
      const moved = keep && place !== from;
      glide(list, () => {
        list.classList.remove("arranging");
        document.documentElement.classList.remove("nav-dragging");
        node.classList.remove("dragging");
        slot.remove();
        home.forEach((_, el) => { el.style.transform = ""; });
        if (moved) { put(key, place.g, place.i); draw(); }
      }, key);
      setTimeout(() => { dragged = false; });
      if (moved) saveChange();
    };
    const move = (ev) => {
      if (ev.pointerId !== pointer) return;
      last = ev.clientY;
      if (!held && Math.abs(last - start) >= 4) lift();
      if (held) ev.preventDefault();
    };
    const up = (ev) => {
      if (ev.pointerId !== pointer) return;
      if (held && ev.type === "pointerup") { last = ev.clientY; follow(); }
      finish(ev.type === "pointerup");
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
    drop = () => finish(false);
  };
  const pressed = (e) => {
    if (drop || e.button > 0 || e.ctrlKey || e.target.closest(".nav-eye")) return;
    const node = e.target.closest(".nav-row");
    if (!node || (e.pointerType === "touch" && !e.target.closest(".nav-grip"))) return;
    dragRow(e, node);
  };
  list.addEventListener("pointerdown", pressed);
  list.addEventListener("keydown", keys);
  list.classList.add("nav-edit", "opening");
  setTimeout(() => list.classList.remove("opening"), 250);
  draw();
  drawFoot();

  return {
    /** Shows another arrangement (one that couldn't be saved goes back to the last that was). */
    set: (to) => { drop?.(); ({ groups, hidden } = copy(to)); undo = null; glide(list, draw); drawFoot(); },
    stop: () => {
      drop?.();
      off.forEach((fn) => fn());
      live.remove();
      list.removeEventListener("pointerdown", pressed);
      list.removeEventListener("keydown", keys);
    },
  };
}

const copy = ({ groups, hidden }) => ({ groups: groups.map((g) => ({ ...g, keys: [...g.keys] })), hidden: new Set(hidden) });
