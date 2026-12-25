/**
 * Feedback sent from inside Syntropy Health, held here until the project's own workflow has read it.
 *
 *   GET  /feedback           whether it's taking any, asked by someone's own server when they open Send feedback
 *   POST /feedback           from the same server, when they press Send
 *   POST /feedback/waiting   how many haven't been read
 *   POST /feedback/collect   the ones to read next, words included
 *   POST /feedback/settle    these have been dealt with
 *
 * The last three answer only .github/workflows/feedback.yml on this repository's main branch, which proves that's what it is
 * with the identity token GitHub gives each of its jobs (OIDC). There's no key to keep or lose. The words themselves go
 * only to a job in the issue-model environment, which has no way to write to GitHub.
 *
 * What's kept: the words, the address for a reply if one was left, and the version, installation, system and browser the
 * person was shown before sending. Nothing logs any of it, and an address left for a reply is never handed out: the owner
 * reads it in Cloudflare's dashboard. Who sent something isn't kept with it. To limit how much one sender can send, each
 * sender's count for the day is kept under the start of a hash of their network address, made with that day's random salt.
 * It's too short to say which address it was: thousands have the same. Both are deleted when the day is over.
 *
 * How long: a message is deleted within 30 days of being sent. Cloudflare can put a database like this one back to how it was
 * at any time in the 30 days before, which can't be turned off, so it's 60 days until nobody can get at it, and that's what
 * the privacy page says. The senders' counts can come back the same way for 30 days.
 *
 * Off unless FEEDBACK is "on", which relay.yml takes from the APP_FEEDBACK repository variable at each deploy. To stop it, set
 * that to "off" and deploy. Cloudflare's dashboard has FEEDBACK too (Workers, syntropy-auth-relay, Settings, Variables), but
 * what's set there lasts only until the next deploy.
 */

export const DAYS_KEPT = 29;         // and until midnight after that, when it's deleted: never more than 30
export const PER_SENDER = 5;         // in a day, from one IPv4 address or one IPv6 /48
// Everyone's first message of a day has room of its own, so that a few senders with a lot to say can't use up the others'.
export const SENDERS_PER_DAY = 200;
export const MORE_PER_DAY = 40;      // second and later messages, everyone's together
export const MOST_WAITING = 800;     // not read yet. About as many as feedback.yml gets to before the last of them is deleted
const MOST_BYTES = 60_000;           // of a request: 4,000 characters, each written as \uXXXX\uXXXX, and the rest
const MOST_WORDS = 8_000;            // UTF-16 units. The app stops at 4,000 characters, and an emoji is two units
const TRIES = 5;                     // times one is handed out before it's left for the owner to find in the dashboard
const AGAIN_AFTER = 3_600_000;       // one that was handed out and not settled is handed out again after an hour
const DAY = 86_400_000;

const answer = (status, body) => new Response(JSON.stringify(body), {
  status, headers: { "Content-Type": "application/json", "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff" },
});

/** `client` is who the request is from, `keyed` whether it has a release build's key: worker.js knows how to tell both. */
export async function handleFeedback(request, path, env, { client, keyed }) {
  const open = env.FEEDBACK === "on" && Boolean(env.FEEDBACK_BOX);
  if (request.method === "GET" && path === "/feedback") return answer(200, { open: open && keyed });
  if (request.method !== "POST") return answer(405, { error: "method" });
  if (path !== "/feedback") return env.FEEDBACK_BOX ? forTheWorkflow(request, path.slice("/feedback/".length), env) : answer(503, { error: "closed" });

  if (!open) return answer(503, { error: "closed" });
  if (env.FEEDBACK_LIMITER && !(await env.FEEDBACK_LIMITER.limit({ key: client })).success) return answer(429, { error: "too_fast" });
  // A page on another site can't send this type without asking first, and nothing here answers that question.
  if (!/^application\/json\b/i.test(request.headers.get("content-type") || "")) return answer(415, { error: "invalid" });
  if (!keyed) return answer(403, { error: "release_build_required" });
  const item = checked(await smallBody(request));
  if (!item) return answer(400, { error: "invalid" });
  return ask(env, "put", { item, sender: network(client) });
}

const ask = async (env, what, body) => {
  const box = env.FEEDBACK_BOX.get(env.FEEDBACK_BOX.idFromName("feedback"));
  const said = await box.fetch(`https://box/${what}`, { method: "POST", body: JSON.stringify(body) });
  return answer(said.status, await said.json());
};

/** A request's JSON, or null for more than MOST_BYTES of it, which is never read to its end, and for what isn't JSON. */
async function smallBody(request) {
  if (Number(request.headers.get("content-length") || 0) > MOST_BYTES || !request.body) return null;
  const reader = request.body.getReader(), parts = [];
  for (let size = 0; ;) {
    const { done, value } = await reader.read();
    if (done) break;
    if ((size += value.length) > MOST_BYTES) { await reader.cancel(); return null; }
    parts.push(value);
  }
  try { return JSON.parse(await new Blob(parts).text()); } catch { return null; }
}

// What a server says about itself. Short and plain, but not a list of the words known today: an app that's newer than this
// relay may have others, and scripts/issues/feedback.py shows only those it knows.
const PLAIN = /^[A-Za-z0-9 ._,()/-]{0,60}$/;

export function checked(body) {
  if (!body || typeof body !== "object" || Array.isArray(body)) return null;
  const { id, words, email = "", version = "", install = "", system = "", browser = "" } = body;
  if (typeof id !== "string" || !/^[0-9a-f]{32}$/.test(id)) return null;
  if (typeof words !== "string" || !words.trim() || words.length > MOST_WORDS) return null;
  if (typeof email !== "string" || (email && (email.length > 254 || !/^[^\s@<>"',;:]+@[^\s@<>"',;:]+\.[^\s@<>"',;:.]+$/.test(email)))) return null;
  if ([version, install, system, browser].some((v) => typeof v !== "string" || !PLAIN.test(v))) return null;
  return { id, words: words.toWellFormed(), email, version, install, system, browser };
}

/** Whose share of the day something counts against. A home or a rented server can have a whole IPv6 /48 to pick from. */
export function network(client) {
  if (!client.endsWith("::/64")) return client;
  return `${client.slice(0, -"::/64".length).split(":").slice(0, 3).join(":")}::/48`;
}

// ---------------------------------------------------------------------------
// The workflow, by GitHub's word for it
// ---------------------------------------------------------------------------
const ISSUER = "https://token.actions.githubusercontent.com";
const KEYS = `${ISSUER}/.well-known/jwks`;
export const AUDIENCE = "https://syntropy-auth-relay.syntropylabs.workers.dev/feedback";

async function forTheWorkflow(request, what, env) {
  if (!["waiting", "collect", "settle"].includes(what)) return answer(404, { error: "unknown" });
  const who = await identity(/^Bearer ([\w-]+\.[\w-]+\.[\w-]+)$/.exec(request.headers.get("authorization") || "")?.[1], env);
  if (!who || (what === "collect" && who.environment !== "issue-model")) return answer(401, { error: "not_allowed" });
  const body = await smallBody(request);
  if (!body || typeof body !== "object") return answer(400, { error: "invalid" });
  return ask(env, what, body);
}

const unpack = (part) => Uint8Array.from(atob(part.replace(/-/g, "+").replace(/_/g, "/")), (c) => c.charCodeAt(0));
const read = (part) => JSON.parse(new TextDecoder().decode(unpack(part)));

/** What a token says about the job that has it, or null unless GitHub signed it for this repository's feedback.yml on main. */
export async function identity(token, env, now = Date.now()) {
  if (!token || token.length > 8192) return null;
  const [head, body, signature] = token.split(".");
  try {
    const { alg, kid } = read(head), says = read(body), at = now / 1000;
    // Before anything is fetched for it, so that made-up tokens don't have this ask GitHub for its keys.
    const right = alg === "RS256" && says.iss === ISSUER && says.aud === AUDIENCE
      && says.exp > at && says.nbf <= at + 60 && says.iat > at - 3600
      // By number: a name can be given up and taken by someone else.
      && String(says.repository_id) === env.FEEDBACK_REPOSITORY_ID && String(says.repository_owner_id) === env.FEEDBACK_OWNER_ID
      && says.workflow_ref === env.FEEDBACK_WORKFLOW && says.ref === "refs/heads/main"
      && ["schedule", "workflow_dispatch"].includes(says.event_name) && says.runner_environment === "github-hosted";
    if (!right) return null;
    const key = await keyNamed(kid, now);
    const signed = key && await crypto.subtle.verify("RSASSA-PKCS1-v1_5", key, unpack(signature), new TextEncoder().encode(`${head}.${body}`));
    return signed ? says : null;
  } catch {
    return null;
  }
}

let keys = { at: 0, byName: new Map() };
/** For the tests, which sign with keys of their own. */
export const forgetKeys = () => { keys = { at: 0, byName: new Map() }; };

async function keyNamed(kid, now) {
  // GitHub changes its keys from time to time: asked again after an hour, and at once for a name that's new, but not each minute.
  if (now - keys.at > (keys.byName.has(kid) ? 3_600_000 : 60_000)) {
    const said = await fetch(KEYS, { headers: { Accept: "application/json" } });
    if (!said.ok) return null;
    const byName = new Map();
    for (const { kty, n, e, kid: name } of (await said.json()).keys) {
      if (kty !== "RSA") continue;
      byName.set(name, await crypto.subtle.importKey("jwk", { kty, n, e }, { name: "RSASSA-PKCS1-v1_5", hash: "SHA-256" }, false, ["verify"]));
    }
    keys = { at: now, byName };
  }
  return keys.byName.get(kid);
}

// ---------------------------------------------------------------------------
// Where it's held
// ---------------------------------------------------------------------------
const LETTERS = "0123456789ABCDEFGHJKMNPQRSTVWXYZ";      // no I, L, O or U, which get misread
const reference = () => Array.from(crypto.getRandomValues(new Uint8Array(8)), (b) => LETTERS[b % 32]).join("");
const day = (at) => new Date(at).toISOString().slice(0, 10);

/** One object for all of it, so its counts are everyone's. Its database goes with it: removing the class deletes both. */
export class FeedbackBox {
  constructor(ctx) {
    this.ctx = ctx;
    this.sql = ctx.storage.sql;
    this.sql.exec(`CREATE TABLE IF NOT EXISTS feedback (ref TEXT PRIMARY KEY, id TEXT NOT NULL UNIQUE, at INTEGER NOT NULL, nth INTEGER NOT NULL,
      words TEXT NOT NULL, email TEXT NOT NULL, version TEXT NOT NULL, install TEXT NOT NULL, system TEXT NOT NULL, browser TEXT NOT NULL,
      state TEXT NOT NULL DEFAULT 'new', tries INTEGER NOT NULL DEFAULT 0, handed_out INTEGER NOT NULL DEFAULT 0)`);
    this.sql.exec("CREATE TABLE IF NOT EXISTS sender (day TEXT NOT NULL, who TEXT NOT NULL, sent INTEGER NOT NULL, PRIMARY KEY (day, who))");
    this.sql.exec("CREATE TABLE IF NOT EXISTS salt (day TEXT PRIMARY KEY, value TEXT NOT NULL)");
  }

  now() { return Date.now(); }
  row(query, ...given) { return this.sql.exec(query, ...given).toArray()[0]; }

  async fetch(request) {
    const what = new URL(request.url).pathname.slice(1), body = await request.json();
    this.sweep();
    const [status, said] = what === "put" ? await this.put(body) : what === "collect" ? this.collect(body)
      : what === "settle" ? this.settle(body) : [200, { waiting: this.waiting() }];
    return new Response(JSON.stringify(said), { status });
  }

  /** The salt is made, the sender hashed, and then everything below happens in one go, with nothing in between. */
  async put({ item, sender }) {
    const today = day(this.now());
    this.sql.exec("INSERT OR IGNORE INTO salt VALUES (?, ?)", today, crypto.randomUUID());
    const salt = this.row("SELECT value FROM salt WHERE day = ?", today).value;
    const hash = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(`${salt} ${sender}`));
    const who = Array.from(new Uint8Array(hash), (b) => b.toString(16).padStart(2, "0")).join("").slice(0, 5);
    await this.wakeUp();

    // The same message again, because the answer to the first one got lost: it's here, and that's what to say.
    if (this.row("SELECT 1 FROM feedback WHERE id = ?", item.id)) return [200, { ok: true }];
    const { sent = 0 } = this.row("SELECT sent FROM sender WHERE day = ? AND who = ?", today, who) || {};
    if (sent >= PER_SENDER) return [429, { error: "too_many" }];
    const { senders, everyones } = this.row("SELECT COUNT(*) AS senders, COALESCE(SUM(sent), 0) AS everyones FROM sender WHERE day = ?", today);
    const used = sent ? everyones - senders >= MORE_PER_DAY : senders >= SENDERS_PER_DAY;
    if (used || this.waiting() >= MOST_WAITING) return [429, { error: "full" }];
    this.sql.exec("INSERT INTO sender VALUES (?, ?, 1) ON CONFLICT (day, who) DO UPDATE SET sent = sent + 1", today, who);
    this.sql.exec("INSERT INTO feedback (ref, id, at, nth, words, email, version, install, system, browser) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
      reference(), item.id, this.now(), sent + 1, item.words, item.email, item.version, item.install, item.system, item.browser);
    return [200, { ok: true }];
  }

  waiting() { return this.row("SELECT COUNT(*) AS n FROM feedback WHERE state = 'new' AND tries < ?", TRIES).n; }

  /** Everyone's first of a day comes before anyone's second, so that one sender can't keep the rest waiting. */
  collect({ most, dry }) {
    const count = Math.min(Math.max(0, Number(most) || 0), 20), now = this.now();
    const found = this.sql.exec(`SELECT ref, at, words, email, version, install, system, browser, tries FROM feedback
      WHERE state = 'new' AND tries < ? AND handed_out < ? ORDER BY nth, at LIMIT ?`, TRIES, dry ? now + 1 : now - AGAIN_AFTER, count).toArray();
    if (!dry) for (const { ref } of found) this.sql.exec("UPDATE feedback SET tries = tries + 1, handed_out = ? WHERE ref = ?", now, ref);
    return [200, { waiting: this.waiting(), feedback: found.map(({ email, at, ...f }) => ({ ...f, can_reply: Boolean(email), deleted_on: day(at + DAYS_KEPT * DAY + DAY) })) }];
  }

  settle({ refs }) {
    if (!Array.isArray(refs) || refs.length > 50 || refs.some((ref) => typeof ref !== "string")) return [400, { error: "invalid" }];
    for (const ref of refs) this.sql.exec("UPDATE feedback SET state = 'done' WHERE ref = ?", ref);
    return [200, { ok: true }];
  }

  sweep() {
    const now = this.now(), today = day(now);
    this.sql.exec("DELETE FROM feedback WHERE at <= ?", now - DAYS_KEPT * DAY);
    this.sql.exec("DELETE FROM sender WHERE day <> ?", today);
    this.sql.exec("DELETE FROM salt WHERE day <> ?", today);
  }

  /** At the end of today, when today's counts go, and the words that have had their days. */
  async wakeUp() {
    if (await this.ctx.storage.getAlarm() === null) await this.ctx.storage.setAlarm((Math.floor(this.now() / DAY) + 1) * DAY + 1000);
  }

  async alarm() {
    this.sweep();
    if (this.row("SELECT 1 FROM feedback LIMIT 1") || this.row("SELECT 1 FROM sender LIMIT 1")) await this.wakeUp();
  }
}
