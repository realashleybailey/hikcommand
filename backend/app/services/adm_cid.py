import asyncio
import json
import re
from typing import Any
from sqlmodel import Session, select
from ..db import engine
from ..models import IntegrationSetting, ZoneMapping
from .event_bus import event_bus

FRAME_RE = re.compile(
    r'^([0-9A-Fa-f]{4})([0-9A-Fa-f]{4})("([A-Z0-9-]+)"([0-9]{4})(R[0-9A-Fa-f]+)?(L[0-9A-Fa-f]+)?#([0-9A-Za-z]+)\[(.*)\](?:_.*)?)$'
)
CID_RE = re.compile(r'(?:#[0-9A-Za-z]+\|)?([136])([0-9]{3})\s*([0-9]{2})\s*([0-9]{3})')
LABEL_RE = re.compile(r'\]\[S([^\]]+)$')


def sia_crc16(data: bytes) -> int:
    crc = 0
    for b in data:
        crc ^= b
        for _ in range(8):
            crc = (crc >> 1) ^ 0xA001 if (crc & 1) else (crc >> 1)
    return crc & 0xFFFF


def build_ack(seq: str, rcvr: str, line: str, acct: str) -> bytes:
    body = f'"ACK"{seq}{rcvr}{line}#{acct}[]'.encode("ascii")
    return f"\n{sia_crc16(body):04X}{len(body):04X}".encode("ascii") + body + b"\r"


def format_cid_message(qual: str, code: str, z_label: str) -> tuple[str, str]:
    qcode = f"{qual}{code}"
    if qcode in ("3401", "3403", "3407", "3408"):
        return ("Alarm armed.", "info")
    if qcode == "3441":
        return ("Stay alarm armed.", "info")
    if qcode in ("1401", "1403", "1407"):
        return ("Alarm disarmed.", "info")
    if qcode in ("1130", "1131", "1132", "1134", "1135"):
        return (f"Intrusion alarm triggered in {z_label}.", "crit")
    if qcode == "1110":
        return (f"Fire alarm triggered in {z_label}.", "crit")
    if qcode in ("1120", "1121", "1122"):
        return ("Panic alarm triggered.", "crit")
    if qcode == "1137":
        return (f"Tamper alert on {z_label}.", "warn")
    if qcode == "1301":
        return ("Warning: Alarm panel AC power lost.", "warn")
    if qcode == "3301":
        return ("Alarm panel AC power restored.", "info")
    if qcode == "1302":
        return ("Warning: Alarm panel battery low.", "warn")
    if qcode == "3302":
        return ("Alarm panel battery restored.", "info")
    if qcode == "1384":
        return (f"Warning: Sensor battery low on {z_label}.", "warn")
    return (f"Contact ID {qcode} on {z_label}", "info")


class AdmCidServer:
    def __init__(self) -> None:
        self._server: asyncio.AbstractServer | None = None
        self.active_peers: set[str] = set()
        self.last_heartbeat: str | None = None

    async def start(self) -> None:
        with Session(engine) as session:
            row = session.get(IntegrationSetting, "adm_cid")
            cfg = json.loads(row.value_json) if row else {"enabled": True, "listen_host": "0.0.0.0", "listen_port": 7777}
        if not cfg.get("enabled", True):
            return
        self._server = await asyncio.start_server(
            self._handle_client, cfg.get("listen_host", "0.0.0.0"), int(cfg.get("listen_port", 7777))
        )

    async def stop(self) -> None:
        if self._server:
            self._server.close()
            await self._server.wait_closed()
            self._server = None

    async def restart(self) -> None:
        await self.stop()
        await self.start()

    async def _handle_client(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        addr = writer.get_extra_info("peername")
        peer = f"{addr[0]}:{addr[1]}" if addr else "unknown"
        self.active_peers.add(peer)
        buf = b""
        try:
            while True:
                chunk = await reader.read(4096)
                if not chunk:
                    break
                buf += chunk
                while b"\r" in buf:
                    line_bytes, buf = buf.split(b"\r", 1)
                    raw = line_bytes.lstrip(b"\n\r ").decode("ascii", errors="replace").strip()
                    if raw:
                        await self._process_frame(raw, peer, writer)
        except Exception:
            pass
        finally:
            self.active_peers.discard(peer)
            writer.close()

    async def _process_frame(self, raw: str, peer: str, writer: asyncio.StreamWriter) -> None:
        m = FRAME_RE.match(raw)
        if not m:
            return
        _, _, _, cmd, seq, rcvr, line, acct, data = m.groups()
        writer.write(build_ack(seq, rcvr or "", line or "", acct))
        await writer.drain()

        if cmd == "NULL":
            self.last_heartbeat = peer
            return

        if cmd != "ADM-CID":
            return

        cm = CID_RE.search(data)
        if not cm:
            return
        qual, code, part, zone = cm.groups()
        lm = LABEL_RE.search(data)
        label = lm.group(1).strip() if lm else None
        zone_int = int(zone)

        with Session(engine) as session:
            zm = session.exec(select(ZoneMapping).where(ZoneMapping.zone_number == zone_int)).first()
            if label and not zm:
                session.add(ZoneMapping(zone_number=zone_int, name=label, area_name=f"Area {int(part)}"))
                session.commit()
            z_label = label or (zm.name if zm else f"zone {zone_int}")

        qcode = f"{qual}{code}"
        if qcode == "1602":
            return

        msg, sev = format_cid_message(qual, code, z_label)
        await event_bus.emit(
            event_type="adm_cid.event",
            source=f"axpro:{peer}",
            summary=msg,
            severity=sev,
            payload={
                "qcode": qcode,
                "qualifier": qual,
                "code": code,
                "area": int(part),
                "zone": zone_int,
                "zone_name": z_label,
                "account": acct,
                "cid_message": msg,
                "raw": data,
            },
        )


adm_cid_server = AdmCidServer()
