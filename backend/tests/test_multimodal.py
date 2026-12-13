"""Multimodal analysis tests (roadmap 16.1): frame descriptions reach the LLM."""

from __future__ import annotations

import time
from pathlib import Path

import pytest

import app.pipeline.candidates as candidates_pipeline
from app.analysis.windowing import SemanticWindow
from app.config import get_settings
from app.database import get_sessionmaker
from app.providers.llm.fake import FakeLLMProvider
from app.providers.transcription.base import SegmentResult
from app.providers.vision import VisionProviderUnavailableError
from app.providers.vision.opencv import OpenCVVisionProvider
from app.providers.vision.synthetic import SyntheticVisionProvider
from app.services import transcripts as transcript_service
from app.services import videos as video_service
from tests.conftest import requires_ffmpeg

TERMINAL = {"completed", "failed", "cancelled"}


class CapturingFakeLLM(FakeLLMProvider):
    """Fake LLM that records every prompt it was asked to judge."""

    def __init__(self) -> None:
        self.prompts: list[str] = []

    def judge_window(self, prompt: str):
        self.prompts.append(prompt)
        return super().judge_window(prompt)


def create_project(client) -> dict:
    response = client.post("/api/projects", json={"name": "Multimodal"})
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


def generate_candidates(client, narrate_video: Path) -> dict:
    """Full manual chain up to candidate generation; returns the video."""
    project = create_project(client)
    video = import_video(client, project["id"], narrate_video)
    run_job(client, video["id"], "extract_audio")
    run_job(client, video["id"], "transcribe")
    set_transcript(video["id"])
    run_job(client, video["id"], "analyze_events")
    job = run_job(client, video["id"], "generate_candidates")
    assert job["status"] == "completed", job
    return video


def test_synthetic_frame_description() -> None:
    provider = SyntheticVisionProvider()
    description = provider.describe_frame(Path("does-not-exist.jpg"))
    assert "Synthetic visual" in description


def test_opencv_frame_description(tmp_path: Path) -> None:
    cv2 = pytest.importorskip("cv2")
    provider = OpenCVVisionProvider()

    bright = tmp_path / "bright.jpg"
    dark = tmp_path / "dark.jpg"
    assert cv2.imwrite(str(bright), _ones(cv2))
    assert cv2.imwrite(str(dark), _zeros(cv2))

    bright_text = provider.describe_frame(bright)
    assert "bright" in bright_text
    assert "no faces" in bright_text
    assert "dark" in provider.describe_frame(dark)
    assert provider.describe_frame(tmp_path / "missing.jpg") == ""


def _ones(cv2):
    import numpy as np

    return np.full((64, 64, 3), 255, dtype=np.uint8)


def _zeros(cv2):
    import numpy as np

    return np.zeros((64, 64, 3), dtype=np.uint8)


def test_render_prompt_includes_frame_section_only_when_given() -> None:
    window = SemanticWindow(start_seconds=0.0, end_seconds=30.0, transcript="hello")
    assert "Frame (mid-window):" not in window.render_prompt()
    prompt = window.render_prompt(frame_description="bright, high-detail; 1 face detected.")
    assert "Frame (mid-window):" in prompt
    assert "1 face detected" in prompt


@requires_ffmpeg
def test_frame_description_reaches_llm_prompt(client, narrate_video: Path, monkeypatch) -> None:
    capturing = CapturingFakeLLM()
    monkeypatch.setattr(candidates_pipeline, "get_llm_provider", lambda settings: capturing)

    video = generate_candidates(client, narrate_video)

    assert capturing.prompts, "LLM was never asked to judge a window"
    assert any(
        "Frame (mid-window):" in prompt and "Synthetic visual" in prompt
        for prompt in capturing.prompts
    )
    candidates = client.get(f"/api/videos/{video['id']}/candidates").json()
    assert candidates


@requires_ffmpeg
def test_generation_continues_without_vision_provider(
    client, narrate_video: Path, monkeypatch
) -> None:
    capturing = CapturingFakeLLM()
    monkeypatch.setattr(candidates_pipeline, "get_llm_provider", lambda settings: capturing)

    def unavailable(settings):
        raise VisionProviderUnavailableError("no vision in this test")

    monkeypatch.setattr(candidates_pipeline, "get_vision_provider", unavailable)

    video = generate_candidates(client, narrate_video)

    assert capturing.prompts
    assert all("Frame (mid-window):" not in prompt for prompt in capturing.prompts)
    candidates = client.get(f"/api/videos/{video['id']}/candidates").json()
    assert candidates


@requires_ffmpeg
def test_multimodal_disabled_skips_frames(client, narrate_video: Path, monkeypatch) -> None:
    capturing = CapturingFakeLLM()
    monkeypatch.setattr(candidates_pipeline, "get_llm_provider", lambda settings: capturing)
    monkeypatch.setenv("LONGVID_MULTIMODAL_ENABLED", "false")
    get_settings.cache_clear()

    video = generate_candidates(client, narrate_video)

    assert capturing.prompts
    assert all("Frame (mid-window):" not in prompt for prompt in capturing.prompts)
    candidates = client.get(f"/api/videos/{video['id']}/candidates").json()
    assert candidates
