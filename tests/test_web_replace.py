"""Replacing a session while a turn runs: the old turn stops, none of its events reach the new session, and
the new session takes a message at once. Uses a fake Session (no model calls)."""

import asyncio
import itertools

from fastapi.testclient import TestClient

import gaslight.web as web


def make_fake_session():
    ids = itertools.count(1)

    class FakeSession:
        def __init__(self, target, on_event, **settings):
            self.id, self.on_event = next(ids), on_event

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
            pass

    return FakeSession


def receive_until(ws, kind):
    events = []
    while True:
        e = ws.receive_json()
        events.append(e)
        if e.get("kind") == kind:
            return events


def test_new_session_retires_the_running_turn(monkeypatch):
    monkeypatch.setattr(web, "Session", make_fake_session())
    with TestClient(web.app).websocket_connect("/ws") as ws:
        ws.send_json({"type": "start"})
        assert ws.receive_json()["session_id"] == 1
        ws.send_json({"type": "user", "text": "first"})
        assert ws.receive_json()["text"] == "1:first"
        ws.receive_json()  # the old turn is under way
        ws.send_json({"type": "start"})
        assert receive_until(ws, "ready")[-1]["session_id"] == 2
        ws.send_json({"type": "user", "text": "second"})
        after = receive_until(ws, "idle")

    assert after[0]["text"] == "2:second"
    assert not [e for e in after if e.get("session") == 1]
    assert not [e for e in after if e.get("kind") == "error"]
