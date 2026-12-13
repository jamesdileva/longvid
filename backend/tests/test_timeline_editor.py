"""Timeline editor tests (roadmap 17.1): clip range edits via PATCH."""

from __future__ import annotations

import time
from pathlib import Path

import pytest

from app.database import get_sessionmaker
from app.models.clip import Clip, ClipStatus
from app.models.video import Video

TERMINAL = {"completed", "failed", "cancelled"}


def create_project(client) -> dict:
    response = client.post("/api/projects", json={"name": "Timeline"})
    assert response.status_code == 201, response.text
    return response.json()


def import_video(client, project_id: str, path: Path) -> dict:
    response = client.post(f"/api/projects/{project_id}/videos", json={"path": str(path)})
    assert response.status_code == 201, response.text
    return response.json()


def seed_clip(
    video_id: int, *, profile: str = "clean", start: float = 0.0, end: float = 2.0
) -> int:
    session = get_sessionmaker()()
    try:
        clip = Clip(
            video_id=video_id,
            start_seconds=start,
            end_seconds=end,
            duration_seconds=end - start,
            editing_profile=profile,
            editing_plan={
                "plan_version": 1,
                "profile": profile,
                "source": "source/clip.mp4",
                "start": start,
                "end": end,
                "aspect_ratio": "original",
                "captions": True,
                "zoom": True,
                "audio_normalization": False,
                "zoom_pulses": {"filter": "stale"},
                "pacing": {"filter": "stale"},
            },
            status=ClipStatus.READY,
        )
        session.add(clip)
        session.commit()
        session.refresh(clip)
        return clip.id
    finally:
        session.close()


def wait_for_render_job(client, video_id: int, timeout: float = 120.0) -> dict:
    deadline = time.monotonic() + timeout
    jobs: list[dict] = []
    while time.monotonic() < deadline:
        jobs = client.get(f"/api/jobs/video/{video_id}").json()
        clip_jobs = [item for item in jobs if item["type"] == "generate_clip"]
        if clip_jobs and all(item["status"] in TERMINAL for item in clip_jobs):
            return clip_jobs[0]
        time.sleep(0.05)
    raise AssertionError(f"Re-render job never settled (jobs: {jobs})")


def setup_video(client, synthetic_video: Path) -> tuple[dict, dict]:
    project = create_project(client)
    video = import_video(client, project["id"], synthetic_video)
    return project, video


def test_range_edit_updates_clip_plan_and_rerenders(client, synthetic_video: Path) -> None:
    project, video = setup_video(client, synthetic_video)
    clip_id = seed_clip(video["id"])

    response = client.patch(
        f"/api/clips/{clip_id}", json={"start_seconds": 0.5, "end_seconds": 1.5}
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["start_seconds"] == 0.5
    assert body["end_seconds"] == 1.5
    assert body["duration_seconds"] == 1.0
    assert body["status"] == "pending"  # awaiting re-render
    plan = body["editing_plan"]
    assert plan["start"] == 0.5 and plan["end"] == 1.5
    assert plan["captions"] is False  # stale timing-derived sections dropped
    assert "zoom_pulses" not in plan and "pacing" not in plan

    job = wait_for_render_job(client, video["id"])
    assert job["status"] == "completed", job
    refreshed = client.get(f"/api/clips/{clip_id}").json()
    assert refreshed["status"] == "ready"

    summary = client.get(f"/api/projects/{project['id']}/feedback/summary").json()
    assert summary["edited"] == 1


def test_range_edit_rejects_end_not_after_start(client, synthetic_video: Path) -> None:
    _, video = setup_video(client, synthetic_video)
    clip_id = seed_clip(video["id"])

    response = client.patch(
        f"/api/clips/{clip_id}", json={"start_seconds": 1.5, "end_seconds": 1.0}
    )
    assert response.status_code == 400
    assert "after" in response.json()["detail"]

    unchanged = client.get(f"/api/clips/{clip_id}").json()
    assert unchanged["status"] == "ready"
    assert unchanged["start_seconds"] == 0.0


def test_range_edit_clamps_to_source_duration(client, synthetic_video: Path) -> None:
    _, video = setup_video(client, synthetic_video)
    clip_id = seed_clip(video["id"])

    response = client.patch(
        f"/api/clips/{clip_id}", json={"start_seconds": 0.0, "end_seconds": 999.0}
    )
    assert response.status_code == 200, response.text
    duration = video["duration_seconds"]
    assert response.json()["end_seconds"] == pytest.approx(duration)


def test_range_edit_clamps_to_profile_cap(client, synthetic_video: Path) -> None:
    _, video = setup_video(client, synthetic_video)
    session = get_sessionmaker()()
    try:
        row = session.get(Video, video["id"])
        assert row is not None
        row.duration_seconds = 3600.0
        session.commit()
    finally:
        session.close()
    clip_id = seed_clip(video["id"], profile="shorts", start=10.0, end=70.0)

    response = client.patch(
        f"/api/clips/{clip_id}", json={"start_seconds": 10.0, "end_seconds": 200.0}
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["end_seconds"] == 70.0  # shorts cap: 10 + 60
    assert body["duration_seconds"] == 60.0


def test_noop_range_edit_keeps_ready_status(client, synthetic_video: Path) -> None:
    project, video = setup_video(client, synthetic_video)
    clip_id = seed_clip(video["id"])

    response = client.patch(
        f"/api/clips/{clip_id}", json={"start_seconds": 0.0, "end_seconds": 2.0}
    )
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "ready"
    assert client.get(f"/api/jobs/video/{video['id']}").json() == []
    summary = client.get(f"/api/projects/{project['id']}/feedback/summary").json()
    assert summary["total"] == 0
