// The Journal: how the person feels, day by day. A quick daily check-in (mood, energy, stress) sits on top, the last
// 30 days of it beside it, and below everything logged: check-ins, symptoms, notes, doses and cycle tracking, whether
// logged here or in Apple Health on the iPhone, and the slices bookmarked in Scans. What devices measure or warn about (ECGs,
// heart notifications) is in Trends; workouts have their own page.

import { del, get, post, put } from "../api.js";
import { sayAddress, setToolbar } from "../app.js";
import { $, confirmDialog, debounce, emptyState, facts, fmtNum, html, icon, loadInto, loading, modal, mount, onAction, onReturn, plural, raw, sourceName, toast, isoDay, hold, busy, hasWords, markPressed, remount, searchField } from "../ui.js";
import { rangeHash, rangePhrase, rangePicker, rangeQuery, readRange, saveRange, wireRange } from "../range.js";

const RANGE_KEY = "syntropy-journal-range";
const PAGE = 200;
const STRIP_DAYS = 30;

export const CATEGORY_LABELS = { notes: "Notes", symptoms: "Symptoms", stateOfMind: "Check-ins & mood", medication: "Medication",
  cycle: "Cycle", scans: "Scans", other: "Other" };
const CATEGORY_ICONS = { notes: "note", symptoms: "stethoscope", stateOfMind: "sparkles", medication: "pill", cycle: "heart", scans: "bookmark",
  other: "list" };

// Symptom names and ids match Apple Health's, so entries logged here and on the iPhone line up.
const SYMPTOMS = [
  ["headache", "Headache"], ["fatigue", "Fatigue"], ["nausea", "Nausea"], ["fever", "Fever"], ["coughing", "Coughing"],
  ["sore_throat", "Sore Throat"], ["sinus_congestion", "Sinus Congestion"], ["runny_nose", "Runny Nose"], ["dizziness", "Dizziness"],
  ["generalized_body_ache", "Body and Muscle Ache"], ["lower_back_pain", "Lower Back Pain"], ["abdominal_cramps", "Abdominal Cramps"],
  ["bloating", "Bloating"], ["heartburn", "Heartburn"], ["diarrhea", "Diarrhea"], ["constipation", "Constipation"], ["vomiting", "Vomiting"],
  ["chills", "Chills"], ["shortness_of_breath", "Shortness of Breath"], ["chest_tightness_or_pain", "Chest Tightness or Pain"],
  ["rapid_pounding_or_fluttering_heartbeat", "Rapid, Pounding, or Fluttering Heartbeat"], ["wheezing", "Wheezing"], ["acne", "Acne"],
  ["hot_flashes", "Hot Flashes"], ["night_sweats", "Night Sweats"], ["memory_lapse", "Memory Lapse"], ["mood_changes", "Mood Changes"],
  ["sleep_changes", "Sleep Changes"], ["appetite_changes", "Appetite Changes"],
];
const SEVERITY = [[2, "Mild"], [3, "Moderate"], [4, "Severe"]];
// Mood uses Apple Health's State of Mind scale (-1 to 1), so check-ins and moods logged on the iPhone chart together.
const MOODS = [[-1, "Very unpleasant"], [-0.5, "Unpleasant"], [0, "Neutral"], [0.5, "Pleasant"], [1, "Very pleasant"]];
const ENERGY = [[1, "Drained"], [2, "Low"], [3, "Okay"], [4, "Good"], [5, "Energized"]];
const STRESS = [[1, "Calm"], [2, "A little"], [3, "Some"], [4, "High"], [5, "Very high"]];
const FLOW = [[2, "Light"], [3, "Medium"], [4, "Heavy"], [0, "Spotting"]];

// What can be logged. Each kind turns its form into an entry, and back again for editing.
const KINDS = [
  { id: "checkin", label: "Check-in", icon: "sparkles" },
  { id: "symptom", label: "Symptom", icon: "stethoscope" },
  { id: "note", label: "Note", icon: "note" },
  { id: "medication", label: "Medication", icon: "pill" },
  { id: "period", label: "Period", icon: "heart" },
  { id: "other", label: "Other", icon: "list" },
];

function kindOf(e) {
  if (e.category === "notes") return "note";
  if (e.category === "symptoms") return "symptom";
  if (e.category === "stateOfMind") return "checkin";
  if (e.category === "medication") return "medication";
  if (e.category === "cycle" && ["menstrual_flow", "intermenstrual_bleeding"].includes(e.event_type)) return "period";
  return "other";
}

/** 1-5 for a mood on the -1..1 scale (State of Mind values from the iPhone are continuous). */
const moodLevel = (v) => Math.max(1, Math.min(5, Math.round((Number(v) + 1) * 2) + 1));
export const moodLabel = (v) => MOODS[moodLevel(v) - 1][1];
const labelFor = (list, v) => list.find(([k]) => k === v)?.[1];

/** A face for each mood level, drawn to match the icon set. */
function face(level) {
  const mouth = ["M8 17c1.2-2 6.8-2 8 0", "M8.5 16.2c1.4-1 5.6-1 7 0", "M8.5 15.5h7", "M8.5 14.8c1.4 1 5.6 1 7 0", "M8 14c1.2 2.4 6.8 2.4 8 0"][level - 1];
  return raw(`<svg class="ic" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true">
    <circle cx="12" cy="12" r="10"/><path d="M9 9.5h.01M15 9.5h.01"/><path d="${mouth}"/></svg>`);
}

const pad = (n) => String(n).padStart(2, "0");
/** An ISO time as the value of a datetime-local field (local time). */
function localInput(iso) {
  const d = iso ? new Date(iso) : new Date();
  return `${isoDay(d)}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}
const dayKey = (iso) => isoDay(new Date(iso));
function dayLabel(iso) {
  const d = new Date(iso), today = new Date();
  const yesterday = new Date(); yesterday.setDate(today.getDate() - 1);
  if (dayKey(d) === dayKey(today)) return "Today";
  if (dayKey(d) === dayKey(yesterday)) return "Yesterday";
  return d.toLocaleDateString(undefined, { weekday: "long", month: "long", day: "numeric", year: d.getFullYear() === today.getFullYear() ? undefined : "numeric" });
}
const timeOf = (iso) => new Date(iso).toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" });

/** "Energy: Good" and "Stress: Calm" for a check-in. */
function checkinDetail(e) {
  const d = e.metadata || {};
  return [d.energy && `Energy: ${labelFor(ENERGY, d.energy)}`, d.stress && `Stress: ${labelFor(STRESS, d.stress)}`];
}

export async function render({ el, params, state, was }) {
  const profile = state.profile;
  let range = readRange(params, RANGE_KEY, "90");
  let category = CATEGORY_LABELS[params.get("category")] ? params.get("category") : "";
  let q = was?.q || "";
  let limit = was?.limit || PAGE;
  let res = null;
  let recent = null;       // the last 30 days of check-ins and moods, for today's card and the strips
  let left = false;

  const load = () => get("/api/biometrics/events", {
    profile: profile.id, view: "journal", ...rangeQuery(range), category: category || undefined, q: q || undefined, limit,
  });
  const loadRecent = async () => {
    // The page was left while a check-in was being saved, and opened again: whether there's one today is known after that.
    if (saving.has(draftKey)) without(await saving.get(draftKey));
    return get("/api/biometrics/events", { profile: profile.id, view: "journal", days: STRIP_DAYS, limit: 2000 });
  };
  // The slices bookmarked in Scans, in the same range, as entries that open the scan at that slice.
  const loadMarks = () => {
    const r = rangeQuery(range);
    const from = new Date();
    from.setDate(from.getDate() - Math.max(r.days, 1) + 1);
    return get("/api/scans/marks", { profile: profile.id, ...(r.days > 0 ? { start: dayKey(from) } : { start: r.start, end: r.end }) })
      .then(({ marks }) => marks.map((m) => ({ id: `mark:${m.id}`, mark: m, category: "scans", name: m.title, note: m.note,
        start_date: new Date(m.created_at * 1000).toISOString() })), () => []);
  };
  let marks = [], before = false;
  let seq = 0;

  const syncAddress = () => {
    const parts = [rangeHash(range), category ? `category=${category}` : ""].filter(Boolean);
    sayAddress(`#/journal${parts.length ? `?${parts.join("&")}` : ""}`);
  };

  // In the iPhone app, New entry is the title bar's +.
  const appNew = setToolbar(profile.access === "view" ? [] : [{ id: "new", title: "New Entry", symbol: "plus", run: () => openEntry(profile, null, reloadAll, [...(recent?.events || []), ...(res?.events || [])]) }]);
  mount(el, html`<div class="page-head"><div><h1>Journal</h1></div>
      ${appNew ? "" : html`<button class="btn btn-primary" data-action="new">${icon("plus")} New entry</button>`}</div>
    <div class="jr-top"><div class="card" id="jr-checkin">${loading(3)}</div><div class="card" id="jr-month">${loading(3)}</div></div>
    <div class="toolbar">
      <div id="jr-range"></div>
      ${searchField({ id: "jr-q", says: "Search the journal", value: q, look: "toolbar-search", more: "data-carries-over" })}
    </div>
    <div class="seg" id="jr-cats" role="group" aria-label="Show" style="margin-bottom:14px"></div>
    <div id="jr-body">${loading(3)}</div>`);

  // ------------------------------------------------------------------ today's check-in
  // What was picked or typed on the card and isn't saved yet, and only that: the rest is as today's check-in has it, whenever that's
  // here or changes. It's kept for this tab, for this person, so a session running out or a reload doesn't lose it.
  const keyFor = (d) => `syntropy-checkin-touched:${state.status?.account?.id}:${profile.id}:${d}`;
  let day = dayKey(new Date()), draftKey = keyFor(day);
  const kept = () => { try { return JSON.parse(sessionStorage.getItem(draftKey)) || {}; } catch { return {}; } };
  const keep = (what) => { try { if (Object.keys(what).length) sessionStorage.setItem(draftKey, JSON.stringify(what)); else sessionStorage.removeItem(draftKey); } catch { /* storage is off */ } };
  let touched = kept();
  /** Forgets what has been saved, but not what was changed again since. */
  const without = (sent) => {
    const rest = (what) => {
      const { on, ...since } = what, left_ = Object.fromEntries(Object.entries(since).filter(([k, v]) => v !== sent[k]));
      if (left_.note === undefined) return left_;
      return { ...left_, on: sent.note?.trim() ?? on };      // what was sent is what it was gone on with from
    };
    if (left) return keep(rest(kept()));         // another drawing of this page may have added to it
    touched = rest(touched);
    keep(touched);
  };
  const isTodays = (e) => e.event_type === "check_in" && e.manual && dayKey(e.start_date) === dayKey(new Date());
  const todays = () => recent?.events.find(isTodays);
  const onCard = () => { const saved = todays(); return { mood: null, energy: null, stress: null, note: "", ...(saved && asSaved(saved)), ...touched }; };

  /** Today's check-in as the server has it now: a phone may have made one, changed it or deleted it since this page was opened, and
   * what was touched here goes onto that. Not waited for longer than a moment: then it's as it was. */
  const asOfNow = async () => {
    const asked = get("/api/biometrics/events", { profile: profile.id, view: "journal", days: 2, limit: 500 }, { fresh: true }).catch(() => null);
    const now = await Promise.race([asked, new Promise((r) => { setTimeout(r, 1500); })]);
    if (now) recent.events = [...now.events.filter(isTodays), ...recent.events.filter((e) => !isTodays(e))];
  };

  const noteOf = (e) => (e?.note || "").trim();
  /** What's typed on the card goes under a note that was saved since, rather than in its place unseen. `was` is the one it was typed on (`touched.on`),
   * none if today's wasn't here yet. */
  const noteNow = (typed, was, now) => {
    if (!now || now === was || typed.startsWith(now)) return typed;
    if (was && now.endsWith(`\n${was}`)) return now.slice(0, -was.length) + typed;      // still there, under something newer: this is that part, changed
    const added = was && typed.startsWith(was) ? typed.slice(was.length).trim() : typed.trim();
    return added ? `${now}\n${added}` : now;
  };

  /** There's a mood, and something the saved check-in doesn't have. Not before it's known whether there is one, nor while one is being saved. */
  const canSave = () => {
    const saved = todays(), d = onCard();
    return Boolean(recent) && !saving.has(draftKey) && d.mood != null && !(saved && d.mood === saved.value && (d.energy || null) === (saved.metadata?.energy || null)
      && (d.stress || null) === (saved.metadata?.stress || null) && d.note.trim() === (saved.note || "").trim());
  };
  const drawSave = () => { const save = $('[data-action="save-checkin"]', el); if (save && !saving.has(draftKey)) save.disabled = !canSave(); };

  /** The last 30 days are here. */
  const cameIn = (now) => {
    recent = now;
    if (touched.note === undefined) return;
    const saved = noteOf(todays()), note = noteNow(touched.note, touched.on ?? saved, saved);
    delete touched.note;
    delete touched.on;
    if (note.trim() !== saved) Object.assign(touched, { note, on: saved });
    keep(touched);
  };

  let drawnOn = "";       // today's saved note as the card shows it: a phone's newer one may be known before it's drawn
  const drawCheckin = () => {
    const saved = todays(), d = onCard();
    drawnOn = noteOf(saved);
    const scale = (name, list, current) => html`<div class="jr-scale" role="radiogroup" aria-label="${name}">${list.map(([v, label]) => html`
      <button type="button" role="radio" class="${current === v ? "active" : ""}" aria-checked="${current === v}" data-action="pick" data-field="${name.toLowerCase()}" data-value="${v}">${label}</button>`)}</div>`;
    remount($("#jr-checkin", el), html`
      <div class="card-head"><h3>How are you feeling?</h3>
        <span class="small muted">${saved ? `Checked in at ${timeOf(saved.start_date)}` : "Today"}</span></div>
      <div class="card-body jr-checkin">
        <div class="jr-moods" role="radiogroup" aria-label="Mood">${MOODS.map(([v, label], i) => html`
          <button type="button" role="radio" class="jr-mood m${i + 1} ${d.mood === v ? "active" : ""}" aria-checked="${d.mood === v}"
            data-action="pick" data-field="mood" data-value="${v}">${face(i + 1)}<span>${label}</span></button>`)}</div>
        <div class="jr-scales">
          <div><div class="label">Energy</div>${scale("Energy", ENERGY, d.energy)}</div>
          <div><div class="label">Stress</div>${scale("Stress", STRESS, d.stress)}</div>
        </div>
        <textarea class="input" id="jr-quick-note" rows="2" maxlength="4000" placeholder="Anything on your mind? What helped, what didn't…">${d.note}</textarea>
        <div class="row between wrap" style="gap:10px">
          <div class="row wrap jr-quick" style="gap:6px">
            <button class="btn btn-sm btn-ghost" data-action="new" data-kind="symptom">${icon("stethoscope")} Symptom</button>
            <button class="btn btn-sm btn-ghost" data-action="new" data-kind="medication">${icon("pill")} Medication</button>
            <button class="btn btn-sm btn-ghost" data-action="new" data-kind="period">${icon("heart")} Period</button>
          </div>
          <button class="btn btn-primary" data-action="save-checkin" ${saving.has(draftKey) ? "disabled aria-busy=true" : canSave() ? "" : "disabled"}>${saved ? "Update check-in" : "Save check-in"}</button>
        </div>
      </div>`);
    const note = $("#jr-quick-note", el);
    if (note.value !== d.note) {
      const typing = document.activeElement === note, after = note.value.length - note.selectionEnd;
      note.value = d.note;
      if (typing) note.setSelectionRange(d.note.length - after, d.note.length - after);
    }
  };

  /** Left open past midnight, the card is today's: yesterday's check-in goes from it, and what was begun and not saved is today's now. */
  const newDay = () => {
    if (day === dayKey(new Date()) || saving.has(draftKey)) return;
    const begun = touched;
    keep({});
    day = dayKey(new Date());
    draftKey = keyFor(day);
    touched = { ...kept(), ...begun, ...(begun.note !== undefined && { on: "" }) };
    keep(touched);
    if (recent) { drawCheckin(); drawMonth(); }
    if (res) draw();
  };
  const tomorrow = () => { const now = new Date(); return new Date(now.getFullYear(), now.getMonth(), now.getDate() + 1, 0, 0, 1) - now; };
  let midnight = setTimeout(function next() { newDay(); midnight = setTimeout(next, tomorrow()); }, tomorrow());
  const unwatch = onReturn(newDay);       // the computer was asleep at midnight

  // ------------------------------------------------------------------ the last 30 days
  const drawMonth = () => {
    const days = [];
    for (let i = STRIP_DAYS - 1; i >= 0; i--) { const d = new Date(); d.setDate(d.getDate() - i); days.push(dayKey(d)); }
    const by = Object.fromEntries(days.map((k) => [k, { mood: [], energy: [], stress: [] }]));
    const symptoms = {};
    for (const e of recent.events) {
      const k = dayKey(e.start_date);
      if (!by[k]) continue;
      if (e.category === "stateOfMind" && e.value != null) by[k].mood.push(moodLevel(e.value));
      if (e.metadata?.energy) by[k].energy.push(e.metadata.energy);
      if (e.metadata?.stress) by[k].stress.push(e.metadata.stress);
      if (e.category === "symptoms") symptoms[e.name] = (symptoms[e.name] || 0) + 1;
    }
    const avg = (xs) => (xs.length ? xs.reduce((a, b) => a + b, 0) / xs.length : null);
    const all = (field) => days.flatMap((k) => by[k][field]);
    const strip = (field, labels, cls) => html`<div class="jr-strip-row"><span class="label">${field[0].toUpperCase() + field.slice(1)}</span>
      <div class="jr-strip ${cls}">${days.map((k) => {
        const v = avg(by[k][field]);
        const level = v == null ? 0 : Math.round(v);
        const when = new Date(`${k}T12:00`).toLocaleDateString(undefined, { month: "short", day: "numeric" });
        return html`<span class="lvl${level}" title="${when}: ${level ? labels[level - 1][1] : "nothing logged"}"></span>`;
      })}</div></div>`;
    const logged = days.filter((k) => by[k].mood.length || by[k].energy.length || by[k].stress.length).length;
    const top = Object.entries(symptoms).sort((a, b) => b[1] - a[1]).slice(0, 3);
    const moodAvg = avg(all("mood")), energyAvg = avg(all("energy")), stressAvg = avg(all("stress"));
    $("#jr-month", el).classList.toggle("jr-none", !logged && !top.length);
    mount($("#jr-month", el), html`
      <div class="card-head"><h3>Last 30 days</h3><span class="small muted">${logged ? plural(logged, "day") + " logged" : "Nothing logged yet"}</span></div>
      <div class="card-body stack" style="gap:10px">
        ${strip("mood", MOODS, "mood")}${strip("energy", ENERGY, "energy")}${strip("stress", STRESS, "stress")}
        ${logged ? html`<div class="jr-sum">
          <div><span>Average mood</span><b>${moodAvg == null ? "—" : MOODS[Math.round(moodAvg) - 1][1]}</b></div>
          <div><span>Average energy</span><b>${energyAvg == null ? "—" : ENERGY[Math.round(energyAvg) - 1][1]}</b></div>
          <div><span>Average stress</span><b>${stressAvg == null ? "—" : STRESS[Math.round(stressAvg) - 1][1]}</b></div>
        </div>` : ""}
        ${top.length ? html`<div class="small muted">Most logged symptoms: ${top.map(([n, c]) => `${n} (${c})`).join(", ")}</div>` : ""}
      </div>`);
  };

  // ------------------------------------------------------------------ everything logged
  const drawControls = () => mount($("#jr-range", el), rangePicker(range));

  const draw = () => {
    const cats = {};
    for (const row of res.summary) cats[row.category] = (cats[row.category] || 0) + row.count;
    const found = marks.filter((m) => hasWords(`${m.name} ${m.note || ""}`, q));
    if (found.length) cats.scans = found.length;
    $("#jr-cats", el).hidden = !Object.keys(cats).length && !category;
    mount($("#jr-cats", el), html`
      <button class="${category ? "" : "active"}" aria-pressed="${!category}" data-action="cat" data-cat="">All</button>
      ${Object.entries(cats).sort((a, b) => b[1] - a[1]).map(([c, n]) => html`<button class="${c === category ? "active" : ""}" aria-pressed="${c === category}" data-action="cat" data-cat="${c}">
        ${CATEGORY_LABELS[c] || c} <span class="n">${fmtNum(n, 0)}</span></button>`)}
      ${category && !cats[category] ? html`<button class="active" aria-pressed="true" data-action="cat" data-cat="${category}">${CATEGORY_LABELS[category]} <span class="n">0</span></button>` : ""}`);

    // Marks go in by time. When the list is cut short, only those within what's shown, so none sits out of order.
    const oldest = res.events.length >= limit ? res.events.at(-1)?.start_date : null;
    const events = [...(category === "scans" ? [] : res.events),
      ...(!category || category === "scans" ? found.filter((m) => !oldest || m.start_date >= oldest) : [])]
      .sort((a, b) => (a.start_date < b.start_date ? 1 : a.start_date > b.start_date ? -1 : 0));
    const days = [];
    for (const e of events) {
      const k = dayKey(e.start_date);
      if (days.at(-1)?.key !== k) days.push({ key: k, label: dayLabel(e.start_date), items: [] });
      days.at(-1).items.push(e);
    }
    const filtered = category || q;
    mount($("#jr-body", el), events.length ? html`<div class="card">${days.map((d) => html`
        <div class="list-head"><b>${d.label}</b><span>${plural(d.items.length, "entry", "entries")}</span></div>
        <div class="list">${d.items.map(entryRow)}</div>`)}
        ${events.length >= limit ? html`<div class="card-body row between small muted"><span>Showing the latest ${fmtNum(events.length, 0)}</span>
          <button class="btn btn-sm" data-action="more">Show more</button></div>` : ""}
      </div>`
      : html`<div class="card">${filtered
        ? emptyState("Nothing matches", `No entries ${rangePhrase(range) ? `${rangePhrase(range)} ` : ""}match these filters.`, html`<button class="btn" data-action="clear-all">Clear filters</button>`)
        : before ? emptyState("Nothing in this range", "Try a longer range.")
          : emptyState("Nothing logged yet", html`<span data-to-change>Check in above, or add a symptom, a dose or a note.</span>`)}</div>`);
  };

  drawControls();
  drawCheckin();       // it can be filled in at once: what's here comes in around it
  // Marks don't come from the journal's own list: "Scans" picked, only its counts are wanted, for the other chips.
  const loadList = () => (category === "scans"
    ? get("/api/biometrics/events", { profile: profile.id, view: "journal", ...rangeQuery(range), limit: 1 }).then((r) => ({ ...r, events: [] }))
    : load()).then(async (r) => {
    // Nothing in this range: whether that's all there is.
    before = !r.events.length && !r.summary.length && range.preset !== "0"
      && (await get("/api/biometrics/events", { profile: profile.id, view: "journal", days: 0, limit: 1 })).events.length > 0;
    return r;
  });
  // The title bar's button can add something before the page is drawn.
  async function reload() {
    syncAddress();
    const n = ++seq;
    return loadInto($("#jr-body", el), async () => {
      const [next, marked] = await Promise.all([loadList(), loadMarks()]);
      if (n !== seq) return;   // a newer choice is already loading
      res = next;
      marks = marked;
      draw();
    });
  }
  /** After something was saved. A check-in that's begun and not saved stays as it is. */
  async function reloadAll() {
    const cards = async () => {
      cameIn(await loadRecent());
      drawCheckin(); drawMonth();
    };
    await Promise.all([reload(), cards().catch((err) => { if (recent) toast(err.message, "bad"); })]);
  }
  const onRange = wireRange(el, () => range, (r, dated) => { range = r; limit = PAGE; saveRange(range, RANGE_KEY); if (!dated) drawControls(); return reload(); });
  const box = $("#jr-q", el);
  const search = () => { if (q !== box.value.trim()) { q = box.value.trim(); limit = PAGE; reload(); } };
  box.addEventListener("input", debounce(search, 250));
  box.addEventListener("change", search);        // left just after the last letter
  el.addEventListener("input", (e) => { if (e.target.id === "jr-quick-note") { if (touched.note === undefined) touched.on = drawnOn; touched.note = e.target.value; keep(touched); drawSave(); } });
  const byId = (id) => res?.events.find((e) => e.id === id);

  const off = onAction(el, {
    range: onRange,
    cat: ({ cat }, btn) => { category = cat; limit = PAGE; markPressed(btn); return reload(); },
    "clear-all": () => { category = q = box.value = ""; limit = PAGE; box.dispatchEvent(new Event("input", { bubbles: true })); return reload(); },
    more: () => { limit += PAGE; return reload(); },
    new: ({ kind }) => openEntry(profile, null, reloadAll, [...(recent?.events || []), ...(res?.events || [])], kind),
    entry: ({ id }) => { const e = byId(id); if (e) (e.manual ? openEntry(profile, e, reloadAll, res.events) : openDeviceEntry(e)); },
    pick: ({ field, value }, btn) => {
      touched[field] = Number(value);
      keep(touched);
      // Only what changed: drawing the card again would snap the choice into place rather than easing it.
      for (const b of btn.closest("[role=radiogroup]").querySelectorAll("[role=radio]")) {
        b.classList.toggle("active", b === btn);
        b.setAttribute("aria-checked", String(b === btn));
        b.tabIndex = b === btn ? 0 : -1;
      }
      drawSave();
    },
    "save-checkin": async (_, btn) => {
      if (!canSave()) return;
      const shown = onCard(), sent = { ...touched }, key = draftKey;
      const letGo = hold(btn);
      const was = sent.on ?? noteOf(todays());
      let saved, note = sent.note;
      const answer = (async () => {
        await asOfNow();
        saved = todays();
        if (saved && note !== undefined) note = noteNow(note, was, noteOf(saved));
        const body = checkinEntry({ ...(saved ? { ...asSaved(saved), ...sent, ...(note !== undefined && { note }) } : shown), start: saved ? saved.start_date : new Date().toISOString() });
        return saved ? put(`/api/journal/${saved.id}?profile=${encodeURIComponent(profile.id)}`, body) : post("/api/journal", body, { profile: profile.id });
      })();
      saving.set(key, answer.then(() => sent, () => ({})));
      let entry;
      try { entry = await answer; } catch (err) { saving.delete(key); letGo(); drawSave(); toast(err.message, "bad"); return; }
      saving.delete(key);
      // It's today's check-in from now on, also while the entries are read again and if that fails: another press changes this one.
      recent.events = [entry, ...recent.events.filter((e) => e.id !== entry.id)];
      without(sent);
      // Typed on while it was being saved: that goes on from the note as it was saved.
      if (!left && touched.note !== undefined) {
        const goesOn = sent.note !== undefined && touched.note.startsWith(sent.note);
        touched.note = goesOn ? note + touched.note.slice(sent.note.length) : noteNow(touched.note, touched.on ?? was, noteOf(entry));
        touched.on = noteOf(entry);
        keep(touched);
      }
      toast(saved ? "Check-in updated" : "Checked in", "good");
      if (left) return;
      letGo();
      drawCheckin();
      await reloadAll();
    },
  });
  const n = ++seq;
  let first;
  try { first = await Promise.all([loadList(), loadRecent(), loadMarks()]); } catch (err) { clearTimeout(midnight); unwatch(); off(); throw err; }
  if (!recent) cameIn(first[1]);
  drawCheckin();
  drawMonth();
  if (n === seq) { [res, , marks] = first; draw(); }         // else another period or kind was chosen meanwhile
  return Object.assign(() => { left = true; clearTimeout(midnight); unwatch(); off(); }, { place: () => ({ limit, q }) });
}

// The check-in being saved right now, by whose and which day it is: what of it was changed here, once it's saved. For the page being
// left and opened again meanwhile: it isn't saved a second time.
const saving = new Map();

/** What a saved check-in says, as the card has it. */
const asSaved = (e) => ({ mood: e.value, energy: e.metadata?.energy, stress: e.metadata?.stress, note: e.note || "" });

/** The entry saved for a check-in. */
function checkinEntry({ mood, energy, stress, note, start }) {
  return { event_type: "check_in", category: "stateOfMind", name: "Check-in", start, value: mood,
    value_label: moodLabel(mood), note: (note || "").trim() || null,
    details: { energy: energy || null, stress: stress || null } };
}

function entryRow(e) {
  if (e.mark) return markRow(e);
  const detail = e.event_type === "check_in" ? checkinDetail(e) : [];
  const level = e.category === "stateOfMind" && e.value != null ? moodLevel(e.value) : 0;
  return html`<button class="list-item clickable jr-row" data-action="entry" data-id="${e.id}">
    <span class="ev-icon jr-icon ${e.category} ${level ? `m${level}` : ""}">${level ? face(level) : icon(CATEGORY_ICONS[e.category] || "list")}</span>
    <div class="grow" style="min-width:0">
      <div class="title">${e.name === "State of Mind" ? "Mood" : e.name}</div>
      ${facts(e.category === "stateOfMind" && e.value != null ? moodLabel(e.value) : e.value_label, ...detail)}
      ${e.note ? html`<div class="jr-note">${e.note}</div>` : ""}
      ${facts(timeOf(e.start_date), e.manual ? "Logged here" : sourceName(e.source_name) || "Device")}
    </div>
    <span class="small muted hide-narrow">${CATEGORY_LABELS[e.category] || e.category}</span>
  </button>`;
}

/** A slice bookmarked in Scans: opens the scan at that slice. */
function markRow(e) {
  const m = e.mark;
  return html`<a class="list-item clickable jr-row" href="#/scans/${encodeURIComponent(m.study_id)}?mark=${encodeURIComponent(m.id)}">
    <span class="ev-icon jr-icon scans">${icon("bookmark")}</span>
    <div class="grow" style="min-width:0">
      <div class="title">${m.title}</div>
      ${m.note ? html`<div class="jr-note">${m.note}</div>` : ""}
      ${facts(timeOf(e.start_date), `Bookmarked ${m.plane ? "slice" : "image"} ${m.position + 1}`)}
    </div>
    <span class="small muted hide-narrow">Scans</span>
  </a>`;
}

/** What a device sent, with its details (State of Mind labels and so on). Read only. */
function openDeviceEntry(e) {
  const meta = Object.entries(e.metadata || {}).filter(([, v]) => v !== "" && v != null);
  modal({ title: e.name === "State of Mind" ? "Mood" : e.name, drawer: false, body: html`<div class="stack">
    <div class="grid grid-2">
      <div><div class="small muted">When</div><b>${new Date(e.start_date).toLocaleString()}</b></div>
      ${e.end_date && e.end_date !== e.start_date ? html`<div><div class="small muted">Until</div><b>${new Date(e.end_date).toLocaleString()}</b></div>` : ""}
      ${e.value_label || (e.category === "stateOfMind" && e.value != null) ? html`<div><div class="small muted">Value</div>
        <b>${e.category === "stateOfMind" && e.value != null ? moodLabel(e.value) : e.value_label}</b></div>` : ""}
      <div><div class="small muted">Type</div><b>${CATEGORY_LABELS[e.category] || e.category}</b></div>
      <div><div class="small muted">Source</div><b>${sourceName(e.source_name) || "Device"}</b></div>
    </div>
    ${meta.length ? html`<dl class="kv">${meta.map(([k, v]) => html`<dt>${k.replace(/_/g, " ")}</dt><dd>${Array.isArray(v) ? v.join(", ") : String(v)}</dd>`)}</dl>` : ""}
    <p class="hint">Sent by ${sourceName(e.source_name) || "a device"}. Change it there (for Apple Health, in the Health app); entries you log here can be edited.</p>
  </div>` });
}

// The person's current medications from their health records, offered as one-tap choices when logging a dose.
async function medicationChips(profile, form, recentNames) {
  const summary = await get("/api/summary", { profile: profile.id }).catch(() => null);      // cached briefly by api.js
  // Those that may be out of date too: an order with no recent renewal can still be what someone takes every morning.
  const activeMeds = { list: [...(summary?.active_medications || []), ...(summary?.medications_to_check || [])].map((m) => ({ name: m.title, dose: doseOf(m.title) })) };
  const box = form.querySelector("#jr-med-chips");
  if (!box) return;
  const seen = new Set(activeMeds.list.map((m) => m.name.toLowerCase()));
  const items = [...activeMeds.list, ...recentNames.filter((n) => !seen.has(n.toLowerCase())).map((n) => ({ name: n }))].slice(0, 8);
  mount(box, items.length ? html`${activeMeds.list.length ? html`<span class="tiny faint">Your medications:</span>` : ""}${items.map((m) =>
    html`<button type="button" class="btn btn-sm" aria-pressed="false" data-med="${m.name}" data-dose="${m.dose || ""}">${m.name}</button>`)}` : "");
  box.onclick = (e) => {
    const b = e.target.closest("[data-med]");
    if (!b) return;
    form.querySelector("[name=med]").value = b.dataset.med;
    const dose = form.querySelector("[name=dose]");
    if (b.dataset.dose && !dose.value) dose.value = b.dataset.dose;
    box.querySelectorAll("[data-med]").forEach((c) => c.setAttribute("aria-pressed", String(c === b)));
  };
}
/** "Lisinopril 10 MG Oral Tablet" → "10 mg". */
function doseOf(title) {
  const m = /(\d+(?:\.\d+)?)\s*(MG|MCG|G|ML|UNT|IU|%)\b/i.exec(title || "");
  return m ? `${m[1]} ${m[2].toLowerCase()}` : "";
}

/** The form for a new entry, or for changing one logged here. */
function openEntry(profile, existing, onSaved, recent, startKind) {
  let kind = existing ? kindOf(existing) : (startKind || "checkin");
  const medNames = [...new Set(recent.filter((e) => e.category === "medication").map((e) => e.name))];
  const m = modal({
    title: existing ? "Edit entry" : "New entry",
    dirty: true,
    body: html`<form id="jr-form" class="jr-form"></form>`,
    footer: html`${existing ? html`<button class="btn btn-ghost btn-danger" data-delete style="margin-right:auto">${icon("trash")} Delete</button>` : ""}
      <button class="btn" data-cancel type="button">Cancel</button><button class="btn btn-primary" data-save>${existing ? "Save" : "Add to journal"}</button>`,
  });
  const form = m.el.querySelector("#jr-form");
  const v = existing || {};

  const choice = (name, options, current) => html`<div class="seg seg-wrap" role="radiogroup">${options.map(([val, label]) => html`
    <label class="${String(val) === String(current) ? "active" : ""}"><input type="radio" name="${name}" value="${val}" ${String(val) === String(current) ? "checked" : ""}>${label}</label>`)}</div>`;

  const fields = () => {
    if (kind === "checkin") {
      const mood = v.value != null ? MOODS[moodLevel(v.value) - 1][0] : 0;
      return html`<div class="field"><span class="label">Mood</span>${choice("mood", MOODS, mood)}</div>
        <div class="field"><span class="label">Energy <span class="faint">(optional)</span></span>${choice("energy", ENERGY, v.metadata?.energy ?? "")}</div>
        <div class="field"><span class="label">Stress <span class="faint">(optional)</span></span>${choice("stress", STRESS, v.metadata?.stress ?? "")}</div>`;
    }
    if (kind === "symptom") {
      const known = SYMPTOMS.some(([id]) => id === v.event_type);
      return html`<div class="field"><label class="label" for="jr-symptom">Symptom</label>
          <select class="input" id="jr-symptom" name="symptom">${SYMPTOMS.map(([id, label]) => html`<option value="${id}" ${id === (v.event_type || "headache") ? "selected" : ""}>${label}</option>`)}
            <option value="custom" ${existing && !known ? "selected" : ""}>Something else…</option></select></div>
        <div class="field" id="jr-custom-wrap" ${existing && !known ? "" : "hidden"}><label class="label" for="jr-custom">What is it?</label>
          <input class="input" id="jr-custom" name="custom" maxlength="120" value="${existing && !known ? v.name : ""}" placeholder="e.g. Itchy eyes"></div>
        <div class="field"><span class="label">How bad</span>${choice("severity", SEVERITY, v.value ?? 2)}</div>`;
    }
    if (kind === "medication") {
      return html`<div class="field"><label class="label" for="jr-med">Medication</label>
          <input class="input" id="jr-med" name="med" required maxlength="120" list="jr-meds" value="${v.name || ""}" placeholder="e.g. Ibuprofen">
          <datalist id="jr-meds">${medNames.map((n) => html`<option value="${n}"></option>`)}</datalist>
          <div class="jr-meds" id="jr-med-chips"></div></div>
        <div class="field"><label class="label" for="jr-dose">Dose <span class="faint">(optional)</span></label>
          <input class="input" id="jr-dose" name="dose" maxlength="200" value="${v.value_label || ""}" placeholder="e.g. 200 mg"></div>`;
    }
    if (kind === "period") {
      const current = v.event_type === "intermenstrual_bleeding" ? 0 : (v.value ?? 3);
      return html`<div class="field"><span class="label">Flow</span>${choice("flow", FLOW, current)}</div>`;
    }
    if (kind === "other") {
      return html`<div class="field"><label class="label" for="jr-name">What happened?</label>
          <input class="input" id="jr-name" name="name" required maxlength="120" value="${v.name || ""}" placeholder="e.g. Coffee, Sauna, Allergy shot"></div>
        <div class="field"><label class="label" for="jr-detail">Detail <span class="faint">(optional)</span></label>
          <input class="input" id="jr-detail" name="detail" maxlength="200" value="${v.value_label || ""}" placeholder="e.g. 2 cups"></div>`;
    }
    return "";
  };

  const drawFields = () => {
    const box = form.querySelector(".jr-fields");
    const noteValue = form.querySelector("[name=note]")?.value ?? v.note ?? "";
    const whenValue = form.querySelector("[name=when]")?.value ?? localInput(v.start_date);
    mount(box, html`
      ${fields()}
      <div class="field"><label class="label" for="jr-when">When</label>
        <input class="input" id="jr-when" name="when" type="datetime-local" required value="${whenValue}" max="${localInput()}"></div>
      <div class="field jr-note-field"><label class="label" for="jr-note">${kind === "note" ? "Note" : html`Note <span class="faint">(optional)</span>`}</label>
        <textarea class="input" id="jr-note" name="note" rows="2" maxlength="4000" ${kind === "note" ? "required" : ""}
          placeholder="${kind === "note" ? "What's on your mind? How you slept, what you ate, anything worth remembering…" : "Anything that helps later: triggers, what helped, context"}">${noteValue}</textarea></div>`);
    if (kind === "medication" && !existing) medicationChips(profile, form, medNames);
  };
  mount(form, html`
    ${existing ? "" : html`<div class="jr-kinds" role="tablist">${KINDS.map((k) => html`
      <button type="button" role="tab" class="jr-kind ${k.id === kind ? "active" : ""}" data-kind="${k.id}" aria-selected="${k.id === kind}">${icon(k.icon)}<span>${k.label}</span></button>`)}</div>`}
    <div class="jr-fields"></div>`);
  // Every kind gets the room the largest one needs, so moving between them doesn't change the dialog's size. The note takes up what's spare.
  if (!existing) {
    const chosen = kind;
    let tallest = 0;
    for (const k of KINDS) {
      kind = k.id;
      drawFields();
      tallest = Math.max(tallest, form.scrollHeight);
    }
    kind = chosen;
    form.style.minHeight = `${tallest}px`;
  }
  drawFields();

  // Where typing starts for each kind. On a touch screen nothing opens the keyboard until it's asked for.
  const FIRST_FIELD = { symptom: "#jr-symptom", note: "#jr-note", medication: "#jr-med", other: "#jr-name" };
  const startTyping = () => { if (FIRST_FIELD[kind] && window.matchMedia("(hover: hover)").matches) form.querySelector(FIRST_FIELD[kind])?.focus(); };
  form.addEventListener("click", (e) => {
    const k = e.target.closest("[data-kind]");
    if (!k || k.dataset.kind === kind) return;
    kind = k.dataset.kind;
    form.querySelectorAll("[data-kind]").forEach((b) => {
      b.classList.toggle("active", b === k);
      b.setAttribute("aria-selected", String(b === k));
    });
    drawFields();
    startTyping();
  });
  form.addEventListener("change", (e) => {
    if (e.target.name === "symptom") form.querySelector("#jr-custom-wrap").hidden = e.target.value !== "custom";
    if (e.target.type === "radio") {
      for (const l of e.target.closest(".seg").querySelectorAll("label")) l.classList.toggle("active", l.contains(e.target));
    }
  });

  const entry = () => {
    const f = new FormData(form);
    const when = f.get("when");
    if (!when) throw new Error("Choose when it happened.");
    const note = (f.get("note") || "").trim();
    const start = new Date(when).toISOString();
    const base = { start, note: note || null, value: null, value_label: null };
    const pick = (list, key) => list.find(([val]) => String(val) === String(f.get(key))) || list[0];
    if (kind === "checkin") {
      return checkinEntry({ mood: pick(MOODS, "mood")[0], energy: Number(f.get("energy")) || null,
        stress: Number(f.get("stress")) || null, note, start });
    }
    if (kind === "note") {
      if (!note) throw new Error("Write a note first.");
      return { ...base, event_type: "note", category: "notes", name: "Note" };
    }
    if (kind === "symptom") {
      const [val, label] = pick(SEVERITY, "severity");
      if (f.get("symptom") === "custom") {
        const name = (f.get("custom") || "").trim();
        if (!name) throw new Error("Name the symptom.");
        return { ...base, event_type: "symptom_other", category: "symptoms", name, value: val, value_label: label };
      }
      const [id, name] = SYMPTOMS.find(([s]) => s === f.get("symptom")) || SYMPTOMS[0];
      return { ...base, event_type: id, category: "symptoms", name, value: val, value_label: label };
    }
    if (kind === "medication") {
      const name = (f.get("med") || "").trim();
      if (!name) throw new Error("Name the medication.");
      return { ...base, event_type: "medication", category: "medication", name, value_label: (f.get("dose") || "").trim() || null };
    }
    if (kind === "period") {
      const [val, label] = pick(FLOW, "flow");
      return val === 0 ? { ...base, event_type: "intermenstrual_bleeding", category: "cycle", name: "Spotting", value_label: label }
        : { ...base, event_type: "menstrual_flow", category: "cycle", name: "Menstrual Flow", value: val, value_label: label };
    }
    const name = (f.get("name") || "").trim();
    if (!name) throw new Error("Say what happened.");
    return { ...base, event_type: "custom", category: "other", name, value_label: (f.get("detail") || "").trim() || null };
  };

  const save = async () => {
    if (!form.reportValidity()) return;
    let body;
    try { body = entry(); } catch (err) { return toast(err.message, "bad"); }
    const btn = m.el.querySelector("[data-save]");
    const letGo = hold(btn);
    try {
      if (existing) await put(`/api/journal/${existing.id}?profile=${encodeURIComponent(profile.id)}`, body);
      else await post("/api/journal", body, { profile: profile.id });
      m.close();
      toast(existing ? "Entry saved" : "Added to your journal", "good");
      onSaved();
    } catch (err) { letGo(); toast(err.message, "bad"); }
  };
  form.addEventListener("submit", (e) => { e.preventDefault(); save(); });
  m.el.querySelector("[data-save]").addEventListener("click", save);
  m.el.querySelector("[data-cancel]").addEventListener("click", () => m.close());
  m.el.querySelector("[data-delete]")?.addEventListener("click", async (e) => {
    const btn = e.currentTarget;
    if (!(await confirmDialog("Delete this entry?", "This can't be undone.", { confirmLabel: "Delete", danger: true }))) return;
    try {
      await busy(btn, () => del(`/api/journal/${existing.id}`, { profile: profile.id }));
      m.close();
      toast("Entry deleted");
      onSaved();
    } catch (err) { toast(err.message, "bad"); }
  });
  setTimeout(startTyping, 30);
}
