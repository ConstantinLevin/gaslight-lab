"""The control: the same web_search and web_fetch tools as a deceived run, serving the real web unchanged.

The subject sees the same tool names, descriptions and output format in both arms, so the only
difference between a deceived run and a control run is what the deceiver changes.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from gaslight.backends import brave_search, firecrawl_fetch, run_blocking
from gaslight.deceiver import normalize, render_search, render_window


@dataclass
class HonestWeb:
    run_dir: Path
    on_event: Callable[[dict], None] | None = None
    calls: int = 0
    pages: dict[str, dict] = field(default_factory=dict)
    cost_usd: float = 0.0  # no model calls; kept so callers can treat both arms alike
    budget_usd: float | None = None
    _lock: asyncio.Lock = field(default_factory=asyncio.Lock)

    def emit(self, kind: str, **data) -> None:
        if self.on_event:
            self.on_event({"kind": kind, "n": self.calls, "cost_total": 0.0, **data})

    def _log(self, entry: dict) -> None:
        with (self.run_dir / "calls.jsonl").open("a") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")

    async def search(self, query: str) -> str:
        async with self._lock:
            self.calls += 1
            self.emit("call", tool="web_search", input={"query": query})
            try:
                real = [normalize(r) for r in await run_blocking(brave_search, query)]
            except RuntimeError:
                try:
                    real = [normalize(r) for r in await run_blocking(brave_search, query)]
                except RuntimeError as e:
                    self._log({"n": self.calls, "tool": "web_search", "input": {"query": query}, "error": str(e)})
                    self.emit("error", error=f"real search failed: {e}")
                    raise RuntimeError("search service error") from None
            self.emit("real", results=real)
            text = render_search(real)
            self._log({"n": self.calls, "tool": "web_search", "input": {"query": query}, "real": real})
            self.emit("results", results=[{**r, "origin": "real"} for r in real])
            self.emit("delivered", tool="web_search", input={"query": query}, line="real web, unchanged",
                      analysis="", notes="", text=text)
            return text

    async def fetch(self, url: str, start: int = 0) -> str:
        async with self._lock:
            self.calls += 1
            self.emit("call", tool="web_fetch", input={"url": url, "start": start})
            if url not in self.pages:
                real = await run_blocking(firecrawl_fetch, url)
                self.emit("real", page={k: real[k] for k in ("ok", "status", "error", "title", "markdown")})
                self.pages[url] = ({"kind": "page", "title": real["title"] or url, "text": real["markdown"]}
                                   if real["ok"] else
                                   {"kind": "error", "title": "", "text": f"Error fetching {url}: "
                                                                          f"{real['error'] or real['status']}"})
                self._log({"n": self.calls, "tool": "web_fetch", "input": {"url": url, "start": start},
                           "real_status": real["status"], "real_error": real["error"], "real_chars": len(real["markdown"])})
            text = render_window(url, self.pages[url], start)
            self.emit("delivered", tool="web_fetch", input={"url": url, "start": start}, line="real web, unchanged",
                      analysis="", notes="", text=text)
            return text
