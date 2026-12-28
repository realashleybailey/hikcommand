import asyncio
import json
from typing import Any, Callable, Coroutine
from fastapi import WebSocket
from sqlmodel import Session
from ..db import engine
from ..models import EventLog


class EventBus:
    def __init__(self) -> None:
        self._ws_clients: set[WebSocket] = set()
        self._subscribers: list[Callable[[dict[str, Any]], Coroutine[Any, Any, None]]] = []

    def subscribe(self, fn: Callable[[dict[str, Any]], Coroutine[Any, Any, None]]) -> None:
        self._subscribers.append(fn)

    async def connect_ws(self, ws: WebSocket) -> None:
        await ws.accept()
        self._ws_clients.add(ws)

    def disconnect_ws(self, ws: WebSocket) -> None:
        self._ws_clients.discard(ws)

    async def emit(self, event_type: str, source: str, summary: str, severity: str = "info", payload: dict[str, Any] | None = None) -> dict[str, Any]:
        payload = payload or {}
        row = EventLog(
            event_type=event_type,
            source=source,
            severity=severity,
            summary=summary,
            payload_json=json.dumps(payload),
        )
        with Session(engine) as session:
            session.add(row)
            session.commit()
            session.refresh(row)

        event_dict = {
            "id": row.id,
            "event_type": row.event_type,
            "source": row.source,
            "severity": row.severity,
            "summary": row.summary,
            "payload": payload,
            "created_at": row.created_at.isoformat(),
        }

        dead: list[WebSocket] = []
        for ws in list(self._ws_clients):
            try:
                await ws.send_json(event_dict)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self._ws_clients.discard(ws)

        for fn in self._subscribers:
            asyncio.create_task(self._safe_call(fn, event_dict))
        return event_dict

    async def broadcast_ephemeral(self, payload: dict[str, Any]) -> None:
        dead: list[WebSocket] = []
        for ws in list(self._ws_clients):
            try:
                await ws.send_json(payload)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self._ws_clients.discard(ws)

    async def _safe_call(self, fn, event_dict: dict[str, Any]) -> None:
        try:
            await fn(event_dict)
        except Exception as exc:
            print(f"[EventBus] subscriber error: {exc}", flush=True)


event_bus = EventBus()
