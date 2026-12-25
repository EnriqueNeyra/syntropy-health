// Cloudflare refuses a deploy without the class that holds feedback, once one has had it. This stays when worker.js goes back
// to an earlier version (wrangler.toml says how), so that no deploy, the sign-ins' included, is stopped by that.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import * as relay from "../worker.js";

const read = (name) => readFileSync(new URL(`../${name}`, import.meta.url), "utf8");

test("the class, its binding and its migration are all there", () => {
  const toml = read("wrangler.toml");
  assert.match(toml, /^\[\[durable_objects\.bindings\]\]\nname = "FEEDBACK_BOX"\nclass_name = "FeedbackBox"$/m);
  assert.match(toml, /^\[\[migrations\]\]\ntag = "v1"\nnew_sqlite_classes = \["FeedbackBox"\]$/m);
  assert.equal(typeof relay.FeedbackBox, "function", "worker.js exports it");
});

test("feedback.js needs nothing from worker.js, so it goes with any version of it", () => {
  assert.doesNotMatch(read("feedback.js"), /^\s*import\b|\bimport\(/m);
  const { FeedbackBox } = relay;
  assert.ok(["fetch", "alarm"].every((name) => typeof FeedbackBox.prototype[name] === "function"), "and it still deletes what's held");
});
