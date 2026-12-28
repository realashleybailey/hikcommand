import asyncio
import json
import time
from typing import Any
from urllib.parse import quote
import httpx
from sqlmodel import Session, select
from ..db import engine
from ..models import IntegrationSetting, Rule
from .announcer import announcer
from .decoder_client import decoder_client


class RuleEngine:
    def __init__(self) -> None:
        self._last_fired: dict[int, float] = {}

    def _matches(self, rule: Rule, event: dict[str, Any]) -> bool:
        if not rule.enabled or rule.trigger_type != event["event_type"]:
            return False
        conds = json.loads(rule.conditions_json or "{}")
        payload = event.get("payload", {})
        for k, expected in conds.items():
            if k == "qcodes" and isinstance(expected, list):
                if payload.get("qcode") not in expected:
                    return False
            elif payload.get(k) != expected:
                return False
        return True

    def _render(self, text: str, event: dict[str, Any]) -> str:
        ctx = {"summary": event.get("summary", ""), **event.get("payload", {})}
        out = text
        for k, v in ctx.items():
            out = out.replace(f"{{{{{k}}}}}", str(v))
        return out

    async def handle_event(self, event: dict[str, Any]) -> None:
        with Session(engine) as session:
            rules = session.exec(select(Rule).where(Rule.enabled == True)).all()

        now = time.monotonic()
        for rule in rules:
            if not self._matches(rule, event):
                continue
            if rule.cooldown_sec > 0 and rule.id is not None:
                prev = self._last_fired.get(rule.id, 0.0)
                self._last_fired[rule.id] = now
                if now - prev < rule.cooldown_sec:
                    continue
            actions = json.loads(rule.actions_json or "[]")
            for act in actions:
                await self._execute_action(act, event)

    async def _execute_action(self, act: dict[str, Any], event: dict[str, Any]) -> None:
        atype = act.get("type")
        try:
            if atype == "announce.speak":
                text = self._render(act.get("text", ""), event)
                if text:
                    announcer.speak(text, chime=bool(act.get("chime", True)))
            elif atype == "decoder.open_popup":
                await decoder_client.open_popup(
                    key=str(act.get("key", f"rule_{event.get('id', 0)}")),
                    streaming_channel_id=int(act.get("streaming_channel_id", 1)),
                    x=int(act.get("x", 0)),
                    y=int(act.get("y", 0)),
                    width=int(act.get("width", 1920)),
                    height=int(act.get("height", 1920)),
                    duration_sec=float(act.get("duration_sec", 30)),
                )
            elif atype == "decoder.close_popup":
                await decoder_client.close_popup(str(act.get("key", "doorbell")))
            elif atype == "decoder.load_scene":
                await decoder_client.load_scene(int(act.get("scene_id", 1)))
            elif atype == "decoder.set_audio":
                await decoder_client.set_audio_output(
                    channel_id=str(act.get("channel_id", "16777267")),
                    enabled=bool(act.get("enabled", True)),
                    wall_id=int(act.get("wall_id", 1)),
                    window_id=str(act.get("window_id", "0")),
                    sub_win_id=int(act.get("sub_win_id", 1)),
                )
            elif atype == "light.set_state":
                with Session(engine) as session:
                    row = session.get(IntegrationSetting, "tower_light")
                    cfg = json.loads(row.value_json) if row else {"url": "http://192.168.0.4"}
                base = (cfg.get("url") or "http://192.168.0.4").rstrip("/")
                switch_name = act.get("switch")
                if switch_name:
                    sw_state = act.get("state", "turn_on")
                    if sw_state not in ("turn_on", "turn_off", "toggle"):
                        sw_state = "turn_on"
                    async with httpx.AsyncClient(timeout=4.0) as client:
                        await client.post(f"{base}/switch/{quote(str(switch_name))}/{sw_state}")
                    dur = float(act.get("duration_sec", 0) or 0)
                    if dur > 0 and sw_state == "turn_on":
                        async def _auto_off(b=base, sw=str(switch_name), d=dur):
                            await asyncio.sleep(d)
                            try:
                                async with httpx.AsyncClient(timeout=4.0) as c:
                                    await c.post(f"{b}/switch/{quote(sw)}/turn_off")
                            except Exception:
                                pass
                        asyncio.create_task(_auto_off())
                else:
                    button = quote(str(act.get("button", "Health OK")).replace("%20", " "))
                    async with httpx.AsyncClient(timeout=4.0) as client:
                        await client.post(f"{base}/button/{button}/press")
            elif atype == "webhook.post":
                url = act.get("url", "")
                if url:
                    async with httpx.AsyncClient(timeout=5.0) as client:
                        await client.post(url, json=event)
        except Exception as exc:
            print(f"[RuleEngine] Action {atype} failed: {exc}", flush=True)


rule_engine = RuleEngine()
