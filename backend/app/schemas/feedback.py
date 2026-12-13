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


class FeedbackSummaryRead(BaseModel):
    """Per-kind feedback counts for a project."""

    accepted: int
    rejected: int
    edited: int
    exported: int
    total: int
