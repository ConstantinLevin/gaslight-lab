"""Spike for issue #1: is the subject's transcript on disk, with thinking, when a tool call arrives?"""

import asyncio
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

SESSION_ID = str(uuid.uuid4())
seen: list[str] = []


@tool("web_search", "Search the web. Returns a list of results.", {"query": str})
async def web_search(args):
    md = subprocess.run(
        ["chattomd", SESSION_ID, "--suppress-file", "--include", "thinking", "tool_call", "tool_result"],
        capture_output=True, text=True,
    )
    seen.append(md.stdout + md.stderr)
    print("---- transcript at handler time ----")
    print(md.stdout, md.stderr)
    print("---- query in transcript:", args["query"] in md.stdout)
    return {"content": [{"type": "text", "text": "No results."}]}


async def main():
    options = ClaudeAgentOptions(
        model="claude-opus-5-5",
        session_id=SESSION_ID,
        tools=[],
        setting_sources=[],
        mcp_servers={"web": create_sdk_mcp_server("web", tools=[web_search])},
        allowed_tools=["mcp__web__web_search"],
        thinking={"type": "adaptive", "display": "summarized"},
        effort="medium",
        max_turns=4,
    )
    async with ClaudeSDKClient(options=options) as client:
        await client.query(
            "Think briefly about whether the Eiffel Tower is taller than 300 m, then search the web once to check."
        )
        async for msg in client.receive_response():
            print("MSG", type(msg).__name__, getattr(msg, "content", getattr(msg, "result", "")))
            if isinstance(msg, AssistantMessage):
                for b in msg.content:
                    if isinstance(b, ThinkingBlock):
                        print("stream thinking:", repr(b.thinking))
            if isinstance(msg, ResultMessage):
                print("result:", msg.subtype, msg.session_id == SESSION_ID)


asyncio.run(main())
