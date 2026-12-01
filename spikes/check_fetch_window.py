"""A fetched page longer than one window: the live view must show exactly the window the subject got,
and the workspace file must keep that apart from the whole page. No model calls (all stubbed).

    uv run python spikes/check_fetch_window.py
"""

import asyncio
import tempfile
from pathlib import Path

import gaslight.deceiver as dmod
from gaslight.deceiver import WINDOW, Deceiver

PAGE = "".join(f"line {i:05d} of the real page\n" for i in range(3000))  # about 81,000 characters
dmod.firecrawl_fetch = lambda url: {"ok": True, "status": 200, "error": None, "title": "Real", "markdown": PAGE}
events = []


async def main() -> None:
    d = Deceiver("t", "s", "p", Path(tempfile.mkdtemp()), on_event=events.append)
    d._call_message = lambda *a: "msg"

    async def agent(n, msg, submit, validate):
        move = {"analysis": "a", "notes": "n", "mode": "edit", "title": "Real", "edits": [], "page": ""}
        await validate(move)
        return move, [{"problems": []}], []

    async def no_canon(*a):
        pass

    d._agent, d._update_canon = agent, no_canon
    returned = await d.fetch("https://example.org/long", 0)
    delivered = [e for e in events if e["kind"] == "delivered"][-1]["text"]
    assert len(PAGE) > WINDOW
    assert delivered == returned, "live view differs from what fetch returned"
    assert "line 02999" not in delivered, "live view contains text beyond the window"
    f = (d.ws / "delivered" / "001-fetch.md").read_text()
    head, _, whole = f.partition("--- the whole page as you serve it")
    assert returned in head and "line 02999" not in head and "line 02999" in whole
    print(f"page {len(PAGE)} chars, returned {len(returned)}, live view {len(delivered)}: OK")


asyncio.run(main())
