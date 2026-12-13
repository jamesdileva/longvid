"""Feedback API: read the recorded user-decision history (roadmap 15.1)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.feedback import FeedbackKind
from app.schemas import FeedbackRead, FeedbackSummaryRead, PreferenceProfileRead
from app.services import feedback as feedback_service
from app.services import projects as project_service

DbSession = Annotated[Session, Depends(get_db)]

router = APIRouter(prefix="/projects", tags=["feedback"])


@router.get("/{project_id}/feedback", response_model=list[FeedbackRead])
def list_feedback(
    project_id: str,
    db: DbSession,
    kind: FeedbackKind | None = None,
    limit: int = Query(default=100, ge=1, le=500),
) -> list[dict]:
    """Recent feedback events for a project, newest first."""
    if project_service.get_project(db, project_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Project not found")
    events = feedback_service.list_feedback(db, project_id, kind=kind, limit=limit)
    return [feedback_service.to_read_dict(event, filename) for event, filename in events]


@router.get("/{project_id}/preferences", response_model=PreferenceProfileRead)
def project_preferences(project_id: str, db: DbSession) -> dict:
    """Learned preference profile for a project (roadmap 15.2)."""
    if project_service.get_project(db, project_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Project not found")
    return feedback_service.get_project_preferences(db, project_id)


@router.get("/{project_id}/feedback/summary", response_model=FeedbackSummaryRead)
def feedback_summary(project_id: str, db: DbSession) -> dict[str, int]:
    """Per-kind feedback counts for a project."""
    if project_service.get_project(db, project_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Project not found")
    return feedback_service.summarize_feedback(db, project_id)
