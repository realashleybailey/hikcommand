import collections
import math
import os
import queue
import struct
import subprocess
import threading
import time
from ..config import FFMPEG_BIN, MEDIAMTX_RTSP_URL, PIPER_BIN, PIPER_MODEL

SAMPLE_RATE = 8000
FRAME_MS = 20
SAMPLES_PER_FRAME = SAMPLE_RATE * FRAME_MS // 1000
BYTES_PER_FRAME = SAMPLES_PER_FRAME * 2
SILENCE_FRAME = b"\x00" * BYTES_PER_FRAME


def make_chime() -> bytes:
    chunks = []
    for freq, dur in [(659.25, 0.16), (523.25, 0.28)]:
        n = int(SAMPLE_RATE * dur)
        for i in range(n):
            env = min(1.0, i / 120.0) * math.exp(-3.5 * i / n)
            val = int(12000 * env * math.sin(2.0 * math.pi * freq * i / SAMPLE_RATE))
            chunks.append(struct.pack("<h", val))
    chunks.append(b"\x00" * (SAMPLE_RATE // 5 * 2))
    return b"".join(chunks)


CHIME_PCM = make_chime()


def synthesize_tts(text: str, chime: bool = True) -> bytes:
    p1 = subprocess.run(
        [PIPER_BIN, "--model", PIPER_MODEL, "--output_raw"],
        input=text.encode("utf-8"),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=15,
    )
    if p1.returncode != 0 or not p1.stdout:
        raise RuntimeError(f"piper failed ({p1.returncode}): {p1.stderr.decode(errors='replace')}")

    p2 = subprocess.run(
        [
            FFMPEG_BIN, "-hide_banner", "-loglevel", "error",
            "-f", "s16le", "-ar", "22050", "-ac", "1", "-i", "pipe:0",
            "-f", "s16le", "-ar", str(SAMPLE_RATE), "-ac", "1", "pipe:1",
        ],
        input=p1.stdout,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=15,
    )
    if p2.returncode != 0 or not p2.stdout:
        raise RuntimeError(f"ffmpeg resample failed: {p2.stderr.decode(errors='replace')}")

    pcm = (CHIME_PCM if chime else b"") + p2.stdout + (b"\x00" * (SAMPLE_RATE // 4 * 2))
    rem = len(pcm) % BYTES_PER_FRAME
    if rem:
        pcm += b"\x00" * (BYTES_PER_FRAME - rem)
    return pcm


class AnnouncerService:
    def __init__(self) -> None:
        self.pcm_lock = threading.Lock()
        self.pcm_queue: collections.deque[bytes] = collections.deque()
        self.tts_jobs: queue.Queue[tuple[str, bool]] = queue.Queue(maxsize=32)
        self.stop_event = threading.Event()
        self.proc = None
        self.started = False
        self.history: collections.deque[dict] = collections.deque(maxlen=50)

    def start(self) -> None:
        if self.started:
            return
        if not os.path.exists(PIPER_BIN) or not os.path.exists(PIPER_MODEL):
            print("[Announcer] Piper binary or model not found; TTS synthesis disabled until installed", flush=True)
            return
        self.started = True
        self.stop_event.clear()
        threading.Thread(target=self._tts_worker, daemon=True).start()
        threading.Thread(target=self._feed_loop, daemon=True).start()

    def stop(self) -> None:
        self.stop_event.set()
        self.started = False
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()

    def speak(self, text: str, chime: bool = True) -> None:
        self.history.appendleft({
            "text": text,
            "chime": chime,
            "ts": time.strftime("%Y-%m-%d %H:%M:%S"),
        })
        if self.started:
            self.tts_jobs.put_nowait((text, chime))

    def _tts_worker(self) -> None:
        while not self.stop_event.is_set():
            try:
                text, chime = self.tts_jobs.get(timeout=0.5)
            except queue.Empty:
                continue
            try:
                pcm = synthesize_tts(text, chime=chime)
                frames = [pcm[i:i + BYTES_PER_FRAME] for i in range(0, len(pcm), BYTES_PER_FRAME)]
                with self.pcm_lock:
                    self.pcm_queue.extend(frames)
            except Exception as exc:
                print(f"[Announcer] TTS error: {exc}", flush=True)

    def _feed_loop(self) -> None:
        rtsp_url = f"{MEDIAMTX_RTSP_URL}/announce"
        while not self.stop_event.is_set():
            cmd = [
                FFMPEG_BIN, "-hide_banner", "-loglevel", "warning",
                "-f", "lavfi", "-i", "color=c=black:s=320x240:r=1",
                "-f", "s16le", "-ar", str(SAMPLE_RATE), "-ac", "1", "-i", "pipe:0",
                "-map", "0:v:0", "-map", "1:a:0",
                "-c:v", "libx264", "-preset", "ultrafast", "-tune", "zerolatency",
                "-pix_fmt", "yuv420p", "-g", "2", "-b:v", "50k",
                "-c:a", "pcm_mulaw", "-ar", str(SAMPLE_RATE), "-ac", "1",
                "-f", "rtsp", "-rtsp_transport", "tcp", rtsp_url,
            ]
            self.proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, bufsize=0)
            next_t = time.monotonic()
            try:
                while not self.stop_event.is_set():
                    if self.proc.poll() is not None:
                        break
                    with self.pcm_lock:
                        frame = self.pcm_queue.popleft() if self.pcm_queue else SILENCE_FRAME
                    self.proc.stdin.write(frame)
                    next_t += FRAME_MS / 1000.0
                    sleep_s = next_t - time.monotonic()
                    if sleep_s > 0:
                        time.sleep(sleep_s)
                    elif sleep_s < -0.5:
                        next_t = time.monotonic()
            except Exception:
                pass
            finally:
                if self.proc and self.proc.poll() is None:
                    self.proc.terminate()
                self.stop_event.wait(2)


announcer = AnnouncerService()
