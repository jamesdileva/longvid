"""Feedback schemas — the API contract mirrored by the frontend ``types/``."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel

from app.models.feedback import FeedbackKind


class FeedbackRead(BaseModel):
    """One recorded user decision, with its video filename for display."""

    id: int
    kind: FeedbackKind
    project_id: str
    video_id: int | None
    candidate_id: int | None
    clip_id: int | None
    export_id: int | None
    video_filename: str | None
    created_at: datetime


class CategoryPreferenceRead(BaseModel):
    """How often accepted candidates carried this category."""

    category: str
    count: int
    share: float


class ProfilePreferenceRead(BaseModel):
    """How often exported/edited clips used this editing profile."""

    profile: str
    count: int
    share: float


class PreferenceProfileRead(BaseModel):
    """Learned per-project preferences (roadmap 15.2).

    Learned fields are null/empty until at least three positive samples
    (accepted candidates + exported clips) exist; ``confidence`` ramps
    from 0 to 1 with the number of resolved feedback samples.
    """

    accepted: int
    rejected: int
    edited: int
    exported: int
    total: int
    enough_data: bool
    confidence: float
    median_duration_seconds: float | None
    duration_range_seconds: list[float] | None
    preferred_categories: list[CategoryPreferenceRead]
    preferred_profiles: list[ProfilePreferenceRead]
    accepted_audio_score: float | None
    rejected_audio_score: float | None
    captions_share: float | None
    zoom_share: float | None


class FeedbackSummaryRead(BaseModel):
    """Per-kind feedback counts for a project."""

    accepted: int
    rejected: int
    edited: int
    exported: int
    total: int
