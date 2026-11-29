"""Watched folders: register directories and import new videos (roadmap 14.1).

Scanning is intentionally incremental: every successfully seen source path is
recorded on the folder row, so a file is imported exactly once. Imports run
through the same validation, probing, and preview pipeline as manual imports.
"""

from __future__ import annotations

import logging
import threading
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models.project import Project
from app.models.video import Video
from app.models.watched_folder import WatchedFolder
from app.services import videos as video_service
from app.utils.time import utcnow
from app.workers.automation import start_auto_chain

logger = logging.getLogger("longvid.watcher")

# The background poller and the manual "scan now" endpoint must not import the
# same file twice.
_SCAN_LOCK = threading.Lock()


class WatchedFolderError(ValueError):
    """Raised when a folder cannot be watched."""


def list_watched_folders(db: Session, project_id: str) -> list[WatchedFolder]:
    """All folders registered for a project, oldest first."""
    stmt = (
        select(WatchedFolder)
        .where(WatchedFolder.project_id == project_id)
        .order_by(WatchedFolder.created_at.asc())
    )
    return list(db.execute(stmt).scalars())


def get_watched_folder(db: Session, folder_id: int) -> WatchedFolder | None:
    """One watched folder by id, or ``None``."""
    return db.get(WatchedFolder, folder_id)


def add_watched_folder(db: Session, project: Project, path: str) -> WatchedFolder:
    """Register an existing directory for automatic imports.

    The path must be absolute and must exist; relative paths would resolve
    against the backend's working directory, which is never what a user means.
    """
    root = Path(path).expanduser()
    if not root.is_absolute():
        raise WatchedFolderError("Folder path must be absolute")
    root = root.resolve()
    if not root.is_dir():
        raise WatchedFolderError(f"Folder does not exist: {root}")

    existing = db.execute(
        select(WatchedFolder).where(
            WatchedFolder.project_id == project.id,
            WatchedFolder.path == str(root),
        )
    ).scalar_one_or_none()
    if existing is not None:
        raise WatchedFolderError("This folder is already being watched")

    folder = WatchedFolder(
        project_id=project.id,
        path=str(root),
        imported_paths=[],
    )
    db.add(folder)
    db.commit()
    db.refresh(folder)
    return folder


def set_watched_folder_enabled(db: Session, folder: WatchedFolder, enabled: bool) -> WatchedFolder:
    """Enable or pause polling for a folder without deleting its history."""
    folder.enabled = enabled
    db.commit()
    db.refresh(folder)
    return folder


def remove_watched_folder(db: Session, folder_id: int) -> bool:
    """Forget a watched folder. Already imported videos are kept."""
    folder = get_watched_folder(db, folder_id)
    if folder is None:
        return False
    db.delete(folder)
    db.commit()
    return True


def scan_watched_folder(db: Session, folder: WatchedFolder) -> list[Video]:
    """Import every new supported video file below a watched folder.

    Files are imported in path order for deterministic behavior. A file that
    fails to import is recorded as seen so a corrupt file does not wedge every
    subsequent scan; the error is surfaced on the folder row.
    """
    settings = get_settings()
    folder.last_scan_at = utcnow()

    with _SCAN_LOCK:
        root = Path(folder.path)
        if not root.is_dir():
            folder.last_error = f"Folder not found: {folder.path}"
            db.commit()
            return []

        imported = {str(p) for p in (folder.imported_paths or [])}
        pending = [
            candidate
            for candidate in sorted(root.rglob("*"))
            if candidate.is_file()
            and candidate.suffix.lower() in settings.allowed_video_extensions
            and str(candidate.resolve()) not in imported
        ]

        videos: list[Video] = []
        errors: list[str] = []
        for candidate in pending:
            key = str(candidate.resolve())
            try:
                video = video_service.import_video(db, folder.project, candidate)
            except Exception as exc:  # noqa: BLE001 - one bad file must not stop the scan
                logger.warning("Watched import failed for %s: %s", candidate, exc)
                errors.append(f"{candidate.name}: {exc}")
                imported.add(key)
                continue

            video.auto_process = True
            db.commit()
            imported.add(key)
            folder.imported_paths = sorted(imported)
            db.commit()
            start_auto_chain(db, video)
            videos.append(video)

        folder.imported_paths = sorted(imported)
        folder.last_error = "; ".join(errors) if errors else None
        db.commit()

    if videos:
        logger.info("Watched folder %s imported %s video(s)", folder.id, len(videos))
    return videos


def scan_all_watched_folders(db: Session) -> int:
    """Scan every enabled folder once; return the number of imported videos."""
    stmt = select(WatchedFolder).where(WatchedFolder.enabled.is_(True))
    total = 0
    for folder in db.execute(stmt).scalars():
        total += len(scan_watched_folder(db, folder))
    return total
