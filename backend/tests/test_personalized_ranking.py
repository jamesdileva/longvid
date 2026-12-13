"""Personalized ranking integration (roadmap 15.3): re-scoring flips order."""

from __future__ import annotations

import time
from pathlib import Path

from app.database import get_sessionmaker
from app.models.candidate import ClipCandidate
from app.models.feedback import FeedbackKind
from app.services import feedback as feedback_service

TERMINAL = {"completed", "failed", "cancelled"}


def create_project(client) -> dict:
    response = client.post("/api/projects", json={"name": "Personalized"})
    assert response.status_code == 201, response.text
    return response.json()


def import_video(client, project_id: str, path: Path) -> dict:
    response = client.post(f"/api/projects/{project_id}/videos", json={"path": str(path)})
    assert response.status_code == 201, response.text
    return response.json()


def add_candidate(
    db,
    video_id: int,
    *,
    start: float,
    end: float,
    semantic: float,
    audio: float,
    context: float,
    category: str,
    overall: float,
) -> ClipCandidate:
    candidate = ClipCandidate(
        video_id=video_id,
        start_seconds=start,
        end_seconds=end,
        semantic_score=semantic,
        audio_score=audio,
        context_score=context,
        category=category,
        overall_score=overall,
    )
    db.add(candidate)
    db.commit()
    db.refresh(candidate)
    return candidate


def wait_for_job(client, job_id: int, timeout: float = 120.0) -> dict:
    deadline = time.monotonic() + timeout
    job: dict = {}
    while time.monotonic() < deadline:
        job = client.get(f"/api/jobs/{job_id}").json()
        if job["status"] in TERMINAL:
            return job
        time.sleep(0.05)
    raise AssertionError(f"Job {job_id} never settled (last: {job})")


def test_rescore_applies_learned_preferences(client, synthetic_video: Path) -> None:
    project = create_project(client)
    video = import_video(client, project["id"], synthetic_video)

    session = get_sessionmaker()()
    try:
        # Teach LongVid: "reaction" moments around 40s with loud audio win.
        for _ in range(3):
            seed = add_candidate(
                session,
                video["id"],
                start=0.0,
                end=40.0,
                semantic=0.5,
                audio=0.9,
                context=0.5,
                category="reaction",
                overall=0.1,
            )
            feedback_service.record_feedback(
                session,
                kind=FeedbackKind.ACCEPTED,
                project_id=project["id"],
                video_id=video["id"],
                candidate_id=seed.id,
            )
        rejected_seed = add_candidate(
            session,
            video["id"],
            start=0.0,
            end=80.0,
            semantic=0.5,
            audio=0.2,
            context=0.5,
            category="highlight",
            overall=0.1,
        )
        feedback_service.record_feedback(
            session,
            kind=FeedbackKind.REJECTED,
            project_id=project["id"],
            video_id=video["id"],
            candidate_id=rejected_seed.id,
        )

        # Base scoring ranks A (semantic 0.95) above B (0.90); learned
        # preference favors B (reaction category, 40s inside [40, 40]).
        candidate_a = add_candidate(
            session,
            video["id"],
            start=50.0,
            end=130.0,
            semantic=0.95,
            audio=0.1,
            context=0.5,
            category="highlight",
            overall=0.99,
        )
        candidate_b = add_candidate(
            session,
            video["id"],
            start=0.0,
            end=40.0,
            semantic=0.90,
            audio=0.1,
            context=0.5,
            category="reaction",
            overall=0.80,
        )
    finally:
        session.close()

    prefs = client.get(f"/api/projects/{project['id']}/preferences").json()
    assert prefs["enough_data"] is True
    assert prefs["duration_range_seconds"] == [40.0, 40.0]
    assert prefs["confidence"] == 4 / 20

    started = client.post(f"/api/videos/{video['id']}/process", json={"type": "score_candidates"})
    assert started.status_code == 202, started.text
    job = wait_for_job(client, started.json()["id"])
    assert job["status"] == "completed", job

    ranked = client.get(f"/api/videos/{video['id']}/candidates").json()
    positions = {candidate["id"]: index for index, candidate in enumerate(ranked)}
    assert positions[candidate_b.id] < positions[candidate_a.id], ranked
    by_id = {candidate["id"]: candidate for candidate in ranked}
    assert by_id[candidate_b.id]["overall_score"] > by_id[candidate_a.id]["overall_score"]
