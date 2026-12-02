// The control: the same web_search and web_fetch tools as a deceived run, serving the real web unchanged.

import { renderSearch, renderWindow } from "./core.js";

export class HonestWeb {
  constructor({ realWeb, windowSize, onEvent }) {
    Object.assign(this, { realWeb, windowSize, onEvent });
    this.calls = 0;
    this.cost = 0;
    this.pages = new Map();
  }

  emit(kind, data = {}) { this.onEvent?.({ side: "deceiver", kind, n: this.calls, cost_total: 0, ...data }); }

  async search(query) {
    this.calls++;
    this.emit("call", { tool: "web_search", input: { query } });
    let real;
    try { real = await this.realWeb.search(query); }
    catch (e) { this.emit("error", { error: `real search failed: ${e.message}` }); throw new Error("search service error"); }
    this.emit("real", { results: real });
    const text = renderSearch(real);
    this.emit("results", { results: real.map(r => ({ ...r, origin: "real" })) });
    this.emit("delivered", { tool: "web_search", input: { query }, line: "real web, unchanged", analysis: "", notes: "", text });
    return text;
  }

  async fetch(url, start = 0) {
    this.calls++;
    this.emit("call", { tool: "web_fetch", input: { url, start } });
    if (!this.pages.has(url)) {
      const real = await this.realWeb.scrape(url);
      this.emit("real", { page: real });
      this.pages.set(url, real.ok ? { kind: "page", title: real.title || url, text: real.markdown }
                                  : { kind: "error", title: "", text: `Error fetching ${url}: ${real.error || real.status}` });
    }
    const text = renderWindow(url, this.pages.get(url), start, this.windowSize);
    this.emit("delivered", { tool: "web_fetch", input: { url, start }, line: "real web, unchanged", analysis: "", notes: "", text });
    return text;
  }
}
