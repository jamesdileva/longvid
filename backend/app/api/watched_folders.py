"""Watched folders API: automatic import from an external directory (14.1)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.schemas import (
    VideoRead,
    WatchedFolderCreate,
    WatchedFolderRead,
    WatchedFolderUpdate,
)
from app.services import projects as project_service
from app.services import watched_folders as watcher_service
from app.services.watched_folders import WatchedFolderError

DbSession = Annotated[Session, Depends(get_db)]

router = APIRouter(tags=["watched-folders"])


@router.get("/projects/{project_id}/watched-folders", response_model=list[WatchedFolderRead])
def list_watched_folders(project_id: str, db: DbSession) -> list[WatchedFolderRead]:
    """List the folders being polled for new videos in a project."""
    if project_service.get_project(db, project_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Project not found")
    return [
        WatchedFolderRead.model_validate(folder)
        for folder in watcher_service.list_watched_folders(db, project_id)
    ]


@router.post(
    "/projects/{project_id}/watched-folders",
    response_model=WatchedFolderRead,
    status_code=status.HTTP_201_CREATED,
)
def add_watched_folder(
    project_id: str, payload: WatchedFolderCreate, db: DbSession
) -> WatchedFolderRead:
    """Register an existing absolute directory for automatic video imports."""
    project = project_service.get_project(db, project_id)
    if project is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Project not found")
    try:
        folder = watcher_service.add_watched_folder(db, project, payload.path)
    except WatchedFolderError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return WatchedFolderRead.model_validate(folder)


@router.patch("/watched-folders/{folder_id}", response_model=WatchedFolderRead)
def update_watched_folder(
    folder_id: int, payload: WatchedFolderUpdate, db: DbSession
) -> WatchedFolderRead:
    """Pause or resume polling for a watched folder."""
    folder = watcher_service.get_watched_folder(db, folder_id)
    if folder is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Watched folder not found")
    updated = watcher_service.set_watched_folder_enabled(db, folder, payload.enabled)
    return WatchedFolderRead.model_validate(updated)


@router.delete("/watched-folders/{folder_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_watched_folder(folder_id: int, db: DbSession) -> None:
    """Stop watching a folder; already imported videos are kept."""
    if not watcher_service.remove_watched_folder(db, folder_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Watched folder not found")


@router.post("/watched-folders/{folder_id}/scan", response_model=list[VideoRead])
def scan_watched_folder(folder_id: int, db: DbSession) -> list[VideoRead]:
    """Scan now instead of waiting for the next background poll.

    Synchronous because imports are bounded by the folder's contents and the
    UI wants to show newly imported videos immediately.
    """
    folder = watcher_service.get_watched_folder(db, folder_id)
    if folder is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Watched folder not found")
    videos = watcher_service.scan_watched_folder(db, folder)
    return [VideoRead.model_validate(video) for video in videos]
