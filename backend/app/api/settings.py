"""Settings API: effective configuration for display (roadmap 20)."""

from __future__ import annotations

import shutil

from fastapi import APIRouter

from app.config import get_settings
from app.schemas.settings import SystemSettingsRead

router = APIRouter(prefix="/settings", tags=["settings"])


@router.get("", response_model=SystemSettingsRead)
def system_settings() -> SystemSettingsRead:
    """Report the running configuration (env-driven; restart to change)."""
    settings = get_settings()
    return SystemSettingsRead(
        host=settings.host,
        port=settings.port,
        data_dir=str(settings.data_dir),
        llm_enabled=settings.llm_enabled,
        llm_provider=settings.llm_provider,
        llm_model=settings.ollama_model,
        llm_host=settings.ollama_host,
        transcription_provider=settings.transcription_provider,
        whisper_model=settings.whisper_model,
        vision_provider=settings.vision_provider,
        multimodal_enabled=settings.multimodal_enabled,
        preference_max_weight=settings.preference_max_weight,
        job_workers=settings.job_workers,
        job_max_runtime_seconds=settings.job_max_runtime_seconds,
        watch_enabled=settings.watch_enabled,
        watch_interval_seconds=settings.watch_interval_seconds,
        ffmpeg_available=shutil.which(settings.ffmpeg_path) is not None,
        ffprobe_available=shutil.which(settings.ffprobe_path) is not None,
    )
