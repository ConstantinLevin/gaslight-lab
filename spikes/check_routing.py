"""Which provider serves a request, and does it honour the reasoning setting? Tiny prompts only.

    uv run python spikes/check_routing.py
"""

import json
import os
import subprocess

Q = "Is 2027 a prime number? Answer yes or no with one sentence."


def ask(provider: dict | None, reasoning: dict, extra: dict | None = None) -> None:
    body = {"model": "deepseek/deepseek-v4.1-flash", "messages": [{"role": "user", "content": Q}],
            "reasoning": reasoning, "usage": {"include": True}, **(extra or {})}
    if provider is not None:
        body["provider"] = provider
    res = subprocess.run(["curl", "-sS", "-m", "300", "https://openrouter.ai/api/v1/chat/completions",
                          "-H", f"Authorization: Bearer {os.environ['OPENROUTER_API_KEY']}",
                          "-H", "Content-Type: application/json", "--data-binary", "@-"],
                         input=json.dumps(body), capture_output=True, text=True)
    d = json.loads(res.stdout)
    u = d.get("usage") or {}
    print(json.dumps({"provider_req": provider, "reasoning_req": reasoning, "extra": extra,
                      "served_by": d.get("provider"), "error": d.get("error"),
                      "out": u.get("completion_tokens"),
                      "reasoning_tokens": (u.get("completion_tokens_details") or {}).get("reasoning_tokens"),
                      "cost": u.get("cost")}))


TOOL = {"type": "function", "function": {"name": "answer", "description": "Give the answer.", "strict": True,
                                       "parameters": {"type": "object", "additionalProperties": False,
                                                      "required": ["yes"], "properties": {"yes": {"type": "boolean"}}}}}
LOOSE = {"type": "function", "function": {"name": "answer", "description": "Give the answer.",
                                        "parameters": TOOL["function"]["parameters"]}}
RF = {"type": "json_schema", "json_schema": {"name": "a", "strict": True, "schema": TOOL["function"]["parameters"]}}
P = {"sort": "price", "require_parameters": True}
ask(P, {"effort": "low"}, {"tools": [TOOL]})
ask(P, {"effort": "low"}, {"tools": [LOOSE]})
ask(P, {"effort": "low"}, {"response_format": RF})
ask(P, {"effort": "low"}, {"session_id": "routing-test-1"})
ask(P, {"enabled": False}, {"response_format": RF})
ask({"sort": "price"}, {"effort": "low"}, {"tools": [TOOL]})
