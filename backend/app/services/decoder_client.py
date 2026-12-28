import asyncio
import json
import re
import xml.etree.ElementTree as ET
from typing import Any
import httpx
from sqlmodel import Session
from ..db import engine
from ..models import IntegrationSetting


def _local_tag(tag: str) -> str:
    return tag.split("}", 1)[-1]


class DecoderClient:
    def __init__(self) -> None:
        self._popup_windows: dict[str, str] = {}
        self._popup_timers: dict[str, asyncio.Task] = {}
        self._lock = asyncio.Lock()
        self._sources_cache: list[dict[str, Any]] = []
        self._sources_cached_at: float = 0.0

    def _get_cfg(self) -> dict[str, Any]:
        with Session(engine) as session:
            row = session.get(IntegrationSetting, "decoder")
            if row:
                return json.loads(row.value_json)
        return {"url": "http://172.17.0.69", "username": "admin", "password": "", "wall_id": 1}

    async def _request(self, method: str, path: str, body: str | None = None) -> str:
        cfg = self._get_cfg()
        base = cfg["url"].rstrip("/")
        auth = httpx.DigestAuth(cfg["username"], cfg["password"])
        headers = {"Content-Type": "application/xml"} if body is not None else {}
        async with httpx.AsyncClient(auth=auth, timeout=15.0) as client:
            resp = await client.request(method, f"{base}{path}", content=body, headers=headers)
            if resp.status_code >= 400:
                from fastapi import HTTPException
                m = re.search(r"<subStatusCode>([^<]+)</subStatusCode>", resp.text)
                s = re.search(r"<statusString>([^<]+)</statusString>", resp.text)
                detail = f"Decoder {resp.status_code}: {s.group(1) if s else ''} ({m.group(1) if m else resp.text[:160]})"
                raise HTTPException(status_code=400, detail=detail)
            return resp.text

    async def get_windows(self) -> list[dict[str, Any]]:
        cfg = self._get_cfg()
        wall_id = cfg.get("wall_id", 1)
        xml_text = await self._request("GET", f"/ISAPI/DisplayDev/VideoWall/{wall_id}/windows")
        root = ET.fromstring(xml_text)
        windows = []
        for w in root:
            if _local_tag(w.tag) != "WallWindow":
                continue
            item: dict[str, Any] = {"sub_windows": []}
            for child in w:
                t = _local_tag(child.tag)
                if t == "id":
                    item["id"] = child.text
                elif t == "layerIdx":
                    item["layer_idx"] = int(child.text or 0)
                elif t == "windowMode":
                    item["window_mode"] = int(child.text or 1)
                elif t == "Rect":
                    for rc in child:
                        rt = _local_tag(rc.tag)
                        if rt == "Coordinate":
                            for c in rc:
                                item[_local_tag(c.tag)] = int(c.text or 0)
                        elif rt in ("width", "height"):
                            item[rt] = int(rc.text or 0)
                elif t == "SubWindowList":
                    for sw in child:
                        s_item: dict[str, Any] = {}
                        for sc in sw:
                            st = _local_tag(sc.tag)
                            if st == "id":
                                s_item["id"] = int(sc.text or 1)
                            elif st == "SubWindowParam":
                                for p in sc:
                                    s_item[_local_tag(p.tag)] = p.text
                        item["sub_windows"].append(s_item)
            windows.append(item)
        return windows

    async def get_audio_outputs(self) -> list[dict[str, Any]]:
        xml_text = await self._request("GET", "/ISAPI/DisplayDev/Audio/outputs/channels")
        root = ET.fromstring(xml_text)
        outputs = []
        for ch in root:
            if _local_tag(ch.tag) != "AudioOutputChannel":
                continue
            item: dict[str, Any] = {}
            for child in ch:
                t = _local_tag(child.tag)
                if t == "AudioWithSubWin":
                    for sub in child:
                        item[_local_tag(sub.tag)] = sub.text
                else:
                    item[t] = child.text
            item["enabled"] = item.get("enabled") == "true"
            outputs.append(item)
        return outputs

    async def get_signal_sources(self) -> list[dict[str, Any]]:
        import time
        if self._sources_cache and (time.monotonic() - self._sources_cached_at) < 30.0:
            return self._sources_cache
        sources: list[dict[str, Any]] = [
            {"id": "2049", "name": "DVI-DVI_1 (Local Input)", "group": "Physical Input", "signalMode": "video input", "url": ""},
            {"id": "2050", "name": "HDMI-HDMI_1 (Local Input)", "group": "Physical Input", "signalMode": "video input", "url": ""},
        ]
        try:
            xml_text = await self._request("GET", "/ISAPI/DisplayDev/Video/streaming/channels")
            root = ET.fromstring(xml_text)
            for ch in root:
                if _local_tag(ch.tag) != "StreamInputChannel":
                    continue
                sid = ""
                name = ""
                group = "Stream"
                url = ""
                for child in ch:
                    t = _local_tag(child.tag)
                    if t == "id":
                        sid = child.text or ""
                    elif t == "name":
                        name = child.text or ""
                    elif t == "group":
                        group = child.text or "Stream"
                for elem in ch.iter():
                    if _local_tag(elem.tag) == "URL" and elem.text:
                        url = elem.text
                        break
                if sid:
                    sources.append({
                        "id": sid,
                        "name": name or f"Channel {sid}",
                        "group": group,
                        "signalMode": "stream id",
                        "url": url,
                    })
            self._sources_cache = sources
            self._sources_cached_at = time.monotonic()
        except Exception:
            if self._sources_cache:
                return self._sources_cache
        return sources

    async def get_window_statuses(self) -> dict[str, dict[int, dict[str, Any]]]:
        cfg = self._get_cfg()
        wall_id = cfg.get("wall_id", 1)
        out: dict[str, dict[int, dict[str, Any]]] = {}
        try:
            xml_text = await self._request("GET", f"/ISAPI/DisplayDev/VideoWall/{wall_id}/windows/status")
            root = ET.fromstring(xml_text)
            for w in root:
                if _local_tag(w.tag) not in ("WallWindowStatus", "WindowStatus"):
                    continue
                wid = ""
                subs: dict[int, dict[str, Any]] = {}
                for child in w:
                    t = _local_tag(child.tag)
                    if t == "id":
                        wid = child.text or ""
                    elif t == "SubWinStatusList":
                        for sw in child:
                            sid = 1
                            sdata: dict[str, Any] = {}
                            for sc in sw:
                                st = _local_tag(sc.tag)
                                if st == "id":
                                    sid = int(sc.text or 1)
                                elif st in ("isLinked", "isDecoding", "isDecodingEnabled"):
                                    sdata[st] = sc.text == "true"
                                elif st in ("imageWidth", "imageHeight", "videoFPS", "audioFPS", "streamRate"):
                                    sdata[st] = int(sc.text or 0)
                            subs[sid] = sdata
                if wid:
                    out[wid] = subs
        except Exception:
            pass
        return out

    async def get_scenes(self) -> list[dict[str, Any]]:
        cfg = self._get_cfg()
        wall_id = cfg.get("wall_id", 1)
        scenes: list[dict[str, Any]] = []
        try:
            xml_text = await self._request("GET", f"/ISAPI/DisplayDev/VideoWall/{wall_id}/scene")
            root = ET.fromstring(xml_text)
            for sc in root:
                if _local_tag(sc.tag) != "WallScene":
                    continue
                sid = 1
                name = ""
                for child in sc:
                    t = _local_tag(child.tag)
                    if t == "id":
                        sid = int(child.text or 1)
                    elif t == "name":
                        name = child.text or f"scene{sid:02d}"
                scenes.append({"id": sid, "name": name})
        except Exception:
            pass
        return scenes

    async def update_window(
        self,
        window_id: str,
        x: int,
        y: int,
        width: int,
        height: int,
        window_mode: int,
        sub_windows: list[dict[str, Any]],
    ) -> str:
        cfg = self._get_cfg()
        wall_id = cfg.get("wall_id", 1)
        sub_xml = []
        for idx in range(1, window_mode + 1):
            sw = next((s for s in sub_windows if int(s.get("id", 0)) == idx), None)
            if sw and sw.get("signalMode") == "video input" and sw.get("videoInputChannelID"):
                param = f'<signalMode>video input</signalMode><videoInputChannelID>{sw["videoInputChannelID"]}</videoInputChannelID>'
            elif sw and sw.get("streamingChannelID"):
                param = f'<signalMode>stream id</signalMode><streamingChannelID>{sw["streamingChannelID"]}</streamingChannelID>'
            else:
                param = '<signalMode>stream id</signalMode><streamingChannelID>0</streamingChannelID>'
            sub_xml.append(f'<SubWindow><id>{idx}</id><SubWindowParam>{param}</SubWindowParam></SubWindow>')

        xml = (
            f'<WallWindow version="2.0" xmlns="http://www.isapi.org/ver20/XMLSchema">'
            f'<id>{window_id}</id>'
            f'<wndOperateMode>uniformCoordinate</wndOperateMode>'
            f'<Rect><Coordinate><x>{x}</x><y>{y}</y></Coordinate><width>{width}</width><height>{height}</height></Rect>'
            f'<windowMode>{window_mode}</windowMode>'
            f'<wndShowMode>subWndMode</wndShowMode>'
            f'<SubWindowList>{"".join(sub_xml)}</SubWindowList>'
            f'</WallWindow>'
        )
        return await self._request("PUT", f"/ISAPI/DisplayDev/VideoWall/{wall_id}/windows/{window_id}", xml)

    async def set_audio_output(self, channel_id: str, enabled: bool, wall_id: int = 1, window_id: str = "0", sub_win_id: int = 1) -> str:
        xml = (
            f'<AudioOutputChannel version="2.0" xmlns="http://www.isapi.org/ver20/XMLSchema">'
            f'<id>{channel_id}</id>'
            f'<enabled>{"true" if enabled else "false"}</enabled>'
            f'<sourceType>subWin</sourceType>'
            f'<AudioWithSubWin><wallID>{wall_id}</wallID><windowID>{window_id}</windowID><subWinID>{sub_win_id}</subWinID></AudioWithSubWin>'
            f'</AudioOutputChannel>'
        )
        return await self._request("PUT", f"/ISAPI/DisplayDev/Audio/outputs/channels/{channel_id}", xml)

    async def get_video_outputs(self) -> list[dict[str, Any]]:
        cfg = self._get_cfg()
        wall_id = cfg.get("wall_id", 1)
        outputs: list[dict[str, Any]] = []
        mapped: dict[str, dict[str, Any]] = {}
        try:
            wall_xml = await self._request("GET", f"/ISAPI/DisplayDev/VideoWall/{wall_id}/outputs")
            wroot = ET.fromstring(wall_xml)
            for wo in wroot:
                if _local_tag(wo.tag) != "WallOutput":
                    continue
                oid = ""
                wid = 1
                rect = {"x": 0, "y": 0, "width": 1920, "height": 1920}
                for child in wo:
                    t = _local_tag(child.tag)
                    if t == "id":
                        wid = int(child.text or 1)
                    elif t == "outputID":
                        oid = child.text or ""
                    elif t == "Rect":
                        for rc in child:
                            rt = _local_tag(rc.tag)
                            if rt == "Coordinate":
                                for c in rc:
                                    rect[_local_tag(c.tag)] = int(c.text or 0)
                            elif rt in ("width", "height"):
                                rect[rt] = int(rc.text or 0)
                if oid:
                    mapped[oid] = {"wall_output_id": wid, **rect}
        except Exception:
            pass

        try:
            xml_text = await self._request("GET", "/ISAPI/DisplayDev/Video/outputs/channels")
            root = ET.fromstring(xml_text)
            for ch in root:
                if _local_tag(ch.tag) != "VideoOutputChannel":
                    continue
                oid = ""
                ptype = ""
                port_id = 1
                res = ""
                for child in ch:
                    t = _local_tag(child.tag)
                    if t == "id":
                        oid = child.text or ""
                    elif t == "portType":
                        ptype = child.text or ""
                    elif t == "PortInBoard":
                        for p in child:
                            if _local_tag(p.tag) == "portID":
                                port_id = int(p.text or 1)
                    elif t == "OutputResolution":
                        for r in child:
                            if _local_tag(r.tag) == "resolution":
                                res = r.text or ""
                m = mapped.get(oid)
                outputs.append({
                    "id": oid,
                    "wall_output_id": m["wall_output_id"] if m else None,
                    "name": f"{ptype} {port_id}",
                    "portType": ptype,
                    "portID": port_id,
                    "resolution": res,
                    "mapped": m is not None,
                    "x": m["x"] if m else 0,
                    "y": m["y"] if m else 0,
                    "width": m["width"] if m else 1920,
                    "height": m["height"] if m else 1920,
                })
        except Exception:
            pass
        return outputs

    async def set_wall_outputs(self, outputs: list[dict[str, Any]]) -> str:
        cfg = self._get_cfg()
        wall_id = cfg.get("wall_id", 1)
        current = {o["id"]: o for o in await self.get_video_outputs() if o.get("mapped")}

        for o in outputs:
            oid = str(o["id"])
            cur = current.get(oid)
            want_mapped = bool(o.get("mapped"))

            if not want_mapped and cur and cur.get("wall_output_id") is not None:
                await self._request("DELETE", f"/ISAPI/DisplayDev/VideoWall/{wall_id}/outputs/{cur['wall_output_id']}")
            elif want_mapped and not cur:
                xml = (
                    f'<WallOutput version="2.0" xmlns="http://www.isapi.org/ver20/XMLSchema">'
                    f'<id></id><outputID>{oid}</outputID>'
                    f'<Rect><Coordinate><x>{int(o.get("x", 0))}</x><y>{int(o.get("y", 0))}</y></Coordinate>'
                    f'<width>{int(o.get("width", 1920))}</width><height>{int(o.get("height", 1920))}</height></Rect>'
                    f'</WallOutput>'
                )
                await self._request("POST", f"/ISAPI/DisplayDev/VideoWall/{wall_id}/outputs", xml)
            elif want_mapped and cur and (
                int(o.get("x", 0)) != cur["x"]
                or int(o.get("y", 0)) != cur["y"]
                or int(o.get("width", 1920)) != cur["width"]
                or int(o.get("height", 1920)) != cur["height"]
            ):
                await self._request("DELETE", f"/ISAPI/DisplayDev/VideoWall/{wall_id}/outputs/{cur['wall_output_id']}")
                xml = (
                    f'<WallOutput version="2.0" xmlns="http://www.isapi.org/ver20/XMLSchema">'
                    f'<id></id><outputID>{oid}</outputID>'
                    f'<Rect><Coordinate><x>{int(o.get("x", 0))}</x><y>{int(o.get("y", 0))}</y></Coordinate>'
                    f'<width>{int(o.get("width", 1920))}</width><height>{int(o.get("height", 1920))}</height></Rect>'
                    f'</WallOutput>'
                )
                await self._request("POST", f"/ISAPI/DisplayDev/VideoWall/{wall_id}/outputs", xml)
        return "ok"

    async def create_window(
        self,
        x: int,
        y: int,
        width: int,
        height: int,
        streaming_channel_id: int = 0,
        window_mode: int = 1,
        signal_mode: str = "stream id",
        video_input_channel_id: int = 0,
    ) -> str:
        cfg = self._get_cfg()
        wall_id = cfg.get("wall_id", 1)
        if signal_mode == "video input" and video_input_channel_id:
            param = f'<signalMode>video input</signalMode><videoInputChannelID>{video_input_channel_id}</videoInputChannelID>'
        else:
            param = f'<signalMode>stream id</signalMode><streamingChannelID>{streaming_channel_id}</streamingChannelID>'
        xml = (
            f'<WallWindow version="2.0" xmlns="http://www.isapi.org/ver20/XMLSchema">'
            f'<wndOperateMode>uniformCoordinate</wndOperateMode>'
            f'<Rect><Coordinate><x>{x}</x><y>{y}</y></Coordinate><width>{width}</width><height>{height}</height></Rect>'
            f'<windowMode>{window_mode}</windowMode>'
            f'<wndShowMode>subWndMode</wndShowMode>'
            f'<SubWindowList><SubWindow><id>1</id><SubWindowParam>{param}</SubWindowParam></SubWindow></SubWindowList></WallWindow>'
        )
        resp = await self._request("POST", f"/ISAPI/DisplayDev/VideoWall/{wall_id}/windows", xml)
        m = re.search(r"<ID>(\d+)</ID>", resp)
        if not m:
            raise RuntimeError(f"Unexpected decoder response: {resp}")
        return m.group(1)

    async def upsert_streaming_channel(self, name: str, url: str, channel_id: str | None = None, group: str = "NVR") -> str:
        from xml.sax.saxutils import escape
        cid_xml = f"<id>{escape(str(channel_id))}</id>" if channel_id else ""
        xml = (
            f'<StreamInputChannel version="2.0" xmlns="http://www.isapi.org/ver20/XMLSchema">'
            f'{cid_xml}'
            f'<name>{escape(name)}</name>'
            f'<group>{escape(group)}</group>'
            f'<startDecoding>false</startDecoding>'
            f'<StreamInput version="2.0" xmlns="http://www.isapi.org/ver20/XMLSchema">'
            f'<streamInputMode>realtime</streamInputMode>'
            f'<StreamInputRealtime><durationInUnit>0</durationInUnit>'
            f'<StreamRealtimeUnitList><StreamRealtimeUnit version="2.0" xmlns="http://www.isapi.org/ver20/XMLSchema">'
            f'<streamType>in URL</streamType><StreamInURL><URL>{escape(url)}</URL></StreamInURL>'
            f'</StreamRealtimeUnit></StreamRealtimeUnitList></StreamInputRealtime>'
            f'<streamEncryptEnable>false</streamEncryptEnable>'
            f'</StreamInput></StreamInputChannel>'
        )
        self._sources_cache = []
        self._sources_cached_at = 0.0
        if channel_id:
            return await self._request("PUT", f"/ISAPI/DisplayDev/Video/streaming/channels/{channel_id}", xml)
        return await self._request("POST", "/ISAPI/DisplayDev/Video/streaming/channels", xml)

    async def delete_streaming_channel(self, channel_id: str) -> None:
        self._sources_cache = []
        self._sources_cached_at = 0.0
        await self._request("DELETE", f"/ISAPI/DisplayDev/Video/streaming/channels/{channel_id}")

    async def delete_window(self, window_id: str) -> None:
        cfg = self._get_cfg()
        wall_id = cfg.get("wall_id", 1)
        await self._request("DELETE", f"/ISAPI/DisplayDev/VideoWall/{wall_id}/windows/{window_id}")

    async def save_scene(self, scene_id: int = 1) -> str:
        cfg = self._get_cfg()
        wall_id = cfg.get("wall_id", 1)
        return await self._request("PUT", f"/ISAPI/DisplayDev/VideoWall/{wall_id}/scene/{scene_id}/saveData")

    async def load_scene(self, scene_id: int = 1) -> str:
        cfg = self._get_cfg()
        wall_id = cfg.get("wall_id", 1)
        return await self._request("PUT", f"/ISAPI/DisplayDev/VideoWall/{wall_id}/scene/{scene_id}/switch")

    async def open_popup(self, key: str, streaming_channel_id: int, x: int = 0, y: int = 0, width: int = 1920, height: int = 1920, duration_sec: float = 30.0) -> str:
        async with self._lock:
            windows = await self.get_windows()
            existing_id = self._popup_windows.get(key)
            if existing_id and any(w.get("id") == existing_id for w in windows):
                self._schedule_close_locked(key, duration_sec)
                return existing_id

            # Adopt an untracked matching popup window (e.g. left over from a service restart)
            for w in windows:
                if w.get("id") in ("16777217", "16777218", "16777219"):
                    continue
                sw_ch = [str(sw.get("streamingChannelID")) for sw in w.get("sub_windows", [])]
                if (
                    w.get("x") == x and w.get("y") == y
                    and w.get("width") == width and w.get("height") == height
                    and str(streaming_channel_id) in sw_ch
                ):
                    self._popup_windows[key] = w["id"]
                    self._schedule_close_locked(key, duration_sec)
                    return w["id"]

            win_id = await self.create_window(x, y, width, height, streaming_channel_id)
            self._popup_windows[key] = win_id
            print(f"[Decoder] Opened popup key={key} win_id={win_id} duration={duration_sec}s", flush=True)
            self._schedule_close_locked(key, duration_sec)
            return win_id

    def _schedule_close_locked(self, key: str, duration_sec: float) -> None:
        old = self._popup_timers.pop(key, None)
        if old:
            old.cancel()
        if duration_sec > 0:
            async def _auto_close():
                await asyncio.sleep(duration_sec)
                await self.close_popup(key)
            self._popup_timers[key] = asyncio.create_task(_auto_close())

    async def close_popup(self, key: str) -> None:
        async with self._lock:
            old = self._popup_timers.pop(key, None)
            if old and old is not asyncio.current_task():
                old.cancel()
            win_id = self._popup_windows.pop(key, None)
        if win_id:
            try:
                await self.delete_window(win_id)
                print(f"[Decoder] Closed popup key={key} win_id={win_id}", flush=True)
            except Exception as exc:
                print(f"[Decoder] Failed closing popup key={key} win_id={win_id}: {exc}", flush=True)


decoder_client = DecoderClient()
