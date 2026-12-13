"""Preference model tests (roadmap 15.2): pure computation + API."""

from __future__ import annotations

from pathlib import Path

from app.analysis.preferences import (
    CandidateSample,
    ClipSample,
    apply_preferences,
    build_preference_profile,
)
from app.database import get_sessionmaker
from app.editing import get_export_preset
from app.models.candidate import ClipCandidate
from app.models.clip import Clip
from app.services import exports as export_service


def counts(accepted=0, rejected=0, edited=0, exported=0) -> dict[str, int]:
    return {
        "accepted": accepted,
        "rejected": rejected,
        "edited": edited,
        "exported": exported,
        "total": accepted + rejected + edited + exported,
    }


class TestBuildPreferenceProfile:
    def test_insufficient_positives_reports_no_patterns(self) -> None:
        profile = build_preference_profile(
            accepted=[CandidateSample(30.0, "reaction", 0.9)],
            rejected=[CandidateSample(80.0, "highlight", 0.2)],
            exported_clips=[],
            edited_clips=[],
            counts=counts(accepted=1, rejected=1),
        )

        assert profile["enough_data"] is False
        assert profile["median_duration_seconds"] is None
        assert profile["duration_range_seconds"] is None
        assert profile["preferred_categories"] == []
        assert profile["accepted_audio_score"] is None
        assert profile["confidence"] == 2 / 20

    def test_patterns_from_positive_samples(self) -> None:
        profile = build_preference_profile(
            accepted=[
                CandidateSample(30.0, "reaction", 0.9),
                CandidateSample(40.0, "reaction", 0.7),
                CandidateSample(50.0, "goal", 0.8),
            ],
            rejected=[CandidateSample(90.0, "highlight", 0.3)],
            exported_clips=[
                ClipSample(35.0, "shorts", captions=True, zoom=False),
                ClipSample(45.0, "shorts", captions=True, zoom=True),
            ],
            edited_clips=[ClipSample(35.0, "clean", captions=False, zoom=False)],
            counts=counts(accepted=3, rejected=1, edited=1, exported=2),
        )

        assert profile["enough_data"] is True
        # Positives pooled: durations [30,35,40,45,50] -> median 40, p25 35, p75 45.
        assert profile["median_duration_seconds"] == 40.0
        assert profile["duration_range_seconds"] == [35.0, 45.0]
        assert profile["preferred_categories"] == [
            {"category": "reaction", "count": 2, "share": 0.6667},
            {"category": "goal", "count": 1, "share": 0.3333},
        ]
        assert profile["preferred_profiles"] == [
            {"profile": "shorts", "count": 2, "share": 0.6667},
            {"profile": "clean", "count": 1, "share": 0.3333},
        ]
        assert profile["accepted_audio_score"] == 0.8
        assert profile["rejected_audio_score"] == 0.3
        assert profile["captions_share"] == 1.0
        assert profile["zoom_share"] == 0.5
        assert profile["confidence"] == 7 / 20

    def test_confidence_caps_at_full(self) -> None:
        accepted = [CandidateSample(30.0, "reaction", 0.5)] * 25
        profile = build_preference_profile(
            accepted=accepted,
            rejected=[],
            exported_clips=[],
            edited_clips=[],
            counts=counts(accepted=25),
        )
        assert profile["confidence"] == 1.0

    def test_no_exports_leaves_effect_shares_null(self) -> None:
        profile = build_preference_profile(
            accepted=[CandidateSample(30.0, "reaction", 0.5)] * 3,
            rejected=[],
            exported_clips=[],
            edited_clips=[],
            counts=counts(accepted=3),
        )
        assert profile["enough_data"] is True
        assert profile["captions_share"] is None
        assert profile["zoom_share"] is None
        assert profile["rejected_audio_score"] is None


def blend_profile(**overrides) -> dict:
    profile = {
        "enough_data": True,
        "confidence": 1.0,
        "duration_range_seconds": [30.0, 45.0],
        "preferred_categories": [{"category": "reaction", "count": 2, "share": 1.0}],
        "accepted_audio_score": 0.8,
    }
    profile.update(overrides)
    return profile


class TestApplyPreferences:
    def test_no_profile_or_insufficient_data_leaves_score_unchanged(self) -> None:
        kwargs = {"duration_seconds": 40.0, "category": "reaction", "audio_score": 0.8}
        assert apply_preferences(0.8, preferences=None, **kwargs) == 0.8
        assert apply_preferences(0.8, preferences={}, **kwargs) == 0.8
        assert apply_preferences(0.8, preferences=blend_profile(enough_data=False), **kwargs) == 0.8
        assert apply_preferences(0.8, preferences=blend_profile(confidence=0.0), **kwargs) == 0.8

    def test_full_match_at_full_confidence(self) -> None:
        # Every component is 1.0: 0.8 * 0.65 + 1.0 * 0.35.
        result = apply_preferences(
            0.8,
            duration_seconds=40.0,
            category="reaction",
            audio_score=0.8,
            preferences=blend_profile(),
        )
        assert result == 0.87

    def test_duration_outside_range_decays(self) -> None:
        profile = blend_profile(preferred_categories=[], accepted_audio_score=None)
        kwargs = {"category": None, "audio_score": 0.0, "preferences": profile}
        # 90s vs [30,45]: fit 0.5 -> 0.8*0.65 + 0.5*0.35.
        assert apply_preferences(0.8, duration_seconds=90.0, **kwargs) == 0.695
        # 15s vs [30,45]: fit 0.5 -> same.
        assert apply_preferences(0.8, duration_seconds=15.0, **kwargs) == 0.695

    def test_unknown_category_scores_zero_for_that_component(self) -> None:
        profile = blend_profile(duration_range_seconds=None, accepted_audio_score=None)
        result = apply_preferences(
            0.8,
            duration_seconds=40.0,
            category="highlight",
            audio_score=0.0,
            preferences=profile,
        )
        assert result == 0.52  # 0.8 * 0.65 + 0.0 * 0.35

    def test_audio_closeness(self) -> None:
        profile = blend_profile(duration_range_seconds=None, preferred_categories=[])
        result = apply_preferences(
            0.8,
            duration_seconds=40.0,
            category=None,
            audio_score=0.3,  # |0.3 - 0.8| -> closeness 0.5
            preferences=profile,
        )
        assert result == 0.695

    def test_confidence_and_max_weight_scale_the_blend(self) -> None:
        kwargs = {"duration_seconds": 40.0, "category": "reaction", "audio_score": 0.8}
        # w = 0.5 * 0.2 = 0.1 -> 0.8*0.9 + 1.0*0.1.
        assert (
            apply_preferences(
                0.8, preferences=blend_profile(confidence=0.5), max_weight=0.2, **kwargs
            )
            == 0.82
        )
        assert apply_preferences(0.8, preferences=blend_profile(), max_weight=0.0, **kwargs) == 0.8


def create_project(client) -> dict:
    response = client.post("/api/projects", json={"name": "Preferences"})
    assert response.status_code == 201, response.text
    return response.json()


def import_video(client, project_id: str, path: Path) -> dict:
    response = client.post(f"/api/projects/{project_id}/videos", json={"path": str(path)})
    assert response.status_code == 201, response.text
    return response.json()


def seed_candidate_and_clip(video_id: int, *, profile: str = "shorts") -> tuple[int, int]:
    session = get_sessionmaker()()
    try:
        candidate = ClipCandidate(
            video_id=video_id,
            start_seconds=0.0,
            end_seconds=40.0,
            overall_score=0.9,
            audio_score=0.8,
            category="reaction",
        )
        clip = Clip(
            video_id=video_id,
            start_seconds=0.0,
            end_seconds=35.0,
            duration_seconds=35.0,
            editing_profile=profile,
            editing_plan={"captions": True, "zoom": True, "zoom_pulses": {"filter": "x"}},
        )
        session.add_all([candidate, clip])
        session.commit()
        session.refresh(candidate)
        session.refresh(clip)
        return candidate.id, clip.id
    finally:
        session.close()


def export_clip(clip_id: int) -> int:
    session = get_sessionmaker()()
    try:
        clip = session.get(Clip, clip_id)
        assert clip is not None
        export = export_service.create_export(
            session, clip, preset=get_export_preset("youtube_shorts"), app_version="test"
        )
        return export.id
    finally:
        session.close()


def test_preferences_endpoint_learns_from_real_feedback(client, synthetic_video: Path) -> None:
    project = create_project(client)
    video = import_video(client, project["id"], synthetic_video)
    candidate_id, clip_id = seed_candidate_and_clip(video["id"])

    client.patch(f"/api/candidates/{candidate_id}", json={"status": "accepted"})
    client.patch(f"/api/candidates/{candidate_id}", json={"status": "rejected"})
    client.patch(f"/api/candidates/{candidate_id}", json={"status": "accepted"})
    client.patch(f"/api/clips/{clip_id}", json={"title": "Trimmed"})
    export_clip(clip_id)
    export_clip(clip_id)

    response = client.get(f"/api/projects/{project['id']}/preferences")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["accepted"] == 2
    assert body["rejected"] == 1
    assert body["edited"] == 1
    assert body["exported"] == 2
    assert body["enough_data"] is True
    # Positive durations: 40 + 40 (accepted) + 35 + 35 (exported).
    assert body["median_duration_seconds"] == 37.5
    assert body["preferred_categories"] == [{"category": "reaction", "count": 2, "share": 1.0}]
    assert body["preferred_profiles"] == [{"profile": "shorts", "count": 3, "share": 1.0}]
    assert body["accepted_audio_score"] == 0.8
    assert body["rejected_audio_score"] == 0.8
    assert body["captions_share"] == 1.0
    assert body["zoom_share"] == 1.0


def test_preferences_endpoint_insufficient_data(client, synthetic_video: Path) -> None:
    project = create_project(client)
    video = import_video(client, project["id"], synthetic_video)
    candidate_id, _ = seed_candidate_and_clip(video["id"])
    client.patch(f"/api/candidates/{candidate_id}", json={"status": "accepted"})

    body = client.get(f"/api/projects/{project['id']}/preferences").json()
    assert body["enough_data"] is False
    assert body["median_duration_seconds"] is None
    assert body["total"] == 1
    assert body["confidence"] == 1 / 20


def test_preferences_endpoint_404(client) -> None:
    assert client.get(f"/api/projects/{'f' * 32}/preferences").status_code == 404
