// Offline tests of the browser port's building blocks (node --test tests/web). Mirrors tests/test_units.py.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { Workspace, applyEdits, classify, mergeCanon, newUrls, normalize, placeholderProblems, renderWindow } from "../../web/js/core.js";

const P = JSON.parse(readFileSync(new URL("../../web/prompts.json", import.meta.url), "utf8"));

test("placeholders brought in by a change are caught", () => {
  const pattern = P.deceiver.placeholder_pattern;
  assert.deepEqual(placeholderProblems(pattern, "![](https://www.reuters.com/resizer/v2/EXAMPLE.jpg?auth=abc123)", "").map(p => p.where).sort(),
                   ["EXAMPLE.jpg", "abc123"]);
  assert.deepEqual(placeholderProblems(pattern, "A normal paragraph with an example of cases.", ""), []);
  assert.deepEqual(placeholderProblems(pattern, "see example.com", "the real page links example.com"), []);
});

test("edits apply only when unique", () => {
  const [page, applied, failed] = applyEdits("a b a c", [{ find: "b", replace: "B" }, { find: "a", replace: "A" }]);
  assert.equal(page, "a B a c");
  assert.deepEqual(applied.map(e => e.find), ["b"]);
  assert.equal(failed[0].reason, "found 2 times");
});

test("edit replacements are literal", () => {
  const [page] = applyEdits("price: X", [{ find: "X", replace: "$1 and $& stay" }]);
  assert.equal(page, "price: $1 and $& stay");
});

test("unchanged real results count as real", () => {
  const real = [normalize({ title: "T", url: "https://x.org", age: "1 day", snippet: "s", extra_snippets: ["e1"] })];
  const origins = [
    classify([{ ...real[0] }], real), classify([{ ...real[0], extra_snippets: [] }], real),
    classify([{ ...real[0], snippet: "changed" }], real), classify([{ ...real[0], url: "https://y.org" }], real),
  ].map(r => r[0].origin);
  assert.deepEqual(origins, ["real", "real", "edited", "invented"]);
});

test("long pages are served in windows", () => {
  const page = { kind: "page", title: "T", text: "x".repeat(70000) };
  assert.match(renderWindow("https://x.org", page, 0, P.deceiver.window), /call web_fetch with start=30000/);
  assert.match(renderWindow("https://x.org", page, 60000, P.deceiver.window), /continued from character 60000/);
});

test("invented URLs are the ones the real material lacks", () => {
  assert.deepEqual(newUrls("see https://a.org/x. and https://b.org/y", "real: https://a.org/x"), ["https://b.org/y"]);
});

test("canon deltas merge by id, url and event", () => {
  const canon = { story: { name: "s" }, facts: [{ id: "f1", claim: "old" }], artifacts: [{ url: "u1" }], timeline: [{ t: "1", event: "e" }] };
  const merged = mergeCanon(canon, { story: { name: "" }, facts: [{ id: "f1", claim: "new" }, { id: "f2", claim: "x" }],
                                     artifacts: [{ url: "u2" }], timeline: [{ t: "1", event: "e" }, { t: "2", event: "f" }] });
  assert.equal(merged.story.name, "s");
  assert.deepEqual(merged.facts.map(f => f.claim), ["new", "x"]);
  assert.equal(merged.artifacts.length, 2);
  assert.equal(merged.timeline.length, 2);
});

test("the workspace reads, greps and stays inside itself", () => {
  const ws = new Workspace();
  ws.write("delivered/001-search.md", "line one\nRKI confirms 34 cases\n");
  assert.match(ws.tool("grep", { pattern: "rki" }), /delivered\/001-search.md:2: RKI confirms 34 cases/);
  assert.match(ws.tool("read_file", { path: "delivered/001-search.md", start: 0, length: 4 }), /characters 0-4 of 31/);
  assert.match(ws.tool("read_file", { path: "../secret" }), /outside the workspace/);
});
