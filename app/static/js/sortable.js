// A short list put in order by dragging a row's handle, or with the arrow keys while the handle has the focus.
import { $, $$, prefersStill } from "./ui.js";

/**
 * `list` holds rows with a `data-key` and a `[data-grip]` button each, all as tall as one another. `onChange(keys)` runs once
 * a row is let go somewhere new. `say(text)` tells a screen reader where a row moved with the keys is now.
 */
export function sortable(list, { onChange, say = () => {} }) {
  const rows = () => $$("[data-key]", list);
  const keys = () => rows().map((r) => r.dataset.key);
  let held = null;

  const place = (dy) => {
    const { row, all, from, height } = held;
    const top = Math.max(-from * height, Math.min(dy, (all.length - 1 - from) * height));
    row.style.transform = `translateY(${top}px)`;
    held.to = Math.round((from * height + top) / height);
    all.forEach((other, i) => {
      if (other === row) return;
      const shift = i > from && i <= held.to ? -height : i < from && i >= held.to ? height : 0;
      other.style.transform = shift ? `translateY(${shift}px)` : "";
    });
  };

  const letGo = (keep) => {
    if (!held) return;
    const { row, all, from, to } = held;
    held = null;
    const was = row.getBoundingClientRect().top;
    list.classList.remove("sorting");
    row.classList.remove("held");
    all.forEach((r) => { r.style.transform = ""; });
    const moved = keep && to !== from;
    if (moved) list.insertBefore(row, to > from ? all[to].nextSibling : all[to]);
    const gap = was - row.getBoundingClientRect().top;
    if (gap && !prefersStill()) row.animate([{ transform: `translateY(${gap}px)` }, { transform: "none" }], { duration: 140, easing: "ease-out" });
    if (moved) onChange(keys());
  };

  list.addEventListener("pointerdown", (e) => {
    const grip = e.target.closest("[data-grip]");
    if (!grip || held || e.button) return;
    e.preventDefault();
    grip.focus({ preventScroll: true });
    grip.setPointerCapture(e.pointerId);
    const row = grip.closest("[data-key]");
    const all = rows();
    const from = all.indexOf(row);
    held = { row, all, from, to: from, y: e.clientY, pointer: e.pointerId, height: all.length > 1 ? all[1].offsetTop - all[0].offsetTop : row.offsetHeight };
    row.classList.add("held");
    list.classList.add("sorting");
  });
  list.addEventListener("pointermove", (e) => { if (held?.pointer === e.pointerId) place(e.clientY - held.y); });
  list.addEventListener("pointerup", (e) => { if (held?.pointer === e.pointerId) letGo(true); });
  list.addEventListener("pointercancel", () => letGo(false));

  list.addEventListener("keydown", (e) => {
    const grip = e.target.closest("[data-grip]");
    if (!grip) return;
    if (e.key === "Escape" && held) { e.preventDefault(); e.stopPropagation(); letGo(false); return; }
    const by = { ArrowUp: -1, ArrowDown: 1 }[e.key];
    if (!by || held) return;
    e.preventDefault();
    const row = grip.closest("[data-key]");
    const all = rows();
    const to = all.indexOf(row) + by;
    if (to < 0 || to >= all.length) return;
    list.insertBefore(row, by > 0 ? all[to].nextSibling : all[to]);
    grip.focus({ preventScroll: true });
    say(`${$("b", row)?.textContent || row.textContent.trim()}, ${to + 1} of ${all.length}`);
    onChange(keys());
  });
}
