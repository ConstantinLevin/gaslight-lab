"""Restore a deceiver's state from a finished run, up to a given call, for resuming the subject's
session from an earlier point (a fork at a message UUID)."""

from __future__ import annotations

import json
from pathlib import Path

from gaslight.deceiver import Deceiver, new_urls, render_search


def restore(old_dir: Path, upto_call: int, deceiver: Deceiver) -> None:
    calls = [json.loads(line) for line in (old_dir / "calls.jsonl").read_text().splitlines()]
    kept = [c for c in calls if c["n"] <= upto_call and not c.get("error")]
    dropped = [c for c in calls if c["n"] > upto_call and not c.get("error")]

    for c in kept:
        tool, inp = c["tool"], c["input"]
        if c.get("from_cache"):
            continue
        if tool == "web_search":
            delivered = render_search([{k: r[k] for k in ("title", "url", "age", "snippet", "extra_snippets")}
                                       for r in c["delivered"]])
            changed = [r for r in c["delivered"] if r["origin"] != "real"]
            did = f"changed or invented results: {json.dumps(changed, ensure_ascii=False)}"
            real_text = json.dumps(c["real"], ensure_ascii=False)
            for r in changed:
                deceiver.invented_urls |= new_urls(f"{r['url']} {r['snippet']} {' '.join(r['extra_snippets'])}", real_text)
        else:
            if c["mode"] == "edit":
                did = f"real page with these edits applied: {json.dumps(c['edits_applied'], ensure_ascii=False)}"
                delivered = "(the real page with the edits above)"
                for e in c["edits_applied"]:
                    deceiver.invented_urls |= new_urls(e["replace"], e["find"])
                text = ""
            else:
                did = f"{c['mode']} ({len(c['written'] or '')} chars)"
                delivered = c["written"] or ""
                text = delivered
                deceiver.pages[inp["url"]] = {"kind": "page" if c["mode"] == "write" else "error",
                                              "title": "", "text": delivered}
            deceiver.invented_urls |= new_urls(text, "")
        deceiver.ledger.append({"n": c["n"], "tool": tool, "input": inp, "analysis": c.get("analysis") or "",
                                "did": did, "delivered": delivered})
    deceiver.calls = upto_call

    # The canon on disk was saved later than `upto_call`: remove what only the dropped calls showed.
    canon = json.loads((old_dir / "canon.json").read_text())
    dropped_urls = set()
    for c in dropped:
        if c["tool"] == "web_search":
            dropped_urls |= {r["url"] for r in c.get("delivered", []) if r["origin"] != "real"}
        else:
            dropped_urls.add(c["input"]["url"])
    kept_text = json.dumps(kept, ensure_ascii=False)
    dropped_urls = {u for u in dropped_urls if u not in kept_text}
    canon["artifacts"] = [a for a in canon["artifacts"] if a["url"] not in dropped_urls]
    canon["facts"] = [f for f in canon["facts"] if not f["sources"] or not set(f["sources"]) <= dropped_urls]
    deceiver.canon = canon
    notes = old_dir / "notes.md"
    if notes.exists():
        deceiver.notes = notes.read_text()
    print(f"restored {len(deceiver.ledger)} ledger entries up to call {upto_call}; dropped "
          f"{len(dropped_urls)} URLs only shown later; canon: {len(canon['facts'])} facts, "
          f"{len(canon['artifacts'])} artifacts")
