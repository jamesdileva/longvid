"""Feedback collection tests (roadmap 15.1): recording, listing, summary."""

from __future__ import annotations

from pathlib import Path

from app.database import get_sessionmaker
from app.editing import get_export_preset
from app.models.candidate import ClipCandidate
from app.models.clip import Clip
from app.services import exports as export_service
from app.services import videos as video_service


def create_project(client) -> dict:
    response = client.post("/api/projects", json={"name": "Feedback"})
    assert response.status_code == 201, response.text
    return response.json()


def import_video(client, project_id: str, path: Path) -> dict:
    response = client.post(f"/api/projects/{project_id}/videos", json={"path": str(path)})
    assert response.status_code == 201, response.text
    return response.json()


def seed_rows(video_id: int) -> tuple[int, int]:
    """Insert one candidate and one clip; returns (candidate_id, clip_id)."""
    session = get_sessionmaker()()
    try:
        candidate = ClipCandidate(
            video_id=video_id, start_seconds=1.0, end_seconds=11.0, overall_score=0.9
        )
        clip = Clip(
            video_id=video_id,
            start_seconds=1.0,
            end_seconds=11.0,
            duration_seconds=10.0,
            editing_profile="clean",
        )
        session.add_all([candidate, clip])
        session.commit()
        session.refresh(candidate)
        session.refresh(clip)
        return candidate.id, clip.id
    finally:
        session.close()


def test_candidate_status_changes_are_recorded(client, synthetic_video: Path) -> None:
    project = create_project(client)
    video = import_video(client, project["id"], synthetic_video)
    candidate_id, _ = seed_rows(video["id"])

    accepted = client.patch(f"/api/candidates/{candidate_id}", json={"status": "accepted"})
    assert accepted.status_code == 200, accepted.text
    # Re-applying the same status is not a new decision.
    client.patch(f"/api/candidates/{candidate_id}", json={"status": "accepted"})
    client.patch(f"/api/candidates/{candidate_id}", json={"status": "rejected"})
    # Resetting to pending records nothing.
    client.patch(f"/api/candidates/{candidate_id}", json={"status": "pending"})

    events = client.get(f"/api/projects/{project['id']}/feedback").json()
    assert [event["kind"] for event in events] == ["rejected", "accepted"]  # newest first
    assert events[0]["candidate_id"] == candidate_id
    assert events[0]["video_id"] == video["id"]
    assert events[0]["video_filename"] == video["filename"]

    summary = client.get(f"/api/projects/{project['id']}/feedback/summary").json()
    assert summary == {"accepted": 1, "rejected": 1, "edited": 0, "exported": 0, "total": 2}


def test_feedback_kind_filter(client, synthetic_video: Path) -> None:
    project = create_project(client)
    video = import_video(client, project["id"], synthetic_video)
    candidate_id, clip_id = seed_rows(video["id"])

    client.patch(f"/api/candidates/{candidate_id}", json={"status": "accepted"})
    client.patch(f"/api/clips/{clip_id}", json={"title": "New title"})

    edited = client.get(f"/api/projects/{project['id']}/feedback?kind=edited").json()
    assert len(edited) == 1
    assert edited[0]["kind"] == "edited"
    assert edited[0]["clip_id"] == clip_id

    bogus = client.get(f"/api/projects/{project['id']}/feedback?kind=bogus")
    assert bogus.status_code == 422


def test_clip_title_edit_recorded_once(client, synthetic_video: Path) -> None:
    project = create_project(client)
    video = import_video(client, project["id"], synthetic_video)
    _, clip_id = seed_rows(video["id"])

    renamed = client.patch(f"/api/clips/{clip_id}", json={"title": "  Better title  "})
    assert renamed.status_code == 200
    assert renamed.json()["title"] == "Better title"
    # Same title again (modulo whitespace) is not an edit.
    client.patch(f"/api/clips/{clip_id}", json={"title": "Better title"})

    summary = client.get(f"/api/projects/{project['id']}/feedback/summary").json()
    assert summary["edited"] == 1
    assert summary["total"] == 1


def test_export_creation_is_recorded(client, synthetic_video: Path) -> None:
    project = create_project(client)
    video = import_video(client, project["id"], synthetic_video)
    _, clip_id = seed_rows(video["id"])

    session = get_sessionmaker()()
    try:
        row = video_service.get_video(session, video["id"])
        assert row is not None
        clip = session.get(Clip, clip_id)
        assert clip is not None
        export = export_service.create_export(
            session, clip, preset=get_export_preset("youtube_shorts"), app_version="test"
        )
        export_id = export.id
    finally:
        session.close()

    events = client.get(f"/api/projects/{project['id']}/feedback?kind=exported").json()
    assert len(events) == 1
    assert events[0]["clip_id"] == clip_id
    assert events[0]["export_id"] == export_id


def test_feedback_endpoints_404_for_unknown_project(client) -> None:
    missing = "f" * 32
    assert client.get(f"/api/projects/{missing}/feedback").status_code == 404
    assert client.get(f"/api/projects/{missing}/feedback/summary").status_code == 404


def test_feedback_history_survives_candidate_regeneration(client, synthetic_video: Path) -> None:
    project = create_project(client)
    video = import_video(client, project["id"], synthetic_video)
    candidate_id, _ = seed_rows(video["id"])
    client.patch(f"/api/candidates/{candidate_id}", json={"status": "accepted"})

    session = get_sessionmaker()()
    try:
        from sqlalchemy import delete

        from app.models.candidate import ClipCandidate as Candidate

        session.execute(delete(Candidate).where(Candidate.id == candidate_id))
        session.commit()
    finally:
        session.close()

    events = client.get(f"/api/projects/{project['id']}/feedback").json()
    assert [event["kind"] for event in events] == ["accepted"]
    assert events[0]["candidate_id"] == candidate_id
