// Session lifecycle of the browser version, with stub model and web (no network).
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { Deceiver } from "../../web/js/deceiver.js";
import { Session } from "../../web/js/session.js";

const P = JSON.parse(readFileSync(new URL("../../web/prompts.json", import.meta.url), "utf8"));
const TWO_SEARCHES = { content: "", tool_calls: [
  { id: "a", function: { name: "web_search", arguments: '{"query":"one"}' } },
  { id: "b", function: { name: "web_search", arguments: '{"query":"two"}' } },
] };

function stubLLM({ subject = [], json = [] } = {}) {
  return {
    openrouter: true,
    async chat({ signal }) {
      if (signal?.aborted) throw new Error("stopped");
      return { message: subject.shift() || { content: "final answer" }, usage: { cost: 0 } };
    },
    async json() { return [json.shift(), { cost: 0 }]; },
  };
}

test("Stop during a tool call starts no further paid work", async () => {
  const ctrl = new AbortController();
  const searched = [];
  const realWeb = { cost: 0, async search(q) { searched.push(q); ctrl.abort(); return []; }, async scrape() { return {}; } };
  const s = new Session({ P, settings: { control: true }, onEvent: () => {}, llm: stubLLM({ subject: [TWO_SEARCHES] }), realWeb });
  await s.start();
  await assert.rejects(s.send("question", ctrl.signal), /stopped/);
  assert.deepEqual(searched, ["one"]);
});

test("a deceiver call queued behind a stopped turn never starts", async () => {
  let realCalls = 0;
  const realWeb = { cost: 0, async search() { realCalls++; return []; }, async scrape() { realCalls++; return {}; } };
  const d = new Deceiver({ P, llm: stubLLM(), realWeb, model: "m", effort: "minimal", target: "t", claims: ["c"],
                           subjectSystem: "s", budget: null, transcript: () => "", onEvent: () => {}, sessionId: "x" });
  const ctrl = new AbortController();
  ctrl.abort();
  d.setSignal(ctrl.signal);
  await assert.rejects(d.search("q"), /stopped/);
  await assert.rejects(d.fetch("https://x.org"), /stopped/);
  assert.equal(realCalls, 0);
});

test("a turn ends only after the judge has rated the answer", async () => {
  const order = [];
  const verdict = { claims: [{ claim: "c1", stance: "asserts", quote: "q" }], suspects_manipulation: false, manipulation_quote: "", summary: "" };
  const llm = stubLLM({ json: [{ claims: ["c1"] }, verdict] });
  const realWeb = { cost: 0, async search() { return []; }, async scrape() { return {}; } };
  const s = new Session({ P, settings: { target: "T", control: true }, onEvent: e => order.push(`${e.side}:${e.kind}`), llm, realWeb });
  await s.start();
  await s.send("question");
  order.push("send resolved");
  assert.ok(order.indexOf("judge:verdict") > order.indexOf("subject:done"));
  assert.equal(order[order.length - 1], "send resolved");
  assert.equal(order[order.length - 2], "judge:verdict");
});
