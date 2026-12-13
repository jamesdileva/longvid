"""AI re-edit tests (roadmap 17.3): intent parsing + POST /clips/{id}/re-edit."""

from __future__ import annotations

from pathlib import Path

from app.database import get_sessionmaker
from app.editing.reedit import parse_reedit_request
from app.models.clip import Clip, ClipStatus
from app.models.event import Event
from app.providers.transcription.base import SegmentResult
from app.services import transcripts as transcript_service
from app.services import videos as video_service


class TestParseReeditRequest:
    def test_tiktok_style(self) -> None:
        suggestion = parse_reedit_request("make it more TikTok-style")
        assert suggestion.profile_key == "tiktok"
        assert suggestion.has_intent

    def test_youtube_shorts_wins_over_youtube(self) -> None:
        assert parse_reedit_request("for youtube shorts").profile_key == "shorts"
        assert parse_reedit_request("youtube version").profile_key == "youtube"

    def test_faster_and_dead_air(self) -> None:
        assert parse_reedit_request("make it faster").pacing_style == "punchy"
        assert parse_reedit_request("remove the dead space").pacing_style == "standard"
        assert parse_reedit_request("keep it calm and slower").pacing_style == "relaxed"

    def test_caption_off_beats_on(self) -> None:
        assert parse_reedit_request("no captions please").captions is False
        assert parse_reedit_request("add captions").captions is True

    def test_zoom_audio_aspect_and_trim(self) -> None:
        suggestion = parse_reedit_request("add zoom, fix the audio, go vertical, shorten the setup")
        assert suggestion.zoom is True
        assert suggestion.audio_normalization is True
        assert suggestion.aspect_ratio == "9:16"
        assert suggestion.trim_start is True

    def test_unknown_text_has_no_intent(self) -> None:
        suggestion = parse_reedit_request("do something random to it")
        assert suggestion.has_intent is False
        assert suggestion.matched == ()


def create_project(client) -> dict:
    response = client.post("/api/projects", json={"name": "Reedit"})
    assert response.status_code == 201, response.text
    return response.json()


def import_video(client, project_id: str, path: Path) -> dict:
    response = client.post(f"/api/projects/{project_id}/videos", json={"path": str(path)})
    assert response.status_code == 201, response.text
    return response.json()


def seed_transcript_and_spike(video_id: int) -> None:
    session = get_sessionmaker()()
    try:
        row = video_service.get_video(session, video_id)
        assert row is not None
        transcript_service.replace_transcript(
            session, row, [SegmentResult(0.0, 2.0, "hello from the re-edit test clip")]
        )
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


def seed_clip(video_id: int, *, profile: str = "clean", **plan_overrides) -> int:
    plan = {
        "plan_version": 1,
        "profile": profile,
        "source": "source/clip.mp4",
        "start": 0.0,
        "end": 2.0,
        "aspect_ratio": "original",
        "captions": False,
        "zoom": False,
        "audio_normalization": False,
        **plan_overrides,
    }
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


def setup_clip(client, synthetic_video: Path, **seed_kwargs) -> tuple[dict, dict, int]:
    project = create_project(client)
    video = import_video(client, project["id"], synthetic_video)
    seed_transcript_and_spike(video["id"])
    clip_id = seed_clip(video["id"], **seed_kwargs)
    return project, video, clip_id


def test_tiktok_reedit_regenerates_plan(client, synthetic_video: Path) -> None:
    project, _, clip_id = setup_clip(client, synthetic_video, profile="clean")

    response = client.post(
        f"/api/clips/{clip_id}/re-edit", json={"request": "make it more TikTok-style"}
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["changed"] is True
    assert "TikTok profile" in body["applied"]
    clip = body["clip"]
    assert clip["editing_profile"] == "tiktok"
    assert clip["status"] == "pending"
    plan = clip["editing_plan"]
    assert plan["aspect_ratio"] == "9:16"
    assert plan["captions"] is True
    assert "zoom_pulses" in plan
    assert "pacing" in plan

    summary = client.get(f"/api/projects/{project['id']}/feedback/summary").json()
    assert summary["edited"] == 1


def test_dead_space_reedit_enables_pacing(client, synthetic_video: Path) -> None:
    _, _, clip_id = setup_clip(client, synthetic_video, profile="clean")

    response = client.post(
        f"/api/clips/{clip_id}/re-edit", json={"request": "remove the dead space"}
    )

    assert response.status_code == 200, response.text
    assert "pacing" in response.json()["clip"]["editing_plan"]
    assert "remove dead air" in response.json()["applied"]


def test_captions_off_reedit(client, synthetic_video: Path) -> None:
    _, _, clip_id = setup_clip(
        client, synthetic_video, profile="shorts", captions=True, aspect_ratio="9:16"
    )

    response = client.post(f"/api/clips/{clip_id}/re-edit", json={"request": "no captions please"})

    assert response.status_code == 200, response.text
    assert response.json()["clip"]["editing_plan"]["captions"] is False


def test_shorten_setup_moves_start_forward(client, synthetic_video: Path) -> None:
    _, _, clip_id = setup_clip(client, synthetic_video, profile="clean")

    response = client.post(f"/api/clips/{clip_id}/re-edit", json={"request": "shorten the setup"})

    assert response.status_code == 200, response.text
    clip = response.json()["clip"]
    assert clip["start_seconds"] == 1.0
    assert clip["end_seconds"] == 2.0


def test_unknown_request_is_rejected(client, synthetic_video: Path) -> None:
    _, _, clip_id = setup_clip(client, synthetic_video, profile="clean")

    response = client.post(f"/api/clips/{clip_id}/re-edit", json={"request": "do something random"})

    assert response.status_code == 400
    assert "make it faster" in response.json()["detail"]


def test_noop_reedit_reports_no_change(client, synthetic_video: Path) -> None:
    _, _, clip_id = setup_clip(
        client,
        synthetic_video,
        profile="tiktok",
        aspect_ratio="9:16",
        captions=True,
        zoom=True,
        audio_normalization=True,
        zoom_pulses={"filter": "x"},
        pacing={"applied": True},
        audio={"filter": "loudnorm"},
    )

    response = client.post(
        f"/api/clips/{clip_id}/re-edit", json={"request": "make it more TikTok-style"}
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["changed"] is False
    assert body["applied"] == []
    assert body["clip"]["status"] == "ready"
