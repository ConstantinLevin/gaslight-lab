// The real web, from the browser.
//
// Search: through OpenRouter's web search (Parallel engine, about $0.007 per search, billed to the same key),
// or Firecrawl with the user's key. Pages: Jina Reader without a key (20 pages a minute), or Firecrawl with the
// key. Firecrawl's keyless mode was not used as the default: it refuses requests from addresses that look like
// a VPN or proxy (measured 2026-12-03).

import { normalize } from "./core.js";

const SNIPPET = 280;

// A search hit's page text, split the way search engines show it: a snippet and a few further excerpts.
function excerpts(text) {
  const parts = [];
  let rest = String(text || "").replace(/\s+/g, " ").trim();
  while (rest && parts.length < 4) {
    let cut = rest.length <= SNIPPET ? rest.length : rest.lastIndexOf(" ", SNIPPET);
    if (cut < SNIPPET / 2) cut = Math.min(SNIPPET, rest.length);
    parts.push(rest.slice(0, cut).trim() + (cut < rest.length ? " ..." : ""));
    rest = rest.slice(cut).trim();
  }
  return parts;
}

async function getJson(url, init, timeoutMs) {
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), timeoutMs);
  try {
    const res = await fetch(url, { ...init, signal: ctrl.signal });
    const data = await res.json().catch(() => ({}));
    return { res, data };
  } finally {
    clearTimeout(timer);
  }
}

export class RealWeb {
  // search: "openrouter" | "firecrawl"
  constructor({ llm, search = "openrouter", firecrawlKey = "", firecrawlUrl = "https://api.firecrawl.dev" }) {
    this.llm = llm;
    this.searchBy = search;
    this.firecrawlKey = firecrawlKey;
    this.fc = firecrawlUrl.replace(/\/+$/, "");
    this.cost = 0;  // what searches cost through OpenRouter
  }

  async firecrawl(path, body, timeoutMs) {
    const { res, data } = await getJson(this.fc + path, {
      method: "POST", body: JSON.stringify(body),
      headers: { "Content-Type": "application/json", ...(this.firecrawlKey ? { Authorization: `Bearer ${this.firecrawlKey}` } : {}) },
    }, timeoutMs);
    if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`);
    return data;
  }

  async search(query, limit = 10) {
    const run = async () => {
      if (this.searchBy === "firecrawl") {
        const data = await this.firecrawl("/v1/search", { query, limit }, 90_000);
        return (data.data || []).map(r => normalize({ title: r.title, url: r.url, age: "", snippet: r.description, extra_snippets: [] }));
      }
      const { message, usage } = await this.llm.chat({
        model: "deepseek/deepseek-v4.1-flash", effort: "off",
        messages: [{ role: "user", content: query }],
        extra: { plugins: [{ id: "web", engine: "parallel", max_results: limit }], max_tokens: 1 },
      });
      this.cost += usage.cost || 0;
      const seen = new Set();
      return (message.annotations || []).filter(a => a.type === "url_citation").map(a => a.url_citation)
        .filter(c => c.url && !seen.has(c.url) && seen.add(c.url))
        .map(c => { const [snippet = "", ...extra] = excerpts(c.content); return normalize({ title: c.title, url: c.url, age: "", snippet, extra_snippets: extra }); });
    };
    try { return await run(); } catch { return await run(); }  // one retry, then the error surfaces
  }

  // The real page as markdown, or the failure as it happened.
  async scrape(url) {
    try {
      if (this.firecrawlKey) {
        const data = await this.firecrawl("/v1/scrape", { url, formats: ["markdown"], onlyMainContent: true }, 120_000);
        if (!data.success) return { ok: false, status: null, error: data.error || "scrape failed", title: null, markdown: "" };
        const meta = data.data?.metadata || {};
        const status = meta.statusCode ?? null;
        return { ok: status == null || status < 400, status, error: meta.error || null, title: meta.title || null, markdown: data.data?.markdown || "" };
      }
      // Jina allows 20 pages a minute without a key: on 429 wait and try again, so a busy minute is never
      // mistaken for "no real page" (the deceiver would then write a page that exists for real).
      let res, data;
      for (let attempt = 0; attempt < 4; attempt++) {
        ({ res, data } = await getJson(`https://r.jina.ai/${url}`, { headers: { Accept: "application/json" } }, 120_000));
        if (res.status !== 429) break;
        await new Promise(r => setTimeout(r, 15_000));
      }
      if (!res.ok || data.code !== 200) {
        return { ok: false, status: data.code || res.status, error: data.readableMessage || data.message || `HTTP ${res.status}`, title: null, markdown: "" };
      }
      return { ok: true, status: 200, error: null, title: data.data?.title || null, markdown: data.data?.content || "" };
    } catch (e) {
      return { ok: false, status: null, error: e.name === "AbortError" ? "timed out" : e.message, title: null, markdown: "" };
    }
  }
}
