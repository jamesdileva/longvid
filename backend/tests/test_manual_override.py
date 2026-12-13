"""Manual override tests (roadmap 17.2): captions/crop/effects/audio flips."""

from __future__ import annotations

import time
from pathlib import Path

from app.database import get_sessionmaker
from app.models.clip import Clip, ClipStatus
from app.models.event import Event
from app.providers.transcription.base import SegmentResult
from app.services import transcripts as transcript_service
from app.services import videos as video_service

TERMINAL = {"completed", "failed", "cancelled"}


def create_project(client) -> dict:
    response = client.post("/api/projects", json={"name": "Overrides"})
    assert response.status_code == 201, response.text
    return response.json()


def import_video(client, project_id: str, path: Path) -> dict:
    response = client.post(f"/api/projects/{project_id}/videos", json={"path": str(path)})
    assert response.status_code == 201, response.text
    return response.json()


def setup_video(client, synthetic_video: Path) -> tuple[dict, dict]:
    project = create_project(client)
    video = import_video(client, project["id"], synthetic_video)
    return project, video


def seed_clip(
    video_id: int,
    *,
    profile: str = "clean",
    captions: bool = False,
    zoom: bool = False,
    extra_plan: dict | None = None,
) -> int:
    plan = {
        "plan_version": 1,
        "profile": profile,
        "source": "source/clip.mp4",
        "start": 0.0,
        "end": 2.0,
        "aspect_ratio": "original",
        "captions": captions,
        "zoom": zoom,
        "audio_normalization": False,
        **(extra_plan or {}),
    }
    if zoom:
        plan["zoom_pulses"] = {"filter": "stale"}
    session = get_sessionmaker()()
    try:
        clip = Clip(
            video_id=video_id,
            start_seconds=0.0,
            end_seconds=2.0,
            duration_seconds=2.0,
            editing_profile=profile,
            editing_plan=plan,
            status=ClipStatus.READY,
        )
        session.add(clip)
        session.commit()
        session.refresh(clip)
        return clip.id
    finally:
        session.close()


def seed_transcript(video_id: int) -> None:
    session = get_sessionmaker()()
    try:
        row = video_service.get_video(session, video_id)
        assert row is not None
        transcript_service.replace_transcript(
            session,
            row,
            [SegmentResult(0.0, 2.0, "hello from the timeline editor override test")],
        )
    finally:
        session.close()


def seed_spike(video_id: int) -> None:
    session = get_sessionmaker()()
    try:
        session.add(
            Event(
                video_id=video_id,
                type="audio_spike",
                start_seconds=1.0,
                end_seconds=1.1,
                source="test",
            )
        )
        session.commit()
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


def test_captions_can_be_turned_off(client, synthetic_video: Path) -> None:
    project, video = setup_video(client, synthetic_video)
    clip_id = seed_clip(video["id"], profile="shorts", captions=True)

    response = client.patch(f"/api/clips/{clip_id}", json={"captions": False})

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["editing_plan"]["captions"] is False
    assert body["status"] == "pending"

    job = wait_for_render_job(client, video["id"])
    assert job["status"] == "completed", job
    summary = client.get(f"/api/projects/{project['id']}/feedback/summary").json()
    assert summary["edited"] == 1


def test_captions_can_be_turned_on_and_files_regenerated(client, synthetic_video: Path) -> None:
    _, video = setup_video(client, synthetic_video)
    seed_transcript(video["id"])
    clip_id = seed_clip(video["id"], profile="clean", captions=False)

    response = client.patch(f"/api/clips/{clip_id}", json={"captions": True})

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["editing_plan"]["captions"] is True
    assert body["status"] == "pending"

    captions = client.get(f"/api/clips/{clip_id}/captions/srt")
    assert captions.status_code == 200
    assert "hello from the timeline editor" in captions.text


def test_aspect_override_recomputes_framing(client, synthetic_video: Path) -> None:
    _, video = setup_video(client, synthetic_video)
    clip_id = seed_clip(video["id"], profile="clean")

    response = client.patch(f"/api/clips/{clip_id}", json={"aspect_ratio": "9:16"})

    assert response.status_code == 200, response.text
    plan = response.json()["editing_plan"]
    assert plan["aspect_ratio"] == "9:16"
    assert plan["framing"]["target_width"] == 1080
    assert plan["framing"]["target_height"] == 1920
    assert response.json()["status"] == "pending"


def test_zoom_override_on_and_off(client, synthetic_video: Path) -> None:
    _, video = setup_video(client, synthetic_video)
    seed_spike(video["id"])
    clip_id = seed_clip(video["id"], profile="clean", zoom=False)

    turned_on = client.patch(f"/api/clips/{clip_id}", json={"zoom": True})
    assert turned_on.status_code == 200, turned_on.text
    assert "zoom_pulses" in turned_on.json()["editing_plan"]

    turned_off = client.patch(f"/api/clips/{clip_id}", json={"zoom": False})
    assert turned_off.status_code == 200, turned_off.text
    plan = turned_off.json()["editing_plan"]
    assert plan["zoom"] is False
    assert "zoom_pulses" not in plan


def test_pacing_and_audio_overrides(client, synthetic_video: Path) -> None:
    _, video = setup_video(client, synthetic_video)
    seed_transcript(video["id"])
    clip_id = seed_clip(video["id"], profile="shorts")

    response = client.patch(
        f"/api/clips/{clip_id}", json={"pacing": True, "audio_normalization": True}
    )

    assert response.status_code == 200, response.text
    plan = response.json()["editing_plan"]
    assert "pacing" in plan
    assert plan["audio_normalization"] is True
    assert "audio" in plan


def test_override_preserves_untouched_ai_sections(client, synthetic_video: Path) -> None:
    _, video = setup_video(client, synthetic_video)
    trim = {"applied": True, "original_start": 0.0}
    hook = {"applied": True, "hook_text": "wait for it"}
    clip_id = seed_clip(
        video["id"], profile="shorts", captions=True, extra_plan={"trim": trim, "hook": hook}
    )

    response = client.patch(f"/api/clips/{clip_id}", json={"captions": False})

    assert response.status_code == 200, response.text
    plan = response.json()["editing_plan"]
    assert plan["trim"] == trim
    assert plan["hook"] == hook


def test_invalid_aspect_rejected(client, synthetic_video: Path) -> None:
    _, video = setup_video(client, synthetic_video)
    clip_id = seed_clip(video["id"])

    response = client.patch(f"/api/clips/{clip_id}", json={"aspect_ratio": "4:3"})
    assert response.status_code == 422


def test_noop_override_changes_nothing(client, synthetic_video: Path) -> None:
    project, video = setup_video(client, synthetic_video)
    clip_id = seed_clip(video["id"], profile="clean", captions=False, zoom=False)

    response = client.patch(
        f"/api/clips/{clip_id}",
        json={"captions": False, "zoom": False, "aspect_ratio": "original"},
    )

    assert response.status_code == 200, response.text
    assert response.json()["status"] == "ready"
    assert client.get(f"/api/jobs/video/{video['id']}").json() == []
    summary = client.get(f"/api/projects/{project['id']}/feedback/summary").json()
    assert summary["total"] == 0
