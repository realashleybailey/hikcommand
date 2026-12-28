import asyncio
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware
from .config import FRONTEND_DIST_DIR, get_secret_key
from .db import init_db
from .routers import auth, core
from .services.adm_cid import adm_cid_server
from .services.announcer import announcer
from .services.doorbell import doorbell_service
from .services.event_bus import event_bus
from .services.proxmox_poller import proxmox_poller
from .services.rule_engine import rule_engine
from .services.stream_manager import stream_manager
from .services.tower_light import tower_light_monitor


@asynccontextmanager
async def lifespan(app: FastAPI):
    import json
    from sqlmodel import Session
    from .db import engine
    from .models import IntegrationSetting
    init_db()
    with Session(engine) as session:
        row = session.get(IntegrationSetting, "announcer")
        if row:
            cfg = json.loads(row.value_json)
            announcer.configure_mixer(cfg.get("bg_stream_slug", ""), cfg.get("bg_volume", 0.35), cfg.get("duck_volume", 0.08))
    event_bus.subscribe(rule_engine.handle_event)
    announcer.start()
    await stream_manager.start()
    await adm_cid_server.start()
    doorbell_service.start(asyncio.get_running_loop())
    await proxmox_poller.start()
    await tower_light_monitor.start()
    try:
        yield
    finally:
        await tower_light_monitor.stop()
        await proxmox_poller.stop()
        doorbell_service.stop()
        await adm_cid_server.stop()
        await stream_manager.stop()
        announcer.stop()


app = FastAPI(
    title="HikCommand API",
    version="1.0.0",
    docs_url="/api/docs",
    redoc_url="/api/redoc",
    openapi_url="/api/openapi.json",
    lifespan=lifespan,
)

app.add_middleware(SessionMiddleware, secret_key=get_secret_key())
app.include_router(auth.router)
app.include_router(core.router)

if FRONTEND_DIST_DIR.exists():
    assets_dir = FRONTEND_DIST_DIR / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

    @app.get("/{full_path:path}")
    async def spa_fallback(full_path: str):
        if full_path.startswith("api/"):
            return {"detail": "Not found"}
        target = FRONTEND_DIST_DIR / full_path
        if full_path and target.is_file():
            return FileResponse(target)
        return FileResponse(FRONTEND_DIST_DIR / "index.html")
