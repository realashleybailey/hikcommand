import asyncio
import json
import os
import subprocess
import time
from pathlib import Path
from typing import Any
import httpx
from PIL import Image, ImageDraw, ImageFont
from sqlmodel import Session, select
from ..config import DATA_DIR, FFMPEG_BIN, MEDIAMTX_API_URL, MEDIAMTX_RTSP_URL
from ..db import engine
from ..models import StreamConfig

RUNTIME_DIR = DATA_DIR / "streams"
RUNTIME_DIR.mkdir(parents=True, exist_ok=True)


def _render_alert_png(path: Path, title: str, subtitle: str, accent: str) -> None:
    img = Image.new("RGB", (920, 220), "#0f172a")
    draw = ImageDraw.Draw(img)
    draw.rectangle([0, 0, 14, 220], fill=accent)
    draw.rectangle([0, 0, 919, 219], outline=accent, width=3)
    try:
        font_lg = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 34)
        font_sm = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 22)
    except Exception:
        font_lg = ImageFont.load_default()
        font_sm = ImageFont.load_default()
    draw.text((38, 42), title, fill="#f8fafc", font=font_lg)
    draw.text((38, 108), subtitle, fill="#cbd5e1", font=font_sm)
    draw.text((38, 165), time.strftime("HikCommand • %H:%M:%S"), fill="#64748b", font=font_sm)
    img.save(path, format="PNG")


class StreamWorker:
    def __init__(self, cfg: StreamConfig) -> None:
        self.cfg = cfg
        self.proc: subprocess.Popen | None = None
        self.stop_flag = False
        self.last_error = ""
        self.started_at: float | None = None

    def build_command(self) -> list[str] | None:
        rtsp_out = f"{MEDIAMTX_RTSP_URL}/{self.cfg.slug}"
        if self.cfg.kind == "announce":
            return None  # Managed by AnnouncerService

        if self.cfg.kind == "bbc_hls":
            runner = RUNTIME_DIR / f"run_{self.cfg.slug}.sh"
            sub_filter = ""
            if self.cfg.subtitles_enabled:
                sub_file = RUNTIME_DIR / f"{self.cfg.slug}_sub.txt"
                sub_file.write_text("", encoding="utf-8")
                sub_filter = (
                    f'-vf "drawtext=fontfile=/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf:'
                    f'textfile={sub_file}:reload=1:fontcolor=yellow:fontsize=30:box=1:boxcolor=black@0.75:'
                    f'boxborderw=10:x=(w-text_w)/2:y=h-text_h-{self.cfg.subtitle_y_offset}:line_spacing=6"'
                )
            audio_args = "-an"
            if self.cfg.audio_mode == "pcm_mulaw":
                audio_args = "-map 1:a:0 -c:a pcm_mulaw -ar 8000 -ac 1"
            elif self.cfg.audio_mode == "aac":
                audio_args = "-map 1:a:0 -c:a aac -profile:a aac_low -ar 48000 -ac 2 -b:a 128k"
            elif self.cfg.audio_mode == "copy":
                audio_args = "-map 1:a:0 -c:a copy"

            script = f"""#!/usr/bin/env bash
set -euo pipefail
BASE_M3U8=$(curl -fsSL "{self.cfg.source_url}" | python3 -c 'import sys, json; d=json.load(sys.stdin); print([c["href"] for m in d["media"] if m.get("kind")=="video" for c in m["connection"] if c.get("transferFormat")=="hls" and c.get("protocol")=="https"][0])')
BASE_DIR="${{BASE_M3U8%/*}}"
MASTER=$(curl -fsSL "$BASE_M3U8")
VIDEO_REL=$(echo "$MASTER" | awk '/RESOLUTION=1280x720/{{getline; print; exit}}')
[ -n "$VIDEO_REL" ] || VIDEO_REL=$(echo "$MASTER" | grep -E '\\.m3u8$' | tail -n 1)
AUDIO_REL=$(echo "$MASTER" | sed -n 's/.*TYPE=AUDIO,URI="\\([^"]*\\)".*/\\1/p' | head -n 1)
exec {FFMPEG_BIN} -hide_banner -loglevel warning -re -reconnect 1 -reconnect_streamed 1 -reconnect_delay_max 5 -i "${{BASE_DIR}}/${{VIDEO_REL}}" -reconnect 1 -reconnect_streamed 1 -reconnect_delay_max 5 -i "${{BASE_DIR}}/${{AUDIO_REL}}" -map 0:v:0 {sub_filter} -c:v libx264 -preset superfast -tune zerolatency -r {self.cfg.fps} -pix_fmt yuv420p -g {self.cfg.fps} -b:v {self.cfg.video_bitrate} {audio_args} -f rtsp -rtsp_transport tcp {rtsp_out}
"""
            runner.write_text(script, encoding="utf-8")
            os.chmod(runner, 0o755)
            return ["/bin/bash", str(runner)]

        if self.cfg.kind in ("pve_alert", "pve_vitals"):
            extra = json.loads(self.cfg.extra_json or "{}")
            png_path = RUNTIME_DIR / f"{self.cfg.slug}.png"
            _render_alert_png(
                png_path,
                extra.get("title", self.cfg.name),
                "Monitoring active — no active alert" if self.cfg.kind == "pve_alert" else "Proxmox Host Telemetry",
                extra.get("color", "#3b82f6"),
            )
            return [
                FFMPEG_BIN, "-hide_banner", "-loglevel", "warning",
                "-loop", "1", "-re", "-r", str(self.cfg.fps), "-i", str(png_path),
                "-c:v", "libx264", "-preset", "ultrafast", "-tune", "zerolatency",
                "-pix_fmt", "yuv420p", "-g", str(max(2, self.cfg.fps * 2)),
                "-b:v", self.cfg.video_bitrate,
                "-f", "rtsp", "-rtsp_transport", "tcp", rtsp_out,
            ]

        # Generic custom RTSP / HLS / HTTP restream
        cmd = [FFMPEG_BIN, "-hide_banner", "-loglevel", "warning", "-re"]
        if self.cfg.source_url.startswith("rtsp://"):
            cmd += ["-rtsp_transport", "tcp"]
        else:
            cmd += ["-reconnect", "1", "-reconnect_streamed", "1", "-reconnect_delay_max", "5"]
        cmd += ["-i", self.cfg.source_url, "-map", "0:v:0"]
        if self.cfg.overlay_text:
            safe_txt = self.cfg.overlay_text.replace(":", "\\:").replace("'", "\\'")
            cmd += ["-vf", f"drawtext=text='{safe_txt}':fontcolor=white:fontsize=24:box=1:boxcolor=black@0.6:x=20:y=20"]
        cmd += ["-c:v", "libx264", "-preset", "veryfast", "-tune", "zerolatency", "-pix_fmt", "yuv420p", "-b:v", self.cfg.video_bitrate]
        if self.cfg.audio_mode == "none":
            cmd += ["-an"]
        elif self.cfg.audio_mode == "pcm_mulaw":
            cmd += ["-map", "0:a:0?", "-c:a", "pcm_mulaw", "-ar", "8000", "-ac", "1"]
        elif self.cfg.audio_mode == "aac":
            cmd += ["-map", "0:a:0?", "-c:a", "aac", "-ar", "48000", "-ac", "2", "-b:a", "128k"]
        else:
            cmd += ["-map", "0:a:0?", "-c:a", "copy"]
        cmd += ["-f", "rtsp", "-rtsp_transport", "tcp", rtsp_out]
        return cmd


class StreamManager:
    def __init__(self) -> None:
        self._workers: dict[str, StreamWorker] = {}
        self._task: asyncio.Task | None = None
        self._running = False

    async def start(self) -> None:
        self._running = True
        await self.sync_from_db()
        self._task = asyncio.create_task(self._watchdog_loop())

    async def stop(self) -> None:
        self._running = False
        if self._task:
            self._task.cancel()
        for w in self._workers.values():
            w.stop_flag = True
            if w.proc and w.proc.poll() is None:
                w.proc.terminate()
        self._workers.clear()

    async def sync_from_db(self) -> None:
        with Session(engine) as session:
            configs = session.exec(select(StreamConfig)).all()
        desired = {c.slug: c for c in configs if c.enabled and c.kind != "announce"}

        for slug in list(self._workers.keys()):
            if slug not in desired:
                self._stop_worker(slug)

        for slug, cfg in desired.items():
            cur = self._workers.get(slug)
            if cur is None:
                self._start_worker(cfg)

    def _start_worker(self, cfg: StreamConfig) -> None:
        w = StreamWorker(cfg)
        cmd = w.build_command()
        if cmd:
            w.proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
            w.started_at = time.time()
        self._workers[cfg.slug] = w

    def _stop_worker(self, slug: str) -> None:
        w = self._workers.pop(slug, None)
        if w:
            w.stop_flag = True
            if w.proc and w.proc.poll() is None:
                w.proc.terminate()

    async def restart_stream(self, slug: str) -> None:
        self._stop_worker(slug)
        await self.sync_from_db()

    def update_alert_card(self, slug: str, title: str, subtitle: str, accent: str) -> None:
        _render_alert_png(RUNTIME_DIR / f"{slug}.png", title, subtitle, accent)

    async def _watchdog_loop(self) -> None:
        while self._running:
            await asyncio.sleep(5)
            for slug, w in list(self._workers.items()):
                if w.stop_flag or not w.proc:
                    continue
                if w.proc.poll() is not None:
                    err = ""
                    if w.proc.stderr:
                        err = w.proc.stderr.read().decode(errors="replace")[-400:]
                    w.last_error = f"Exited ({w.proc.returncode}): {err}".strip()
                    await asyncio.sleep(1)
                    self._start_worker(w.cfg)

    async def get_mediamtx_paths(self) -> dict[str, Any]:
        try:
            async with httpx.AsyncClient(timeout=2.0) as client:
                r = await client.get(f"{MEDIAMTX_API_URL}/v3/paths/list")
                if r.status_code == 200:
                    items = r.json().get("items", [])
                    return {item["name"]: item for item in items}
        except Exception:
            pass
        return {}


stream_manager = StreamManager()
