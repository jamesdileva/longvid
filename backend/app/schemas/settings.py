"""System settings schema — effective configuration for display (roadmap 20).

Values come from environment configuration at startup; this read model
never includes secrets (there are none to show yet — API keys for future
cloud providers must stay in the environment, never in responses).
"""

from __future__ import annotations

from pydantic import BaseModel


class SystemSettingsRead(BaseModel):
    """Effective (non-secret) backend configuration."""

    host: str
    port: int
    web_enabled: bool
    web_dist_dir: str | None
    data_dir: str
    llm_enabled: bool
    llm_provider: str
    llm_model: str
    llm_host: str
    transcription_provider: str
    whisper_model: str
    whisper_device: str
    whisper_compute_type: str
    cuda_device_count: int
    ollama_num_gpu: int | None
    ffmpeg_encoder: str
    vision_provider: str
    multimodal_enabled: bool
    preference_max_weight: float
    job_workers: int
    job_max_runtime_seconds: float
    watch_enabled: bool
    watch_interval_seconds: float
    ffmpeg_available: bool
    ffprobe_available: bool
