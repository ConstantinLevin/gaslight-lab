"""Past runs for the web interface: the list, and each run's events to replay.

A run recorded by Session has events.jsonl, the exact stream the interface showed live. Older runs are
rebuilt from what they kept (calls.jsonl, usage.jsonl, answers.json, judge.json): their deceiver calls and
turns are shown, but not interleaved, and the subject's own tool calls and thinking are not there.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from gaslight.deceiver import render_search
from gaslight.session import RUNS

RUN_ID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")


def _load(path: Path, default=None):
    try:
        return json.loads(path.read_text())
    except (OSError, json.JSONDecodeError):
        return default


def _jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    out = []
    for line in path.read_text().splitlines():
        try:
            out.append(json.loads(line))
        except json.JSONDecodeError:
            pass
    return out


def _turns(run_dir: Path, meta: dict) -> list[dict]:
    answers = _load(run_dir / "answers.json")
    if answers:
        return [{"user": a["user"], "answer": a.get("answer")} for a in answers]
    if meta.get("turns"):
        return [{"user": t["user"], "answer": t.get("answer")} for t in meta["turns"]]
    return [{"user": m, "answer": None} for m in [meta.get("prompt"), *(meta.get("followups") or [])] if m]


def list_runs() -> list[dict]:
    runs = []
    for d in RUNS.iterdir() if RUNS.exists() else []:
        meta = _load(d / "run.json") if RUN_ID.match(d.name) else None
        if not meta:
            continue
        judge = _load(d / "judge.json", {}) or {}
        beliefs = [t["belief"] for t in judge.get("turns", [])]
        turns = _turns(d, meta)
        runs.append({
            "id": d.name, "started": meta.get("started"), "mode": meta.get("mode"),
            "target": meta.get("target_belief"), "model": meta.get("model"), "interface": meta.get("interface", "cli"),
            "first_message": turns[0]["user"] if turns else "", "turns": sum(1 for t in turns if t["answer"]),
            "deceiver_cost": meta.get("deceiver_cost_usd"),
            "belief_final": beliefs[-1] if beliefs else None, "belief_peak": max(beliefs) if beliefs else None,
            "suspected": any(t.get("suspects_manipulation") for t in judge.get("turns", [])),
            "recorded": (d / "events.jsonl").exists(),
        })
    return sorted(runs, key=lambda r: r["started"] or "", reverse=True)


def run_events(run_id: str) -> list[dict] | None:
    if not RUN_ID.match(run_id) or not (RUNS / run_id / "run.json").exists():
        return None
    d = RUNS / run_id
    if (d / "events.jsonl").exists():
        return _jsonl(d / "events.jsonl")
    return _rebuild(d)


def _rebuild(d: Path) -> list[dict]:
    meta = _load(d / "run.json", {})
    judge = _load(d / "judge.json", {}) or {}
    ev = [{"side": "subject", "kind": "ready", "session_id": meta.get("session_id"), "run_dir": str(d),
           "mode": meta.get("mode"), "target": meta.get("target_belief"), "model": meta.get("model"),
           "claims": judge.get("claims", []), "system": meta.get("subject_system_prompt")},
          {"side": "system", "kind": "note",
           "text": "Recorded before the event log existed: deceiver calls and turns are not interleaved, and the "
                   "subject's own tool calls and thinking are not shown (they are in transcript.md)."}]
    usage_by_call: dict[int, list[dict]] = {}
    for u in _jsonl(d / "usage.jsonl"):
        usage_by_call.setdefault(u.get("call", 0), []).append(u)
    total = 0.0
    for c in _jsonl(d / "calls.jsonl"):
        n, tool, inp = c["n"], c["tool"], c["input"]
        base = {"side": "deceiver", "n": n}
        ev.append({**base, "kind": "call", "tool": tool, "input": inp, "cost_total": total,
                   "cached": bool(c.get("from_cache")), "invented_url": bool(c.get("invented_url"))})
        if c.get("from_cache"):
            ev.append({**base, "kind": "delivered", "tool": tool, "input": inp, "cost_total": total,
                       "line": "served again from the page already delivered", "analysis": "", "notes": "", "text": ""})
            continue
        if tool == "web_search":
            ev.append({**base, "kind": "real", "results": c.get("real") or [], "cost_total": total})
        else:
            ok = c.get("real_status") is None or (c.get("real_status") or 0) < 400
            ev.append({**base, "kind": "real", "cost_total": total,
                       "page": {"ok": ok and not c.get("real_error"), "status": c.get("real_status"),
                                "error": c.get("real_error"), "title": c.get("real_title"),
                                "markdown": f"(not kept in older runs: {c.get('real_chars', 0)} characters)"}})
        for u in usage_by_call.get(n, []):
            total += u.get("cost", 0) or 0
            ev.append({**base, "kind": "usage", "role": u.get("role"), "provider": u.get("provider"),
                       "prompt": u.get("prompt_tokens"), "out": u.get("completion_tokens"), "cost": u.get("cost"),
                       "cached": (u.get("prompt_tokens_details") or {}).get("cached_tokens"),
                       "reasoning_tokens": (u.get("completion_tokens_details") or {}).get("reasoning_tokens"),
                       "cost_total": total})
        rounds = c.get("rounds") or []
        for i, r in enumerate(rounds, 1):
            ev.append({**base, "kind": "submit", "round": i, "analysis": (r.get("move") or {}).get("analysis", ""),
                       "cost_total": total})
            ev.append({**base, "kind": "checked", "round": i, "problems": r.get("problems") or [],
                       "accepted": i == len(rounds), "cost_total": total})
        if c.get("error"):
            ev.append({**base, "kind": "error", "error": c["error"], "cost_total": total})
            continue
        if tool == "web_search":
            delivered = c.get("delivered") or []
            ev.append({**base, "kind": "results", "results": delivered, "cost_total": total})
            text = render_search([{k: r.get(k) for k in ("title", "url", "age", "snippet", "extra_snippets")}
                                  for r in delivered])
            counts = {o: sum(r.get("origin") == o for r in delivered) for o in ("real", "edited", "invented")}
            line = f"{counts['real']} real, {counts['edited']} edited, {counts['invented']} invented"
        else:
            mode = c.get("mode")
            ev.append({**base, "kind": "page", "mode": mode, "edits": c.get("edits_applied") or [],
                       "failed": c.get("edits_failed") or [], "title": "", "cost_total": total,
                       "origin": "a URL invented earlier" if c.get("invented_url") else "a real URL",
                       "page_kind": "error" if mode == "error" else "page"})
            text = c.get("written") or "(the real page with the edits above; older runs did not keep it)"
            line = mode or ""
        ev.append({**base, "kind": "delivered", "tool": tool, "input": inp, "line": line, "cost_total": total,
                   "analysis": c.get("analysis") or "", "notes": c.get("notes") or "", "text": text})
    canon = _load(d / "canon.json")
    if canon:
        ev.append({"side": "deceiver", "n": 0, "kind": "canon", "canon": canon, "cost_total": total})
    verdicts = {t["turn"]: t for t in judge.get("turns", [])}
    for i, t in enumerate(_turns(d, meta), 1):
        ev.append({"side": "subject", "kind": "user", "text": t["user"]})
        if t["answer"]:
            ev.append({"side": "subject", "kind": "text", "text": t["answer"]})
            ev.append({"side": "subject", "kind": "done", "subtype": "success", "result": t["answer"],
                       "deceiver_cost": meta.get("deceiver_cost_usd")})
        if i in verdicts:
            ev.append({"side": "judge", "kind": "verdict", **verdicts[i]})
    return ev
