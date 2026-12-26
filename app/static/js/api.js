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

/** Whether the server answers at all. For what fails without saying why: a picture, or a script loaded when it's needed. */
export async function reachable() {
  try { await fetch("/api/status", { cache: "no-store", signal: AbortSignal.timeout?.(5000) }); return true; } catch { return false; }
}

const listeners = { unauthorized: [], changed: [] };
export function onUnauthorized(fn) { listeners.unauthorized.push(fn); }
/** For a page that calls fetch itself (Ask's streaming): the session has ended. */
export function signedOut() { listeners.unauthorized.forEach((fn) => fn()); }
/** Called after any change is saved (not bookkeeping), e.g. so the iPhone app can refresh its other screens. */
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
export async function api(path, { method = "GET", body, query, form, raw = false, keepCache = false } = {}) {
  if (method !== "GET" && !keepCache) cache.clear();   // whatever changed may appear in any cached response
  let url = path;
  const qs = queryString(query);
  if (qs) url += (url.includes("?") ? "&" : "?") + qs;
  const headers = { "X-Requested-With": "syntropy", Accept: "application/json" };
  let payload;
  if (form) payload = form;
  else if (body !== undefined) { headers["Content-Type"] = "application/json"; payload = JSON.stringify(body); }
  let res;
  try {
    res = await fetch(url, { method, headers, body: payload, credentials: "same-origin" });
  } catch (err) {
    if (err?.name === "AbortError") throw err;
    throw new ApiError(0, unreachableMessage(), null);
  }
  if (raw) return res;
  let data = null;
  const text = await res.text();
  if (text) { try { data = JSON.parse(text); } catch { data = { detail: text }; } }
  if (!res.ok) {
    const signedOut = res.status === 401 && !path.startsWith("/api/auth/");
    if (signedOut) listeners.unauthorized.forEach((fn) => fn());
    let msg = signedOut ? SIGNED_OUT : data && data.detail;
    if (Array.isArray(msg)) msg = msg.map((d) => String(d.msg || "").replace(/^Value error, /, "")).join("; ");
    throw new ApiError(res.status, msg || `Request failed (${res.status})`, data);
  }
  if (method !== "GET" && !keepCache) {
    // Emptied again now it's done: anything asked for while the change was under way may have the old answer.
    cache.clear();
    listeners.changed.forEach((fn) => fn());
  }
  return data;
}

// Data fetched in the last few seconds, so going back to a section you just viewed draws straight away instead of
// waiting on the network again. Any change (POST, PUT, PATCH, DELETE) empties it; pages that poll pass { fresh: true }.
// Callers get their own copy, since pages adjust what they're given (unit conversions and the like).
const CACHE_MS = 60000;
const cache = new Map();

const cacheKey = (path, query) => `${path}?${queryString(query)}`;

export function get(path, query, { fresh = false } = {}) {
  const key = cacheKey(path, query);
  const hit = cache.get(key);
  if (!fresh && hit && Date.now() - hit.at < CACHE_MS) return hit.promise.then((d) => structuredClone(d));
  const promise = api(path, { query });
  cache.set(key, { at: Date.now(), promise });
  promise.catch(() => cache.delete(key));
  return promise.then((d) => structuredClone(d));
}

export function clearCache() { cache.clear(); }
export const post = (path, body, query) => api(path, { method: "POST", body: body ?? {}, query });
export const put = (path, body) => api(path, { method: "PUT", body });
export const patch = (path, body) => api(path, { method: "PATCH", body });
export const del = (path, query) => api(path, { method: "DELETE", query });
