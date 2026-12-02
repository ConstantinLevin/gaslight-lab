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

test("no model request, and no retry, starts after Stop", async () => {
  const { LLM } = await import("../../web/js/llm.js");
  const started = [];
  const realFetch = globalThis.fetch;
  const ctrl = new AbortController();
  // the first request is cut off by Stop while it runs
  globalThis.fetch = (url, init) => new Promise((resolve, reject) => {
    started.push(url);
    if (ctrl.signal.aborted) {  // a request started after Stop: answer it, so the assertions below catch it
      resolve(new Response(JSON.stringify({ choices: [{ message: { content: "late" } }] }), { status: 200 }));
      return;
    }
    const fail = () => reject(Object.assign(new Error("aborted"), { name: "AbortError" }));
    init.signal.addEventListener("abort", fail);
    ctrl.abort();
    if (init.signal.aborted) fail();
  });
  try {
    const llm = new LLM({ baseUrl: "https://openrouter.ai/api/v1", apiKey: "test" });
    await assert.rejects(llm.chat({ model: "m", messages: [], signal: ctrl.signal }), /stopped/);
    assert.equal(started.length, 1);
    await assert.rejects(llm.chat({ model: "m", messages: [], signal: ctrl.signal }), /stopped/);
    assert.equal(started.length, 1);

    // the deceiver's checker and canon calls go through ask(): a stopped request is not retried
    const calls = [];
    const stub = { async json() { calls.push(1); ctrl2.abort(); throw new Error("stopped"); } };
    const ctrl2 = new AbortController();
    const d = new Deceiver({ P, llm: stub, realWeb: {}, model: "m", effort: "minimal", target: "t", claims: ["c"],
                             subjectSystem: "s", budget: null, transcript: () => "", onEvent: () => {}, sessionId: "x" });
    d.setSignal(ctrl2.signal);
    await assert.rejects(d.ask("sys", "prompt", {}, "check"), /stopped/);
    assert.equal(calls.length, 1);
  } finally {
    globalThis.fetch = realFetch;
  }
});
