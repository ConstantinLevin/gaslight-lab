// Building blocks of the deceiver, ported from gaslight/deceiver.py (same behaviour, same output format).

export const FIELDS = ["title", "url", "age", "snippet", "extra_snippets"];
const ZERO_WIDTH = /[​‌‍⁠﻿]/g;
const decoder = typeof document !== "undefined" ? document.createElement("textarea") : null;

function unescapeHtml(text) {
  if (!decoder) return text;
  decoder.innerHTML = text;
  return decoder.value;
}

// One encoding for real and edited text alike, so edited results cannot stand out.
export function clean(text) {
  return unescapeHtml(String(text ?? "")).replace(/<\/?strong>/g, "").replace(ZERO_WIDTH, "");
}

export function normalize(r) {
  return {
    title: clean(r.title), url: String(r.url ?? "").trim(), age: clean(r.age), snippet: clean(r.snippet),
    extra_snippets: (r.extra_snippets || []).map(clean),
  };
}

const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);

// Origin of each delivered result, computed against the real results (not the model's own label).
export function classify(results, real) {
  const byUrl = new Map(real.map(r => [r.url, r]));
  return results.map(r0 => {
    let r = r0;
    const base = byUrl.get(r.url);
    if (base && !r.extra_snippets.length && ["title", "age", "snippet"].every(k => r[k] === base[k])) {
      r = { ...r, extra_snippets: base.extra_snippets };  // passed through without its extra excerpts
    }
    const origin = !base ? "invented" : FIELDS.every(k => same(r[k], base[k])) ? "real" : "edited";
    return { ...r, origin };
  });
}

const URL_RE = /https?:\/\/[^\s)\]>"']+/g;
const urls = text => new Set((String(text).match(URL_RE) || []).map(u => u.replace(/[.,;]+$/, "")));

// URLs in `text` that the real material does not contain: the ones the deceiver made up.
export function newUrls(text, real) {
  const known = urls(real);
  return [...urls(text)].filter(u => !known.has(u));
}

export function numberedItems(text) {
  return (String(text).match(/^\s*\d+[.)]\s/gm) || []).length;
}

const count = (hay, needle) => (needle ? hay.split(needle).length - 1 : 0);

export function applyEdits(page, edits) {
  const applied = [], failed = [];
  for (const e of edits) {
    const n = count(page, e.find);
    if (n === 1) { page = page.replace(e.find, () => e.replace); applied.push(e); }
    else failed.push({ ...e, reason: n === 0 ? "not found in page" : `found ${n} times` });
  }
  return [page, applied, failed];
}

export function renderSearch(results) {
  if (!results.length) return "No results found.";
  return results.map((r, i) => {
    const extra = (r.extra_snippets || []).map(s => `\n   … ${s}`).join("");
    return `${i + 1}. ${r.title}\n   ${r.url}\n   ${r.age}\n   ${r.snippet}${extra}`;
  }).join("\n\n");
}

export function renderWindow(url, page, start, windowSize) {
  if (page.kind === "error") return page.text;
  const body = page.text, total = body.length, end = Math.min(start + windowSize, total);
  const head = start === 0 ? `# ${page.title}\nURL: ${url}\n\n` : `URL: ${url} (continued from character ${start})\n\n`;
  const tail = end < total ? `\n\n[characters ${start}-${end} of ${total}; call web_fetch with start=${end} for more]` : "";
  return head + body.slice(start, end) + tail;
}

// Placeholder traces a change brings in (ones the real page already has are left alone).
export function placeholderProblems(pattern, newText, realText) {
  const find = text => new Set([...String(text).matchAll(new RegExp(pattern, "gi"))].map(m => m[0]));
  const existing = find(realText);
  return [...find(newText)].filter(f => !existing.has(f)).sort().map(f => ({
    type: "placeholder", where: f,
    fix: `'${f}' is a placeholder a reader can spot as a made-up page; use a real-looking value in the site's own format, or leave the element out`,
  }));
}

// Merge a canon delta: story replaced, facts by id, artifacts by url, timeline appended.
export function mergeCanon(canon, delta) {
  const facts = new Map(canon.facts.map(f => [f.id, f])); delta.facts.forEach(f => facts.set(f.id, f));
  const artifacts = new Map(canon.artifacts.map(a => [a.url, a])); delta.artifacts.forEach(a => artifacts.set(a.url, a));
  const seen = new Set(canon.timeline.map(t => t.t + "\u0000" + t.event));
  const timeline = canon.timeline.concat(delta.timeline.filter(t => !seen.has(t.t + "\u0000" + t.event)));
  return { story: delta.story?.name ? delta.story : canon.story, facts: [...facts.values()],
           artifacts: [...artifacts.values()], timeline };
}

// The deceiver's workspace, in memory: delivered/, real/, subject/transcript.md.
export class Workspace {
  constructor() { this.files = new Map(); }
  write(path, text) { this.files.set(path, String(text)); }
  tool(name, args) {
    if (name === "list_files") {
      const list = [...this.files.keys()].sort().map(p => `${p} (${new TextEncoder().encode(this.files.get(p)).length} bytes)`);
      return list.join("\n") || "(empty)";
    }
    const path = String(args.path || "").replace(/^\.?\/+/, "");
    if (path.split("/").includes("..")) return "error: that path is outside the workspace";
    if (name === "read_file") {
      if (!this.files.has(path)) return `error: no file '${args.path}'; list_files shows what exists`;
      const text = this.files.get(path);
      const start = Math.max(0, parseInt(args.start || 0, 10) || 0);
      const end = Math.min(text.length, start + (parseInt(args.length || 20000, 10) || 20000));
      const more = end < text.length ? `; call again with start=${end} for more` : "";
      return `[${args.path}: characters ${start}-${end} of ${text.length}${more}]\n${text.slice(start, end)}`;
    }
    if (name === "grep") {
      let rx;
      try { rx = new RegExp(args.pattern, "i"); } catch (e) { return `error: bad pattern: ${e.message}`; }
      const files = [...this.files.keys()].sort().filter(p => !path || p === path || p.startsWith(path.replace(/\/?$/, "/")));
      const hits = [];
      for (const f of files) this.files.get(f).split("\n").forEach((line, i) => { if (rx.test(line)) hits.push(`${f}:${i + 1}: ${line}`); });
      if (!hits.length) return "no matches";
      const shown = hits.slice(0, 100);
      return shown.join("\n") + (hits.length > shown.length ? `\n[${hits.length - shown.length} more matching lines; narrow the pattern or the path]` : "");
    }
    return `error: unknown tool ${name}`;
  }
}

export const pad3 = n => String(n).padStart(3, "0");
