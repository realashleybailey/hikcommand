import json
import os
import bcrypt
from sqlmodel import Session, SQLModel, create_engine, select
from .config import DB_PATH, DATA_DIR
from .models import IntegrationSetting, OIDCProvider, Rule, StreamConfig, User

DATA_DIR.mkdir(parents=True, exist_ok=True)
engine = create_engine(f"sqlite:///{DB_PATH}", connect_args={"check_same_thread": False})


def get_session():
    with Session(engine) as session:
        yield session


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def init_db() -> None:
    SQLModel.metadata.create_all(engine)
    seed_defaults()


def seed_defaults() -> None:
    with Session(engine) as session:
        # 1. Default admin user
        if not session.exec(select(User)).first():
            default_pw = os.environ.get("HIKCOMMAND_ADMIN_PASS", "changeme")
            session.add(User(
                username="admin",
                display_name="Administrator",
                password_hash=hash_password(default_pw),
                role="admin",
            ))

        # 2. Default OIDC placeholder
        if not session.exec(select(OIDCProvider)).first():
            session.add(OIDCProvider(
                name="Primary SSO",
                enabled=False,
                discovery_url="",
                client_id="",
                client_secret="",
            ))

        # 3. Default Streams (migrating CTs 150, 151, 153)
        if not session.exec(select(StreamConfig)).first():
            streams = [
                StreamConfig(
                    slug="bbcnews",
                    name="BBC News (Subtitled)",
                    kind="bbc_hls",
                    enabled=True,
                    source_url="https://open.live.bbc.co.uk/mediaselector/6/select/version/2.0/mediaset/pc/vpid/bbc_news24/format/json",
                    audio_mode="pcm_mulaw",
                    subtitles_enabled=True,
                    subtitle_y_offset=115,
                    video_bitrate="4000k",
                    fps=50,
                ),
                StreamConfig(
                    slug="announce",
                    name="Voice Announcer (G.711u)",
                    kind="announce",
                    enabled=True,
                    audio_mode="pcm_mulaw",
                    fps=1,
                ),
                StreamConfig(
                    slug="vitals",
                    name="Proxmox Vitals Dashboard",
                    kind="pve_vitals",
                    enabled=True,
                    fps=2,
                    video_bitrate="800k",
                ),
                StreamConfig(
                    slug="alert-disk",
                    name="Alert Card: Disk Failure",
                    kind="pve_alert",
                    enabled=True,
                    fps=2,
                    extra_json=json.dumps({"category": "disk", "title": "DISK / ZFS FAILURE", "color": "#ef4444"}),
                ),
                StreamConfig(
                    slug="alert-space",
                    name="Alert Card: Low Space",
                    kind="pve_alert",
                    enabled=True,
                    fps=2,
                    extra_json=json.dumps({"category": "space", "title": "LOW DISK SPACE", "color": "#f59e0b"}),
                ),
                StreamConfig(
                    slug="alert-ram",
                    name="Alert Card: High RAM",
                    kind="pve_alert",
                    enabled=True,
                    fps=2,
                    extra_json=json.dumps({"category": "ram", "title": "HIGH MEMORY USAGE", "color": "#f59e0b"}),
                ),
                StreamConfig(
                    slug="alert-cpu",
                    name="Alert Card: High CPU",
                    kind="pve_alert",
                    enabled=True,
                    fps=2,
                    extra_json=json.dumps({"category": "cpu", "title": "HIGH CPU LOAD", "color": "#f59e0b"}),
                ),
            ]
            for s in streams:
                session.add(s)

        # 4. Default Integrations
        defaults = {
            "decoder": {
                "url": "http://172.17.0.69",
                "username": "admin",
                "password": os.environ.get("DECODER_PASS", ""),
                "wall_id": 1,
            },
            "doorbell": {
                "enabled": True,
                "ip": "172.17.0.99",
                "port": 8000,
                "username": "admin",
                "password": os.environ.get("DOORBELL_PASS", ""),
            },
            "adm_cid": {
                "enabled": True,
                "listen_host": "0.0.0.0",
                "listen_port": 7777,
                "arm_cooldown_sec": 20.0,
            },
            "proxmox": {
                "enabled": True,
                "host": "192.168.0.3",
                "ssh_user": "root",
                "ssh_port": 22,
                "poll_interval_sec": 8,
                "warn_space_pct": 85,
                "crit_space_pct": 95,
                "warn_ram_pct": 85,
                "crit_ram_pct": 95,
                "warn_cpu_pct": 85,
                "crit_cpu_pct": 95,
            },
            "tower_light": {
                "enabled": False,
                "url": "http://192.168.0.4",
            },
            "announcer": {
                "chime_enabled": True,
                "voice": "en_GB-alba-medium",
            },
        }
        for k, v in defaults.items():
            if not session.get(IntegrationSetting, k):
                session.add(IntegrationSetting(key=k, value_json=json.dumps(v)))

        # 5. Default Automation Rules (migrating CTs 151, 152, 153, 154)
        if not session.exec(select(Rule)).first():
            rules = [
                Rule(
                    name="Doorbell Ring -> Fullscreen Camera 1 + Voice",
                    description="Opens CAMERA 1 full-screen for 30s on decoder and announces visitor.",
                    enabled=True,
                    trigger_type="doorbell.ring",
                    conditions_json="{}",
                    cooldown_sec=3.0,
                    actions_json=json.dumps([
                        {"type": "announce.speak", "text": "Someone is at the front door.", "chime": True},
                        {"type": "decoder.open_popup", "key": "doorbell", "streaming_channel_id": 1, "x": 0, "y": 0, "width": 1920, "height": 1920, "duration_sec": 30},
                    ]),
                ),
                Rule(
                    name="Door Unlock -> Voice Announcement",
                    description="Speaks when the front door lock is released.",
                    enabled=True,
                    trigger_type="doorbell.unlock",
                    conditions_json="{}",
                    cooldown_sec=3.0,
                    actions_json=json.dumps([
                        {"type": "announce.speak", "text": "Front door unlocked.", "chime": False},
                    ]),
                ),
                Rule(
                    name="AX PRO Armed -> Voice Announcement",
                    description="Deduplicated multi-area arm announcement.",
                    enabled=True,
                    trigger_type="adm_cid.event",
                    conditions_json=json.dumps({"qcodes": ["3401", "3403", "3407", "3408", "3441"]}),
                    cooldown_sec=20.0,
                    actions_json=json.dumps([
                        {"type": "announce.speak", "text": "Alarm armed.", "chime": True},
                    ]),
                ),
                Rule(
                    name="AX PRO Disarmed -> Voice Announcement",
                    description="Deduplicated multi-area disarm announcement.",
                    enabled=True,
                    trigger_type="adm_cid.event",
                    conditions_json=json.dumps({"qcodes": ["1401", "1403", "1407"]}),
                    cooldown_sec=20.0,
                    actions_json=json.dumps([
                        {"type": "announce.speak", "text": "Alarm disarmed.", "chime": True},
                    ]),
                ),
                Rule(
                    name="AX PRO Intrusion / Fire / Panic / Tamper",
                    description="Immediate voice alert with zone name.",
                    enabled=True,
                    trigger_type="adm_cid.event",
                    conditions_json=json.dumps({"qcodes": ["1130", "1131", "1132", "1134", "1135", "1110", "1120", "1137"]}),
                    cooldown_sec=10.0,
                    actions_json=json.dumps([
                        {"type": "announce.speak", "text": "{{cid_message}}", "chime": True},
                    ]),
                ),
                Rule(
                    name="Proxmox Disk Alert -> Popup + Voice",
                    description="Shows Disk Alert card in top-right quarter until resolved.",
                    enabled=True,
                    trigger_type="proxmox.alert",
                    conditions_json=json.dumps({"category": "disk"}),
                    cooldown_sec=60.0,
                    actions_json=json.dumps([
                        {"type": "announce.speak", "text": "Warning: Proxmox disk failure detected.", "chime": True},
                        {"type": "decoder.open_popup", "key": "pve_disk", "streaming_channel_id": 35, "x": 980, "y": 20, "width": 920, "height": 220, "duration_sec": 0},
                    ]),
                ),
                Rule(
                    name="Proxmox Space Alert -> Popup + Voice",
                    description="Shows Low Space card in top-right quarter until resolved.",
                    enabled=True,
                    trigger_type="proxmox.alert",
                    conditions_json=json.dumps({"category": "space"}),
                    cooldown_sec=120.0,
                    actions_json=json.dumps([
                        {"type": "announce.speak", "text": "Warning: Low disk space on Proxmox.", "chime": True},
                        {"type": "decoder.open_popup", "key": "pve_space", "streaming_channel_id": 36, "x": 980, "y": 255, "width": 920, "height": 220, "duration_sec": 0},
                    ]),
                ),
                Rule(
                    name="Proxmox RAM Alert -> Popup + Voice",
                    description="Shows High RAM card in top-right quarter until resolved.",
                    enabled=True,
                    trigger_type="proxmox.alert",
                    conditions_json=json.dumps({"category": "ram"}),
                    cooldown_sec=120.0,
                    actions_json=json.dumps([
                        {"type": "announce.speak", "text": "Warning: High memory usage on Proxmox.", "chime": True},
                        {"type": "decoder.open_popup", "key": "pve_ram", "streaming_channel_id": 37, "x": 980, "y": 490, "width": 920, "height": 220, "duration_sec": 0},
                    ]),
                ),
                Rule(
                    name="Proxmox CPU Alert -> Popup + Voice",
                    description="Shows High CPU card in top-right quarter until resolved.",
                    enabled=True,
                    trigger_type="proxmox.alert",
                    conditions_json=json.dumps({"category": "cpu"}),
                    cooldown_sec=120.0,
                    actions_json=json.dumps([
                        {"type": "announce.speak", "text": "Warning: High CPU usage on Proxmox.", "chime": True},
                        {"type": "decoder.open_popup", "key": "pve_cpu", "streaming_channel_id": 38, "x": 980, "y": 725, "width": 920, "height": 220, "duration_sec": 0},
                    ]),
                ),
            ]
            for r in rules:
                session.add(r)

        session.commit()
