"""Feedback recording and queries (roadmap 15.1).

Recording happens inside the services that already own each mutation
(candidates, clips, exports) so every explicit user decision lands in one
append-only history that the preference model (15.2) will learn from.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.feedback import FeedbackEvent, FeedbackKind
from app.models.video import Video


def record_feedback(
    db: Session,
    *,
    kind: FeedbackKind,
    project_id: str,
    video_id: int | None = None,
    candidate_id: int | None = None,
    clip_id: int | None = None,
    export_id: int | None = None,
) -> FeedbackEvent:
    """Append one feedback event and commit it."""
    event = FeedbackEvent(
        kind=kind,
        project_id=project_id,
        video_id=video_id,
        candidate_id=candidate_id,
        clip_id=clip_id,
        export_id=export_id,
    )
    db.add(event)
    db.commit()
    db.refresh(event)
    return event


def list_feedback(
    db: Session,
    project_id: str,
    *,
    kind: FeedbackKind | None = None,
    limit: int = 100,
) -> list[tuple[FeedbackEvent, str | None]]:
    """Recent feedback for a project, newest first, with video filenames."""
    stmt = (
        select(FeedbackEvent, Video.filename)
        .outerjoin(Video, Video.id == FeedbackEvent.video_id)
        .where(FeedbackEvent.project_id == project_id)
        .order_by(FeedbackEvent.id.desc())
        .limit(limit)
    )
    if kind is not None:
        stmt = stmt.where(FeedbackEvent.kind == kind)
    return [(event, filename) for event, filename in db.execute(stmt).all()]


def summarize_feedback(db: Session, project_id: str) -> dict[str, int]:
    """Per-kind counts for a project, including a total."""
    rows = db.execute(
        select(FeedbackEvent.kind, func.count())
        .where(FeedbackEvent.project_id == project_id)
        .group_by(FeedbackEvent.kind)
    ).all()
    counts = {kind.value: 0 for kind in FeedbackKind}
    for kind, count in rows:
        counts[kind.value] = int(count)
    counts["total"] = sum(counts.values())
    return counts


def to_read_dict(event: FeedbackEvent, video_filename: str | None) -> dict[str, Any]:
    """API representation of one event, with its video filename attached."""
    return {
        "id": event.id,
        "kind": event.kind,
        "project_id": event.project_id,
        "video_id": event.video_id,
        "candidate_id": event.candidate_id,
        "clip_id": event.clip_id,
        "export_id": event.export_id,
        "video_filename": video_filename,
        "created_at": event.created_at,
    }
