"""Long-context understanding tests (roadmap 16.2): topics, enrichment, prompts."""

from __future__ import annotations

import time
from pathlib import Path

import app.pipeline.candidates as candidates_pipeline
from app.analysis.narrative_arc import enrich_windows, video_topics
from app.analysis.windowing import SemanticWindow
from app.database import get_sessionmaker
from app.providers.llm.fake import FakeLLMProvider
from app.providers.transcription.base import SegmentResult
from app.services import transcripts as transcript_service
from app.services import videos as video_service
from tests.conftest import requires_ffmpeg

TERMINAL = {"completed", "failed", "cancelled"}


class CapturingFakeLLM(FakeLLMProvider):
    def __init__(self) -> None:
        self.prompts: list[str] = []

    def judge_window(self, prompt: str):
        self.prompts.append(prompt)
        return super().judge_window(prompt)


class TestVideoTopics:
    def test_frequency_ranked_with_stopwords_removed(self) -> None:
        segments = [
            (0.0, 5.0, "The tractor broke and the tractor stopped"),
            (5.0, 10.0, "Tractor parts arrived for the old tractor"),
            (10.0, 15.0, "A quiet evening on the farm"),
        ]
        topics = video_topics(segments)
        assert topics[0] == "tractor"
        assert "the" not in topics
        assert "and" not in topics

    def test_ties_break_alphabetically_and_limit_applies(self) -> None:
        segments = [(0.0, 5.0, "zebra mango zebra mango kiwi")]
        assert video_topics(segments, limit=2) == ["mango", "zebra"]
        assert video_topics([], limit=5) == []


def _window(start: float, end: float, text: str) -> SemanticWindow:
    return SemanticWindow(start_seconds=start, end_seconds=end, transcript=text)


class TestEnrichWindows:
    def test_neighbors_position_and_topics_attached(self) -> None:
        windows = [
            _window(0.0, 30.0, "opening setup words here"),
            _window(30.0, 60.0, "middle conflict happens"),
            _window(60.0, 90.0, "final payoff lands"),
        ]
        segments = [(0.0, 90.0, "setup conflict payoff tractor tractor")]
        enriched = enrich_windows(windows, duration_seconds=90.0, segments=segments)

        assert enriched[0].position_percent == 0
        assert enriched[0].context_before == ""
        assert "middle conflict" in enriched[0].context_after

        assert enriched[1].position_percent == 33
        assert "opening setup" in enriched[1].context_before
        assert "final payoff" in enriched[1].context_after

        assert enriched[2].position_percent == 67
        assert enriched[2].context_after == ""
        assert enriched[1].video_topics[0] == "tractor"
        # Originals untouched (frozen dataclass, replaced copies).
        assert windows[1].context_before == ""

    def test_prompt_renders_video_context(self) -> None:
        enriched = enrich_windows(
            [_window(0.0, 30.0, "first part"), _window(30.0, 60.0, "second part")],
            duration_seconds=60.0,
            segments=[(0.0, 60.0, "tractor tractor harvest")],
        )
        prompt = enriched[0].render_prompt()
        assert "Video context:" in prompt
        assert "Position: 0% through the video" in prompt
        assert "Topics: tractor" in prompt
        assert "After this window:" in prompt and "second part" in prompt

    def test_prompt_without_context_unchanged(self) -> None:
        prompt = _window(0.0, 30.0, "hello").render_prompt()
        assert "Video context:" not in prompt


def create_project(client) -> dict:
    response = client.post("/api/projects", json={"name": "Narrative"})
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


@requires_ffmpeg
def test_video_context_reaches_llm_prompts(client, narrate_video: Path, monkeypatch) -> None:
    capturing = CapturingFakeLLM()
    monkeypatch.setattr(candidates_pipeline, "get_llm_provider", lambda settings: capturing)

    project = create_project(client)
    video = import_video(client, project["id"], narrate_video)
    run_job(client, video["id"], "extract_audio")
    run_job(client, video["id"], "transcribe")

    session = get_sessionmaker()()
    try:
        row = video_service.get_video(session, video["id"])
        assert row is not None
        duration = row.duration_seconds or 12.0
        transcript_service.replace_transcript(
            session,
            row,
            [
                SegmentResult(0.0, duration / 2, "[HIGHLIGHT] tractor harvest begins"),
                SegmentResult(duration / 2, duration, "[HIGHLIGHT] tractor harvest wins"),
            ],
        )
    finally:
        session.close()

    run_job(client, video["id"], "analyze_events")
    job = run_job(client, video["id"], "generate_candidates")
    assert job["status"] == "completed", job

    assert capturing.prompts
    contextual = [prompt for prompt in capturing.prompts if "Video context:" in prompt]
    assert contextual, capturing.prompts
    assert any("Topics:" in prompt and "tractor" in prompt for prompt in contextual)
    assert any("Position:" in prompt for prompt in contextual)

    candidates = client.get(f"/api/videos/{video['id']}/candidates").json()
    assert candidates
