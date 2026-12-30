// Narrowing a long list: the search box and filters over Records and the Timeline. What each filter offers, and how much it would
// show, comes from the server (/api/record-filters) and is made of what's on record, so a provider that names no clinicians gets no
// clinician filter. What's chosen is kept in the page's address: Back, a reload and a link all bring it back.
import { get } from "./api.js";
import { $, $$, capitalize, CATEGORY_ICON, closeAnimated, debounce, fmtDate, html, icon, modal, mount, isoDay } from "./ui.js";

const FACETS = ["type", "date", "source", "clinician", "place", "kind", "status", "result", "has"];
const LABELS = { type: "Type", date: "Date", source: "Source", clinician: "Clinician", place: "Place", kind: "Kind", status: "Status", result: "Result", has: "Has" };
const KIND_LABELS = { notes: "Note type", reports: "Report type", encounters: "Visit type" };
const WORDS = {
  kind: { lab: "Lab", imaging: "Imaging", other: "Other" },
  result: { out: "Out of range", in: "In range" },
  has: { documents: "A document", corrected: "Your correction" },
};
const LIFE_ICON = { journal: "book", checkins: "sparkles", signals: "bell", workouts: "activity" };
const SEARCH_FROM = 9;           // a list this long gets a box to find something in it
const SORTS = [["newest", "Newest first"], ["oldest", "Oldest first"], ["name", "By name"]];

function daysAgo({ days = 0, months = 0 }) {
  const d = new Date();
  d.setMonth(d.getMonth() - months);
  d.setDate(d.getDate() - days);
  return isoDay(d);
}
const PRESETS = [["Past 30 days", { days: 30 }], ["Past 6 months", { months: 6 }], ["Past year", { months: 12 }], ["Past 5 years", { months: 60 }]];

/**
 * Draws the bar into `el`. `onChange` runs after any change, with the list to fetch again; `query()` is what to ask for.
 * `searchId` names the search box, and `sorts` adds the order. The page awaits `ready` and calls `close()` when it's left.
 */
export function filterBar({ el, profile, view, params, types = [], searchId, placeholder, noun, sorts = false, onChange }) {
  const chosen = { q: params.get("q") || "", since: params.get("since") || "", until: params.get("until") || "", sort: params.get("sort") || "newest" };
  for (const f of FACETS) if (f !== "date") chosen[f] = params.getAll(f);
  if (types.length) chosen.type = types;
  let options = {};
  let open = null;        // the filter whose choices are showing: {facet, el, close}
  let sheet = null;       // on a phone, all of them at once

  const facetLabel = (f) => (f === "kind" && KIND_LABELS[chosen.type[0]]) || LABELS[f];
  const optionLabel = (f, o) => WORDS[f]?.[o.value] || (f === "status" ? capitalize(o.label.replace(/[-_]/g, " ")) : o.label);
  const isOn = (f) => (f === "date" ? Boolean(chosen.since || chosen.until) : chosen[f].length > 0);
  const howMany = () => FACETS.filter(isOn).length;
  const offered = (f) => isOn(f) || (f === "date" ? (options.year || []).length > 0 : f === "has" || f === "result"
    ? (options[f] || []).some((o) => o.value !== "in") : (options[f] || []).length > 1);

  function dateWords() {
    const { since, until } = chosen;
    const preset = !until && PRESETS.find(([, back]) => daysAgo(back) === since);
    if (preset) return preset[0];
    const year = since.slice(0, 4);
    if (since === `${year}-01-01` && until === `${year}-12-31`) return year;
    return since && until ? `${fmtDate(since)} – ${fmtDate(until)}` : since ? `Since ${fmtDate(since)}` : until ? `Until ${fmtDate(until)}` : "";
  }
  function valueWords(f) {
    if (f === "date") return dateWords();
    const known = new Map((options[f] || []).map((o) => [o.value, optionLabel(f, o)]));
    return chosen[f].map((v) => known.get(v) || WORDS[f]?.[v] || capitalize(v)).join(", ");
  }

  mount(el, html`<div class="filters" role="search" data-carries-over>
    <div class="filters-top"><div class="search">${icon("search")}<input class="input" id="${searchId}" type="search" enterkeyhint="search" autocomplete="off" placeholder="${placeholder}" aria-label="${placeholder}" value="${chosen.q}">
        <button class="filter-x" type="button" data-clear-search aria-label="Clear the search" hidden>${icon("x")}</button></div>
      <button class="btn filters-all" type="button" aria-haspopup="dialog">${icon("sliders")} Filters<span class="filter-n" hidden></span></button></div>
    <div class="filters-row">${FACETS.map((f) => html`<div class="filter" data-facet="${f}" hidden><button class="filter-btn" type="button" aria-haspopup="dialog" aria-expanded="false"></button></div>`)}
      <button class="link-btn filters-clear" type="button" hidden>Clear</button>
      <span class="filters-end"><span class="filters-count" role="status"></span>
        ${sorts ? html`<select class="input input-sm" aria-label="Order" data-sort>${SORTS.map(([v, l]) => html`<option value="${v}" ${chosen.sort === v ? "selected" : ""}>${l}</option>`)}</select>` : ""}</span></div></div>`);
  const search = $(`#${searchId}`, el);
  const clearSearch = $("[data-clear-search]", el);

  function drawButtons() {
    for (const holder of $$("[data-facet]", el)) {
      const f = holder.dataset.facet;
      const button = holder.firstElementChild;
      holder.hidden = !offered(f) && open?.facet !== f;
      const count = f === "date" ? 0 : chosen[f].length;
      button.classList.toggle("on", isOn(f));
      button.setAttribute("aria-label", isOn(f) ? `${facetLabel(f)}: ${valueWords(f)}` : facetLabel(f));
      mount(button, html`<span class="truncate">${isOn(f) && count < 2 ? valueWords(f) : facetLabel(f)}</span>${count > 1 ? html`<span class="filter-n">${count}</span>` : ""}${icon("chevronDown")}`);
    }
    $(".filters-clear", el).hidden = !howMany();
    const n = $(".filters-all .filter-n", el);
    n.hidden = !howMany();
    n.textContent = howMany();
    clearSearch.hidden = !search.value;
  }

  // ------------------------------------------------------------------ choices
  /** One filter's choices, drawn into `box`. They keep their places while it's open: what was just ticked shouldn't jump away. */
  function drawChoices(f, box) {
    if (f === "date") return drawDates(box);
    const all = options[f] || [];
    const order = [...all.filter((o) => chosen[f].includes(o.value)), ...all.filter((o) => !chosen[f].includes(o.value))];
    const rows = f === "type" ? all : order;
    const find = rows.length >= SEARCH_FROM && f !== "type";
    mount(box, html`${find ? html`<div class="filter-find"><input class="input input-sm" type="search" autocomplete="off" placeholder="Find" aria-label="Find in ${facetLabel(f)}"></div>` : ""}
      <div class="filter-options" role="group" aria-label="${facetLabel(f)}">${rows.map((o) => html`<label class="filter-option"><input type="checkbox" value="${o.value}" ${chosen[f].includes(o.value) ? "checked" : ""}>
        ${f === "type" ? icon(CATEGORY_ICON[o.value] || LIFE_ICON[o.value] || "records") : ""}<span class="grow">${optionLabel(f, o)}</span><span class="n">${o.count}</span></label>`)}
        <p class="small muted filter-none" hidden>Nothing matches.</p></div>`);
    box.onchange = (e) => {
      if (e.target.type !== "checkbox") return;
      chosen[f] = e.target.checked ? [...chosen[f], e.target.value] : chosen[f].filter((v) => v !== e.target.value);
      if (f === "type") { chosen.kind = []; chosen.status = []; }       // what those offer belongs to the type that was chosen
      changed();
    };
    $(".filter-find input", box)?.addEventListener("input", (e) => {
      const words = e.target.value.trim().toLowerCase().split(/\s+/);
      let shown = 0;
      for (const row of $$(".filter-option", box)) {
        row.hidden = !words.every((w) => row.textContent.toLowerCase().includes(w));
        shown += row.hidden ? 0 : 1;
      }
      $(".filter-none", box).hidden = shown > 0;
    });
  }

  /** New counts for what's already drawn, in place. */
  function recount(f, box) {
    if (f === "date") { if (!box.contains(document.activeElement) || document.activeElement.type !== "date") drawDates(box); return; }
    const counts = new Map((options[f] || []).map((o) => [o.value, o.count]));
    const drawn = $$(".filter-option", box);
    if ([...counts.keys()].some((v) => !drawn.some((r) => r.querySelector("input").value === v))) { drawChoices(f, box); return; }
    for (const row of drawn) {
      const n = counts.get(row.querySelector("input").value) || 0;
      row.querySelector(".n").textContent = n;
      row.classList.toggle("none", !n);
    }
  }

  function drawDates(box) {
    const pick = (since, until, label, count) => {
      const on = chosen.since === since && chosen.until === until;
      return html`<button class="filter-option" type="button" aria-pressed="${on}" data-since="${since}" data-until="${until}"><span class="grow">${label}</span>${count != null ? html`<span class="n">${count}</span>` : ""}${on ? icon("check") : ""}</button>`;
    };
    mount(box, html`<div class="filter-options">${pick("", "", "Any time")}${PRESETS.map(([label, back]) => pick(daysAgo(back), "", label))}
        <div class="menu-sep"></div>${(options.year || []).map((y) => pick(`${y.value}-01-01`, `${y.value}-12-31`, y.value, y.count))}</div>
      <div class="filter-dates"><label>From <input class="input input-sm" type="date" data-bound="since" value="${chosen.since}"></label>
        <label>To <input class="input input-sm" type="date" data-bound="until" value="${chosen.until}"></label></div>`);
    box.onclick = (e) => {
      const b = e.target.closest("[data-since]");
      if (!b) return;
      chosen.since = b.dataset.since;
      chosen.until = b.dataset.until;
      drawDates(box);
      $(`[data-since="${chosen.since}"][data-until="${chosen.until}"]`, box)?.focus({ preventScroll: true });
      changed();
      if (!sheet) open?.close();
    };
    box.onchange = (e) => {
      if (!e.target.dataset.bound) return;
      chosen[e.target.dataset.bound] = e.target.value;
      changed();
    };
  }

  function openFilter(f) {
    const same = open?.facet === f;
    open?.close();
    if (same) return;
    const holder = $(`[data-facet="${f}"]`, el);
    const button = holder.firstElementChild;
    const pop = document.createElement("div");
    pop.className = "filter-pop";
    pop.setAttribute("role", "dialog");
    pop.setAttribute("aria-label", facetLabel(f));
    holder.append(pop);
    drawChoices(f, pop);
    button.setAttribute("aria-expanded", "true");
    const box = pop.getBoundingClientRect();
    const over = box.right - (document.documentElement.clientWidth - 12);
    if (over > 0) pop.style.left = `${-over}px`;
    const list = $(".filter-options", pop);
    list.style.maxHeight = `${Math.max(180, Math.min(400, window.innerHeight - list.getBoundingClientRect().top - 24))}px`;
    const close = (refocus = false) => {
      document.removeEventListener("pointerdown", outside, true);
      document.removeEventListener("keydown", keys, true);
      button.setAttribute("aria-expanded", "false");
      closeAnimated(pop);
      open = null;
      if (refocus) button.focus({ preventScroll: true });
      drawButtons();
    };
    const outside = (e) => {
      if (holder.contains(e.target)) return;
      close();
      // The list is all things that open: a click to put the choices away isn't one to open what was behind them.
      if (el.contains(e.target)) return;
      const swallow = (c) => { c.preventDefault(); c.stopPropagation(); };
      window.addEventListener("click", swallow, { capture: true, once: true });
      window.addEventListener("pointerup", () => setTimeout(() => window.removeEventListener("click", swallow, true), 50), { once: true });
    };
    const keys = (e) => {
      if (e.key === "Escape") { e.stopPropagation(); close(true); return; }
      const step = { ArrowDown: 1, ArrowUp: -1 }[e.key];
      if (!step || !pop.contains(document.activeElement) || document.activeElement.type === "date") return;
      const stops = $$(".filter-find input, .filter-option:not([hidden]) input, button.filter-option", pop);
      e.preventDefault();
      stops[(stops.indexOf(document.activeElement) + step + stops.length) % stops.length]?.focus();
    };
    // Tabbing out of it closes it, as clicking elsewhere does.
    pop.addEventListener("focusout", (e) => { if (e.relatedTarget && !holder.contains(e.relatedTarget)) close(); });
    document.addEventListener("pointerdown", outside, true);
    document.addEventListener("keydown", keys, true);
    open = { facet: f, el: pop, close };
    $(".filter-find input, .filter-option input, button.filter-option", pop)?.focus({ preventScroll: true });
  }

  /** On a phone: every filter on one sheet, each folded to what's chosen, with the list updating behind it. */
  function openSheet() {
    const m = modal({ title: "Filters", body: html`<div class="filter-sheet">${FACETS.filter(offered).map((f) => html`<details data-sheet="${f}"><summary><b>${facetLabel(f)}</b><span class="truncate muted"></span>${icon("chevronDown")}</summary><div></div></details>`)}</div>`,
      footer: html`<button class="btn" type="button" data-sheet-clear>Clear all</button><button class="btn btn-primary" type="button" data-sheet-done></button>`, onClose: () => { sheet = null; } });
    sheet = m;
    m.el.classList.add("filter-modal");
    for (const d of $$("[data-sheet]", m.el)) d.addEventListener("toggle", () => { if (d.open) drawChoices(d.dataset.sheet, d.lastElementChild); });
    $("[data-sheet-done]", m.el).addEventListener("click", () => m.close());
    $("[data-sheet-clear]", m.el).addEventListener("click", clearAll);
    drawSheet();
  }
  function drawSheet() {
    if (!sheet) return;
    const drawn = new Set();
    for (const d of $$("[data-sheet]", sheet.el)) {
      const f = d.dataset.sheet;
      drawn.add(f);
      $("summary b", d).textContent = facetLabel(f);
      $("summary span", d).textContent = isOn(f) ? valueWords(f) : "";
      d.hidden = !offered(f) && !d.open;
      if (d.open) recount(f, d.lastElementChild);
    }
    // One type chosen brings filters of its own.
    const more = FACETS.filter((f) => offered(f) && !drawn.has(f));
    for (const f of more) {
      const d = document.createElement("details");
      d.dataset.sheet = f;
      mount(d, html`<summary><b>${facetLabel(f)}</b><span class="truncate muted"></span>${icon("chevronDown")}</summary><div></div>`);
      d.addEventListener("toggle", () => { if (d.open) drawChoices(f, d.lastElementChild); });
      const after = FACETS.slice(0, FACETS.indexOf(f)).reverse().map((x) => $(`[data-sheet="${x}"]`, sheet.el)).find(Boolean);
      after ? after.after(d) : $(".filter-sheet", sheet.el).prepend(d);
    }
    $("[data-sheet-clear]", sheet.el).disabled = !howMany();
    $("[data-sheet-done]", sheet.el).textContent = options.total == null ? "Done" : `Show ${countWords(options.total)}`;
  }

  // ------------------------------------------------------------------ state
  const countWords = (n) => `${n.toLocaleString()} ${n === 1 ? noun[0] : noun[1]}`;
  function query() {
    const q = { profile: profile.id, q: chosen.q || undefined, since: chosen.since || undefined, until: chosen.until || undefined };
    for (const f of FACETS) if (f !== "date") q[f] = chosen[f];
    return q;
  }
  let seq = 0;
  async function refresh() {
    const mine = ++seq;
    const got = await get("/api/record-filters", { ...query(), view });
    if (mine !== seq) return;
    options = got;
    $(".filters-count", el).textContent = countWords(got.total);
    drawButtons();
    if (open) recount(open.facet, open.el);
    drawSheet();
  }
  /** What's chosen, for the address: everything but the type, which each page writes its own way. */
  function search_() {
    const p = new URLSearchParams();
    if (chosen.q) p.set("q", chosen.q);
    for (const f of FACETS) if (f !== "date" && f !== "type") for (const v of chosen[f]) p.append(f, v);
    if (chosen.since) p.set("since", chosen.since);
    if (chosen.until) p.set("until", chosen.until);
    if (chosen.sort !== "newest") p.set("sort", chosen.sort);
    return p;
  }
  /** The counts again. If they can't be had, the ones there stay: the list itself says what went wrong. */
  const recountAll = () => refresh().catch(() => {});
  let left = false;       // the page has gone: something typed just before mustn't change the next one's address
  function changed() {
    if (left) return;
    drawButtons();
    drawSheet();
    recountAll();
    onChange();
  }
  function clearAll() {
    for (const f of FACETS) if (f !== "date") chosen[f] = [];
    chosen.since = chosen.until = "";
    for (const d of sheet ? $$("[data-sheet][open]", sheet.el) : []) d.open = false;
    changed();
  }

  // ------------------------------------------------------------------ controls
  for (const holder of $$("[data-facet]", el)) holder.firstElementChild.addEventListener("click", () => openFilter(holder.dataset.facet));
  $(".filters-all", el).addEventListener("click", openSheet);
  $(".filters-clear", el).addEventListener("click", () => { open?.close(); clearAll(); $(".filter:not([hidden]) button", el)?.focus({ preventScroll: true }); });
  $("[data-sort]", el)?.addEventListener("change", (e) => { chosen.sort = e.target.value; onChange(); });
  const searched = () => { if (chosen.q !== search.value.trim()) { chosen.q = search.value.trim(); changed(); } };
  const typed = debounce(searched, 220);
  search.addEventListener("change", searched);        // left just after the last letter
  search.addEventListener("input", () => { clearSearch.hidden = !search.value; typed(); });
  search.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && search.value) { e.stopPropagation(); clearSearch.click(); }
    if (e.key === "Enter") search.blur();       // puts a phone's keyboard away; the list is already there
  });
  clearSearch.addEventListener("click", () => { search.value = ""; typed(); drawButtons(); search.focus(); });
  drawButtons();

  // `ready` is the first answer, for the page to wait for. Without it the page still has its list and its search, and the choices
  // come with the next change. Unless this person's records are no longer theirs to see, or the server can't be reached: the page fails
  // with that, and says so.
  const ready = refresh().catch((err) => { if ([0, 403, 404].includes(err.status)) throw err; });
  return { ready, chosen, query, refresh: recountAll, clearAll, address: search_, active: () => Boolean(howMany() || chosen.q), close: () => { left = true; open?.close(); sheet?.close(); } };
}
