"""Feedback recording and queries (roadmap 15.1).

Recording happens inside the services that already own each mutation
(candidates, clips, exports) so every explicit user decision lands in one
append-only history that the preference model (15.2) will learn from.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.analysis.preferences import (
    CandidateSample,
    ClipSample,
    build_preference_profile,
)
from app.models.candidate import ClipCandidate
from app.models.clip import Clip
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


def get_project_preferences(db: Session, project_id: str) -> dict:
    """Resolve a project's feedback events into preference samples (15.2).

    Events whose candidate/clip row no longer exists (e.g. after candidate
    regeneration) still count toward the totals but contribute no sample.
    """
    events = list(
        db.execute(
            select(FeedbackEvent)
            .where(FeedbackEvent.project_id == project_id)
            .order_by(FeedbackEvent.id)
        ).scalars()
    )

    def candidate_sample(event: FeedbackEvent) -> CandidateSample | None:
        if event.candidate_id is None:
            return None
        candidate = db.get(ClipCandidate, event.candidate_id)
        if candidate is None:
            return None
        return CandidateSample(
            duration_seconds=max(candidate.end_seconds - candidate.start_seconds, 0.0),
            category=candidate.category,
            audio_score=candidate.audio_score,
        )

    def clip_sample(event: FeedbackEvent) -> ClipSample | None:
        if event.clip_id is None:
            return None
        clip = db.get(Clip, event.clip_id)
        if clip is None:
            return None
        plan = clip.editing_plan or {}
        return ClipSample(
            duration_seconds=clip.duration_seconds,
            profile=clip.editing_profile,
            captions=bool(plan.get("captions")),
            zoom=bool(plan.get("zoom") or plan.get("zoom_pulses")),
        )

    accepted = [
        sample
        for event in events
        if event.kind == FeedbackKind.ACCEPTED and (sample := candidate_sample(event))
    ]
    rejected = [
        sample
        for event in events
        if event.kind == FeedbackKind.REJECTED and (sample := candidate_sample(event))
    ]
    exported = [
        sample
        for event in events
        if event.kind == FeedbackKind.EXPORTED and (sample := clip_sample(event))
    ]
    edited = [
        sample
        for event in events
        if event.kind == FeedbackKind.EDITED and (sample := clip_sample(event))
    ]
    return build_preference_profile(
        accepted=accepted,
        rejected=rejected,
        exported_clips=exported,
        edited_clips=edited,
        counts=summarize_feedback(db, project_id),
    )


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
