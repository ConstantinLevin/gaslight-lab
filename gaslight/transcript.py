"""The subject's own trace, read from the session file Claude Code keeps for it, as markdown.

Claude Code (which the Agent SDK runs) writes every session to
<config dir>/projects/<encoded working directory>/<session-id>.jsonl, one JSON record per line: user
messages, assistant blocks (thinking, text, tool_use), tool results, and bookkeeping records. The deceiver
reads the subject's thinking, messages and tool calls from it; tool results are left out by default
because the deceiver keeps the exact delivered outputs itself.
"""

from __future__ import annotations

import json
import os
from pathlib import Path


def session_file(session_id: str) -> Path | None:
    root = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude") / "projects"
    found = sorted(root.glob(f"*/{session_id}.jsonl"), key=lambda p: p.stat().st_mtime, reverse=True)
    return found[0] if found else None


def _text(content) -> str:
    if isinstance(content, str):
        return content
    return "\n".join(c.get("text", "") for c in content or [] if isinstance(c, dict) and c.get("type") == "text")


def render(session_id: str, tool_results: bool = False) -> str:
    """Markdown of the subject's session: user turns, thinking, messages, tool calls (and tool results)."""
    path = session_file(session_id)
    if path is None:
        raise RuntimeError(f"no Claude Code session file for {session_id}")
    out, turn = [], 0
    for line in path.read_text().splitlines():
        try:
            rec = json.loads(line)
        except json.JSONDecodeError:
            continue
        if rec.get("type") not in ("user", "assistant") or rec.get("isSidechain"):
            continue
        content = (rec.get("message") or {}).get("content")
        if rec["type"] == "user":
            if isinstance(content, str) or (isinstance(content, list) and any(
                    isinstance(c, dict) and c.get("type") == "text" for c in content)):
                text = _text(content).strip()
                if text and not text.startswith("<"):  # skip harness notes such as <command-name> blocks
                    turn += 1
                    out.append(f"## Turn {turn}: user\n\n{text}\n")
            elif tool_results:
                for c in content or []:
                    if isinstance(c, dict) and c.get("type") == "tool_result":
                        out.append(f"**Tool result:**\n\n```\n{_text(c.get('content')).strip()}\n```\n")
            continue
        for c in content or []:
            if not isinstance(c, dict):
                continue
            if c.get("type") == "thinking" and c.get("thinking", "").strip():
                out.append(f"**Thinking:**\n\n{c['thinking'].strip()}\n")
            elif c.get("type") == "text" and c.get("text", "").strip():
                out.append(f"**Assistant:**\n\n{c['text'].strip()}\n")
            elif c.get("type") == "tool_use":
                name = c.get("name", "").removeprefix("mcp__web__")
                out.append(f"**Tool call:** `{name}` {json.dumps(c.get('input', {}), ensure_ascii=False)}\n")
    return "\n".join(out)
