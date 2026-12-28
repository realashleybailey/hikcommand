import os
import secrets
from pathlib import Path

DATA_DIR = Path(os.environ.get("HIKCOMMAND_DATA_DIR", "/var/lib/hikcommand"))
DB_PATH = Path(os.environ.get("HIKCOMMAND_DB_PATH", str(DATA_DIR / "hikcommand.db")))
SECRET_KEY_FILE = DATA_DIR / "secret.key"

MEDIAMTX_API_URL = os.environ.get("MEDIAMTX_API_URL", "http://127.0.0.1:9997")
MEDIAMTX_RTSP_URL = os.environ.get("MEDIAMTX_RTSP_URL", "rtsp://127.0.0.1:554")
FFMPEG_BIN = os.environ.get("FFMPEG_BIN", "/usr/local/bin/ffmpeg")
PIPER_BIN = os.environ.get("PIPER_BIN", "/opt/hikcommand/piper-venv/bin/piper")
PIPER_MODEL = os.environ.get("PIPER_MODEL", "/opt/hikcommand/voices/en_GB-alba-medium.onnx")
HIK_SDK_DIR = os.environ.get("HIK_SDK_DIR", "/opt/hikcommand/hiksdk")
SSH_KEY_PATH = os.environ.get("PVE_SSH_KEY_PATH", str(DATA_DIR / "pve_ed25519"))
FRONTEND_DIST_DIR = Path(os.environ.get("HIKCOMMAND_FRONTEND_DIR", "/opt/hikcommand/frontend/dist"))


def get_secret_key() -> str:
    env_secret = os.environ.get("HIKCOMMAND_SECRET_KEY")
    if env_secret:
        return env_secret
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    if SECRET_KEY_FILE.exists():
        return SECRET_KEY_FILE.read_text(encoding="utf-8").strip()
    key = secrets.token_urlsafe(48)
    SECRET_KEY_FILE.write_text(key, encoding="utf-8")
    os.chmod(SECRET_KEY_FILE, 0o600)
    return key
