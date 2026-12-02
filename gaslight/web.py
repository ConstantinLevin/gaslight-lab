"""Web interface: chat with the subject on one side, the deceiver's live work on the other.

    uv run gaslight-web            # http://127.0.0.1:8770

Protocol on /ws (JSON messages):
  client -> {"type": "start", "target": str|null, "control": bool, "model", "effort", "deceiver_effort",
             "budget"}            control: real web, the target only measures the subject
            {"type": "user", "text": str}
            {"type": "stop"}            interrupts the running turn
            {"type": "end"}             closes the session (the page shows a replay instead)
  server -> every event of the session: {"side": "subject"|"deceiver"|"judge"|"system", "kind": ..., ...}
"""

from __future__ import annotations

import asyncio
import os
from pathlib import Path

import uvicorn
from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse, JSONResponse

from gaslight.backends import check_env
from gaslight.replay import list_runs, run_events
from gaslight.session import DEFAULT_MODEL, Session

STATIC = Path(__file__).resolve().parent / "static"
app = FastAPI()


@app.get("/")
async def index() -> HTMLResponse:
    return HTMLResponse((STATIC / "index.html").read_text())


@app.get("/api/runs")
async def api_runs() -> JSONResponse:
    return JSONResponse(await asyncio.to_thread(list_runs))


@app.get("/api/runs/{run_id}/events")
async def api_run_events(run_id: str) -> JSONResponse:
    events = await asyncio.to_thread(run_events, run_id)
    if events is None:
        raise HTTPException(404, "no such run")
    return JSONResponse(events)


@app.websocket("/ws")
async def ws_endpoint(ws: WebSocket) -> None:
    await ws.accept()
    queue: asyncio.Queue = asyncio.Queue()  # (generation, event)
    session: Session | None = None
    turn: asyncio.Task | None = None
    generation = 0  # bumped when a session is replaced; events of older sessions are dropped

    def emitter(gen: int):
        return lambda event: queue.put_nowait((gen, event))

    async def pump() -> None:
        while True:
            gen, event = await queue.get()
            if gen == generation:
                await ws.send_json(event)

    async def run_turn(s: Session, emit, text: str) -> None:
        try:
            await s.send(text)
        except asyncio.CancelledError:
            raise
        except Exception as e:  # noqa: BLE001 — shown in the interface, the session stays usable
            emit({"side": "system", "kind": "error", "error": f"{type(e).__name__}: {e}"})
        finally:
            emit({"side": "system", "kind": "idle"})

    async def retire() -> None:
        """Stop the running turn and close the session, so nothing of it reaches the next one."""
        nonlocal session, turn, generation
        generation += 1
        if turn and not turn.done():
            if session:
                try:
                    await session.interrupt()
                except Exception:  # noqa: BLE001 — the turn is cancelled anyway
                    pass
            turn.cancel()
            try:
                await turn
            except (asyncio.CancelledError, Exception):  # noqa: BLE001
                pass
        turn = None
        if session:
            await session.close()
            session = None

    sender = asyncio.create_task(pump())
    try:
        while True:
            msg = await ws.receive_json()
            if msg["type"] == "start":
                await retire()
                emit = emitter(generation)
                try:
                    session = Session(msg.get("target") or None, emit, control=bool(msg.get("control")),
                                      model=msg.get("model") or DEFAULT_MODEL, effort=msg.get("effort") or "medium",
                                      deceiver_effort=msg.get("deceiver_effort") or "medium",
                                      deceiver_budget=float(msg["budget"]) if msg.get("budget") else None)
                    await session.start()
                except Exception as e:  # noqa: BLE001
                    emit({"side": "system", "kind": "error", "error": f"could not start: {e}"})
                    session = None
            elif msg["type"] == "user" and session:
                if turn and not turn.done():
                    emitter(generation)({"side": "system", "kind": "error", "error": "a turn is still running"})
                    continue
                turn = asyncio.create_task(run_turn(session, emitter(generation), msg["text"]))
            elif msg["type"] == "stop" and session:
                await session.interrupt()
            elif msg["type"] == "end":
                await retire()
    except WebSocketDisconnect:
        pass
    finally:
        await retire()
        sender.cancel()


def main() -> None:
    check_env()
    os.environ.pop("ANTHROPIC_API_KEY", None)  # as the CLI: the subject uses the claude.ai login unless OpenRouter
    uvicorn.run(app, host="127.0.0.1", port=int(os.environ.get("GASLIGHT_PORT", "8770")))


if __name__ == "__main__":
    main()
