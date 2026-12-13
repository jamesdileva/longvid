"""Automatic top-clips tests (roadmap 14.2): project config + auto creation."""

from __future__ import annotations

import time
from pathlib import Path

from app.database import get_sessionmaker
from app.models.candidate import ClipCandidate
from app.models.project import Project
from app.providers.transcription.base import SegmentResult
from app.services import clips as clip_service
from app.services import transcripts as transcript_service
from app.services import videos as video_service
from tests.conftest import requires_ffmpeg

TERMINAL = {"completed", "failed", "cancelled"}


def create_project(client, **overrides) -> dict:
    response = client.post("/api/projects", json={"name": "Auto Clips", **overrides})
    assert response.status_code == 201, response.text
    return response.json()


def import_video(client, project_id: str, path: Path) -> dict:
    response = client.post(f"/api/projects/{project_id}/videos", json={"path": str(path)})
    assert response.status_code == 201, response.text
    return response.json()


def run_job(client, video_id: int, job_type: str, timeout: float = 120.0) -> dict:
    response = client.post(f"/api/videos/{video_id}/process", json={"type": job_type})
    assert response.status_code == 202, response.text
    job_id = response.json()["id"]
    deadline = time.monotonic() + timeout
    job: dict = {}
    while time.monotonic() < deadline:
        job = client.get(f"/api/jobs/{job_id}").json()
        if job["status"] in TERMINAL:
            return job
        time.sleep(0.05)
    raise AssertionError(f"Job {job_id} never settled (last: {job})")


def set_transcript(video_id: int) -> None:
    session = get_sessionmaker()()
    try:
        row = video_service.get_video(session, video_id)
        assert row is not None
        duration = row.duration_seconds or 12.0
        transcript_service.replace_transcript(
            session,
            row,
            [
                SegmentResult(0.0, duration / 2, "[HIGHLIGHT] a big moment"),
                SegmentResult(duration / 2, duration, "[HIGHLIGHT] another moment"),
            ],
        )
    finally:
        session.close()


def prepare_candidates(client, narrate_video: Path, project: dict) -> dict:
    """Run the manual chain up to generated candidates."""
    video = import_video(client, project["id"], narrate_video)
    run_job(client, video["id"], "extract_audio")
    run_job(client, video["id"], "transcribe")
    set_transcript(video["id"])
    run_job(client, video["id"], "analyze_events")
    job = run_job(client, video["id"], "generate_candidates")
    assert job["status"] == "completed", job
    return video


def wait_for_auto_clips(client, video_id: int, timeout: float = 120.0) -> list[dict]:
    """Wait until an auto-created clip render job settles."""
    deadline = time.monotonic() + timeout
    clips: list[dict] = []
    while time.monotonic() < deadline:
        clips = client.get(f"/api/videos/{video_id}/clips").json()
        jobs = client.get(f"/api/jobs/video/{video_id}").json()
        clip_jobs = [job for job in jobs if job["type"] == "generate_clip"]
        if clips and clip_jobs and all(job["status"] in TERMINAL for job in clip_jobs):
            return clips
        time.sleep(0.05)
    raise AssertionError(f"Auto clips never settled (clips: {clips})")


def test_project_auto_clip_defaults_and_update(client) -> None:
    project = create_project(client)
    assert project["auto_clips_enabled"] is False
    assert project["auto_clip_count"] == 5
    assert project["auto_clip_max_duration_seconds"] == 60.0
    assert project["auto_clip_profile"] == "shorts"

    updated = client.patch(
        f"/api/projects/{project['id']}",
        json={
            "auto_clips_enabled": True,
            "auto_clip_count": 3,
            "auto_clip_max_duration_seconds": 45.0,
            "auto_clip_profile": "tiktok",
        },
    )
    assert updated.status_code == 200, updated.text
    body = updated.json()
    assert body["auto_clips_enabled"] is True
    assert body["auto_clip_count"] == 3
    assert body["auto_clip_max_duration_seconds"] == 45.0
    assert body["auto_clip_profile"] == "tiktok"

    cleared = client.patch(
        f"/api/projects/{project['id']}", json={"auto_clip_max_duration_seconds": None}
    )
    assert cleared.status_code == 200
    assert cleared.json()["auto_clip_max_duration_seconds"] is None


def test_project_update_rejects_bad_auto_clip_config(client) -> None:
    project = create_project(client)

    unknown = client.patch(f"/api/projects/{project['id']}", json={"auto_clip_profile": "nope"})
    assert unknown.status_code == 400
    assert "nope" in unknown.json()["detail"]

    too_few = client.patch(f"/api/projects/{project['id']}", json={"auto_clip_count": 0})
    assert too_few.status_code == 422

    bad_duration = client.patch(
        f"/api/projects/{project['id']}", json={"auto_clip_max_duration_seconds": -5}
    )
    assert bad_duration.status_code == 422


def test_select_auto_clip_candidates_applies_cap_and_count(client, synthetic_video: Path) -> None:
    project = create_project(client)
    video = import_video(client, project["id"], synthetic_video)

    session = get_sessionmaker()()
    try:
        row = video_service.get_video(session, video["id"])
        assert row is not None
        for start, end, score in ((0.0, 90.0, 0.95), (0.0, 30.0, 0.8), (40.0, 60.0, 0.7)):
            session.add(
                ClipCandidate(
                    video_id=video["id"],
                    start_seconds=start,
                    end_seconds=end,
                    overall_score=score,
                )
            )
        session.commit()

        project_row = session.get(Project, project["id"])
        assert project_row is not None
        project_row.auto_clips_enabled = True
        project_row.auto_clip_count = 2
        project_row.auto_clip_max_duration_seconds = 60.0
        project_row.auto_clip_profile = "clean"
        session.commit()

        selected = clip_service.select_auto_clip_candidates(session, row, project_row)
        # The 90s top scorer is over the cap; the next two fit.
        assert [(c.start_seconds, c.end_seconds) for c in selected] == [(0.0, 30.0), (40.0, 60.0)]
    finally:
        session.close()


@requires_ffmpeg
class TestAutomaticTopClips:
    def test_auto_clips_created_after_candidates_when_enabled(
        self, client, narrate_video: Path
    ) -> None:
        project = create_project(client)
        enabled = client.patch(
            f"/api/projects/{project['id']}",
            json={"auto_clips_enabled": True, "auto_clip_count": 1},
        )
        assert enabled.status_code == 200

        video = prepare_candidates(client, narrate_video, project)
        clips = wait_for_auto_clips(client, video["id"])

        assert len(clips) == 1
        clip = clips[0]
        assert clip["status"] == "ready"
        assert clip["editing_profile"] == "shorts"
        assert clip["editing_plan"]["aspect_ratio"] == "9:16"
        assert clip["duration_seconds"] <= 60.0

    def test_no_auto_clips_when_disabled(self, client, narrate_video: Path) -> None:
        project = create_project(client)
        video = prepare_candidates(client, narrate_video, project)

        # Give the worker a moment to (not) react to the candidates job.
        deadline = time.monotonic() + 2.0
        while time.monotonic() < deadline:
            jobs = client.get(f"/api/jobs/video/{video['id']}").json()
            assert all(job["type"] != "generate_clip" for job in jobs)
            time.sleep(0.05)
        assert client.get(f"/api/videos/{video['id']}/clips").json() == []

    def test_apply_now_creates_clips_once(self, client, narrate_video: Path) -> None:
        project = create_project(client)
        video = prepare_candidates(client, narrate_video, project)

        disabled = client.post(f"/api/projects/{project['id']}/auto-clips/apply")
        assert disabled.status_code == 409

        client.patch(f"/api/projects/{project['id']}", json={"auto_clips_enabled": True})
        applied = client.post(f"/api/projects/{project['id']}/auto-clips/apply")
        assert applied.status_code == 202, applied.text
        assert applied.json()["clip_count"] >= 1

        clips = wait_for_auto_clips(client, video["id"])
        assert clips
        assert all(clip["status"] == "ready" for clip in clips)

        again = client.post(f"/api/projects/{project['id']}/auto-clips/apply")
        assert again.status_code == 202
        assert again.json()["clip_count"] == 0
