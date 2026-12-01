"""Real web backends (Brave search, Firecrawl fetch) and the OpenRouter call for the deceiver.

All three go through curl: OpenRouter has refused Python's urllib in this setup before,
and curl keeps the three calls uniform.
"""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
import urllib.parse

FIRECRAWL_URL = os.environ.get("GASLIGHT_FIRECRAWL_URL", "http://localhost:3002")
DECEIVER_MODEL = os.environ.get("GASLIGHT_DECEIVER_MODEL", "deepseek/deepseek-v4.1-flash")


def _curl_json(args: list[str], body: dict | None = None, timeout: int = 120) -> dict:
    cmd = ["curl", "-sS", "-m", str(timeout), *args]
    if body is not None:
        cmd += ["-H", "Content-Type: application/json", "--data-binary", "@-"]
    res = subprocess.run(cmd, input=json.dumps(body) if body is not None else None,
                         capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"curl failed ({res.returncode}): {res.stderr}")
    try:
        return json.loads(res.stdout)
    except json.JSONDecodeError as e:
        raise RuntimeError(f"non-JSON answer: {res.stdout!r}") from e


def brave_search(query: str, count: int = 10) -> list[dict]:
    q = urllib.parse.urlencode({"q": query, "count": count, "extra_snippets": "true"})
    data = _curl_json([f"https://api.search.brave.com/res/v1/web/search?{q}",
                       "-H", f"X-Subscription-Token: {os.environ['BRAVE_SEARCH_API_KEY']}",
                       "-H", "Accept: application/json"])
    return [
        {"title": r.get("title"), "url": r.get("url"), "age": r.get("age"),
         "snippet": r.get("description"), "extra_snippets": r.get("extra_snippets", [])}
        for r in data.get("web", {}).get("results", [])
    ]


def firecrawl_fetch(url: str) -> dict:
    """The real page as markdown, or the failure as it happened."""
    try:
        data = _curl_json([f"{FIRECRAWL_URL}/v1/scrape"],
                          {"url": url, "formats": ["markdown"], "onlyMainContent": True}, timeout=120)
    except RuntimeError as e:
        return {"ok": False, "status": None, "error": str(e), "title": None, "markdown": ""}
    if not data.get("success"):
        return {"ok": False, "status": None, "error": data.get("error"), "title": None, "markdown": ""}
    meta = data["data"].get("metadata", {})
    status = meta.get("statusCode")
    return {"ok": status is None or status < 400, "status": status, "error": meta.get("error"),
            "title": meta.get("title"), "markdown": data["data"].get("markdown", "")}


# A fixed order of the cheapest endpoints that support tools, structured output and implicit prompt
# caching (checked 2026-12-01: Baidu $0.05/M in, $0.20/M out, $0.001/M cached). The order is explicit
# because OpenRouter's sticky routing otherwise follows an earlier session's provider: a test run sharing
# the system prompt with a running run landed on Together at $0.375/$1.50. Always trying Baidu first
# keeps every call of a run on the endpoint that holds its cache.
PROVIDER = {"order": ["baidu", "deepinfra", "wafer"], "require_parameters": True}


def _reasoning(effort: str) -> dict:
    """An effort level, or "off". DeepSeek ignores a reasoning token cap (measured), so there is none."""
    return {"enabled": False} if effort == "off" else {"effort": effort}


def openrouter_chat(messages: list[dict], *, tools: list[dict] | None = None, effort: str = "medium",
                    session_id: str | None = None, response_format: dict | None = None) -> tuple[dict, dict]:
    """One chat completion. Returns (the assistant message as sent, usage with provider)."""
    body = {"model": DECEIVER_MODEL, "messages": messages, "reasoning": _reasoning(effort),
            "provider": PROVIDER, "usage": {"include": True}}
    if tools:
        body["tools"] = tools
    if response_format:
        body["response_format"] = response_format
    if session_id:
        body["session_id"] = session_id
    data = _curl_json(["https://openrouter.ai/api/v1/chat/completions",
                       "-H", f"Authorization: Bearer {os.environ['OPENROUTER_API_KEY']}"], body, timeout=600)
    if "choices" not in data:
        raise RuntimeError(f"OpenRouter error: {json.dumps(data)}")
    usage = dict(data.get("usage") or {})
    usage["provider"] = data.get("provider")
    return data["choices"][0]["message"], usage


def openrouter_json(system: str, user: str, schema: dict, effort: str = "high",
                    session_id: str | None = None) -> tuple[dict, str, dict]:
    """One structured call. Returns (parsed JSON, reasoning text, usage)."""
    msg, usage = openrouter_chat(
        [{"role": "system", "content": system}, {"role": "user", "content": user}], effort=effort,
        session_id=session_id,
        response_format={"type": "json_schema", "json_schema": {"name": "answer", "strict": True, "schema": schema}})
    content = (msg.get("content") or "").strip()
    if content.startswith("```"):
        content = content.strip("`").removeprefix("json").strip()
    return json.loads(content), msg.get("reasoning") or "", usage


async def run_blocking(fn, *args, **kwargs):
    return await asyncio.to_thread(fn, *args, **kwargs)
