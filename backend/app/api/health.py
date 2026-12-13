"""Health and readiness endpoints."""

from __future__ import annotations

import shutil

from fastapi import APIRouter

from app import __version__
from app.config import get_settings
from app.database import db_health_check
from app.schemas.health import HealthResponse

router = APIRouter(prefix="/health", tags=["health"])


@router.get("", response_model=HealthResponse)
def health() -> HealthResponse:
    """Report service, database, and media-tool availability (roadmap 19)."""
    settings = get_settings()
    database = db_health_check()
    ffmpeg = shutil.which(settings.ffmpeg_path) is not None
    ffprobe = shutil.which(settings.ffprobe_path) is not None
    healthy = database == "ok" and ffmpeg and ffprobe
    return HealthResponse(
        status="ok" if healthy else "degraded",
        version=__version__,
        database=database,
        ffmpeg=ffmpeg,
        ffprobe=ffprobe,
    )
