"""Watched folder schemas - the API contract mirrored by frontend types."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class WatchedFolderCreate(BaseModel):
    """Absolute path of a directory to poll for new videos."""

    path: str = Field(min_length=1, max_length=1000)


class WatchedFolderUpdate(BaseModel):
    """Enable or pause automatic polling for a folder."""

    enabled: bool


class WatchedFolderRead(BaseModel):
    """Watched folder representation returned by the API."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    project_id: str
    path: str
    enabled: bool
    imported_count: int
    last_scan_at: datetime | None
    last_error: str | None
    created_at: datetime
    updated_at: datetime
