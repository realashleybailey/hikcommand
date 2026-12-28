from datetime import datetime, timezone
from typing import Optional
from sqlmodel import Field, SQLModel


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class User(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    username: str = Field(index=True, unique=True)
    display_name: str = ""
    email: Optional[str] = Field(default=None, index=True)
    password_hash: Optional[str] = None
    role: str = "admin"
    is_active: bool = True
    oidc_subject: Optional[str] = Field(default=None, index=True)
    created_at: datetime = Field(default_factory=utcnow)


class PasskeyCredential(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="user.id", index=True)
    name: str = "Passkey"
    credential_id: str = Field(index=True, unique=True)
    public_key: str
    sign_count: int = 0
    transports: str = "[]"
    created_at: datetime = Field(default_factory=utcnow)


class OIDCProvider(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    name: str = Field(unique=True)
    enabled: bool = False
    discovery_url: str = ""
    client_id: str = ""
    client_secret: str = ""
    scopes: str = "openid profile email"
    auto_create_users: bool = True
    created_at: datetime = Field(default_factory=utcnow)


class ApiKey(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="user.id", index=True)
    name: str
    prefix: str
    key_hash: str = Field(index=True, unique=True)
    scopes: str = "admin"
    last_used_at: Optional[datetime] = None
    created_at: datetime = Field(default_factory=utcnow)


class StreamConfig(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    slug: str = Field(index=True, unique=True)
    name: str
    kind: str  # bbc_hls | rtsp_restream | pve_vitals | pve_alert | announce
    enabled: bool = True
    source_url: str = ""
    audio_mode: str = "none"  # none | copy | aac | pcm_mulaw
    subtitles_enabled: bool = False
    subtitle_y_offset: int = 115
    video_bitrate: str = "4000k"
    fps: int = 25
    overlay_text: str = ""
    extra_json: str = "{}"
    created_at: datetime = Field(default_factory=utcnow)


class IntegrationSetting(SQLModel, table=True):
    key: str = Field(primary_key=True)
    value_json: str = "{}"
    updated_at: datetime = Field(default_factory=utcnow)


class ZoneMapping(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    zone_number: int = Field(index=True, unique=True)
    name: str
    area_name: str = ""
    announce_enabled: bool = True


class Rule(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    name: str
    description: str = ""
    enabled: bool = True
    trigger_type: str  # doorbell.ring | doorbell.unlock | adm_cid.event | proxmox.alert | proxmox.ok | stream.down | manual
    conditions_json: str = "{}"
    cooldown_sec: float = 0.0
    actions_json: str = "[]"
    created_at: datetime = Field(default_factory=utcnow)


class EventLog(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    event_type: str = Field(index=True)
    source: str
    severity: str = "info"  # info | warn | crit
    summary: str
    payload_json: str = "{}"
    created_at: datetime = Field(default_factory=utcnow, index=True)
