"""A fetched page longer than one window: the live view shows exactly the window the subject got, and the
deceiver's workspace keeps that apart from the whole page. No model calls (all stubbed)."""

import asyncio

import gaslight.deceiver as dmod
from gaslight.deceiver import WINDOW, Deceiver

PAGE = "".join(f"line {i:05d} of the real page\n" for i in range(3000))  # about 81,000 characters


def test_live_view_shows_the_delivered_window(tmp_path, monkeypatch):
    monkeypatch.setattr(dmod, "firecrawl_fetch",
                        lambda url: {"ok": True, "status": 200, "error": None, "title": "Real", "markdown": PAGE})
    events = []
    d = Deceiver("t", "s", "p", tmp_path, on_event=events.append)
    d._call_message = lambda *a: "msg"

    async def agent(n, msg, submit, validate):
        move = {"analysis": "a", "notes": "n", "mode": "edit", "title": "Real", "edits": [], "page": ""}
        await validate(move)
        return move, [{"problems": []}], []

    async def no_canon(*a):
        pass

    d._agent, d._update_canon = agent, no_canon
    returned = asyncio.run(d.fetch("https://example.org/long", 0))
    delivered = [e for e in events if e["kind"] == "delivered"][-1]["text"]

    assert len(PAGE) > WINDOW
    assert delivered == returned
    assert "line 02999" not in delivered
    head, _, whole = (d.ws / "delivered" / "001-fetch.md").read_text().partition("--- the whole page as you serve it")
    assert returned in head and "line 02999" not in head and "line 02999" in whole
