from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app import db, jobs
from app.config import get_settings
from app.routers.api import router as api_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    settings.ensure_dirs()
    db.init_db()
    await jobs.start_worker_loop()
    # Surface token once for local personal use
    from app.workers.face_engines import list_engines, resolve_engine_name

    print("=" * 60)
    print(f"{settings.app_name} · web-local-first · {settings.app_mode}")
    print(f"  URL:   http://{settings.host}:{settings.port}")
    print(f"  Token: {settings.app_access_token}")
    if settings.local_bootstrap_enabled:
        print("  Local bootstrap: ON (browser can auto-unlock on loopback)")
    else:
        print("  Local bootstrap: OFF — paste token in UI")
    print(f"  Image gen: {'ON' if settings.image_gen_enabled else 'OFF (placeholder)'}")
    print(f"  Face engines: {', '.join(list_engines())} · active={resolve_engine_name(settings)}")
    print(f"  Face quality: {settings.face_swap_quality}")
    print("=" * 60)
    yield
    await jobs.stop_worker_loop()


app = FastAPI(
    title="MemeForge",
    description="High-fidelity photo/video studio · compose · identity transfer",
    version="0.3.1",
    lifespan=lifespan,
)

# Local-only CORS. Origins must match this app's bind port (default 8790).
_settings_boot = get_settings()
_local_origins = [
    f"http://127.0.0.1:{_settings_boot.port}",
    f"http://localhost:{_settings_boot.port}",
]
app.add_middleware(
    CORSMiddleware,
    allow_origins=_local_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["*"],
)

app.include_router(api_router)

STATIC_DIR = Path(__file__).resolve().parent / "static"
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.get("/")
async def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/help")
async def help_page() -> FileResponse:
    return FileResponse(STATIC_DIR / "help.html")


@app.get("/settings")
async def settings_page() -> FileResponse:
    return FileResponse(STATIC_DIR / "settings.html")
