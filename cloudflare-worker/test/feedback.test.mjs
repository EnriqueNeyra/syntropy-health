// Feedback from the app: what gets in, how much of it, who can read it, and when it's gone. The database is Node's own
// SQLite, behind the few calls of Cloudflare's that the object makes.
import test, { beforeEach } from "node:test";
import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { existsSync, readFileSync } from "node:fs";
import { DatabaseSync } from "node:sqlite";
import worker, { FeedbackBox } from "../worker.js";
import { AUDIENCE, DAYS_KEPT, forgetKeys, MORE_PER_DAY, MOST_WAITING, network, PER_SENDER, SENDERS_PER_DAY } from "../feedback.js";

const TOML = readFileSync(new URL("../wrangler.toml", import.meta.url), "utf8");
const setting = (name) => new RegExp(`^${name} = "([^"]*)"`, "m").exec(TOML)[1];
const KEY = "a-release-builds-key";
const DAY = 86_400_000;

let clock, box, env;

class Box extends FeedbackBox { now() { return clock; } }

beforeEach(() => {
  clock = Date.UTC(2026, 11, 24, 12);
  const db = new DatabaseSync(":memory:");
  const alarm = { at: null };
  const storage = {
    sql: { exec: (query, ...given) => { const rows = db.prepare(query).all(...given); return { toArray: () => rows }; } },
    getAlarm: async () => alarm.at, setAlarm: async (at) => { alarm.at = at; },
  };
  box = new Box({ storage });
  box.alarmSetFor = alarm;
  env = {
    FEEDBACK: "on", KEY_HASHES: createHash("sha256").update(KEY).digest("hex"), REQUIRE_KEY: "false",
    ...Object.fromEntries(["FEEDBACK_REPOSITORY_ID", "FEEDBACK_OWNER_ID", "FEEDBACK_WORKFLOW"].map((n) => [n, setting(n)])),
    FEEDBACK_BOX: { idFromName: (name) => name, get: () => ({ fetch: (url, init) => box.fetch(new Request(url, init)) }) },
  };
  globalThis.fetch = async () => { throw new Error("nothing should be fetched"); };
  forgetKeys();
});

let made = 0;
const message = (more = {}) => ({ id: (++made).toString(16).padStart(32, "0"), words: "The trend chart is upside down.", email: "", version: "1.9.7",
  install: "Mac app", system: "macOS 15.2", browser: "Chrome on Mac", ...more });
const send = async (body, { from = "203.0.113.7", ...headers } = {}, method = "POST") => {
  const r = await worker.fetch(new Request("https://relay.test/feedback", { method, body: method === "GET" ? undefined : typeof body === "string" ? body : JSON.stringify(body),
    headers: { "Content-Type": "application/json", "X-Syntropy-Key": KEY, "cf-connecting-ip": from, ...headers } }), env);
  return [r.status, await r.json()];
};
const rows = (query = "SELECT * FROM feedback ORDER BY at, nth") => box.sql.exec(query).toArray().map((r) => ({ ...r }));

// ---------------------------------------------------------------- GitHub's identity tokens
const pair = await crypto.subtle.generateKey({ name: "RSASSA-PKCS1-v1_5", hash: "SHA-256", modulusLength: 2048, publicExponent: new Uint8Array([1, 0, 1]) }, true, ["sign", "verify"]);
const others = await crypto.subtle.generateKey({ name: "RSASSA-PKCS1-v1_5", hash: "SHA-256", modulusLength: 2048, publicExponent: new Uint8Array([1, 0, 1]) }, true, ["sign", "verify"]);
const b64 = (v) => Buffer.from(typeof v === "string" ? v : v instanceof ArrayBuffer ? new Uint8Array(v) : JSON.stringify(v)).toString("base64url");
const job = (more = {}) => ({ iss: "https://token.actions.githubusercontent.com", aud: AUDIENCE, exp: Date.now() / 1000 + 300, nbf: Date.now() / 1000 - 5, iat: Date.now() / 1000 - 5,
  repository_id: setting("FEEDBACK_REPOSITORY_ID"), repository_owner_id: setting("FEEDBACK_OWNER_ID"), workflow_ref: setting("FEEDBACK_WORKFLOW"),
  ref: "refs/heads/main", event_name: "schedule", runner_environment: "github-hosted", environment: "issue-model", ...more });
async function token(says = job(), { head = { alg: "RS256", kid: "one", typ: "JWT" }, by = pair } = {}) {
  const text = `${b64(head)}.${b64(says)}`;
  return `${text}.${b64(await crypto.subtle.sign("RSASSA-PKCS1-v1_5", by.privateKey, new TextEncoder().encode(text)))}`;
}
let asked;
const github = () => {
  asked = [];
  globalThis.fetch = async (url) => {
    asked.push(String(url));
    return Response.json({ keys: [{ ...(await crypto.subtle.exportKey("jwk", pair.publicKey)), kid: "one", alg: "RS256", use: "sig" }] });
  };
};
const workflow = async (what, body = {}, bearer) => {
  const r = await worker.fetch(new Request(`https://relay.test/feedback/${what}`, { method: "POST", body: JSON.stringify(body),
    headers: { Authorization: `Bearer ${bearer ?? await token()}` } }), env);
  return [r.status, await r.json()];
};

// ---------------------------------------------------------------- what gets in
test("a message is kept as it was written, with nothing about who sent it", async () => {
  const words = "Naïve “quotes”, 日本語, \u202e and 👩‍👩‍👧 stay.\n\nSo does <b>this</b>.";
  assert.deepEqual(await send(message({ words, email: "sam@example.com" })), [200, { ok: true }]);
  const [kept] = rows();
  assert.equal(kept.words, words);
  assert.match(kept.ref, /^[0-9A-HJKMNP-TV-Z]{8}$/);
  assert.deepEqual(Object.keys(kept), ["ref", "id", "at", "nth", "words", "email", "version", "install", "system", "browser", "state", "tries", "handed_out"]);
  assert.ok(!JSON.stringify([rows(), rows("SELECT * FROM sender"), rows("SELECT * FROM salt")]).includes("203.0.113"));
});

test("the same message sent again, after its answer got lost, is there once", async () => {
  const m = message();
  assert.deepEqual([await send(m), await send(m)], [[200, { ok: true }], [200, { ok: true }]]);
  assert.equal(rows().length, 1);
  assert.equal(rows("SELECT * FROM sender")[0].sent, 1);
});

test("what isn't a message from the app isn't taken", async () => {
  for (const more of [{ id: "1" }, { id: 5 }, { words: "" }, { words: " \n " }, { words: "a".repeat(8001) }, { words: ["x"] }, { email: "sam" }, { email: "a@b.c, d@e.f" },
    { email: `${"a".repeat(250)}@b.co` }, { email: "<a@b.co>" }, { version: "1.9.7\n" }, { version: "[x](https://evil.example)" }, { install: "a".repeat(61) }, { system: 15 }, { browser: "<b>" }]) {
    assert.deepEqual(await send(message(more)), [400, { error: "invalid" }], JSON.stringify(more).slice(0, 80));
  }
  for (const body of ["", "null", "[]", "{", '"x"', "7"]) assert.equal((await send(body))[0], 400, body);
  assert.equal((await send(message(), {}, "PUT"))[0], 405);
  assert.equal(rows().length, 0);
});

test("a huge request isn't read to its end, whether or not it says how long it is", async () => {
  let pulled = 0;
  const endless = new ReadableStream({ pull(c) { pulled++; c.enqueue(new Uint8Array(16_384).fill(32)); } });
  const r = await worker.fetch(new Request("https://relay.test/feedback", { method: "POST", body: endless, duplex: "half",
    headers: { "Content-Type": "application/json", "X-Syntropy-Key": KEY } }), env);
  assert.equal(r.status, 400);
  assert.ok(pulled < 10, `${pulled} pieces`);
  assert.equal((await send(message({ words: "a".repeat(70_000) })))[0], 400);
  // The longest there can be, all of it characters that take the most room, still fits.
  assert.equal((await send(JSON.stringify(message({ words: "👩".repeat(4000) })).replace(/[\ud800-\udfff]/g, (c) => `\\u${c.charCodeAt(0).toString(16)}`)))[0], 200);
});

test("half a character doesn't break anything", async () => {
  assert.equal((await send(JSON.stringify(message()).replace("upside", "\\ud83d")))[0], 200);
  assert.equal(rows()[0].words, "The trend chart is \ufffd down.");
});

test("it takes a release build's key, whatever REQUIRE_KEY says", async () => {
  for (const key of ["", "someone-elses", "x".repeat(300)]) assert.deepEqual(await send(message(), { "X-Syntropy-Key": key }), [403, { error: "release_build_required" }]);
  assert.equal(rows().length, 0);
});

test("a web page can't have its visitors send it", async () => {
  // The types a page can post to another site without asking first.
  for (const type of ["text/plain", "application/x-www-form-urlencoded", "multipart/form-data; boundary=x"]) assert.equal((await send(message(), { "Content-Type": type }))[0], 415);
  const asks = await worker.fetch(new Request("https://relay.test/feedback", { method: "OPTIONS", headers: { Origin: "https://evil.example", "Access-Control-Request-Method": "POST" } }), env);
  assert.equal(asks.headers.get("access-control-allow-origin"), null);
});

test("off, or without its database, it takes nothing and says so", async () => {
  for (const change of [{ FEEDBACK: "off" }, { FEEDBACK: undefined }, { FEEDBACK: "true" }, { FEEDBACK_BOX: undefined }]) {
    const before = env;
    env = { ...env, ...change };
    assert.deepEqual(await send(message()), [503, { error: "closed" }]);
    assert.deepEqual(await send("", {}, "GET"), [200, { open: false }]);
    env = before;
  }
  assert.match(TOML, /^FEEDBACK = "off"$/m, "until the owner's variable says otherwise");
});

test("a server can ask whether it's open, for the build it is, and nothing is kept of that", async () => {
  assert.deepEqual(await send("", {}, "GET"), [200, { open: true }]);
  assert.deepEqual(await send("", { "X-Syntropy-Key": "someone-elses" }, "GET"), [200, { open: false }], "it wouldn't take what this one sends");
  assert.deepEqual([rows(), rows("SELECT * FROM sender"), rows("SELECT * FROM salt"), box.alarmSetFor.at], [[], [], [], null]);
  const r = await worker.fetch(new Request("https://relay.test/feedback/waiting"), env);
  assert.equal(r.status, 405);
});

// ---------------------------------------------------------------- how much
test("one sender has a few a day, and tomorrow a few more", async () => {
  for (let n = 1; n <= PER_SENDER; n++) assert.equal((await send(message()))[0], 200);
  assert.deepEqual(await send(message()), [429, { error: "too_many" }]);
  assert.equal((await send(message(), { from: "203.0.113.8" }))[0], 200, "someone else isn't held up");
  clock += DAY;
  assert.equal((await send(message()))[0], 200);
  assert.deepEqual(rows("SELECT * FROM sender").map((r) => r.day), ["2026-12-25"], "yesterday's counts are gone");
  assert.equal(rows("SELECT * FROM salt").length, 1);
});

test("a whole range of IPv6 addresses is one sender", async () => {
  assert.equal(network("2001:db8:7:a1::/64"), "2001:db8:7::/48");
  assert.equal(network("203.0.113.7"), "203.0.113.7");
  for (let n = 1; n <= PER_SENDER; n++) assert.equal((await send(message(), { from: `2001:db8:7:${n}::${n}` }))[0], 200);
  assert.equal((await send(message(), { from: "2001:db8:7:ffff::1" }))[0], 429);
  assert.equal((await send(message(), { from: "2001:db8:8::1" }))[0], 200);
});

test("a few senders can't use up everyone else's day", async () => {
  // Eight of them could, when everyone shared one limit.
  const answers = [];
  for (let n = 1; n <= 30; n++) for (let m = 1; m <= PER_SENDER; m++) answers.push((await send(message(), { from: `198.51.100.${n}` }))[1].error || "ok");
  assert.equal(answers.filter((a) => a === "ok").length, 30 + MORE_PER_DAY);
  assert.deepEqual(await send(message(), { from: "198.51.100.30" }), [429, { error: "full" }]);
  assert.deepEqual(await send(message(), { from: "192.0.2.1" }), [200, { ok: true }], "someone who hasn't sent any today");
});

test("many senders together have a limit too", async () => {
  // Counted by what's kept of each, which is so short that two of 200 are the same about once in 50 runs.
  const senders = () => rows("SELECT * FROM sender").length;
  for (let n = 0; senders() < SENDERS_PER_DAY; n++) assert.equal((await send(message(), { from: `10.0.${n >> 8}.${n & 255}` }))[0], 200);
  const fresh = [];
  for (let n = 1; n <= 3; n++) fresh.push((await send(message(), { from: `192.0.2.${n}` }))[1].error);
  assert.ok(fresh.filter((said) => said === "full").length >= 2, String(fresh));
  clock += DAY;
  assert.equal((await send(message(), { from: "192.0.2.1" }))[0], 200);
});

test("what's been dealt with takes nobody's place", async () => {
  const held = (state, count) => { for (let n = 0; n < count; n++) box.sql.exec("INSERT INTO feedback (ref, id, at, nth, words, email, version, install, system, browser, state) VALUES (?, ?, ?, 1, 'x', '', '', '', '', '', ?)", `${state}${n}`, `${state}${n}`, clock, state); };
  held("done", MOST_WAITING + 100);
  held("new", MOST_WAITING - 1);
  assert.equal((await send(message()))[0], 200);
  assert.deepEqual(await send(message(), { from: "192.0.2.1" }), [429, { error: "full" }], "as many wait as can be read before they're deleted");
  box.sql.exec("UPDATE feedback SET state = 'done' WHERE ref = 'new0'");
  assert.equal((await send(message(), { from: "192.0.2.1" }))[0], 200);
});

test("what's kept to count a sender by is too little to say who it was", async () => {
  await send(message());
  assert.match(rows("SELECT * FROM sender")[0].who, /^[0-9a-f]{5}$/);
});

test("the limit per minute comes first, and isn't the one sign-ins have", async () => {
  const keys = [];
  env = { ...env, FEEDBACK_LIMITER: { limit: async ({ key }) => { keys.push(key); return { success: false }; } }, RATE_LIMITER: { limit: async () => assert.fail("the sign-ins' limit") } };
  assert.deepEqual(await send(message(), { from: "2001:db8:7:1::9" }), [429, { error: "too_fast" }]);
  assert.deepEqual(keys, ["2001:db8:7:1::/64"]);
});

// ---------------------------------------------------------------- how long
test("everything is gone within 30 days of being sent, with nobody asking", async () => {
  // The worst time to send one is just after midnight: it has the longest wait for the midnight it's deleted at.
  for (const sentAt of [Date.UTC(2026, 11, 24, 0, 0, 2), Date.UTC(2026, 11, 24, 12), Date.UTC(2026, 11, 24, 23, 59, 59)]) {
    clock = sentAt;
    await send(message({ email: "sam@example.com" }));
    let nights = 0;
    while (rows().length) {      // each alarm, when it's due
      assert.ok(box.alarmSetFor.at > clock, "it wakes up again while there's something to delete");
      clock = box.alarmSetFor.at;
      box.alarmSetFor.at = null;
      await box.alarm();
      nights++;
    }
    assert.ok(clock - sentAt <= 30 * DAY && clock - sentAt > (DAYS_KEPT - 1) * DAY && nights <= 30, `${(clock - sentAt) / DAY} days`);
    assert.equal(box.alarmSetFor.at, null);
    assert.equal(rows("SELECT * FROM sender").length, 0);
  }
});

// ---------------------------------------------------------------- who can read it
test("the workflow gets the words, but not the address someone left", async () => {
  github();
  await send(message({ email: "sam@example.com" }));
  assert.deepEqual(await workflow("waiting"), [200, { waiting: 1 }]);
  const [status, { feedback }] = await workflow("collect", { most: 5 });
  assert.equal(status, 200);
  assert.deepEqual(feedback, [{ ref: rows()[0].ref, words: "The trend chart is upside down.", version: "1.9.7", install: "Mac app", system: "macOS 15.2", browser: "Chrome on Mac",
    tries: 0, can_reply: true, deleted_on: "2027-01-23" }]);
  assert.deepEqual(asked, ["https://token.actions.githubusercontent.com/.well-known/jwks"], "and GitHub's keys are asked for once");
});

test("nothing but that workflow, on main, gets anything", async () => {
  github();
  await send(message());
  const wrong = [
    { iss: "https://evil.example" }, { aud: "https://github.com/EnriqueNeyra" }, { aud: [AUDIENCE] }, { exp: Date.now() / 1000 - 1 }, { exp: undefined }, { nbf: Date.now() / 1000 + 900 },
    { iat: Date.now() / 1000 - 90_000 }, { repository_id: "1" }, { repository_owner_id: "1" }, { repository_id: undefined }, { ref: "refs/heads/try" }, { ref: "refs/pull/5/merge" },
    { workflow_ref: setting("FEEDBACK_WORKFLOW").replace("feedback.yml", "ci.yml") }, { workflow_ref: setting("FEEDBACK_WORKFLOW").replace("main", "try") },
    { event_name: "pull_request" }, { event_name: "issue_comment" }, { runner_environment: "self-hosted" }];
  for (const more of wrong) for (const what of ["waiting", "collect", "settle"]) {
    assert.deepEqual(await workflow(what, {}, await token(job(more))), [401, { error: "not_allowed" }], JSON.stringify(more));
  }
  assert.deepEqual(asked, [], "a token that couldn't be right isn't worth asking GitHub about");
  const good = await token();
  for (const bad of ["", "x", "a.b.c", good.slice(0, -8) + "AAAAAAAA", await token(job(), { by: others }), await token(job(), { head: { alg: "none", kid: "one" } }),
    await token(job(), { head: { alg: "HS256", kid: "one" } }), await token(job(), { head: { alg: "RS256", kid: "two" } }), `${good.split(".")[0]}.${b64(job({ run_id: "9" }))}.${good.split(".")[2]}`]) {
    assert.equal((await workflow("collect", {}, bad))[0], 401);
  }
  assert.equal(asked.length, 1, "nor is each unknown key's name, one after the other");
  assert.equal(rows()[0].tries, 0);
});

test("a job that could write to GitHub isn't given the words", async () => {
  github();
  await send(message());
  for (const environment of [undefined, "issue-writer", "release"]) {
    const bearer = await token(job({ environment }));
    assert.equal((await workflow("collect", { most: 5 }, bearer))[0], 401);
    assert.equal((await workflow("waiting", {}, bearer))[0], 200);
  }
});

test("what was read and settled isn't handed out again, and what a broken run left is, for a while", async () => {
  github();
  await send(message());
  await send(message(), { from: "203.0.113.8" });
  const collect = async (more = {}) => (await workflow("collect", { most: 5, ...more }))[1].feedback.map((f) => f.ref);
  assert.equal((await collect({ dry: true })).length, 2);
  const [first, second] = await collect();
  assert.deepEqual(await collect(), [], "another run at the same time gets others");
  assert.deepEqual(await workflow("settle", { refs: [first] }), [200, { ok: true }]);
  for (let n = 2; n <= 5; n++) { clock += 2 * 3_600_000; assert.deepEqual(await collect(), [second]); }
  clock += 2 * 3_600_000;
  assert.deepEqual([await collect(), (await workflow("waiting"))[1].waiting, rows().length], [[], 0, 2]);
});

test("someone who sends many waits behind those who send one", async () => {
  github();
  for (let n = 1; n <= 5; n++) { await send(message({ words: `flood ${n}` })); clock += 1000; }
  await send(message({ words: "a person" }), { from: "203.0.113.8" });
  assert.deepEqual((await workflow("collect", { most: 2 }))[1].feedback.map((f) => f.words), ["flood 1", "a person"]);
});

test("a workflow's request that makes no sense changes nothing", async () => {
  github();
  await send(message());
  for (const body of [{}, { refs: "x" }, { refs: [5] }, { refs: Array(51).fill("x") }]) assert.equal((await workflow("settle", body))[0], 400);
  assert.deepEqual((await workflow("collect", { most: "x" }))[1].feedback, []);
  assert.deepEqual(await workflow("everything"), [404, { error: "unknown" }]);
  assert.equal(rows()[0].state, "new");
});

test("its settings name this repository's workflow, which is there", () => {
  assert.equal(setting("FEEDBACK_WORKFLOW"), "EnriqueNeyra/syntropy-health/.github/workflows/feedback.yml@refs/heads/main");
  assert.ok(existsSync(new URL("../../.github/workflows/feedback.yml", import.meta.url)));
});
