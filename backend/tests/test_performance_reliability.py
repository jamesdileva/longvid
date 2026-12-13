"""Performance & reliability tests (roadmap 19): caching, guard, storage, cleanup."""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path

import pytest

from app.config import get_settings
from app.database import get_sessionmaker
from app.models.candidate import ClipCandidate
from app.models.clip import Clip
from app.models.processing import JobStatus, JobType, ProcessingJob
from app.providers.llm.factory import get_llm_provider
from app.providers.transcription.factory import get_transcription_provider
from app.services import jobs as job_service
from app.services.workspace import workspace_path
from app.utils.time import utcnow


def create_project(client) -> dict:
    response = client.post("/api/projects", json={"name": "Perf"})
    assert response.status_code == 201, response.text
    return response.json()


def import_video(client, project_id: str, path: Path) -> dict:
    response = client.post(f"/api/projects/{project_id}/videos", json={"path": str(path)})
    assert response.status_code == 201, response.text
    return response.json()


def test_provider_factories_cache_instances() -> None:
    settings = get_settings()
    # Same configuration -> same cached instance (Whisper model loads once).
    assert get_transcription_provider(settings) is get_transcription_provider(settings)
    assert get_llm_provider(settings) is get_llm_provider(settings)


def test_opencv_cascade_is_cached_per_instance() -> None:
    cv2 = pytest.importorskip("cv2")
    from app.providers.vision.opencv import OpenCVVisionProvider

    provider = OpenCVVisionProvider()
    assert provider._get_cascade(cv2) is provider._get_cascade(cv2)


def test_recovery_fails_jobs_past_max_runtime(client, synthetic_video: Path) -> None:
    project = create_project(client)
    video = import_video(client, project["id"], synthetic_video)
    session = get_sessionmaker()()
    try:
        stale = ProcessingJob(
            video_id=video["id"],
            type=JobType.EXTRACT_AUDIO,
            status=JobStatus.RUNNING,
            progress=0.5,
            started_at=utcnow() - timedelta(hours=5),
        )
        recent = ProcessingJob(
            video_id=video["id"],
            type=JobType.TRANSCRIBE,
            status=JobStatus.RUNNING,
            progress=0.5,
            started_at=utcnow(),
        )
        session.add_all([stale, recent])
        session.commit()
        session.refresh(stale)
        session.refresh(recent)

        queued = job_service.recover_interrupted_jobs(session)

        assert [job.id for job in queued] == [recent.id]
        session.refresh(stale)
        assert stale.status == JobStatus.FAILED
        assert "exceeded max runtime" in (stale.error or "")
        session.refresh(recent)
        assert recent.status == JobStatus.QUEUED
    finally:
        session.close()


def test_storage_and_cleanup(client, synthetic_video: Path) -> None:
    project = create_project(client)
    video = import_video(client, project["id"], synthetic_video)

    session = get_sessionmaker()()
    try:
        candidate = ClipCandidate(
            video_id=video["id"], start_seconds=0.0, end_seconds=1.0, overall_score=0.5
        )
        clip = Clip(
            video_id=video["id"],
            start_seconds=0.0,
            end_seconds=1.0,
            duration_seconds=1.0,
            editing_profile="clean",
        )
        session.add_all([candidate, clip])
        session.commit()
        session.refresh(candidate)
        session.refresh(clip)
        clip_id, candidate_id = clip.id, candidate.id
    finally:
        session.close()

    workspace = workspace_path(project["id"])
    files: dict[Path, int] = {}

    def write(relative: str, size: int) -> Path:
        path = workspace / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"x" * size)
        files[path] = size
        return path

    keep_clip = write(f"clips/generated/{clip_id}.mp4", 100)
    write("clips/generated/9999.mp4", 200)  # orphan render
    write(f"clips/captions/{clip_id}.srt", 10)
    write("exports/8888.mp4", 300)  # orphan export
    write(f"media/candidate-thumbs/{video['id']}/{candidate_id}.jpg", 40)  # real thumb
    write(f"media/candidate-thumbs/{video['id']}/window-0.jpg", 50)  # frame cache
    write(f"media/candidate-thumbs/{video['id']}/7777.jpg", 60)  # stale candidate thumb

    storage = client.get(f"/api/projects/{project['id']}/storage")
    assert storage.status_code == 200, storage.text
    body = storage.json()
    assert body["project_id"] == project["id"]
    assert body["categories"]["clips"] >= 310
    assert body["categories"]["source"] > 0
    assert body["total_bytes"] == sum(body["categories"].values())

    cleaned = client.post(f"/api/projects/{project['id']}/cleanup")
    assert cleaned.status_code == 200, cleaned.text
    result = cleaned.json()
    # Orphan render + orphan export + window frame + stale thumb.
    assert result["removed_files"] == 4
    assert result["removed_bytes"] == 200 + 300 + 50 + 60
    assert keep_clip.is_file()
    assert (workspace / f"media/candidate-thumbs/{video['id']}/{candidate_id}.jpg").is_file()

    again = client.post(f"/api/projects/{project['id']}/cleanup").json()
    assert again == {"removed_files": 0, "removed_bytes": 0}


def test_storage_endpoints_404(client) -> None:
    missing = "f" * 32
    assert client.get(f"/api/projects/{missing}/storage").status_code == 404
    assert client.post(f"/api/projects/{missing}/cleanup").status_code == 404
