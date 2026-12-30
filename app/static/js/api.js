// Thin fetch wrapper: JSON in/out, CSRF header, uniform errors.
import { SIGNED_OUT } from "./ui.js";

export class ApiError extends Error {
  constructor(status, message, body) { super(message); this.status = status; this.body = body; }
}

/** What to say when the request never reached the server (it's off, asleep or on another network, or we're offline). */
export function unreachableMessage() {
  return navigator.onLine === false
    ? "You're offline. Reconnect to your network, then try again."
    : "Can't reach Syntropy Health. Check that the computer it runs on is on and connected, then try again.";
}

/** Whether the server answers at all. For what fails without saying why: a picture, or a script loaded when it's needed. Asked again
 * each second until it does: a browser keeps up to six connections, and once a phone has changed networks they may all be dead. */
export async function reachable(within = 5000) {
  const stop = new AbortController();
  const ends = setTimeout(() => stop.abort(), within);
  const ask = () => fetch("/health", { cache: "no-store", signal: stop.signal });
  let more = null;
  const others = new Promise((found) => { more = setInterval(() => ask().then(found, () => {}), 1000); });
  try { await Promise.race([ask(), others]); return true; } catch { return false; } finally { clearTimeout(ends); clearInterval(more); stop.abort(); }
}

/** Calls `fn` once the server answers again. Asks now and then, only while the page is being looked at, and at once when it comes
 * back into view or onto a network. Returns what stops it. */
export function whenBack(fn, every = 5000) {
  let timer = null, asking = false, over = false;
  const stop = () => {
    over = true;
    clearTimeout(timer);
    document.removeEventListener("visibilitychange", ask);
    window.removeEventListener("online", ask);
  };
  async function ask() {
    if (over || asking || document.hidden) return;
    clearTimeout(timer);
    asking = true;
    const back = await reachable();
    asking = false;
    if (over) return;
    if (back) { stop(); fn(); } else timer = setTimeout(ask, every);
  }
  timer = setTimeout(ask, every);
  document.addEventListener("visibilitychange", ask);
  window.addEventListener("online", ask);
  return stop;
}

// Every read ends. A browser waits a minute or more on a connection that has gone silent (the computer with the server fell asleep,
// the phone went from Wi-Fi to mobile data), and the page behind it never comes. So a read still waiting after CHECK_AFTER_MS has
// the server asked whether it's there:
// - No: it starts again, once, on a new connection (all six a browser opens may be silent). If that doesn't answer either, the
//   server can't be reached, and the page says so.
// - Yes: it's slow, or only this connection is silent. A second request goes alongside, and the first to answer counts. A slow
//   server gets SLOW_MS.
// One that breaks at once, as connections do that were open when a phone went to sleep, also starts again once.
const CHECK_AFTER_MS = 5000, CHECK_MS = 4000, SECOND_TRY_MS = 8000, SLOW_MS = 60000, BREATH_MS = 300;
let checking = null;        // one question, however many are waiting
const serverThere = () => (checking ??= reachable(CHECK_MS).finally(() => { checking = null; }));

const SILENT = new TypeError("The server didn't answer in time"), GONE = new TypeError("The server went away while saving");
const GONE_AFTER = 2;       // times in a row without an answer at all: about twenty seconds
export const UPLOAD_GONE_AFTER = 5;     // an upload may take all the connection there is, and leave none for asking
/** The first of `tries` to succeed; SILENT is thrown after `ms`. When all have failed, what the first failed with is. */
function within(ms, ...tries) {
  let timer;
  const late = new Promise((_, fail) => { timer = setTimeout(() => fail(SILENT), ms); });
  return Promise.race([Promise.any(tries).catch((err) => { throw err.errors[0]; }), late]).finally(() => clearTimeout(timer));
}

let slowNow = 0;
function slowReads(by) {
  slowNow += by;
  listeners.slow.forEach((fn) => fn(slowNow > 0));
}
/** `fn(true)` each time a read has taken so long that it's worth saying, though the server is there, and `fn(false)` once none does. */
export function onSlow(fn) { listeners.slow.push(fn); }

/** `make(signal, begun)` is one try at a read, which says with `begun` that its answer is on its way. Resolves with what it does, or
 * throws what fetch would when there's no reaching the server. */
async function patient(make) {
  const stops = [];
  let coming = false;
  const start = () => {
    const stop = new AbortController();
    stops.push(stop);
    const done = make(stop.signal, () => { coming = true; });
    done.catch(() => {});       // one that's given up on has nobody waiting for it
    return done;
  };
  const first = start();
  try {
    try { return await within(CHECK_AFTER_MS, first); } catch (err) {
      if (err !== SILENT) {
        await new Promise((done) => { setTimeout(done, BREATH_MS); });
        return await within(CHECK_AFTER_MS + SECOND_TRY_MS, start());
      }
    }
    const there = await Promise.race([serverThere(), first.then((got) => [got], () => true)]);
    if (Array.isArray(there)) return there[0];
    if (there) {
      slowReads(1);
      return await (coming ? within(SLOW_MS, first) : within(SLOW_MS, first, start())).finally(() => slowReads(-1));
    }
    stops[0].abort();
    return await within(SECOND_TRY_MS, start());
  } finally {
    for (const stop of stops) stop.abort();     // what has answered has nothing left to stop
  }
}

/** `doing`, which is asked once and may take as long as it takes while the server is there. A browser waits a minute or more on a
 * connection that has gone silent, and what's waiting for it stays busy. `stop` ends it when the server hasn't answered `misses` times. */
export async function whileThere(doing, stop, misses = GONE_AFTER) {
  doing.catch(() => {});
  for (let gone = 0; ;) {
    try { return await within(CHECK_AFTER_MS, doing); } catch (err) { if (err !== SILENT) throw err; }
    gone = await Promise.race([serverThere(), doing.then(() => true, () => true)]) ? 0 : gone + 1;
    if (gone === misses) { stop(); throw GONE; }
  }
}

/** Sends `body` and gives each line of the answer, which is one JSON object, to `each` as it comes. `look(response)` is asked first, and
 * false ends it there. What fetch throws when there's no reaching the server is thrown here too. */
export async function streamed(path, body, each, { signal, look }) {
  const stop = new AbortController(), end = () => stop.abort();
  signal.addEventListener("abort", end);
  try {
    const res = await whileThere(fetch(path, { method: "POST", credentials: "same-origin", signal: stop.signal,
      headers: { "Content-Type": "application/json", "X-Requested-With": "syntropy" }, body: JSON.stringify(body) }), end);
    if (res.status === 401) signedOut();
    if (look?.(res) === false) return;
    if (!res.ok) throw new Error(await refusal(res));
    const reader = res.body.getReader(), decoder = new TextDecoder();
    for (let text = ""; ;) {
      const { value, done } = await whileThere(reader.read(), end);
      if (done) return;
      const lines = (text + decoder.decode(value, { stream: true })).split("\n");
      text = lines.pop();
      for (const line of lines) if (line.trim()) each(JSON.parse(line));
    }
  } finally { signal.removeEventListener("abort", end); }
}

const refusal = async (res) => {
  const { detail } = await res.json().catch(() => ({}));
  return (Array.isArray(detail) ? detail.map((d) => String(d.msg || "").replace(/^Value error, /, "")).join("; ") : detail) || `Request failed (${res.status})`;
};

/** A page's code, which the browser fetches by itself: it can't be asked for again while it waits, but the page can say so. */
export async function codeArrives(loading) {
  for (const since = Date.now(); ;) {
    try { return await within(CHECK_AFTER_MS, loading); } catch (err) { if (err !== SILENT) throw err; }
    if ((!(await serverThere()) && !(await serverThere())) || Date.now() - since > SLOW_MS) throw Object.assign(new ApiError(0, unreachableMessage(), null), { code: true });
  }
}

const listeners = { unauthorized: [], changed: [], slow: [] };
export function onUnauthorized(fn) { listeners.unauthorized.push(fn); }
/** For a page that calls fetch itself (Ask's streaming): the session has ended. */
export function signedOut() { listeners.unauthorized.forEach((fn) => fn()); }
/** `fn(sent, path)` after any change is saved (not bookkeeping), e.g. so the iPhone app can refresh its other screens. */
export function onDataChanged(fn) { listeners.changed.push(fn); }

/** A query string. A list gives its name once for each value; nothing, or nothing in it, is left out. */
function queryString(query) {
  const params = new URLSearchParams();
  for (const [k, v] of Object.entries(query || {})) {
    for (const one of Array.isArray(v) ? v : [v]) if (one !== undefined && one !== null && one !== "") params.append(k, one);
  }
  return params.toString();
}

/** `keepCache` is for bookkeeping writes (e.g. which alerts were seen) that don't change any data a page shows. */
export async function api(path, { method = "GET", body, query, form, keepCache = false } = {}) {
  if (method !== "GET" && !keepCache) cache.clear();   // whatever changed may appear in any cached response
  let url = path;
  const qs = queryString(query);
  if (qs) url += (url.includes("?") ? "&" : "?") + qs;
  const headers = { "X-Requested-With": "syntropy", Accept: "application/json" };
  let payload;
  if (form) payload = form;
  else if (body !== undefined) { headers["Content-Type"] = "application/json"; payload = JSON.stringify(body); }
  const ask = (signal) => fetch(url, { method, headers, body: payload, credentials: "same-origin", signal });
  let res, text;
  try {
    // What changes something is asked once: it may have been done, and only its answer was lost.
    if (method !== "GET") {
      const stop = new AbortController();
      [res, text] = await whileThere(ask(stop.signal).then(async (r) => [r, await r.text()]), () => stop.abort(), form ? UPLOAD_GONE_AFTER : GONE_AFTER);
    } else [res, text] = await patient(async (signal, begun) => { const r = await ask(signal); begun(); return [r, await r.text()]; });
  } catch (err) {
    if (err?.name === "AbortError") throw err;
    throw new ApiError(0, err === GONE ? "The server stopped answering, so this may not have been saved. Check before trying again." : unreachableMessage(), null);
  }
  let data = null;
  if (text) { try { data = JSON.parse(text); } catch { data = { detail: text }; } }
  const status = data?.failed || res.status;      // work that took minutes says inside that it failed (app/api/waiting.py)
  if (!res.ok || data?.failed) {
    const signedOut = status === 401 && !path.startsWith("/api/auth/");
    if (signedOut) listeners.unauthorized.forEach((fn) => fn());
    let msg = signedOut ? SIGNED_OUT : data && data.detail;
    if (Array.isArray(msg)) msg = msg.map((d) => String(d.msg || "").replace(/^Value error, /, "")).join("; ");
    throw new ApiError(status, msg || `Request failed (${status})`, data);
  }
  if (method !== "GET" && !keepCache) {
    // Emptied again now it's done: anything asked for while the change was under way may have the old answer.
    cache.clear();
    listeners.changed.forEach((fn) => fn(body, path));
  }
  return data;
}

// Data fetched in the last minute, so going back to a section you just viewed draws straight away instead of
// waiting on the network again. Any change (POST, PUT, PATCH, DELETE) empties it; pages that poll pass { fresh: true }.
// Callers get their own copy, since pages adjust what they're given (unit conversions and the like).
const CACHE_MS = 60000;
// A page opened again after longer than that still starts with what it had, if that's no older than this (see `fromBefore`).
const BEFORE_MS = 30 * 60000;
const cache = new Map();        // what was asked: { at, promise, came: whether it has arrived, before: the one it's replacing, until then }

const cacheKey = (path, query) => `${path}?${queryString(query)}`;

let opening = null;
/** From here until `news` is asked for, reads are answered with what the server said before, and it's asked again meanwhile. So a
 * page seen earlier is there at once. `news()` says, once the server has answered, whether any of it is different now, and `err`
 * is why it couldn't be asked. Kept in this page's memory only, and gone with any change saved. Not `on`: reads are as usual. */
export function fromBefore(on = true) {
  const asked = [], mine = { asked };
  opening = on ? mine : null;
  return async () => {
    if (opening === mine) opening = null;
    const all = await Promise.all(asked);
    return { changed: all.some((a) => a === true), err: all.find((a) => a instanceof Error) || null };
  };
}

export function get(path, query, { fresh = false } = {}) {
  const key = cacheKey(path, query);
  const own = (promise) => promise.then((d) => structuredClone(d));
  let now = cache.get(key);
  if (!now || fresh || Date.now() - now.at >= CACHE_MS) {
    const was = now?.came ? now : now?.before, promise = api(path, { query });
    now = { at: Date.now(), promise, came: false, before: was && Date.now() - was.at < BEFORE_MS ? was : null };
    cache.set(key, now);
    const mine = now;
    promise.then(() => { mine.came = true; mine.before = null; }, (err) => {
      if (cache.get(key) !== mine) return;
      // Not reached: what it said before is still what's known, and the next one to ask tries again.
      if (err?.status === 0 && mine.before) cache.set(key, mine.before); else cache.delete(key);
    });
  }
  // Whoever asked for it (the bell, a page left before it came), a page being opened doesn't wait, and hears if it's different.
  if (fresh || !opening || !now.before) return own(now.promise);
  opening.asked.push(Promise.all([now.promise, now.before.promise]).then(([a, b]) => JSON.stringify(a) !== JSON.stringify(b), (err) => err));
  return own(now.before.promise);
}

export function clearCache() { cache.clear(); }
export const post = (path, body, query) => api(path, { method: "POST", body: body ?? {}, query });
export const put = (path, body) => api(path, { method: "PUT", body });
export const patch = (path, body) => api(path, { method: "PATCH", body });
export const del = (path, query) => api(path, { method: "DELETE", query });
