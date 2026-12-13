"""Clips API: turn candidates into rendered MP4 clips (roadmap Phase 9)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.database import get_db
from app.editing import UnknownProfileError, get_profile, parse_reedit_request
from app.models.candidate import CandidateStatus, ClipCandidate
from app.models.processing import JobType
from app.schemas import ClipGenerateRequest, ClipRead, ClipReeditRequest, ClipUpdate
from app.services import candidates as candidate_service
from app.services import clips as clip_service
from app.services import jobs as job_service
from app.services import projects as project_service
from app.services import videos as video_service
from app.services.workspace import WorkspaceError, asset_path
from app.workers.queue import get_queue

DbSession = Annotated[Session, Depends(get_db)]

router = APIRouter(tags=["clips"])

SELECTION_SIZES = {"top5": 5, "top10": 10}

CAPTION_MEDIA_TYPES = {"srt": "application/x-subrip", "ass": "text/x-ssa"}


@router.post(
    "/videos/{video_id}/generate-clips",
    response_model=dict,
    status_code=status.HTTP_202_ACCEPTED,
)
def generate_clips(video_id: int, payload: ClipGenerateRequest, db: DbSession) -> dict:
    """Create clip definitions for the chosen candidates and queue rendering."""
    video = video_service.get_video(db, video_id)
    if video is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Video not found")
    if job_service.active_job_exists(db, video_id, JobType.GENERATE_CLIP):
        raise HTTPException(status.HTTP_409_CONFLICT, "Clip generation is already active")

    candidates = candidate_service.list_video_candidates(db, video_id)
    if not candidates:
        raise HTTPException(status.HTTP_409_CONFLICT, "No candidates; detect highlights first")

    try:
        profile = get_profile(payload.editing_profile)
    except UnknownProfileError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc

    existing = clip_service.existing_candidate_ids(db, video_id)
    selected = _select_candidates(candidates, payload, existing)
    if not selected:
        raise HTTPException(status.HTTP_409_CONFLICT, "No new candidates to clip")

    clip_service.create_clips_for_candidates(db, video, selected, profile)
    db.commit()

    job = job_service.create_job(db, video_id, JobType.GENERATE_CLIP)
    get_queue().submit(job.id)
    return {"job_id": job.id, "status": job.status.value, "clip_count": len(selected)}


@router.get("/videos/{video_id}/clips", response_model=list[ClipRead])
def list_video_clips(video_id: int, db: DbSession) -> list[ClipRead]:
    """Clips for a video, newest first."""
    if video_service.get_video(db, video_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Video not found")
    return [ClipRead.model_validate(clip) for clip in clip_service.list_video_clips(db, video_id)]


@router.get("/projects/{project_id}/clips", response_model=list[ClipRead])
def list_project_clips(project_id: str, db: DbSession) -> list[ClipRead]:
    """All clips across a project's videos, newest first."""
    if project_service.get_project(db, project_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Project not found")
    return [
        ClipRead.model_validate(clip) for clip in clip_service.list_project_clips(db, project_id)
    ]


@router.get("/clips/{clip_id}", response_model=ClipRead)
def get_clip(clip_id: int, db: DbSession) -> ClipRead:
    """One clip by id."""
    clip = clip_service.get_clip(db, clip_id)
    if clip is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Clip not found")
    return ClipRead.model_validate(clip)


@router.patch("/clips/{clip_id}", response_model=ClipRead)
def update_clip(clip_id: int, payload: ClipUpdate, db: DbSession) -> ClipRead:
    """Update a clip's editable fields (title, range, manual overrides).

    A range edit or a flipped override marks the clip pending and queues
    a re-render job.
    """
    existing = clip_service.get_clip(db, clip_id)
    if existing is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Clip not found")
    old_range = (existing.start_seconds, existing.end_seconds)
    was_ready = existing.status.value == "ready"
    try:
        clip = clip_service.update_clip(
            db,
            clip_id,
            payload.title,
            start_seconds=payload.start_seconds,
            end_seconds=payload.end_seconds,
            captions=payload.captions,
            zoom=payload.zoom,
            pacing=payload.pacing,
            audio_normalization=payload.audio_normalization,
            aspect_ratio=payload.aspect_ratio,
        )
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    if clip is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Clip not found")
    range_changed = (clip.start_seconds, clip.end_seconds) != old_range
    pending_after = clip.status.value == "pending" and was_ready
    if (range_changed or pending_after) and not job_service.active_job_exists(
        db, clip.video_id, JobType.GENERATE_CLIP
    ):
        job = job_service.create_job(db, clip.video_id, JobType.GENERATE_CLIP)
        get_queue().submit(job.id)
    return ClipRead.model_validate(clip)


@router.post("/clips/{clip_id}/re-edit", response_model=dict)
def reedit_clip(clip_id: int, payload: ClipReeditRequest, db: DbSession) -> dict:
    """Apply a free-text AI re-edit request to a clip (roadmap 17.3).

    The request is parsed deterministically into structured changes; the
    editing plan is regenerated and, when anything flipped, a re-render
    is queued. Unrecognized requests are rejected with examples.
    """
    clip = clip_service.get_clip(db, clip_id)
    if clip is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Clip not found")
    suggestion = parse_reedit_request(payload.request)
    if not suggestion.has_intent:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "Couldn't understand that re-edit. Try e.g. 'make it faster', "
            "'remove the dead space', 'more TikTok-style', 'add captions', "
            "or 'shorten the setup'.",
        )
    try:
        updated, applied, changed = clip_service.reedit_clip(db, clip, suggestion)
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    if changed and not job_service.active_job_exists(db, updated.video_id, JobType.GENERATE_CLIP):
        job = job_service.create_job(db, updated.video_id, JobType.GENERATE_CLIP)
        get_queue().submit(job.id)
    return {
        "clip": ClipRead.model_validate(updated).model_dump(mode="json"),
        "matched": list(suggestion.matched),
        "applied": applied,
        "changed": changed,
    }


@router.delete("/clips/{clip_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_clip(clip_id: int, db: DbSession) -> None:
    """Delete a clip and its rendered file."""
    if not clip_service.delete_clip(db, clip_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Clip not found")


@router.get("/clips/{clip_id}/file")
def get_clip_file(clip_id: int, db: DbSession) -> FileResponse:
    """Stream a rendered clip MP4."""
    clip = clip_service.get_clip(db, clip_id)
    if clip is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Clip not found")
    try:
        path = asset_path(clip.video.project_id, clip.file_path)
    except WorkspaceError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    if path is None or not path.is_file():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Clip file not rendered")
    return FileResponse(path, media_type="video/mp4")


@router.get("/clips/{clip_id}/captions/{fmt}")
def get_clip_captions(clip_id: int, fmt: str, db: DbSession) -> FileResponse:
    """Download a clip's SRT or ASS caption track."""
    if fmt not in CAPTION_MEDIA_TYPES:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Unknown caption format")
    clip = clip_service.get_clip(db, clip_id)
    if clip is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Clip not found")
    try:
        path = asset_path(clip.video.project_id, clip_service.relative_caption_path(clip.id, fmt))
    except WorkspaceError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    if path is None or not path.is_file():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Clip has no captions")
    return FileResponse(
        path,
        media_type=CAPTION_MEDIA_TYPES[fmt],
        filename=f"clip-{clip_id}.{fmt}",
    )


def _select_candidates(
    candidates: list[ClipCandidate], payload: ClipGenerateRequest, existing: set[int]
) -> list[ClipCandidate]:
    """Candidates to clip, in score order, excluding any already clipped.

    The selection (top N / all / accepted / explicit ids) is applied against
    the full ranked candidate list first, so "Top 5" always means the same
    five candidates regardless of what has already been clipped.
    """
    if payload.candidate_ids is not None:
        wanted = set(payload.candidate_ids)
        chosen = [candidate for candidate in candidates if candidate.id in wanted]
    elif payload.selection == "accepted":
        chosen = [c for c in candidates if c.status == CandidateStatus.ACCEPTED]
    elif payload.selection == "all":
        chosen = list(candidates)
    else:
        chosen = candidates[: SELECTION_SIZES[payload.selection]]
    return [candidate for candidate in chosen if candidate.id not in existing]
