"""Background processing tests (roadmap 14.3): startup job recovery."""

from __future__ import annotations

import time
from pathlib import Path

from app.database import get_sessionmaker
from app.models.processing import JobStatus, JobType, ProcessingJob
from app.services import jobs as job_service
from app.workers.queue import resume_pending_jobs
from tests.conftest import requires_ffmpeg

TERMINAL = {"completed", "failed", "cancelled"}


def import_video(client, synthetic_video: Path) -> dict:
    project = client.post("/api/projects", json={"name": "Background"}).json()
    video = client.post(
        f"/api/projects/{project['id']}/videos", json={"path": str(synthetic_video)}
    ).json()
    return video


def add_job(db, video_id: int, job_type: JobType, status: JobStatus, **kwargs) -> ProcessingJob:
    kwargs.setdefault("progress", 0.0)
    job = ProcessingJob(video_id=video_id, type=job_type, status=status, **kwargs)
    db.add(job)
    db.commit()
    db.refresh(job)
    return job


def wait_for_job(client, job_id: int, timeout: float = 120.0) -> dict:
    deadline = time.monotonic() + timeout
    job: dict = {}
    while time.monotonic() < deadline:
        job = client.get(f"/api/jobs/{job_id}").json()
        if job["status"] in TERMINAL:
            return job
        time.sleep(0.05)
    raise AssertionError(f"Job {job_id} never settled (last: {job})")


def test_recover_resets_running_jobs_to_queued(client, synthetic_video: Path) -> None:
    video = import_video(client, synthetic_video)
    session = get_sessionmaker()()
    try:
        running = add_job(
            session, video["id"], JobType.EXTRACT_AUDIO, JobStatus.RUNNING, progress=0.5
        )
        queued = add_job(session, video["id"], JobType.TRANSCRIBE, JobStatus.QUEUED)
        done = add_job(session, video["id"], JobType.ANALYZE_EVENTS, JobStatus.COMPLETED)
        done.progress = 1.0
        session.commit()

        recovered = job_service.recover_interrupted_jobs(session)

        assert [job.id for job in recovered] == [running.id, queued.id]
        session.refresh(running)
        assert running.status == JobStatus.QUEUED
        assert running.progress == 0.0
        assert running.started_at is None
        session.refresh(done)
        assert done.status == JobStatus.COMPLETED  # untouched
    finally:
        session.close()


@requires_ffmpeg
def test_resume_pending_jobs_runs_queued_work(client, synthetic_video: Path) -> None:
    video = import_video(client, synthetic_video)
    session = get_sessionmaker()()
    try:
        job = job_service.create_job(session, video["id"], JobType.EXTRACT_AUDIO)
        job_id = job.id
    finally:
        session.close()

    # Simulates a restart: the queued job was never submitted before shutdown.
    assert resume_pending_jobs() == 1

    finished = wait_for_job(client, job_id)
    assert finished["status"] == "completed", finished


def test_resume_fails_jobs_without_handlers(client, synthetic_video: Path) -> None:
    video = import_video(client, synthetic_video)
    session = get_sessionmaker()()
    try:
        job = add_job(session, video["id"], JobType.INGEST, JobStatus.QUEUED)
        job_id = job.id
    finally:
        session.close()

    assert resume_pending_jobs() == 0

    session = get_sessionmaker()()
    try:
        refreshed = job_service.get_job(session, job_id)
        assert refreshed is not None
        assert refreshed.status == JobStatus.FAILED
        assert "No handler" in (refreshed.error or "")
    finally:
        session.close()


def test_job_summary_counts_active_work(client, synthetic_video: Path) -> None:
    video = import_video(client, synthetic_video)
    session = get_sessionmaker()()
    try:
        add_job(session, video["id"], JobType.EXTRACT_AUDIO, JobStatus.QUEUED)
        add_job(session, video["id"], JobType.TRANSCRIBE, JobStatus.RUNNING)
        add_job(session, video["id"], JobType.ANALYZE_EVENTS, JobStatus.COMPLETED)
    finally:
        session.close()

    response = client.get("/api/jobs/summary")

    assert response.status_code == 200, response.text
    assert response.json() == {"queued": 1, "running": 1, "active": 2}
