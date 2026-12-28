import asyncio
import re
import time
from typing import Any
from urllib.parse import urlparse
import httpx
from fastapi import WebSocket
from ..config import DATA_DIR, FFMPEG_BIN
from .decoder_client import decoder_client

SOI = b"\xff\xd8"
EOI = b"\xff\xd9"


class PreviewHub:
    def __init__(self) -> None:
        self._subs: dict[WebSocket, set[str]] = {}
        self._workers: dict[str, asyncio.Task] = {}
        self._latest: dict[str, bytes] = {}
        self._lock = asyncio.Lock()

    async def set_channels(self, ws: WebSocket, channels: list[str]) -> None:
        wanted = {str(c) for c in channels if c}
        async with self._lock:
            self._subs[ws] = wanted
            for ch in wanted:
                if ch not in self._workers or self._workers[ch].done():
                    self._workers[ch] = asyncio.create_task(self._run_channel(ch))
        # Immediately push last cached frame for instant render
        for ch in wanted:
            frame = self._latest.get(ch)
            if frame:
                await self._send_frame(ws, ch, frame)

    async def remove(self, ws: WebSocket) -> None:
        async with self._lock:
            self._subs.pop(ws, None)

    def _subscriber_count(self, ch: str) -> int:
        return sum(1 for chans in self._subs.values() if ch in chans)

    async def _send_frame(self, ws: WebSocket, ch: str, frame: bytes) -> None:
        ch_b = ch.encode("utf-8")
        pkt = bytes([len(ch_b)]) + ch_b + frame
        try:
            await ws.send_bytes(pkt)
        except Exception:
            await self.remove(ws)

    async def _broadcast(self, ch: str, frame: bytes) -> None:
        self._latest[ch] = frame
        targets = [ws for ws, chans in list(self._subs.items()) if ch in chans]
        if not targets:
            return
        ch_b = ch.encode("utf-8")
        pkt = bytes([len(ch_b)]) + ch_b + frame
        dead: list[WebSocket] = []
        for ws in targets:
            try:
                await ws.send_bytes(pkt)
            except Exception:
                dead.append(ws)
        for ws in dead:
            await self.remove(ws)

    async def _run_channel(self, ch: str) -> None:
        idle_since: float | None = None
        while True:
            if self._subscriber_count(ch) == 0:
                if idle_since is None:
                    idle_since = time.monotonic()
                elif time.monotonic() - idle_since >= 3.0:
                    return
                await asyncio.sleep(0.5)
                continue
            idle_since = None

            try:
                sources = await decoder_client.get_signal_sources()
                src = next((s for s in sources if s.get("signalMode") == "stream id" and str(s.get("id")) == ch), None)
                url = (src or {}).get("url", "").strip()
                if not url:
                    await asyncio.sleep(2.0)
                    continue

                parsed = urlparse(url)
                slug = parsed.path.strip("/").split("/")[-1] if parsed.path else ""
                card_path = (DATA_DIR / "cards" / f"{slug}.png") if slug else None
                if card_path and card_path.exists():
                    last_mtime = -1
                    while self._subscriber_count(ch) > 0 and card_path.exists():
                        st = card_path.stat()
                        if st.st_mtime_ns != last_mtime:
                            last_mtime = st.st_mtime_ns
                            await self._broadcast(ch, card_path.read_bytes())
                        await asyncio.sleep(1.0)
                    continue

                # Hikvision NVR channels use proprietary H.264+ over RTSP; stream hardware JPEGs via ISAPI keep-alive
                m = re.search(r"/Streaming/Channels/(\d+)", url, re.IGNORECASE)
                if m and parsed.hostname and parsed.username is not None:
                    ch_num = m.group(1)
                    snap_url = f"http://{parsed.hostname}/ISAPI/Streaming/channels/{ch_num}/picture"
                    auth = httpx.DigestAuth(parsed.username, parsed.password or "")
                    async with httpx.AsyncClient(auth=auth, timeout=4.0) as client:
                        while self._subscriber_count(ch) > 0:
                            t0 = time.monotonic()
                            try:
                                resp = await client.get(snap_url)
                                if resp.status_code == 200 and resp.content:
                                    await self._broadcast(ch, resp.content)
                            except Exception:
                                await asyncio.sleep(0.5)
                            elapsed = time.monotonic() - t0
                            await asyncio.sleep(max(0.05, 0.3 - elapsed))
                    continue

                rtsp_url = re.sub(r"^rtsp://172\.16\.0\.155(?::554)?/", "rtsp://127.0.0.1:554/", url)
                proc = await asyncio.create_subprocess_exec(
                    FFMPEG_BIN,
                    "-hide_banner", "-loglevel", "error",
                    "-rtsp_transport", "tcp",
                    "-fflags", "nobuffer", "-flags", "low_delay",
                    "-i", rtsp_url,
                    "-threads", "1",
                    "-vf", "fps=10,scale=420:-1",
                    "-q:v", "8",
                    "-f", "image2pipe", "-vcodec", "mjpeg", "-",
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.DEVNULL,
                )
                buf = bytearray()
                try:
                    while True:
                        if self._subscriber_count(ch) == 0:
                            if idle_since is None:
                                idle_since = time.monotonic()
                            elif time.monotonic() - idle_since >= 3.0:
                                break
                        else:
                            idle_since = None

                        chunk = await asyncio.wait_for(proc.stdout.read(16384), timeout=5.0)
                        if not chunk:
                            break
                        buf.extend(chunk)
                        while True:
                            start = buf.find(SOI)
                            if start == -1:
                                buf.clear()
                                break
                            if start > 0:
                                del buf[:start]
                            end = buf.find(EOI, 2)
                            if end == -1:
                                break
                            frame = bytes(buf[: end + 2])
                            del buf[: end + 2]
                            await self._broadcast(ch, frame)
                finally:
                    if proc.returncode is None:
                        proc.kill()
                        await proc.wait()
            except asyncio.CancelledError:
                return
            except Exception:
                await asyncio.sleep(1.5)


preview_hub = PreviewHub()
