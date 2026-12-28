# HikCommand

Unified, non-Docker Proxmox LXC control plane consolidating RTSP restreaming, Hikvision Video Wall (`DS-6904UDI(B)`) management, Piper TTS voice announcements, Hikvision Doorbell (`DS-KD8003-IME2(B)`) SDK events, AX PRO `ADM-CID` (SIA DC-09) alarm receiving, Proxmox SSH health polling, and a visual Trigger → Action automation engine.

## Stack
- **Backend**: Python 3.13 + FastAPI + SQLModel (SQLite) + `httpx` + `PyJWT` + `bcrypt` + `authlib` (OIDC) + `webauthn` (Passkeys)
- **Frontend**: Vue 3 + Vite + TypeScript + Tailwind CSS + Pinia + `@simplewebauthn/browser`
- **Media & Voice**: MediaMTX (`:554` RTSP, `:9997` API) + FFmpeg + Piper TTS (`en_GB-alba-medium`)

## Features
- **Authentication & API**: Password login, OIDC SSO, WebAuthn Passkeys, scoped `hikc_...` API keys, and OpenAPI docs (`/api/docs`).
- **Video Wall Studio**: Visual `3840×1920` canvas, window CRUD, `AUDIO_OUT_1..4` HDMI routing, and scene Save/Recall.
- **Streams & Restreaming**: Dynamic RTSP/HLS/HTTP restreaming, BBC News with EBU-TT-D subtitles, Proxmox Vitals & alert cards, and persistent `G.711u` voice announcement stream.
- **Receivers & Polling**: Hikvision SDK port `8000` doorbell/unlock listener, SIA DC-09 / `ADM-CID` TCP receiver (`:7777`) with CRC-16 `ACK` and sliding-window deduplication, and Proxmox SSH health polling.
- **Automations**: Configurable Trigger → Condition → Cooldown → Action rules in SQLite.
