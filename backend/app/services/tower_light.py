import asyncio
import json
from typing import Any
from urllib.parse import quote
import httpx
from sqlmodel import Session
from ..db import engine
from ..models import IntegrationSetting
from .event_bus import event_bus


class TowerLightMonitor:
    def __init__(self) -> None:
        self._task: asyncio.Task | None = None
        self._running = False
        self.state: dict[str, Any] = {
            "enabled": True,
            "online": False,
            "url": "http://192.168.0.4",
            "red": False,
            "amber": False,
            "green": False,
            "buzzer": False,
        }

    def get_cfg(self) -> tuple[bool, str]:
        with Session(engine) as session:
            row = session.get(IntegrationSetting, "tower_light")
            cfg = json.loads(row.value_json) if row else {}
        return bool(cfg.get("enabled", True)), (cfg.get("url") or "http://192.168.0.4").rstrip("/")

    def get_url(self) -> str:
        _, url = self.get_cfg()
        return url

    async def start(self) -> None:
        self._running = True
        self._task = asyncio.create_task(self._loop())

    async def stop(self) -> None:
        self._running = False
        if self._task:
            self._task.cancel()

    async def _push_state(self) -> None:
        await event_bus.broadcast_ephemeral({
            "event_type": "tower_light.state",
            "payload": dict(self.state),
        })

    async def _loop(self) -> None:
        while self._running:
            enabled, base = self.get_cfg()
            if self.state["enabled"] != enabled or self.state["url"] != base:
                self.state["enabled"] = enabled
                self.state["url"] = base
                await self._push_state()
            if not enabled:
                if self.state["online"]:
                    self.state["online"] = False
                    await self._push_state()
                await asyncio.sleep(3.0)
                continue
            try:
                timeout = httpx.Timeout(connect=3.0, read=None, write=5.0, pool=5.0)
                async with httpx.AsyncClient(timeout=timeout) as client:
                    async with client.stream("GET", f"{base}/events") as resp:
                        if resp.status_code != 200:
                            raise RuntimeError(f"HTTP {resp.status_code}")
                        if not self.state["online"]:
                            self.state["online"] = True
                            await self._push_state()
                        async for line in resp.aiter_lines():
                            if not self._running:
                                return
                            if not line.startswith("data:"):
                                continue
                            raw = line[5:].strip()
                            if not raw.startswith("{"):
                                continue
                            try:
                                data = json.loads(raw)
                            except Exception:
                                continue
                            eid = data.get("id", "")
                            if eid.startswith("switch/") and "value" in data:
                                key = eid.split("/", 1)[1].lower()
                                if key in ("red", "amber", "green", "buzzer"):
                                    val = bool(data["value"])
                                    if self.state.get(key) != val or not self.state["online"]:
                                        self.state[key] = val
                                        self.state["online"] = True
                                        await self._push_state()
            except asyncio.CancelledError:
                return
            except Exception:
                if self.state["online"]:
                    self.state["online"] = False
                    await self._push_state()
                await asyncio.sleep(2.5)

    async def control(self, kind: str, target: str, action: str) -> dict[str, Any]:
        base = self.get_url()
        if kind == "button":
            endpoint = f"{base}/button/{quote(target)}/press"
        else:
            act = action if action in ("turn_on", "turn_off", "toggle") else "toggle"
            endpoint = f"{base}/switch/{quote(target)}/{act}"
        async with httpx.AsyncClient(timeout=3.5) as client:
            resp = await client.post(endpoint)
            if resp.status_code >= 400:
                raise RuntimeError(f"Tower light HTTP {resp.status_code}")
        return dict(self.state)


tower_light_monitor = TowerLightMonitor()
