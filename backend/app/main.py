"""FastAPI application factory and programmatic entrypoint.

Run from the ``backend/`` directory::

    .venv\\Scripts\\python -m app.main
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles

from app import __version__
from app.api import api_router
from app.config import REPO_ROOT, Settings, get_settings
from app.database import init_db
from app.workers.queue import resume_pending_jobs, shutdown_queue
from app.workers.watcher import start_watcher, stop_watcher

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
logger = logging.getLogger("longvid")


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    """Initialize storage on startup; drain the job queue on shutdown."""
    settings = get_settings()
    Path(settings.data_dir).mkdir(parents=True, exist_ok=True)
    init_db()
    # Background processing (14.3): pick up jobs interrupted by a previous
    # shutdown before accepting new work, so nothing is lost to a restart.
    resume_pending_jobs()
    if settings.watch_enabled:
        start_watcher(settings.watch_interval_seconds)
    logger.info("LongVid backend initialized (data dir: %s)", settings.data_dir)
    yield
    stop_watcher()
    shutdown_queue()
    logger.info("LongVid backend stopped")


def create_app() -> FastAPI:
    """Build the application, wire routers, and initialize the database."""
    app = FastAPI(title="LongVid", version=__version__, lifespan=lifespan)
    # The Vite dev server runs on a different origin than the backend.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://127.0.0.1:5173",
            "http://localhost:5173",
            "null",  # packaged renderer loads from file:// (Origin: null)
        ],
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(api_router)
    _mount_web_app(app)
    return app


def _resolve_web_dist(settings: Settings) -> Path | None:
    """Frontend build directory to serve, or None when web mode is off."""
    if settings.web_dist_dir is not None:
        candidate = Path(settings.web_dist_dir)
        return candidate if (candidate / "index.html").is_file() else None
    if not settings.web_enabled:
        return None
    candidate = REPO_ROOT / "frontend" / "dist"
    return candidate if (candidate / "index.html").is_file() else None


def _mount_web_app(app: FastAPI) -> None:
    """Serve the built frontend with SPA fallback (roadmap 20 web mode).

    API routes were registered first and keep precedence; unknown non-API
    paths fall back to index.html (with an API-base meta marker the
    frontend uses to resolve same-origin API URLs). No auth exists in web
    mode — the bind address is the trust boundary (default loopback).
    """
    dist = _resolve_web_dist(get_settings())
    if dist is None:
        return
    logger.info("Serving web UI from %s", dist)
    assets = dist / "assets"
    if assets.is_dir():
        app.mount("/assets", StaticFiles(directory=assets), name="web-assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    def spa_fallback(full_path: str) -> HTMLResponse:
        if full_path == "api" or full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="Not Found")
        index = dist / "index.html"
        if not index.is_file():
            raise HTTPException(status_code=404, detail="Not Found")
        html = index.read_text(encoding="utf-8")
        if "longvid-api-base" not in html:
            marker = '<meta name="longvid-api-base" content="/api">'
            html = (
                html.replace("</head>", f"{marker}</head>", 1)
                if "</head>" in html
                else marker + html
            )
        return HTMLResponse(html)


app = create_app()


def run() -> None:
    """Serve the API with uvicorn using configured host/port."""
    import uvicorn

    settings = get_settings()
    Path(settings.data_dir).mkdir(parents=True, exist_ok=True)
    init_db()
    uvicorn.run(app, host=settings.host, port=settings.port, log_level=settings.log_level)


if __name__ == "__main__":
    run()
