"""Project entity — an isolated video-editing workspace."""

import enum
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, Enum, Float, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.models.base import enum_values
from app.utils.time import utcnow

if TYPE_CHECKING:
    from app.models.video import Video
    from app.models.watched_folder import WatchedFolder


class ProjectStatus(str, enum.Enum):
    """Lifecycle state of a project."""

    ACTIVE = "active"
    ARCHIVED = "archived"


class Project(Base):
    """A workspace that owns videos, jobs, analysis, clips, and exports."""

    __tablename__ = "projects"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[ProjectStatus] = mapped_column(
        Enum(ProjectStatus, values_callable=enum_values),
        default=ProjectStatus.ACTIVE,
        nullable=False,
    )
    workspace_path: Mapped[str] = mapped_column(String(255), nullable=False)
    # Automatic top clips (roadmap 14.2): when candidate generation completes
    # for a video in this project, the best `auto_clip_count` candidates that
    # fit the duration cap are turned into rendered clips automatically.
    # `shorts` is the roadmap default (9:16, captioned, <=60s).
    auto_clips_enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    auto_clip_count: Mapped[int] = mapped_column(Integer, default=5, nullable=False)
    auto_clip_max_duration_seconds: Mapped[float | None] = mapped_column(
        Float, default=60.0, nullable=True
    )
    auto_clip_profile: Mapped[str] = mapped_column(String(32), default="shorts", nullable=False)
    created_at: Mapped[datetime] = mapped_column(default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow, nullable=False)

    videos: Mapped[list["Video"]] = relationship(
        back_populates="project",
        cascade="all, delete-orphan",
    )
    watched_folders: Mapped[list["WatchedFolder"]] = relationship(
        back_populates="project",
        cascade="all, delete-orphan",
    )
