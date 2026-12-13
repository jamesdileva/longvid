"""Project schemas — the API contract mirrored by the frontend ``types/``."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.models.project import ProjectStatus


class ProjectCreate(BaseModel):
    """Payload for creating a project."""

    name: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=2000)


class ProjectUpdate(BaseModel):
    """Payload for updating a project. All fields optional."""

    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    status: ProjectStatus | None = None
    # Automatic top clips (roadmap 14.2). `auto_clip_max_duration_seconds`
    # may be set to null to remove the project-level duration cap.
    auto_clips_enabled: bool | None = None
    auto_clip_count: int | None = Field(default=None, ge=1, le=50)
    auto_clip_max_duration_seconds: float | None = Field(default=None, gt=0, le=3600)
    auto_clip_profile: str | None = Field(default=None, min_length=1, max_length=32)


class StorageRead(BaseModel):
    """Workspace disk usage by top-level category (roadmap 19)."""

    project_id: str
    total_bytes: int
    categories: dict[str, int]


class CleanupResult(BaseModel):
    """Outcome of an orphan-file cleanup (roadmap 19)."""

    removed_files: int
    removed_bytes: int


class ProjectRead(BaseModel):
    """Project representation returned by the API."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    description: str | None
    status: ProjectStatus
    workspace_path: str
    auto_clips_enabled: bool
    auto_clip_count: int
    auto_clip_max_duration_seconds: float | None
    auto_clip_profile: str
    video_count: int
    clip_count: int
    created_at: datetime
    updated_at: datetime
