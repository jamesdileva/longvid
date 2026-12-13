"""Automatic pipeline chaining for watcher-imported videos (roadmap 14.1).

Manually imported videos stop after each stage so the user stays in control.
Watcher imports set ``Video.auto_process``; for those the queue submits the next
analysis stage as soon as the current one completes.
"""

from __future__ import annotations

import logging

from sqlalchemy.orm import Session

from app.models.processing import JobStatus, JobType, ProcessingJob
from app.models.video import Video
from app.services import clips as clip_service
from app.services import jobs as job_service

logger = logging.getLogger("longvid.automation")

# Stages run sequentially because each one consumes the previous one's output.
AUTO_CHAIN: dict[JobType, JobType] = {
    JobType.EXTRACT_AUDIO: JobType.TRANSCRIBE,
    JobType.TRANSCRIBE: JobType.ANALYZE_EVENTS,
    JobType.ANALYZE_EVENTS: JobType.GENERATE_CANDIDATES,
}


def start_auto_chain(db: Session, video: Video) -> ProcessingJob | None:
    """Queue the first analysis stage for an auto-processed video."""
    return _enqueue(db, video.id, JobType.EXTRACT_AUDIO)


def advance_auto_chain(db: Session, job_id: int) -> ProcessingJob | None:
    """Queue the next stage after a completed auto-processed job.

    Returns the newly queued job, or ``None`` when the chain is done, the job
    did not complete, or a job of the next type is already active.
    """
    job = job_service.get_job(db, job_id)
    if job is None or job.status != JobStatus.COMPLETED:
        return None
    video = job.video
    if video is None or not video.auto_process:
        return None
    next_type = AUTO_CHAIN.get(job.type)
    if next_type is None:
        return None
    return _enqueue(db, video.id, next_type)


def maybe_create_auto_clips(db: Session, job_id: int) -> None:
    """After candidate generation, apply the project's auto-clip config (14.2).

    Runs for every completed ``generate_candidates`` job whose project has
    automatic top clips enabled — watcher imports and manual runs alike.
    A failure here must not fail the (already completed) candidates job.
    """
    job = job_service.get_job(db, job_id)
    if job is None or job.type != JobType.GENERATE_CANDIDATES:
        return
    if job.status != JobStatus.COMPLETED:
        return
    video = job.video
    if video is None or video.project is None or not video.project.auto_clips_enabled:
        return
    try:
        clip_service.create_auto_clips(db, video)
    except Exception:  # auto clips are best-effort; never fail the candidates job
        logger.exception("Auto-clip creation failed for video %s", video.id)
        db.rollback()


def _enqueue(db: Session, video_id: int, job_type: JobType) -> ProcessingJob | None:
    """Create and submit a job unless one of the same type is already active."""
    if job_service.active_job_exists(db, video_id, job_type):
        return None
    from app.workers.queue import get_queue

    job = job_service.create_job(db, video_id, job_type)
    get_queue().submit(job.id)
    return job
