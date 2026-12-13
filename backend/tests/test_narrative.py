"""Narrative detection tests (roadmap 16.3): roles, units, extension, prompts."""

from __future__ import annotations

import time
from pathlib import Path

import app.pipeline.candidates as candidates_pipeline
from app.analysis.narrative import (
    NarrativeUnit,
    classify_window_narrative,
    detect_narrative_units,
    extend_to_narrative_unit,
    unit_containing,
)
from app.analysis.windowing import SemanticWindow, WindowEvent
from app.database import get_sessionmaker
from app.providers.llm.fake import FakeLLMProvider
from app.providers.transcription.base import SegmentResult
from app.services import transcripts as transcript_service
from app.services import videos as video_service
from tests.conftest import requires_ffmpeg

TERMINAL = {"completed", "failed", "cancelled"}


def window(
    start: float,
    end: float,
    text: str,
    *,
    role: str = "",
    position: int | None = None,
    events: list[WindowEvent] | None = None,
) -> SemanticWindow:
    return SemanticWindow(
        start_seconds=start,
        end_seconds=end,
        transcript=text,
        events=events or [],
        narrative_role=role,
        position_percent=position,
    )


class TestClassifyWindowNarrative:
    def test_payoff_markers_win_over_spikes(self) -> None:
        spike = [WindowEvent("audio_spike", 1.0, 2.0)]
        w = window(0.0, 30.0, "and finally the tractor starts", events=spike)
        assert classify_window_narrative(w) == "payoff"

    def test_audio_spike_without_reveal_is_reaction(self) -> None:
        spike = [WindowEvent("audio_spike", 1.0, 2.0)]
        w = window(0.0, 30.0, "look at that", events=spike)
        assert classify_window_narrative(w) == "reaction"

    def test_setup_markers_only_early(self) -> None:
        early = window(0.0, 30.0, "today we look at tractors", position=10)
        late = window(60.0, 90.0, "today we look at tractors", position=80)
        assert classify_window_narrative(early) == "setup"
        assert classify_window_narrative(late) == "neutral"

    def test_plain_window_is_neutral(self) -> None:
        assert classify_window_narrative(window(0.0, 30.0, "some words")) == "neutral"


class TestDetectNarrativeUnits:
    def test_setup_to_payoff_forms_complete_unit(self) -> None:
        windows = [
            window(0.0, 30.0, "", role="setup"),
            window(30.0, 60.0, "", role="neutral"),
            window(60.0, 90.0, "", role="reaction"),
            window(90.0, 120.0, "", role="payoff"),
            window(120.0, 150.0, "", role="neutral"),
        ]
        units = detect_narrative_units(windows)

        assert len(units) == 2
        first = units[0]
        assert first.complete is True
        assert first.has_reaction is True
        assert (first.start_seconds, first.end_seconds) == (0.0, 120.0)
        assert first.roles == ("setup", "neutral", "reaction", "payoff")
        assert units[1].complete is False

    def test_unclosed_setup_is_incomplete(self) -> None:
        units = detect_narrative_units(
            [window(0.0, 30.0, "", role="setup"), window(30.0, 60.0, "", role="neutral")]
        )
        assert len(units) == 1
        assert units[0].complete is False

    def test_standalone_payoff_and_reaction_are_incomplete(self) -> None:
        units = detect_narrative_units(
            [window(0.0, 30.0, "", role="payoff"), window(30.0, 60.0, "", role="reaction")]
        )
        assert [unit.complete for unit in units] == [False, False]
        assert [unit.roles for unit in units] == [("payoff",), ("reaction",)]

    def test_roles_classified_when_absent(self) -> None:
        windows = [
            window(0.0, 30.0, "today let's fix the tractor"),
            window(30.0, 60.0, "and finally it turns out the part was loose"),
        ]
        units = detect_narrative_units(windows)
        assert len(units) == 1
        assert units[0].complete is True

    def test_unit_containing(self) -> None:
        units = [NarrativeUnit(0.0, 60.0, ("setup", "payoff"))]
        assert unit_containing(units, 0.0) is units[0]
        assert unit_containing(units, 59.9) is units[0]
        assert unit_containing(units, 60.0) is None
        assert unit_containing([], 10.0) is None


class TestExtendToNarrativeUnit:
    def test_complete_unit_widens_range(self) -> None:
        unit = NarrativeUnit(0.0, 90.0, ("setup", "neutral", "payoff"))
        start, end, extended = extend_to_narrative_unit(30.0, 60.0, unit, max_seconds=120.0)
        assert (start, end, extended) == (0.0, 90.0, True)

    def test_incomplete_or_oversized_units_do_not_widen(self) -> None:
        incomplete = NarrativeUnit(0.0, 90.0, ("payoff",))
        assert extend_to_narrative_unit(30.0, 60.0, incomplete, max_seconds=120.0) == (
            30.0,
            60.0,
            False,
        )
        complete = NarrativeUnit(0.0, 90.0, ("setup", "payoff"))
        assert extend_to_narrative_unit(30.0, 60.0, complete, max_seconds=60.0) == (
            30.0,
            60.0,
            False,
        )
        assert extend_to_narrative_unit(30.0, 60.0, None, max_seconds=120.0) == (
            30.0,
            60.0,
            False,
        )


def test_prompt_renders_narrative_role() -> None:
    prompt = window(0.0, 30.0, "hello", role="setup").render_prompt()
    assert "- Narrative role: setup" in prompt
    assert "Narrative role:" not in window(0.0, 30.0, "hello").render_prompt()


class CapturingFakeLLM(FakeLLMProvider):
    def __init__(self) -> None:
        self.prompts: list[str] = []

    def judge_window(self, prompt: str):
        self.prompts.append(prompt)
        return super().judge_window(prompt)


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
def test_narrative_roles_reach_llm_prompts(client, narrate_video: Path, monkeypatch) -> None:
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
                SegmentResult(0.0, duration / 2, "[HIGHLIGHT] today let's harvest the field"),
                SegmentResult(duration / 2, duration, "[HIGHLIGHT] and finally the harvest wins"),
            ],
        )
    finally:
        session.close()

    run_job(client, video["id"], "analyze_events")
    job = run_job(client, video["id"], "generate_candidates")
    assert job["status"] == "completed", job

    assert capturing.prompts
    assert any("Narrative role: payoff" in prompt for prompt in capturing.prompts)

    candidates = client.get(f"/api/videos/{video['id']}/candidates").json()
    assert candidates
