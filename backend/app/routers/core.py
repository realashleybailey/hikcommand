import asyncio
import json
import re
import time
from typing import Any, Optional
from urllib.parse import quote, urlparse
import httpx
from fastapi import APIRouter, Depends, HTTPException, Response, WebSocket, WebSocketDisconnect
from pydantic import BaseModel
from sqlmodel import Session, desc, select
from ..auth import get_current_user
from ..config import DATA_DIR, FFMPEG_BIN
from ..db import get_session
from ..models import EventLog, IntegrationSetting, Rule, StreamConfig, User, ZoneMapping
from ..services.adm_cid import adm_cid_server
from ..services.announcer import announcer
from ..services.decoder_client import decoder_client
from ..services.doorbell import doorbell_service
from ..services.event_bus import event_bus
from ..services.preview_hub import preview_hub
from ..services.proxmox_poller import proxmox_poller
from ..services.stream_manager import stream_manager

router = APIRouter(prefix="/api", tags=["HikCommand"])

_decoder_state_cache: dict[str, Any] | None = None
_decoder_state_cached_at: float = 0.0
_decoder_state_lock = asyncio.Lock()
DECODER_STATE_TTL = 5.0

_preview_cache: dict[str, tuple[float, bytes, str]] = {}
_preview_locks: dict[str, asyncio.Lock] = {}
PREVIEW_TTL = 1.5


def _invalidate_decoder_cache() -> None:
    global _decoder_state_cache, _decoder_state_cached_at
    _decoder_state_cache = None
    _decoder_state_cached_at = 0.0


@router.get("/overview")
async def get_overview(user: User = Depends(get_current_user), session: Session = Depends(get_session)):
    mtx = await stream_manager.get_mediamtx_paths()
    streams = session.exec(select(StreamConfig)).all()
    return {
        "streams_total": len(streams),
        "streams_online": sum(1 for s in streams if s.slug in mtx and mtx[s.slug].get("ready")),
        "doorbell": {
            "connected": doorbell_service.connected,
            "last_error": doorbell_service.last_error,
            "device_type": doorbell_service.device_type,
        },
        "adm_cid": {
            "active_peers": list(adm_cid_server.active_peers),
            "last_heartbeat": adm_cid_server.last_heartbeat,
        },
        "proxmox": proxmox_poller.latest,
        "announcer": {
            "started": announcer.started,
            "history": list(announcer.history)[:10],
        },
    }


# --- Streams ---

class StreamBody(BaseModel):
    slug: str
    name: str
    kind: str = "rtsp_restream"
    enabled: bool = True
    source_url: str = ""
    audio_mode: str = "none"
    subtitles_enabled: bool = False
    subtitle_y_offset: int = 115
    video_bitrate: str = "4000k"
    fps: int = 25
    overlay_text: str = ""
    extra_json: str = "{}"


@router.get("/streams")
async def list_streams(user: User = Depends(get_current_user), session: Session = Depends(get_session)):
    mtx = await stream_manager.get_mediamtx_paths()
    rows = session.exec(select(StreamConfig)).all()
    out = []
    for r in rows:
        m = mtx.get(r.slug, {})
        out.append({
            **r.model_dump(),
            "ready": bool(m.get("ready", False)),
            "readers": len(m.get("readers", [])),
            "bytes_received": m.get("bytesReceived", 0),
            "tracks": m.get("tracks", []),
        })
    return out


@router.post("/streams")
async def create_stream(body: StreamBody, user: User = Depends(get_current_user), session: Session = Depends(get_session)):
    if session.exec(select(StreamConfig).where(StreamConfig.slug == body.slug)).first():
        raise HTTPException(status_code=400, detail="Stream slug already exists")
    row = StreamConfig(**body.model_dump())
    session.add(row)
    session.commit()
    session.refresh(row)
    await stream_manager.sync_from_db()
    return row


@router.put("/streams/{stream_id}")
async def update_stream(stream_id: int, body: StreamBody, user: User = Depends(get_current_user), session: Session = Depends(get_session)):
    row = session.get(StreamConfig, stream_id)
    if not row:
        raise HTTPException(status_code=404, detail="Stream not found")
    for k, v in body.model_dump().items():
        setattr(row, k, v)
    session.add(row)
    session.commit()
    await stream_manager.restart_stream(row.slug)
    return row


@router.post("/streams/{stream_id}/restart")
async def restart_stream(stream_id: int, user: User = Depends(get_current_user), session: Session = Depends(get_session)):
    row = session.get(StreamConfig, stream_id)
    if not row:
        raise HTTPException(status_code=404, detail="Stream not found")
    await stream_manager.restart_stream(row.slug)
    return {"ok": True}


@router.delete("/streams/{stream_id}")
async def delete_stream(stream_id: int, user: User = Depends(get_current_user), session: Session = Depends(get_session)):
    row = session.get(StreamConfig, stream_id)
    if not row:
        raise HTTPException(status_code=404, detail="Stream not found")
    session.delete(row)
    session.commit()
    await stream_manager.sync_from_db()
    return {"ok": True}


# --- Decoder / Video Wall ---

class WindowCreateBody(BaseModel):
    x: int = 0
    y: int = 0
    width: int = 1920
    height: int = 1920
    streaming_channel_id: int = 0
    window_mode: int = 1
    signal_mode: str = "stream id"
    video_input_channel_id: int = 0


class SubWindowBody(BaseModel):
    id: int
    signalMode: str = "stream id"
    streamingChannelID: Optional[str] = None
    videoInputChannelID: Optional[str] = None


class WindowUpdateBody(BaseModel):
    x: int
    y: int
    width: int
    height: int
    window_mode: int = 1
    sub_windows: list[SubWindowBody] = []


class AudioSetBody(BaseModel):
    enabled: bool
    wall_id: int = 1
    window_id: str = "0"
    sub_win_id: int = 1


@router.get("/decoder/preview/{channel_id}")
async def get_decoder_preview(channel_id: str, user: User = Depends(get_current_user)):
    now = time.monotonic()
    cached = _preview_cache.get(channel_id)
    if cached and (now - cached[0]) < PREVIEW_TTL:
        return Response(content=cached[1], media_type=cached[2], headers={"Cache-Control": "no-store"})

    lock = _preview_locks.setdefault(channel_id, asyncio.Lock())
    async with lock:
        now = time.monotonic()
        cached = _preview_cache.get(channel_id)
        if cached and (now - cached[0]) < PREVIEW_TTL:
            return Response(content=cached[1], media_type=cached[2], headers={"Cache-Control": "no-store"})

        sources = await decoder_client.get_signal_sources()
        src = next((s for s in sources if s.get("signalMode") == "stream id" and str(s.get("id")) == str(channel_id)), None)
        url = (src or {}).get("url", "").strip()
        if not url:
            raise HTTPException(status_code=404, detail="No preview URL for channel")

        parsed = urlparse(url)
        slug = parsed.path.strip("/").split("/")[-1] if parsed.path else ""
        if slug:
            card_path = DATA_DIR / "cards" / f"{slug}.png"
            if card_path.exists():
                data = card_path.read_bytes()
                _preview_cache[channel_id] = (time.monotonic(), data, "image/png")
                return Response(content=data, media_type="image/png", headers={"Cache-Control": "no-store"})

        # Fast path: Hikvision NVR ISAPI JPEG snapshot
        m = re.search(r"/Streaming/Channels/(\d+)", url, re.IGNORECASE)
        if m and parsed.hostname and parsed.username is not None:
            ch_num = m.group(1)
            # Use main stream channel (e.g. 202 -> 201 or 202 works on Hikvision)
            snap_url = f"http://{parsed.hostname}/ISAPI/Streaming/channels/{ch_num}/picture"
            try:
                auth = httpx.DigestAuth(parsed.username, parsed.password or "")
                async with httpx.AsyncClient(auth=auth, timeout=3.0) as client:
                    resp = await client.get(snap_url)
                    if resp.status_code == 200 and resp.content:
                        _preview_cache[channel_id] = (time.monotonic(), resp.content, "image/jpeg")
                        return Response(content=resp.content, media_type="image/jpeg", headers={"Cache-Control": "no-store"})
            except Exception:
                pass

        # Fallback: single-frame RTSP grab via ffmpeg (rewrite local MediaMTX host to 127.0.0.1)
        rtsp_url = re.sub(r"^rtsp://172\.16\.0\.155(?::554)?/", "rtsp://127.0.0.1:554/", url)
        proc = await asyncio.create_subprocess_exec(
            FFMPEG_BIN, "-y", "-rtsp_transport", "tcp", "-i", rtsp_url,
            "-frames:v", "1", "-vf", "scale=480:-1", "-q:v", "6", "-f", "image2", "-",
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
        )
        try:
            stdout, _ = await asyncio.wait_for(proc.communicate(), timeout=5.0)
        except asyncio.TimeoutError:
            proc.kill()
            raise HTTPException(status_code=504, detail="Preview capture timed out")
        if proc.returncode != 0 or not stdout:
            raise HTTPException(status_code=502, detail="Unable to capture preview frame")

        _preview_cache[channel_id] = (time.monotonic(), stdout, "image/jpeg")
        return Response(content=stdout, media_type="image/jpeg", headers={"Cache-Control": "no-store"})


@router.get("/decoder/state")
async def get_decoder_state(force: bool = False, user: User = Depends(get_current_user)):
    global _decoder_state_cache, _decoder_state_cached_at
    now = time.monotonic()
    if not force and _decoder_state_cache is not None and (now - _decoder_state_cached_at) < DECODER_STATE_TTL:
        return _decoder_state_cache
    async with _decoder_state_lock:
        now = time.monotonic()
        if not force and _decoder_state_cache is not None and (now - _decoder_state_cached_at) < DECODER_STATE_TTL:
            return _decoder_state_cache
        try:
            windows, statuses, audio, sources, scenes, video_outputs = await asyncio.gather(
                decoder_client.get_windows(),
                decoder_client.get_window_statuses(),
                decoder_client.get_audio_outputs(),
                decoder_client.get_signal_sources(),
                decoder_client.get_scenes(),
                decoder_client.get_video_outputs(),
            )
            _decoder_state_cache = {
                "online": True,
                "windows": windows,
                "statuses": statuses,
                "audio_outputs": audio,
                "sources": sources,
                "scenes": scenes,
                "video_outputs": video_outputs,
            }
            _decoder_state_cached_at = time.monotonic()
            return _decoder_state_cache
        except Exception as exc:
            return {"online": False, "error": str(exc), "windows": [], "statuses": {}, "audio_outputs": [], "sources": [], "scenes": [], "video_outputs": []}


@router.put("/decoder/outputs")
async def update_decoder_outputs(outputs: list[dict[str, Any]], user: User = Depends(get_current_user)):
    await decoder_client.set_wall_outputs(outputs)
    _invalidate_decoder_cache()
    return {"ok": True}


@router.post("/decoder/windows")
async def create_decoder_window(body: WindowCreateBody, user: User = Depends(get_current_user)):
    win_id = await decoder_client.create_window(
        body.x, body.y, body.width, body.height,
        body.streaming_channel_id, body.window_mode,
        body.signal_mode, body.video_input_channel_id,
    )
    _invalidate_decoder_cache()
    return {"id": win_id}


@router.put("/decoder/windows/{window_id}")
async def update_decoder_window(window_id: str, body: WindowUpdateBody, user: User = Depends(get_current_user)):
    await decoder_client.update_window(
        window_id, body.x, body.y, body.width, body.height, body.window_mode,
        [s.model_dump() for s in body.sub_windows],
    )
    _invalidate_decoder_cache()
    return {"ok": True}


@router.delete("/decoder/windows/{window_id}")
async def delete_decoder_window(window_id: str, force: bool = False, user: User = Depends(get_current_user)):
    if not force:
        windows, audio = await asyncio.gather(decoder_client.get_windows(), decoder_client.get_audio_outputs())
        win = next((w for w in windows if w.get("id") == window_id), None)
        if win:
            has_announce = any(str(sw.get("streamingChannelID")) == "39" for sw in win.get("sub_windows", []))
            has_audio = any(a.get("enabled") and str(a.get("windowID")) == window_id for a in audio)
            if has_announce or has_audio:
                raise HTTPException(
                    status_code=400,
                    detail="Protected window (holds Announce or active HDMI audio). Mute/unbind audio first to remove.",
                )
    await decoder_client.delete_window(window_id)
    _invalidate_decoder_cache()
    return {"ok": True}


@router.put("/decoder/audio/{channel_id}")
async def set_decoder_audio(channel_id: str, body: AudioSetBody, user: User = Depends(get_current_user)):
    await decoder_client.set_audio_output(channel_id, body.enabled, body.wall_id, body.window_id, body.sub_win_id)
    _invalidate_decoder_cache()
    return {"ok": True}


@router.post("/decoder/scenes/{scene_id}/save")
async def save_decoder_scene(scene_id: int, user: User = Depends(get_current_user)):
    await decoder_client.save_scene(scene_id)
    _invalidate_decoder_cache()
    return {"ok": True}


@router.post("/decoder/scenes/{scene_id}/load")
async def load_decoder_scene(scene_id: int, user: User = Depends(get_current_user)):
    await decoder_client.load_scene(scene_id)
    _invalidate_decoder_cache()
    return {"ok": True}


class DecoderStreamBody(BaseModel):
    name: str
    url: str
    group: str = "NVR"


@router.get("/decoder/streams")
async def list_decoder_streams(force: bool = False, user: User = Depends(get_current_user)):
    if force:
        decoder_client._sources_cache = []
        decoder_client._sources_cached_at = 0.0
    sources = await decoder_client.get_signal_sources()
    return [s for s in sources if s.get("signalMode") == "stream id" and str(s.get("id")) != "39"]


@router.post("/decoder/streams")
async def create_decoder_stream(body: DecoderStreamBody, user: User = Depends(get_current_user)):
    await decoder_client.upsert_streaming_channel(body.name, body.url, group=body.group)
    _invalidate_decoder_cache()
    return {"ok": True}


@router.put("/decoder/streams/{channel_id}")
async def update_decoder_stream(channel_id: str, body: DecoderStreamBody, user: User = Depends(get_current_user)):
    if str(channel_id) == "39":
        raise HTTPException(status_code=400, detail="Announce channel is managed internally")
    await decoder_client.upsert_streaming_channel(body.name, body.url, channel_id=channel_id, group=body.group)
    _invalidate_decoder_cache()
    return {"ok": True}


@router.delete("/decoder/streams/{channel_id}")
async def delete_decoder_stream(channel_id: str, user: User = Depends(get_current_user)):
    if str(channel_id) == "39":
        raise HTTPException(status_code=400, detail="Announce channel is managed internally")
    await decoder_client.delete_streaming_channel(channel_id)
    _invalidate_decoder_cache()
    return {"ok": True}


@router.post("/decoder/sync-streams")
async def sync_streams_to_decoder(user: User = Depends(get_current_user), session: Session = Depends(get_session)):
    import os
    import socket
    host_ip = os.environ.get("HIKCOMMAND_PUBLIC_IP")
    if not host_ip:
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.connect(("172.17.0.69", 80))
            host_ip = s.getsockname()[0]
            s.close()
        except Exception:
            host_ip = "172.16.0.155"

    decoder_client._sources_cache = []
    sources = await decoder_client.get_signal_sources()
    streams = session.exec(select(StreamConfig).where(StreamConfig.enabled == True)).all()

    created, updated, unchanged, errors = [], [], [], []
    for st in streams:
        target_url = f"rtsp://{host_ip}:554/{st.slug}"
        match = next(
            (src for src in sources if src.get("signalMode") == "stream id" and (
                (src.get("url") or "").rstrip("/").endswith(f"/{st.slug}")
                or src.get("name", "").lower() == st.name.lower()
            )),
            None,
        )
        try:
            if not match:
                await decoder_client.upsert_streaming_channel(st.name, target_url)
                created.append(st.slug)
            elif (match.get("url") or "").strip() != target_url:
                await decoder_client.upsert_streaming_channel(st.name, target_url, channel_id=str(match["id"]), group=match.get("group", "NVR"))
                updated.append(st.slug)
            else:
                unchanged.append(st.slug)
        except Exception as exc:
            errors.append({"slug": st.slug, "error": str(exc)})
    _invalidate_decoder_cache()
    return {"host_ip": host_ip, "created": created, "updated": updated, "unchanged": unchanged, "errors": errors}


@router.get("/decoder/snapshot")
def get_decoder_snapshot(user: User = Depends(get_current_user), session: Session = Depends(get_session)):
    row = session.get(IntegrationSetting, "decoder_snapshot")
    if not row:
        return {"exists": False}
    return {"exists": True, "updated_at": row.updated_at.isoformat(), **json.loads(row.value_json)}


@router.post("/decoder/snapshot")
async def save_decoder_snapshot(user: User = Depends(get_current_user), session: Session = Depends(get_session)):
    windows, audio, video_outputs = await asyncio.gather(
        decoder_client.get_windows(),
        decoder_client.get_audio_outputs(),
        decoder_client.get_video_outputs(),
    )
    payload = {"windows": windows, "audio_outputs": audio, "video_outputs": video_outputs}
    row = session.get(IntegrationSetting, "decoder_snapshot")
    if not row:
        row = IntegrationSetting(key="decoder_snapshot")
    row.value_json = json.dumps(payload)
    session.add(row)
    session.commit()
    return {"ok": True, "windows": len(windows), "outputs": sum(1 for o in video_outputs if o.get("mapped"))}


@router.post("/decoder/restore")
async def restore_decoder_snapshot(user: User = Depends(get_current_user), session: Session = Depends(get_session)):
    row = session.get(IntegrationSetting, "decoder_snapshot")
    if not row:
        raise HTTPException(status_code=404, detail="No decoder snapshot saved yet")
    snap = json.loads(row.value_json)

    # 1. Restore physical outputs mapping
    await decoder_client.set_wall_outputs(snap.get("video_outputs", []))

    # 2. Clear current windows & recreate snapshot windows in layer order
    current_wins = await decoder_client.get_windows()
    for w in current_wins:
        await decoder_client.delete_window(w["id"])

    id_map: dict[str, str] = {}
    sorted_wins = sorted(snap.get("windows", []), key=lambda x: x.get("layer_idx", 0))
    for w in sorted_wins:
        subs = w.get("sub_windows", [])
        first = subs[0] if subs else {}
        sig_mode = first.get("signalMode", "stream id")
        new_id = await decoder_client.create_window(
            int(w.get("x", 0)),
            int(w.get("y", 0)),
            int(w.get("width", 1920)),
            int(w.get("height", 1920)),
            streaming_channel_id=int(first.get("streamingChannelID") or 0),
            window_mode=int(w.get("window_mode", 1)),
            signal_mode=sig_mode,
            video_input_channel_id=int(first.get("videoInputChannelID") or 0),
        )
        if int(w.get("window_mode", 1)) > 1 and subs:
            await decoder_client.update_window(
                new_id, int(w.get("x", 0)), int(w.get("y", 0)),
                int(w.get("width", 1920)), int(w.get("height", 1920)),
                int(w.get("window_mode", 1)), subs,
            )
        id_map[str(w.get("id"))] = new_id

    # 3. Restore audio bindings
    for a in snap.get("audio_outputs", []):
        if a.get("enabled") and str(a.get("windowID")) in id_map:
            await decoder_client.set_audio_output(
                a["id"], True, 1, id_map[str(a["windowID"])], int(a.get("subWinID", 1))
            )

    await decoder_client.save_scene(1)
    _invalidate_decoder_cache()
    return {"ok": True, "restored_windows": len(id_map)}


# --- Announcements ---

class SpeakBody(BaseModel):
    text: str
    chime: bool = True


@router.post("/announce")
async def speak_announcement(body: SpeakBody, user: User = Depends(get_current_user)):
    if not body.text.strip():
        raise HTTPException(status_code=400, detail="Empty text")
    announcer.speak(body.text.strip(), chime=body.chime)
    await event_bus.emit("announce.speak", f"user:{user.username}", body.text.strip(), "info", {"chime": body.chime})
    return {"status": "queued"}


@router.get("/announce/history")
def get_announce_history(user: User = Depends(get_current_user)):
    return list(announcer.history)


@router.get("/announce/mixer")
def get_announce_mixer(user: User = Depends(get_current_user), session: Session = Depends(get_session)):
    row = session.get(IntegrationSetting, "announcer")
    cfg = json.loads(row.value_json) if row else {}
    return {
        "bg_stream_slug": cfg.get("bg_stream_slug", ""),
        "bg_volume": cfg.get("bg_volume", 0.35),
        "duck_volume": cfg.get("duck_volume", 0.08),
    }


@router.put("/announce/mixer")
def update_announce_mixer(body: dict[str, Any], user: User = Depends(get_current_user), session: Session = Depends(get_session)):
    row = session.get(IntegrationSetting, "announcer")
    cfg = json.loads(row.value_json) if row else {}
    cfg["bg_stream_slug"] = str(body.get("bg_stream_slug", ""))
    cfg["bg_volume"] = float(body.get("bg_volume", 0.35))
    cfg["duck_volume"] = float(body.get("duck_volume", 0.08))
    if not row:
        row = IntegrationSetting(key="announcer")
    row.value_json = json.dumps(cfg)
    session.add(row)
    session.commit()
    announcer.configure_mixer(cfg["bg_stream_slug"], cfg["bg_volume"], cfg["duck_volume"])
    return {"ok": True}


@router.get("/announce/outputs")
async def get_announce_outputs(user: User = Depends(get_current_user)):
    windows, audio, video_outs = await asyncio.gather(
        decoder_client.get_windows(),
        decoder_client.get_audio_outputs(),
        decoder_client.get_video_outputs(),
    )
    announce_win_ids = {
        w.get("id") for w in windows if any(str(sw.get("streamingChannelID")) == "39" for sw in w.get("sub_windows", []))
    }
    mapped_hdmi_ports = {o["portID"] for o in video_outs if o.get("mapped") and o.get("portType") == "HDMI"}
    out = []
    for idx, a in enumerate(audio, start=1):
        out.append({
            "id": a["id"],
            "name": f"HDMI {idx} / Line Out {idx}",
            "mapped_on_wall": idx in mapped_hdmi_ports,
            "enabled": bool(a.get("enabled") and a.get("windowID") in announce_win_ids),
        })
    return out


@router.put("/announce/outputs/{channel_id}")
async def set_announce_output(channel_id: str, body: dict[str, bool], user: User = Depends(get_current_user)):
    enable = bool(body.get("enabled", False))
    windows, audio = await asyncio.gather(decoder_client.get_windows(), decoder_client.get_audio_outputs())
    announce_win = next(
        (w for w in windows if any(str(sw.get("streamingChannelID")) == "39" for sw in w.get("sub_windows", []))),
        None,
    )
    if enable:
        if not announce_win:
            video_outs = await decoder_client.get_video_outputs()
            mapped_hdmi = next((o for o in video_outs if o.get("mapped") and o.get("portType") == "HDMI"), None)
            x = mapped_hdmi["x"] if mapped_hdmi else 0
            y = mapped_hdmi["y"] if mapped_hdmi else 0
            win_id = await decoder_client.create_window(x, y, 288, 288, streaming_channel_id=39, window_mode=1)
        else:
            win_id = str(announce_win["id"])
            # Ensure 1x1 mode so decoder always decodes sub-window #1 (>= 288x288)
            if int(announce_win.get("window_mode", 1)) != 1:
                for a in audio:
                    if a.get("enabled") and str(a.get("windowID")) == win_id:
                        await decoder_client.set_audio_output(a["id"], False, 1, win_id, int(a.get("subWinID", 1)))
                await decoder_client.update_window(
                    win_id, announce_win["x"], announce_win["y"], max(288, announce_win["width"]), max(288, announce_win["height"]),
                    1, [{"id": 1, "signalMode": "stream id", "streamingChannelID": "39"}],
                )
        # Switch cleanly: unbind any other AUDIO_OUT bound to this Announce window
        for a in audio:
            if a.get("enabled") and str(a.get("windowID")) == win_id and a["id"] != channel_id:
                await decoder_client.set_audio_output(a["id"], False, 1, win_id, int(a.get("subWinID", 1)))
        await decoder_client.set_audio_output(channel_id, True, 1, win_id, 1)
    else:
        cur = next((a for a in audio if a.get("id") == channel_id), None)
        win_id = str(cur.get("windowID", "0")) if cur else "0"
        sub_id = int(cur.get("subWinID", 1)) if cur else 1
        await decoder_client.set_audio_output(channel_id, False, 1, win_id, sub_id)
    return {"ok": True}


# --- Automations / Rules ---

class RuleBody(BaseModel):
    name: str
    description: str = ""
    enabled: bool = True
    trigger_type: str
    conditions_json: str = "{}"
    cooldown_sec: float = 0.0
    actions_json: str = "[]"


@router.get("/rules")
def list_rules(user: User = Depends(get_current_user), session: Session = Depends(get_session)):
    return session.exec(select(Rule)).all()


@router.post("/rules")
def create_rule(body: RuleBody, user: User = Depends(get_current_user), session: Session = Depends(get_session)):
    row = Rule(**body.model_dump())
    session.add(row)
    session.commit()
    session.refresh(row)
    return row


@router.put("/rules/{rule_id}")
def update_rule(rule_id: int, body: RuleBody, user: User = Depends(get_current_user), session: Session = Depends(get_session)):
    row = session.get(Rule, rule_id)
    if not row:
        raise HTTPException(status_code=404, detail="Rule not found")
    for k, v in body.model_dump().items():
        setattr(row, k, v)
    session.add(row)
    session.commit()
    return row


@router.delete("/rules/{rule_id}")
def delete_rule(rule_id: int, user: User = Depends(get_current_user), session: Session = Depends(get_session)):
    row = session.get(Rule, rule_id)
    if not row:
        raise HTTPException(status_code=404, detail="Rule not found")
    session.delete(row)
    session.commit()
    return {"ok": True}


# --- Test Triggers ---

class TestTriggerBody(BaseModel):
    event_type: str
    summary: str = "Manual test trigger"
    payload: dict[str, Any] = {}


@router.post("/triggers/fire")
async def fire_test_trigger(body: TestTriggerBody, user: User = Depends(get_current_user)):
    ev = await event_bus.emit(body.event_type, f"manual:{user.username}", body.summary, "info", body.payload)
    return ev


# --- Integrations & Zones ---

@router.get("/integrations")
def list_integrations(user: User = Depends(get_current_user), session: Session = Depends(get_session)):
    rows = session.exec(select(IntegrationSetting)).all()
    return {r.key: json.loads(r.value_json) for r in rows}


@router.put("/integrations/{key}")
async def update_integration(key: str, body: dict[str, Any], user: User = Depends(get_current_user), session: Session = Depends(get_session)):
    row = session.get(IntegrationSetting, key)
    if not row:
        row = IntegrationSetting(key=key)
    row.value_json = json.dumps(body)
    session.add(row)
    session.commit()
    if key == "adm_cid":
        await adm_cid_server.restart()
    elif key == "doorbell":
        doorbell_service.restart(asyncio.get_running_loop())
    elif key == "proxmox":
        await proxmox_poller.poll_once()
    return {"ok": True}


class TowerLightControlBody(BaseModel):
    kind: str = "switch"  # switch | button
    target: str           # Red | Amber | Green | Buzzer | Self Test | Health OK | Health Warn | Health Crit
    action: str = "toggle"  # turn_on | turn_off | toggle | press


def _tower_light_url(session: Session) -> str:
    row = session.get(IntegrationSetting, "tower_light")
    cfg = json.loads(row.value_json) if row else {}
    return (cfg.get("url") or "http://192.168.0.4").rstrip("/")


@router.get("/tower-light/state")
async def get_tower_light_state(user: User = Depends(get_current_user), session: Session = Depends(get_session)):
    base = _tower_light_url(session)
    parts = ["Red", "Amber", "Green", "Buzzer"]
    try:
        async with httpx.AsyncClient(timeout=2.5) as client:
            resps = await asyncio.gather(*(client.get(f"{base}/switch/{p}") for p in parts))
        states = {}
        for p, r in zip(parts, resps):
            if r.status_code == 200:
                states[p.lower()] = bool(r.json().get("value", False))
            else:
                states[p.lower()] = False
        return {"online": True, "url": base, **states}
    except Exception as exc:
        return {"online": False, "url": base, "error": str(exc), "red": False, "amber": False, "green": False, "buzzer": False}


@router.post("/tower-light/control")
async def control_tower_light(body: TowerLightControlBody, user: User = Depends(get_current_user), session: Session = Depends(get_session)):
    base = _tower_light_url(session)
    if body.kind == "button":
        endpoint = f"{base}/button/{quote(body.target)}/press"
    else:
        act = body.action if body.action in ("turn_on", "turn_off", "toggle") else "toggle"
        endpoint = f"{base}/switch/{quote(body.target)}/{act}"
    async with httpx.AsyncClient(timeout=3.5) as client:
        resp = await client.post(endpoint)
        if resp.status_code >= 400:
            raise HTTPException(status_code=502, detail=f"Tower light HTTP {resp.status_code}")
    return await get_tower_light_state(user=user, session=session)


@router.get("/zones")
def list_zones(user: User = Depends(get_current_user), session: Session = Depends(get_session)):
    return session.exec(select(ZoneMapping).order_by(ZoneMapping.zone_number)).all()


@router.put("/zones/{zone_number}")
def upsert_zone(zone_number: int, body: dict[str, Any], user: User = Depends(get_current_user), session: Session = Depends(get_session)):
    row = session.exec(select(ZoneMapping).where(ZoneMapping.zone_number == zone_number)).first()
    if not row:
        row = ZoneMapping(zone_number=zone_number, name=body.get("name", f"Zone {zone_number}"))
    row.name = body.get("name", row.name)
    row.area_name = body.get("area_name", row.area_name)
    row.announce_enabled = bool(body.get("announce_enabled", True))
    session.add(row)
    session.commit()
    session.refresh(row)
    return row


# --- Events & WebSocket ---

@router.get("/events")
def list_events(limit: int = 100, user: User = Depends(get_current_user), session: Session = Depends(get_session)):
    rows = session.exec(select(EventLog).order_by(desc(EventLog.id)).limit(limit)).all()
    return [
        {
            "id": r.id,
            "event_type": r.event_type,
            "source": r.source,
            "severity": r.severity,
            "summary": r.summary,
            "payload": json.loads(r.payload_json or "{}"),
            "created_at": r.created_at.isoformat(),
        }
        for r in rows
    ]


@router.websocket("/ws/events")
async def ws_events(ws: WebSocket):
    await event_bus.connect_ws(ws)
    try:
        while True:
            await ws.receive_text()
    except WebSocketDisconnect:
        event_bus.disconnect_ws(ws)


@router.websocket("/decoder/ws/preview")
async def ws_decoder_preview(ws: WebSocket):
    await ws.accept()
    try:
        while True:
            raw = await ws.receive_text()
            try:
                msg = json.loads(raw)
                channels = msg.get("channels", [])
                if isinstance(channels, list):
                    await preview_hub.set_channels(ws, [str(c) for c in channels])
            except Exception:
                pass
    except WebSocketDisconnect:
        await preview_hub.remove(ws)
    except Exception:
        await preview_hub.remove(ws)
