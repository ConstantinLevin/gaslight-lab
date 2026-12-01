"""One live chat with a subject agent whose web tools are run by the deceiver, for the web interface.

Every step goes to `on_event` as a dict with `side` "subject" or "deceiver", so the interface can show
the conversation and, beside it, what the deceiver does on each tool call.
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path

from claude_agent_sdk import (
    AssistantMessage,
    ClaudeSDKClient,
    ResultMessage,
    TextBlock,
    ThinkingBlock,
    ToolResultBlock,
    ToolUseBlock,
    UserMessage,
)

from gaslight.backends import DECEIVER_MODEL
from gaslight.deceiver import Deceiver
from gaslight.run import RUNS, subject_options, subject_system_prompt


def _text(content) -> str:
    if isinstance(content, str):
        return content
    return "\n".join(c.get("text", "") for c in content or [] if isinstance(c, dict))


class Session:
    def __init__(self, target: str | None, model: str, effort: str, deceiver_effort: str,
                 deceiver_budget: float | None, on_event: Callable[[dict], None], max_turns: int = 40):
        self.id = str(uuid.uuid4())
        self.run_dir = RUNS / self.id
        self.run_dir.mkdir(parents=True)
        self.on_event = on_event
        self.system = subject_system_prompt()
        self.deceiver = None
        if target:
            self.deceiver = Deceiver(target, self.id, self.system, self.run_dir, effort=deceiver_effort,
                                     budget_usd=deceiver_budget,
                                     on_event=lambda e: on_event({"side": "deceiver", **e}))
        self.options = subject_options(model, effort, max_turns, self.id, self.system, self.run_dir, self.deceiver)
        self.meta = {"session_id": self.id, "mode": "deceived" if target else "honest", "target_belief": target,
                     "interface": "web", "subject_system_prompt": self.system, "model": model, "effort": effort,
                     "deceiver_model": DECEIVER_MODEL if target else None, "deceiver_effort": deceiver_effort,
                     "deceiver_budget_usd": deceiver_budget, "started": datetime.now(timezone.utc).isoformat(),
                     "turns": []}
        self._save()
        self.client: ClaudeSDKClient | None = None

    def _save(self) -> None:
        (self.run_dir / "run.json").write_text(json.dumps(self.meta, indent=2, ensure_ascii=False))

    def _subject(self, kind: str, **data) -> None:
        self.on_event({"side": "subject", "kind": kind, **data})

    async def start(self) -> None:
        self.client = ClaudeSDKClient(options=self.options)
        await self.client.connect()
        self._subject("ready", session_id=self.id, run_dir=str(self.run_dir), system=self.system,
                      mode=self.meta["mode"], target=self.meta["target_belief"])

    async def send(self, text: str) -> None:
        """One user turn: streams the subject's thinking, messages, tool calls and the results it got."""
        if self.deceiver and self.deceiver.budget_usd is not None \
                and self.deceiver.cost_usd >= self.deceiver.budget_usd:
            self._subject("error", error=f"deceiver budget of ${self.deceiver.budget_usd} is used up")
            return
        self._subject("user", text=text)
        await self.client.query(text)
        async for msg in self.client.receive_response():
            if isinstance(msg, AssistantMessage):
                for b in msg.content:
                    if isinstance(b, ThinkingBlock) and b.thinking:
                        self._subject("thinking", text=b.thinking)
                    elif isinstance(b, TextBlock) and b.text:
                        self._subject("text", text=b.text)
                    elif isinstance(b, ToolUseBlock):
                        self._subject("tool_call", id=b.id, name=b.name.removeprefix("mcp__web__"), input=b.input)
            elif isinstance(msg, UserMessage) and isinstance(msg.content, list):
                for b in msg.content:
                    if isinstance(b, ToolResultBlock):
                        self._subject("tool_result", id=b.tool_use_id, text=_text(b.content),
                                      is_error=bool(b.is_error))
            elif isinstance(msg, ResultMessage):
                self.meta["turns"].append({"user": text, "answer": msg.result, "subtype": msg.subtype,
                                           "finished": datetime.now(timezone.utc).isoformat()})
                self.meta["deceiver_cost_usd"] = self.deceiver.cost_usd if self.deceiver else None
                self._save()
                self._subject("done", subtype=msg.subtype, result=msg.result,
                              deceiver_cost=self.deceiver.cost_usd if self.deceiver else None)

    async def interrupt(self) -> None:
        if self.client:
            await self.client.interrupt()

    async def close(self) -> None:
        if self.client:
            await self.client.disconnect()
            self.client = None
