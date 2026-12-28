import asyncio
import json
import os
from typing import Any
import httpx
from sqlmodel import Session
from ..config import SSH_KEY_PATH
from ..db import engine
from ..models import IntegrationSetting
from .decoder_client import decoder_client
from .event_bus import event_bus
from .stream_manager import stream_manager

REMOTE_PROBE_SCRIPT = r"""
python3 - << 'PY'
import json, os, subprocess

def run(cmd):
    p = subprocess.run(cmd, shell=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    return p.returncode, p.stdout.strip()

pools = []
_, out = run("zpool list -H -o name,health,capacity")
for line in out.splitlines():
    parts = line.split("\t")
    if len(parts) >= 3:
        pools.append({"name": parts[0], "health": parts[1], "capacity_pct": int(parts[2].rstrip("%") or 0)})

_, zstatus = run("zpool status -x")
_, df_root = run("df --output=pcent / | tail -n 1")
root_pct = int("".join(c for c in df_root if c.isdigit()) or 0)

_, mem_raw = run("awk '/MemTotal/{t=$2} /MemAvailable/{a=$2} END{printf \"%d\", (t-a)*100/t}' /proc/meminfo")
ram_pct = int(mem_raw or 0)

_, cpu_raw = run("awk 'NR==1{u=$2+$3+$4; t=$2+$3+$4+$5+$6+$7+$8} END{}' /proc/stat; python3 -c 'import time; r=lambda: [int(x) for x in open(\"/proc/stat\").readline().split()[1:8]]; a=r(); time.sleep(0.3); b=r(); dt=sum(b)-sum(a); di=(b[3]+b[4])-(a[3]+a[4]); print(int((dt-di)*100/dt) if dt>0 else 0)'")
cpu_pct = int(cpu_raw.splitlines()[-1] or 0)

smart_fail = []
for dev in sorted(os.listdir("/dev")):
    if len(dev) == 3 and dev.startswith("sd"):
        rc, _ = run(f"smartctl -n standby,0 -H -q silent /dev/{dev}")
        if rc == 2:
            rc, _ = run(f"smartctl -d sat -n standby,0 -H -q silent /dev/{dev}")
        if rc & 8:
            smart_fail.append(f"/dev/{dev}")

_, failed = run("systemctl --failed --no-legend --plain | awk '{print $1}'")
pretend = {k: os.path.exists(f"/run/pretend-{k}") for k in ("disk", "space", "ram", "cpu")}

print(json.dumps({
    "pools": pools,
    "zstatus": zstatus,
    "root_pct": root_pct,
    "ram_pct": ram_pct,
    "cpu_pct": cpu_pct,
    "smart_fail": smart_fail,
    "failed_units": [x for x in failed.splitlines() if x],
    "pretend": pretend,
}))
PY
"""


class ProxmoxPoller:
    def __init__(self) -> None:
        self._task: asyncio.Task | None = None
        self._running = False
        self.latest: dict[str, Any] = {"state": "UNKNOWN", "reasons": []}
        self._active_cats: set[str] = set()

    async def start(self) -> None:
        self._running = True
        self._task = asyncio.create_task(self._loop())

    async def stop(self) -> None:
        self._running = False
        if self._task:
            self._task.cancel()

    async def poll_once(self) -> dict[str, Any]:
        with Session(engine) as session:
            pve_row = session.get(IntegrationSetting, "proxmox")
            light_row = session.get(IntegrationSetting, "tower_light")
        cfg = json.loads(pve_row.value_json) if pve_row else {}
        light_cfg = json.loads(light_row.value_json) if light_row else {}

        if not cfg.get("enabled", True):
            return self.latest
        if not os.path.exists(SSH_KEY_PATH):
            self.latest = {"state": "UNKNOWN", "reasons": [f"SSH key missing at {SSH_KEY_PATH}"]}
            return self.latest

        cmd = [
            "ssh", "-i", SSH_KEY_PATH, "-o", "StrictHostKeyChecking=no", "-o", "BatchMode=yes",
            "-o", "ConnectTimeout=5", "-p", str(cfg.get("ssh_port", 22)),
            f"{cfg.get('ssh_user', 'root')}@{cfg.get('host', '192.168.0.3')}",
            "bash -s",
        ]
        proc = await asyncio.create_subprocess_exec(
            *cmd, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
        )
        stdout, stderr = await asyncio.wait_for(proc.communicate(REMOTE_PROBE_SCRIPT.encode("utf-8")), timeout=15)
        if proc.returncode != 0:
            self.latest = {"state": "WARN", "reasons": [f"SSH poll error: {stderr.decode(errors='replace').strip()}"]}
            return self.latest

        data = json.loads(stdout.decode("utf-8"))
        state = "OK"
        reasons: list[str] = []
        cats: dict[str, list[str]] = {"disk": [], "space": [], "ram": [], "cpu": []}

        def flag(sev: str, cat: str, msg: str):
            nonlocal state
            reasons.append(msg)
            if cat in cats:
                cats[cat].append(msg)
            if sev == "CRIT":
                state = "CRIT"
            elif sev == "WARN" and state != "CRIT":
                state = "WARN"

        for p in data.get("pools", []):
            if p["health"] != "ONLINE":
                flag("CRIT", "disk", f"zpool {p['name']} is {p['health']}")
            if p["name"] != "MediaNAS":
                if p["capacity_pct"] >= cfg.get("crit_space_pct", 95):
                    flag("CRIT", "space", f"zpool {p['name']} at {p['capacity_pct']}%")
                elif p["capacity_pct"] >= cfg.get("warn_space_pct", 85):
                    flag("WARN", "space", f"zpool {p['name']} at {p['capacity_pct']}%")

        zstatus = data.get("zstatus", "")
        if zstatus and "all pools are healthy" not in zstatus:
            if any(k in zstatus.lower() for k in ("degraded", "faulted", "unavail", "offline", "corrupted", "data errors")):
                flag("CRIT", "disk", "zpool status unhealthy")

        for dev in data.get("smart_fail", []):
            flag("CRIT", "disk", f"SMART failed on {dev}")

        if data.get("root_pct", 0) >= cfg.get("crit_space_pct", 95):
            flag("CRIT", "space", f"root / at {data['root_pct']}%")
        elif data.get("root_pct", 0) >= cfg.get("warn_space_pct", 85):
            flag("WARN", "space", f"root / at {data['root_pct']}%")

        if data.get("ram_pct", 0) >= cfg.get("crit_ram_pct", 95):
            flag("CRIT", "ram", f"RAM at {data['ram_pct']}%")
        elif data.get("ram_pct", 0) >= cfg.get("warn_ram_pct", 85):
            flag("WARN", "ram", f"RAM at {data['ram_pct']}%")

        if data.get("cpu_pct", 0) >= cfg.get("crit_cpu_pct", 95):
            flag("CRIT", "cpu", f"CPU at {data['cpu_pct']}%")
        elif data.get("cpu_pct", 0) >= cfg.get("warn_cpu_pct", 85):
            flag("WARN", "cpu", f"CPU at {data['cpu_pct']}%")

        pretend = data.get("pretend", {})
        if pretend.get("disk"):
            flag("CRIT", "disk", "Simulated disk failure")
        if pretend.get("space"):
            flag("WARN", "space", "Simulated low disk space")
        if pretend.get("ram"):
            flag("WARN", "ram", "Simulated high RAM usage")
        if pretend.get("cpu"):
            flag("WARN", "cpu", "Simulated CPU spike")

        self.latest = {
            "state": state,
            "reasons": reasons,
            "metrics": data,
        }

        # Update vitals PNG card
        stream_manager.update_alert_card(
            "vitals",
            f"PROXMOX: {state}",
            f"CPU {data.get('cpu_pct', 0)}% • RAM {data.get('ram_pct', 0)}% • Root {data.get('root_pct', 0)}%",
            "#22c55e" if state == "OK" else ("#ef4444" if state == "CRIT" else "#f59e0b"),
        )

        # Update Tower Light
        if light_cfg.get("enabled", True) and light_cfg.get("url"):
            btn = {"OK": "Health%20OK", "WARN": "Health%20Warn", "CRIT": "Health%20Crit"}[state]
            try:
                async with httpx.AsyncClient(timeout=3.0) as client:
                    await client.post(f"{light_cfg['url'].rstrip('/')}/button/{btn}/press")
            except Exception:
                pass

        # Edge-triggered alerts & auto-closing cleared popups
        for cat, msgs in cats.items():
            if msgs:
                stream_manager.update_alert_card(f"alert-{cat}", f"PVE {cat.upper()} ALERT", "; ".join(msgs), "#ef4444" if state == "CRIT" else "#f59e0b")
                if cat not in self._active_cats:
                    self._active_cats.add(cat)
                    await event_bus.emit(
                        "proxmox.alert", "proxmox", f"Proxmox {cat}: {'; '.join(msgs)}",
                        "crit" if state == "CRIT" else "warn",
                        {"category": cat, "reason": "; ".join(msgs), "state": state},
                    )
            else:
                if cat in self._active_cats:
                    self._active_cats.discard(cat)
                    await decoder_client.close_popup(f"pve_{cat}")
                    await event_bus.emit("proxmox.ok", "proxmox", f"Proxmox {cat} alert cleared", "info", {"category": cat})

        return self.latest

    async def _loop(self) -> None:
        while self._running:
            t0 = asyncio.get_running_loop().time()
            try:
                await self.poll_once()
            except Exception as exc:
                self.latest = {"state": "WARN", "reasons": [str(exc)]}
            with Session(engine) as session:
                row = session.get(IntegrationSetting, "proxmox")
                interval = json.loads(row.value_json).get("poll_interval_sec", 8) if row else 8
            elapsed = asyncio.get_running_loop().time() - t0
            await asyncio.sleep(max(3.0, float(interval) - elapsed))


proxmox_poller = ProxmoxPoller()
