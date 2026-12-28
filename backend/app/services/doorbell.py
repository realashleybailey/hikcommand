import asyncio
import json
import os
import sys
import threading
from ctypes import POINTER, c_char_p, c_int, c_long, c_void_p, cast, cdll, sizeof
from sqlmodel import Session
from ..config import HIK_SDK_DIR
from ..db import engine
from ..models import IntegrationSetting
from .event_bus import event_bus


class DoorbellService:
    def __init__(self) -> None:
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self.connected = False
        self.last_error = ""
        self.device_type = None

    def start(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop
        with Session(engine) as session:
            row = session.get(IntegrationSetting, "doorbell")
            cfg = json.loads(row.value_json) if row else {}
        if not cfg.get("enabled", True):
            return
        so_path = os.path.join(HIK_SDK_DIR, "lib-amd64", "libhcnetsdk.so")
        src_path = os.path.join(HIK_SDK_DIR, "src")
        if not os.path.exists(so_path) or not os.path.exists(src_path):
            self.last_error = f"Hikvision SDK not found at {HIK_SDK_DIR}"
            print(f"[Doorbell] {self.last_error}", flush=True)
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, args=(cfg, so_path, src_path), daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self.connected = False

    def restart(self, loop: asyncio.AbstractEventLoop) -> None:
        self.stop()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=3)
        self.start(loop)

    def _emit_async(self, event_type: str, summary: str, payload: dict) -> None:
        if self._loop and not self._loop.is_closed():
            asyncio.run_coroutine_threadsafe(
                event_bus.emit(event_type, "doorbell", summary, "info", payload),
                self._loop,
            )

    def _run(self, cfg: dict, so_path: str, src_path: str) -> None:
        if src_path not in sys.path:
            sys.path.insert(0, src_path)
        from sdk.hcnetsdk import (
            COMM_ALARM_VIDEO_INTERCOM,
            COMM_UPLOAD_VIDEO_INTERCOM_EVENT,
            DWORD,
            LONG,
            NET_DVR_DEVICEINFO_V30,
            NET_DVR_SETUPALARM_PARAM_V50,
            NET_DVR_VIDEO_INTERCOM_ALARM,
            NET_DVR_VIDEO_INTERCOM_EVENT,
            WORD,
            VideoInterComAlarmType,
            VideoInterComEventType,
            fMessageCallBack,
        )

        lib = cdll.LoadLibrary(so_path)
        lib.NET_DVR_Login_V30.argtypes = [c_char_p, WORD, c_char_p, c_char_p, POINTER(NET_DVR_DEVICEINFO_V30)]
        lib.NET_DVR_Logout_V30.argtypes = [c_int]
        lib.NET_DVR_GetErrorMsg.argtypes = [POINTER(c_long)]
        lib.NET_DVR_GetErrorMsg.restype = c_char_p
        lib.NET_DVR_SetDVRMessageCallBack_V50.argtypes = [c_int, fMessageCallBack, c_void_p]
        lib.NET_DVR_SetupAlarmChan_V50.argtypes = [LONG, NET_DVR_SETUPALARM_PARAM_V50, c_char_p, DWORD]

        if not lib.NET_DVR_Init():
            self.last_error = "NET_DVR_Init failed"
            return
        lib.NET_DVR_SetValidIP(0, True)
        lib.NET_DVR_SetReconnect(5000, True)

        @fMessageCallBack
        def on_message(command, alarmer_p, alarm_info_p, buf_len, user_p):
            try:
                if command == COMM_ALARM_VIDEO_INTERCOM:
                    info = cast(alarm_info_p, POINTER(NET_DVR_VIDEO_INTERCOM_ALARM)).contents
                    atype = info.byAlarmType
                    if atype == VideoInterComAlarmType.DOORBELL_RINGING:
                        self._emit_async("doorbell.ring", "Doorbell pressed", {"alarm_type": int(atype)})
                elif command == COMM_UPLOAD_VIDEO_INTERCOM_EVENT:
                    ev = cast(alarm_info_p, POINTER(NET_DVR_VIDEO_INTERCOM_EVENT)).contents
                    etype = ev.byEventType
                    if etype == VideoInterComEventType.UNLOCK_LOG:
                        self._emit_async("doorbell.unlock", "Front door unlocked", {"event_type": int(etype)})
            except Exception as exc:
                self.last_error = str(exc)
            return True

        self._cb_ref = on_message
        lib.NET_DVR_SetDVRMessageCallBack_V50(0, on_message, None)

        user_id = -1
        alarm_handle = -1
        while not self._stop.is_set():
            if user_id < 0:
                dev = NET_DVR_DEVICEINFO_V30()
                user_id = lib.NET_DVR_Login_V30(
                    cfg["ip"].encode("utf-8"),
                    int(cfg.get("port", 8000)),
                    cfg["username"].encode("utf-8"),
                    cfg["password"].encode("utf-8"),
                    dev,
                )
                if user_id < 0:
                    self.connected = False
                    self.last_error = f"Login failed err={lib.NET_DVR_GetLastError()}"
                    self._stop.wait(10)
                    continue
                self.device_type = dev.wDevType
            if alarm_handle < 0:
                param = NET_DVR_SETUPALARM_PARAM_V50()
                param.dwSize = sizeof(NET_DVR_SETUPALARM_PARAM_V50)
                param.byLevel = 1
                param.byAlarmInfoType = 1
                param.byFaceAlarmDetection = 1
                param.byDeployType = 1
                param.bySupport = param.bySupport & ~0x02
                alarm_handle = lib.NET_DVR_SetupAlarmChan_V50(user_id, param, None, 0)
                if alarm_handle < 0:
                    self.connected = False
                    self.last_error = f"SetupAlarmChan failed err={lib.NET_DVR_GetLastError()}"
                    lib.NET_DVR_Logout_V30(user_id)
                    user_id = -1
                    self._stop.wait(10)
                    continue
                self.connected = True
                self.last_error = ""
            self._stop.wait(5)

        if alarm_handle >= 0:
            lib.NET_DVR_CloseAlarmChan_V30(alarm_handle)
        if user_id >= 0:
            lib.NET_DVR_Logout_V30(user_id)
        lib.NET_DVR_Cleanup()
        self.connected = False


doorbell_service = DoorbellService()
