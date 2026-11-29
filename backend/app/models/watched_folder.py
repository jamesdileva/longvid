"""Watched folder entity - an external directory polled for new videos."""

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.utils.time import utcnow

if TYPE_CHECKING:
    from app.models.project import Project


class WatchedFolder(Base):
    """A folder registered for automatic video import (roadmap 14.1).

    The watcher polls enabled folders and imports video files that have not
    been seen before. ``imported_paths`` records absolute source paths so a
    file is imported exactly once, even if its name changes location inside
    the folder tree.
    """

    __tablename__ = "watched_folders"
    __table_args__ = (UniqueConstraint("project_id", "path", name="uq_watched_folder_path"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    project_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    path: Mapped[str] = mapped_column(String(1000), nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    imported_paths: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    last_scan_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow, nullable=False)

    project: Mapped["Project"] = relationship(back_populates="watched_folders")

    @property
    def imported_count(self) -> int:
        """How many source files this folder has imported so far."""
        return len(self.imported_paths or [])
