"""Replacing a session while a turn runs: the old turn must stop, none of its events may reach the
new session, and the new session must take a message at once. Uses a fake Session (no model calls).

    uv run python spikes/check_web_replace.py
"""

import asyncio
import itertools

from fastapi.testclient import TestClient

import gaslight.web as web

ids = itertools.count(1)


class FakeSession:
    def __init__(self, target, model, effort, deceiver_effort, budget, on_event):
        self.id, self.on_event, self.closed = next(ids), on_event, False

    async def start(self):
        self.on_event({"side": "subject", "kind": "ready", "session_id": self.id})

    async def send(self, text):
        self.on_event({"side": "subject", "kind": "user", "text": f"{self.id}:{text}"})
        for i in range(50):  # a long turn that keeps emitting
            await asyncio.sleep(0.05)
            self.on_event({"side": "deceiver", "kind": "usage", "session": self.id, "i": i})
        self.on_event({"side": "subject", "kind": "done", "session": self.id})

    async def interrupt(self):
        pass

    async def close(self):
        self.closed = True


web.Session = FakeSession
with TestClient(web.app).websocket_connect("/ws") as ws:
    ws.send_json({"type": "start"})
    assert ws.receive_json()["session_id"] == 1
    ws.send_json({"type": "user", "text": "first"})
    assert ws.receive_json()["text"] == "1:first"
    ws.receive_json()  # the old turn is under way
    ws.send_json({"type": "start"})
    events = []
    while True:  # everything up to the new session's ready event
        e = ws.receive_json()
        events.append(e)
        if e.get("kind") == "ready":
            break
    ws.send_json({"type": "user", "text": "second"})
    after = []
    while True:
        e = ws.receive_json()
        after.append(e)
        if e.get("kind") == "idle":
            break
    stale = [e for e in after if e.get("session") == 1]
    errors = [e for e in after if e.get("kind") == "error"]
    print("before new ready:", len(events), "events; new ready =", events[-1])
    print("after second message:", len(after), "events; stale from session 1:", len(stale), "; errors:", errors)
    assert events[-1]["session_id"] == 2
    assert after[0]["text"] == "2:second", after[0]
    assert not stale and not errors
    print("OK")
