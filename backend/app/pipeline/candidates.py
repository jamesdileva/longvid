"""Candidate generation and scoring stage (roadmap 7.4/7.5).

Deterministic-first: semantic windows are built from the transcript, audio,
and scenes; windows are classified by the configured LLM when available
(falling back to deterministic signals), padded, and scored with the
configured weights.
"""

from __future__ import annotations

import logging
from dataclasses import replace

from sqlalchemy.orm import Session

from app.analysis import scoring
from app.analysis.content_profiles import DEFAULT_CONTENT_PROFILE_KEY, get_content_profile
from app.analysis.narrative import (
    classify_window_narrative,
    detect_narrative_units,
    extend_to_narrative_unit,
    unit_containing,
)
from app.analysis.narrative_arc import enrich_windows
from app.analysis.preferences import apply_preferences
from app.analysis.windowing import WindowEvent, build_windows
from app.config import Settings, get_settings
from app.models.candidate import ClipCandidate
from app.models.processing import ProcessingJob
from app.providers.llm import (
    LLMProvider,
    LLMValidationError,
    ProviderUnavailableError,
    get_llm_provider,
)
from app.providers.vision import (
    VisionProvider,
    VisionProviderUnavailableError,
    get_vision_provider,
)
from app.services import analysis as analysis_service
from app.services import candidates as candidate_service
from app.services import feedback as feedback_service
from app.services import ffmpeg_service
from app.services import jobs as job_service
from app.services import transcripts as transcript_service
from app.services.ffmpeg_service import FFmpegError
from app.services.workspace import WorkspaceError, asset_path

logger = logging.getLogger("longvid.candidates")

# Signals considered "interesting enough" to become a candidate without an LLM.
DETERMINISTIC_SIGNAL_EVENTS = {"audio_spike", "speech_density", "scene_change"}


def generate_candidates(db: Session, job: ProcessingJob) -> None:
    """Generate and score candidates for the job's video."""
    settings = get_settings()
    video = job.video
    if video is None:
        raise ValueError(f"Job {job.id} has no video")
    if not video.audio_path:
        raise ValueError("Extract audio before generating candidates")

    duration = video.duration_seconds or 0.0
    if duration <= 0:
        raise ValueError("Video has no known duration")
    content_profile = get_content_profile(video.content_profile or DEFAULT_CONTENT_PROFILE_KEY)

    job_service.update_progress(db, job, 0.1)
    segments = _transcript_segments(db, video.id)
    events = analysis_service.list_events(db, video.id)
    scenes = analysis_service.list_scenes(db, video.id)

    window_events = [
        WindowEvent(
            type=event.type,
            start_seconds=event.start_seconds,
            end_seconds=event.end_seconds,
            confidence=event.confidence,
        )
        for event in events
    ]
    scene_boundaries = [scene.start_seconds for scene in scenes if scene.start_seconds > 0]
    windows = build_windows(
        segments,
        window_events,
        duration_seconds=duration,
        window_seconds=settings.semantic_window_seconds,
        scene_boundaries=scene_boundaries,
    )
    # Long-context understanding (16.2): judge each window with its place in
    # the whole video — position, overall topics, and neighbouring windows.
    windows = enrich_windows(windows, duration_seconds=duration, segments=segments)
    # Narrative detection (16.3): label each window's story role and group
    # windows into arcs so candidates can be built around complete units.
    windows = [
        replace(window, narrative_role=classify_window_narrative(window)) for window in windows
    ]
    narrative_units = detect_narrative_units(windows)
    job_service.update_progress(db, job, 0.35)

    provider = _llm_provider_or_none(settings)
    # Multimodal context (16.1) only matters when an LLM will judge the
    # window; the deterministic fallback path never reads the prompt.
    vision_provider = _vision_provider_or_none(settings) if provider is not None else None
    selected: list[tuple[float, float, dict]] = []
    for window in windows:
        hits = content_profile.keyword_hits(window.transcript)
        judgment = None
        if provider is not None:
            try:
                frame_description = (
                    _describe_window_frame(video, window, vision_provider, settings)
                    if vision_provider is not None
                    else ""
                )
                prompt = window.render_prompt(
                    content_profile.guidance, frame_description=frame_description or None
                )
                judgment = provider.judge_window(prompt)
            except (LLMValidationError, ProviderUnavailableError) as exc:
                # A single bad window must not sink the run.
                logger.warning("Window at %.1fs skipped: %s", window.start_seconds, exc)

        if judgment is not None and judgment.is_highlight:
            start = window.start_seconds + judgment.suggested_start_offset
            end = window.end_seconds + judgment.suggested_end_offset
            semantic = min(judgment.score + _profile_boost(hits), 1.0)
            category = judgment.category
            reason = judgment.reason
            if hits:
                reason = f"{reason} ({content_profile.label} signals matched.)"
            source = provider.name
        elif hits or _has_deterministic_signal(window):
            start, end = window.start_seconds, window.end_seconds
            semantic = min(0.4 + _profile_boost(hits), 0.9)
            category = content_profile.category if hits else "detected"
            reason = (
                f"{content_profile.label} content signals matched."
                if hits
                else "Deterministic signals (audio/spike/events) without LLM judgment."
            )
            source = "deterministic"
        else:
            continue

        # Construct clips around complete narrative units (16.3): a highlight
        # inside a setup->payoff arc is widened to the whole arc so the clip
        # carries its setup, unless that would exceed the candidate cap.
        unit = unit_containing(narrative_units, window.start_seconds)
        start, end, extended = extend_to_narrative_unit(
            start, end, unit, max_seconds=settings.candidate_max_seconds
        )
        if extended:
            suffix = " (complete narrative unit"
            if unit is not None and unit.has_reaction:
                suffix += " with reaction"
            reason = f"{reason}{suffix}.)"

        padded = _pad(start, end, duration, settings)
        if padded is None:
            continue
        selected.append(
            (
                *padded,
                {
                    "video_id": video.id,
                    "semantic": semantic,
                    "category": category,
                    "reason": reason,
                    "source": source,
                    "audio_events": sum(
                        1
                        for event in window.events
                        if event.type in {"audio_spike", "speech_density"}
                    ),
                    "scene_changes": window.scene_count,
                    "speech_density": _window_density(window),
                    "speech_coverage": _coverage(window, duration),
                },
            )
        )
    job_service.update_progress(db, job, 0.7)

    preferences = _preferences_for(db, video)
    candidates = _score_candidates(selected, duration, settings, preferences)
    # Candidate ids change on regeneration; drop stale cached thumbnails.
    candidate_service.clear_candidate_thumbnails(video.project_id, video.id)
    candidate_service.replace_candidates(db, video.id, candidates)
    logger.info("Generated %d candidates for video %s", len(candidates), video.id)
    job_service.complete_job(db, job)


def rescore_candidates(db: Session, job: ProcessingJob) -> None:
    """Re-score existing candidates with current settings/weights."""
    settings = get_settings()
    video = job.video
    if video is None:
        raise ValueError(f"Job {job.id} has no video")

    job_service.update_progress(db, job, 0.2)
    candidates = candidate_service.list_video_candidates(db, video.id)
    duration = video.duration_seconds or 0.0
    events = analysis_service.list_events(db, video.id)
    preferences = _preferences_for(db, video)

    for index, candidate in enumerate(candidates):
        signals = _signals_for(candidate, duration, events, candidates[:index], settings)
        base_score = scoring.score_candidate(signals, settings.scoring_weights)
        candidate.overall_score = apply_preferences(
            base_score,
            duration_seconds=candidate.end_seconds - candidate.start_seconds,
            category=candidate.category,
            audio_score=signals.audio,
            preferences=preferences,
            max_weight=settings.preference_max_weight,
        )
    db.commit()
    job_service.complete_job(db, job)


# ---------------------------------------------------------------------------
# helpers


def _vision_provider_or_none(settings: Settings) -> VisionProvider | None:
    """Vision provider for frame descriptions, or None when unavailable."""
    if not settings.multimodal_enabled:
        return None
    try:
        return get_vision_provider(settings)
    except VisionProviderUnavailableError as exc:
        logger.warning("Vision provider unavailable; text-only analysis: %s", exc)
        return None


def _describe_window_frame(video, window, vision_provider: VisionProvider, settings) -> str:
    """Capture a mid-window frame and describe it (roadmap 16.1).

    Frames are cached under the video's candidate-thumbs directory keyed by
    window start. Any failure (missing source, ffmpeg error) degrades to an
    empty description — the window is still judged on its other modalities.
    """
    try:
        source = asset_path(video.project_id, f"source/{video.relative_path}")
    except WorkspaceError:
        return ""
    if source is None or not source.is_file():
        return ""
    midpoint = (window.start_seconds + window.end_seconds) / 2
    output_dir = candidate_service.candidate_thumbnail_dir(video.project_id, video.id)
    frame_path = output_dir / f"window-{int(window.start_seconds * 1000)}.jpg"
    try:
        if not frame_path.is_file():
            ffmpeg_service.generate_thumbnail(
                source, frame_path, midpoint, settings.thumbnail_width
            )
    except FFmpegError as exc:
        logger.warning("Window frame sampling failed at %.1fs: %s", midpoint, exc)
        return ""
    return vision_provider.describe_frame(frame_path)


def _llm_provider_or_none(settings: Settings) -> LLMProvider | None:
    if not settings.llm_enabled:
        return None
    try:
        return get_llm_provider(settings)
    except ProviderUnavailableError as exc:
        logger.warning("LLM unavailable, using deterministic signals only: %s", exc)
        return None


def _transcript_segments(db: Session, video_id: int) -> list[tuple[float, float, str]]:
    transcript = transcript_service.get_transcript_for_video(db, video_id)
    if transcript is None:
        return []
    return [
        (segment.start_seconds, segment.end_seconds, segment.text)
        for segment in transcript.segments
    ]


def _has_deterministic_signal(window) -> bool:
    return any(event.type in DETERMINISTIC_SIGNAL_EVENTS for event in window.events)


def _profile_boost(hits: int) -> float:
    """Small semantic boost per distinct content-profile keyword (capped)."""
    return min(0.1 * hits, 0.3)


def _pad(start: float, end: float, duration: float, settings) -> tuple[float, float] | None:
    """Apply pre/post-roll padding and clamp to the video bounds."""
    padded_start = start - settings.candidate_pre_roll_seconds
    padded_end = end + settings.candidate_post_roll_seconds
    if padded_end <= padded_start:
        return None
    return (max(padded_start, 0.0), min(padded_end, duration))


def _window_density(window) -> float:
    for event in window.events:
        if event.type == "speech_density" and event.confidence is not None:
            return event.confidence
    return 0.0


def _coverage(window, duration: float) -> float:
    if duration <= 0:
        return 0.0
    return min((window.end_seconds - window.start_seconds) / duration, 1.0)


def _preferences_for(db: Session, video) -> dict | None:
    """The project's learned preferences, best-effort (roadmap 15.3).

    A preference failure must never sink candidate generation — scoring
    simply proceeds without personalization.
    """
    try:
        return feedback_service.get_project_preferences(db, video.project_id)
    except Exception:  # personalization is an enhancement, not a requirement
        logger.warning("Preference profile unavailable for video %s", video.id, exc_info=True)
        return None


def _score_candidates(selected, duration, settings, preferences=None) -> list[ClipCandidate]:
    """Score each candidate; novelty downweights overlap with earlier picks."""
    candidates: list[ClipCandidate] = []
    for start, end, info in selected:
        signals = scoring.CandidateSignals(
            semantic=info["semantic"],
            audio=scoring.audio_signal(
                audio_event_count=info["audio_events"],
                speech_density=info["speech_density"],
            ),
            visual=scoring.visual_signal(
                scene_change_count=info["scene_changes"],
                duration_seconds=end - start,
            ),
            context=scoring.context_signal(speech_coverage=info["speech_coverage"]),
            standalone=scoring.standalone_signal(
                speech_coverage=info["speech_coverage"],
                starts_on_silence=False,
                ends_on_silence=False,
                duration_seconds=end - start,
                min_seconds=settings.candidate_min_seconds,
                max_seconds=settings.candidate_max_seconds,
            ),
            novelty=_novelty(start, end, [c for c in candidates]),
        )
        base_score = scoring.score_candidate(signals, settings.scoring_weights)
        overall = apply_preferences(
            base_score,
            duration_seconds=end - start,
            category=info["category"],
            audio_score=signals.audio,
            preferences=preferences,
            max_weight=settings.preference_max_weight,
        )
        candidates.append(
            ClipCandidate(
                video_id=info["video_id"],
                start_seconds=start,
                end_seconds=end,
                semantic_score=signals.semantic,
                audio_score=signals.audio,
                visual_score=signals.visual,
                context_score=signals.context,
                standalone_score=signals.standalone,
                novelty_score=signals.novelty,
                overall_score=overall,
                category=info["category"],
                reason=info["reason"],
                source=info["source"],
            )
        )
    candidates.sort(key=lambda candidate: -candidate.overall_score)
    return candidates


def _signals_for(candidate, duration, events, earlier, settings) -> scoring.CandidateSignals:
    """Recompute signals for an existing candidate (re-score path)."""
    overlapping = [
        event
        for event in events
        if event.start_seconds < candidate.end_seconds
        and event.end_seconds >= candidate.start_seconds
    ]
    audio_events = sum(
        1 for event in overlapping if event.type in {"audio_spike", "speech_density"}
    )
    scene_changes = sum(1 for event in overlapping if event.type == "scene_change")
    density = next(
        (
            event.confidence
            for event in overlapping
            if event.type == "speech_density" and event.confidence is not None
        ),
        0.0,
    )
    duration_seconds = candidate.end_seconds - candidate.start_seconds
    return scoring.CandidateSignals(
        semantic=candidate.semantic_score,
        audio=scoring.audio_signal(audio_event_count=audio_events, speech_density=density or 0.0),
        visual=scoring.visual_signal(
            scene_change_count=scene_changes, duration_seconds=duration_seconds
        ),
        context=candidate.context_score,
        standalone=candidate.standalone_score,
        novelty=_novelty(candidate.start_seconds, candidate.end_seconds, earlier),
    )


def _novelty(start: float, end: float, earlier) -> float:
    """1.0 minus the largest overlap with an already-selected candidate."""
    worst = 0.0
    for candidate in earlier:
        overlap = min(end, candidate.end_seconds) - max(start, candidate.start_seconds)
        if overlap > 0:
            worst = max(worst, overlap / max(end - start, 0.001))
    return scoring.novelty_signal(worst)
