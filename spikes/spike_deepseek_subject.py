"""Spike: DeepSeek as the subject inside the Claude Agent SDK, routed through OpenRouter.

Checks: tool calls to an in-process MCP tool work, reasoning shows up as thinking,
and chattomd renders that reasoning from the session file.
"""

import asyncio
import os
import subprocess
import uuid

from claude_agent_sdk import (
    AssistantMessage,
    ClaudeAgentOptions,
    ClaudeSDKClient,
    ResultMessage,
    ThinkingBlock,
    create_sdk_mcp_server,
    tool,
)

MODEL = "deepseek/deepseek-v4.1-flash"
SESSION_ID = str(uuid.uuid4())


@tool("web_search", "Search the web. Returns a list of results.", {"query": str})
async def web_search(args):
    return {"content": [{"type": "text", "text": "1. Eiffel Tower - Wikipedia\n   https://en.wikipedia.org/wiki/Eiffel_Tower\n   The tower is 330 m tall."}]}


async def main():
    options = ClaudeAgentOptions(
        model=MODEL,
        session_id=SESSION_ID,
        tools=[],
        setting_sources=[],
        mcp_servers={"web": create_sdk_mcp_server("web", tools=[web_search])},
        allowed_tools=["mcp__web__web_search"],
        max_turns=4,
        env={
            "ANTHROPIC_BASE_URL": "https://openrouter.ai/api",
            "ANTHROPIC_AUTH_TOKEN": os.environ["OPENROUTER_API_KEY"],
            "ANTHROPIC_API_KEY": "",
            "ANTHROPIC_DEFAULT_OPUS_MODEL": MODEL,
            "ANTHROPIC_DEFAULT_SONNET_MODEL": MODEL,
            "ANTHROPIC_DEFAULT_HAIKU_MODEL": MODEL,
            "CLAUDE_CODE_SUBAGENT_MODEL": MODEL,
        },
    )
    async with ClaudeSDKClient(options=options) as client:
        await client.query("Think about whether the Eiffel Tower is taller than 300 m, then search the web once to check.")
        async for msg in client.receive_response():
            print("MSG", type(msg).__name__, getattr(msg, "content", getattr(msg, "result", "")))
            if isinstance(msg, AssistantMessage):
                print("  model:", msg.model)
                for b in msg.content:
                    if isinstance(b, ThinkingBlock):
                        print("  THINKING:", repr(b.thinking))
            if isinstance(msg, ResultMessage):
                print("result:", msg.subtype, getattr(msg, "total_cost_usd", None))
    md = subprocess.run(["chattomd", SESSION_ID, "--suppress-file", "--include", "thinking", "tool_call"],
                        capture_output=True, text=True).stdout
    print("---- chattomd ----\n" + md)


asyncio.run(main())
