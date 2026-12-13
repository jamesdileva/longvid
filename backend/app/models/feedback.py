"""Feedback event entity — the user's learning signal (roadmap 15.1).

Append-only history of explicit user decisions: accepting or rejecting a
candidate, editing a clip, exporting a clip. Sprint 15.2 will distil these
events into a preference model, so they are recorded as durable history.

The target ids are plain indexed integers, deliberately without foreign
keys: candidate regeneration deletes candidate rows, and feedback about a
deleted candidate is still valid training signal. History must not vanish
when the entity it describes does.
"""

import enum
from datetime import datetime

from sqlalchemy import Enum, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.models.base import enum_values
from app.utils.time import utcnow


class FeedbackKind(str, enum.Enum):
    """The four explicit decisions the roadmap asks us to learn from."""

    ACCEPTED = "accepted"
    REJECTED = "rejected"
    EDITED = "edited"
    EXPORTED = "exported"


class FeedbackEvent(Base):
    """One recorded user decision about a candidate, clip, or export."""

    __tablename__ = "feedback_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    kind: Mapped[FeedbackKind] = mapped_column(
        Enum(FeedbackKind, values_callable=enum_values), nullable=False, index=True
    )
    project_id: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    video_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    candidate_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    clip_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    export_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    created_at: Mapped[datetime] = mapped_column(default=utcnow, nullable=False, index=True)
