// Everyone this account looks after, on one page: what's new, what's out of range, and how their sources are.
import { get } from "../api.js";
import { setProfile } from "../app.js";
import { $, fmtDate, html, icon, loading, mount, plural } from "../ui.js";

function facts(p) {
  const arrived = p.new_records == null ? "New records are counted from today" : p.new_records ? `${plural(p.new_records, "new record")} since ${fmtDate(p.new_since)}` : `Nothing new since ${fmtDate(p.new_since)}`;
  const bits = [arrived, p.flagged_labs ? `${plural(p.flagged_labs, "recent result")} out of range` : null,
    plural(p.sources, "source")];
  const wrong = [p.sources_need_signing_in ? `${p.sources_need_signing_in} ${p.sources_need_signing_in === 1 ? "needs" : "need"} signing in again` : null,
    p.sources_failed ? `${p.sources_failed} failed to update` : null, p.sources_not_synced_lately ? `${p.sources_not_synced_lately} not updated lately` : null];
  return [...bits.filter(Boolean).map((b) => html`<span>${b}</span>`), ...wrong.filter(Boolean).map((b) => html`<span class="warn-text">${b}</span>`)];
}

export async function render({ el }) {
  mount(el, loading(3));
  const { people } = await get("/api/profiles/at-a-glance", undefined, { fresh: true });
  mount(el, html`
    <div class="page-head"><h1>Your people</h1></div>
    <div class="set-list" id="people-list">${people.map((p) => html`
      <button type="button" class="people-glance" data-person="${p.id}">
        <span class="grow"><b>${p.name}</b><span class="set-hint facts">${facts(p)}</span></span>${icon("chevronRight")}</button>`)}</div>`);
  $("#people-list", el).addEventListener("click", (e) => {
    const b = e.target.closest("[data-person]");
    if (!b) return;
    setProfile(b.dataset.person);
    location.hash = "#/overview";
  });
}
