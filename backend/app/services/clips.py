"""Clip persistence, selection, and file lifecycle."""

from __future__ import annotations

import logging
from dataclasses import replace
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.editing import (
    DEFAULT_PROFILE_KEY,
    CaptionCue,
    DynamicFraming,
    EditingProfile,
    Framing,
    HookPlan,
    PacingDecision,
    ReeditSuggestion,
    UnknownProfileError,
    ZoomPlan,
    audio_processing,
    build_ass,
    build_editing_plan,
    build_srt,
    clamp_duration,
    cues_for_range,
    dynamic_framing,
    framing_plan,
    get_profile,
    pacing_plan,
    select_hook,
    split_cues,
    style_for_profile,
    trim_clip_range,
    zoom_plan,
)
from app.editing.caption_emphasis import detect_emphasis
from app.models.candidate import ClipCandidate
from app.models.clip import Clip, ClipStatus
from app.models.feedback import FeedbackKind
from app.models.processing import JobType
from app.models.project import Project
from app.models.video import Video
from app.providers.vision import SubjectTrack
from app.services import analysis as analysis_service
from app.services import candidates as candidate_service
from app.services import exports as export_service
from app.services import feedback as feedback_service
from app.services import jobs as job_service
from app.services import transcripts as transcript_service
from app.services.workspace import WorkspaceError, asset_path, ensure_subdir

logger = logging.getLogger("longvid.clips")

RENDERABLE_STATUSES = (ClipStatus.PENDING, ClipStatus.FAILED)
CAPTION_FORMATS = ("srt", "ass")


def create_clip(
    db: Session,
    video_id: int,
    *,
    start_seconds: float,
    end_seconds: float,
    title: str | None,
    candidate_id: int | None = None,
    profile: EditingProfile | None = None,
    trim: dict | None = None,
    caption_cues: list[CaptionCue] | None = None,
    pacing: PacingDecision | None = None,
    hook: HookPlan | None = None,
    emphasis_times: list[float] | None = None,
) -> Clip:
    """Snapshot a timeline definition as a pending clip.

    The range is trimmed to natural boundaries by the caller, clamped to the
    profile's maximum duration here, and recorded with the resolved editing
    plan so the render is reproducible (guide §21/§24). When the profile asks
    for captions and cues are supplied, SRT/ASS files are written up front.
    """
    profile = profile or get_profile(DEFAULT_PROFILE_KEY)
    video = db.get(Video, video_id)
    source = f"source/{video.relative_path}" if video is not None else ""
    plan = build_editing_plan(
        profile, source=source, start_seconds=start_seconds, end_seconds=end_seconds
    )
    if trim is not None:
        plan["trim"] = trim
    settings = get_settings()
    audio = audio_processing(
        profile,
        loudness_target_lufs=settings.audio_loudness_target_lufs,
        true_peak_db=settings.audio_true_peak_db,
        loudness_range=settings.audio_loudness_range,
        gate_threshold_db=settings.audio_gate_threshold_db,
    )
    if audio is not None:
        plan["audio"] = audio.to_dict()
    start = plan["start"]
    end = plan["end"]
    framing = _framing_for_clip(profile, video, settings, start=start, end=end)
    if framing is not None:
        plan["framing"] = framing.to_dict()
    zoom = _zoom_for_clip(
        profile, video, framing, settings, start=start, end=end, emphasis_times=emphasis_times
    )
    if zoom is not None:
        plan["zoom_pulses"] = zoom.to_dict()
    has_captions = bool(profile.captions and caption_cues)
    plan["captions"] = has_captions
    emphases: dict[int, list[str]] = {}
    if has_captions:
        cues = caption_cues or []
        plan["caption_cue_count"] = len(cues)
        if settings.caption_emphasis_enabled:
            for index, cue in enumerate(cues):
                words = detect_emphasis(cue.text, limit=settings.caption_emphasis_limit)
                if words:
                    emphases[index] = words
            if emphases:
                plan["caption_emphasis"] = {
                    "style": style_for_profile(profile).name,
                    "word_count": sum(len(words) for words in emphases.values()),
                    "words": _unique_words(emphases),
                }
    if pacing is not None:
        plan["pacing"] = pacing.to_dict()
    if hook is not None:
        plan["hook"] = hook.to_dict()
    clip = Clip(
        video_id=video_id,
        candidate_id=candidate_id,
        title=title,
        start_seconds=start,
        end_seconds=end,
        duration_seconds=max(end - start, 0.0),
        editing_profile=profile.key,
        editing_plan=plan,
        status=ClipStatus.PENDING,
    )
    db.add(clip)
    if has_captions and video is not None:
        db.flush()  # assign clip.id for the caption filenames
        write_caption_files(
            video.project_id,
            clip.id,
            srt=build_srt(caption_cues or []),
            ass=build_ass(
                caption_cues or [],
                style_for_profile(profile),
                emphases=emphases or None,
            ),
        )
    return clip


def create_clips_for_candidates(
    db: Session,
    video: Video,
    candidates: list[ClipCandidate],
    profile: EditingProfile,
    *,
    max_duration_seconds: float | None = None,
) -> list[Clip]:
    """Create unrendered clips for already-selected candidates.

    Shared by the manual generate-clips API and automatic top clips
    (roadmap 14.2). Each candidate is trimmed to natural boundaries, given
    hook/pacing/caption treatment per settings, and recorded with a
    deterministic editing plan. The caller commits and queues rendering.
    """
    effective = _effective_profile(profile, max_duration_seconds)
    settings = get_settings()
    trim_kwargs = _trim_context(db, video)
    scene_times = _scene_times(db, video.id)
    emphasis_times = _emphasis_times(db, video.id)
    caption_cues_enabled = effective.captions and settings.captions_enabled

    created: list[Clip] = []
    for candidate in candidates:
        trimmed = trim_clip_range(
            candidate.start_seconds,
            candidate.end_seconds,
            **trim_kwargs,
        )
        hook = None
        clip_start = trimmed.start_seconds
        if settings.hook_enabled:
            hook = select_hook(
                effective,
                segments=trim_kwargs["segments"],
                start_seconds=trimmed.start_seconds,
                end_seconds=trimmed.end_seconds,
                emphasis_times=emphasis_times,
                min_opening_seconds=settings.hook_min_opening_seconds,
                min_remaining_seconds=settings.hook_min_remaining_seconds,
                min_score=settings.hook_min_score,
                keyword_limit=settings.hook_keyword_limit,
            )
            if hook is not None and hook.applied:
                clip_start = hook.hook_start_seconds
        captions = None
        if caption_cues_enabled:
            captions = cues_for_range(
                trim_kwargs["segments"],
                start=clip_start,
                end=trimmed.end_seconds,
            )
            captions = split_cues(captions, max_words=settings.caption_max_words)
        pacing = None
        if settings.pacing_enabled:
            plan_start, plan_end = clamp_duration(effective, clip_start, trimmed.end_seconds)
            pacing = pacing_plan(
                effective,
                start_seconds=plan_start,
                end_seconds=plan_end,
                segments=trim_kwargs["segments"],
                silences=trim_kwargs["silences"],
                scene_times=scene_times,
                max_removed_ratio=settings.pacing_max_removed_ratio,
            )
        created.append(
            create_clip(
                db,
                video.id,
                start_seconds=clip_start,
                end_seconds=trimmed.end_seconds,
                title=_title_for(candidate),
                candidate_id=candidate.id,
                profile=effective,
                trim=trimmed.trim,
                caption_cues=captions,
                pacing=pacing,
                hook=hook,
                emphasis_times=emphasis_times,
            )
        )
    return created


def _effective_profile(
    profile: EditingProfile, max_duration_seconds: float | None
) -> EditingProfile:
    """Tighten a profile's duration cap with an additional project cap."""
    caps = [cap for cap in (profile.max_duration_seconds, max_duration_seconds) if cap is not None]
    if not caps:
        return profile
    return replace(profile, max_duration_seconds=min(caps))


def select_auto_clip_candidates(db: Session, video: Video, project: Project) -> list[ClipCandidate]:
    """Top-N ranked candidates fitting the project auto-clip config.

    Selection walks the score-ranked list and keeps the first
    ``auto_clip_count`` candidates that are not already clipped and whose
    raw duration fits the effective cap (the stricter of the profile cap
    and ``auto_clip_max_duration_seconds``).
    """
    try:
        profile = get_profile(project.auto_clip_profile)
    except UnknownProfileError as exc:
        logger.warning("Auto-clip profile unavailable for video %s: %s", video.id, exc)
        return []
    caps = [
        cap
        for cap in (profile.max_duration_seconds, project.auto_clip_max_duration_seconds)
        if cap is not None
    ]
    cap = min(caps) if caps else None
    existing = existing_candidate_ids(db, video.id)
    chosen: list[ClipCandidate] = []
    for candidate in candidate_service.list_video_candidates(db, video.id):
        if candidate.id in existing:
            continue
        if cap is not None and candidate.end_seconds - candidate.start_seconds > cap:
            continue
        chosen.append(candidate)
        if len(chosen) >= max(project.auto_clip_count, 0):
            break
    return chosen


def create_auto_clips(db: Session, video: Video) -> list[Clip]:
    """Create and queue render jobs for a project's automatic top clips.

    Returns the created clips, or ``[]`` when auto clips are disabled for
    the project, nothing qualifies, or a render job is already active.
    """
    project = video.project
    if project is None or not project.auto_clips_enabled:
        return []
    if job_service.active_job_exists(db, video.id, JobType.GENERATE_CLIP):
        return []
    selected = select_auto_clip_candidates(db, video, project)
    if not selected:
        return []
    try:
        profile = get_profile(project.auto_clip_profile)
    except UnknownProfileError:
        return []
    clips = create_clips_for_candidates(
        db,
        video,
        selected,
        profile,
        max_duration_seconds=project.auto_clip_max_duration_seconds,
    )
    if not clips:
        return []
    db.commit()
    from app.workers.queue import get_queue

    job = job_service.create_job(db, video.id, JobType.GENERATE_CLIP)
    get_queue().submit(job.id)
    logger.info("Auto-created %d clip(s) for video %s", len(clips), video.id)
    return clips


def apply_auto_clips_to_project(db: Session, project: Project) -> list[Clip]:
    """Apply a project's auto-clip config to every video that has candidates."""
    if not project.auto_clips_enabled:
        raise ValueError("Automatic top clips are disabled for this project")
    clips: list[Clip] = []
    for video in project.videos:
        clips.extend(create_auto_clips(db, video))
    return clips


def _trim_context(db: Session, video: Video) -> dict:
    """Reusable keyword arguments for trim_clip_range, per video."""
    settings = get_settings()
    return {
        "segments": _transcript_segments(db, video.id),
        "silences": _silence_runs(db, video.id),
        "duration": video.duration_seconds or 0.0,
        "sentence_tolerance": settings.trim_sentence_tolerance_seconds,
        "pre_roll": settings.trim_pre_roll_seconds,
        "post_roll": settings.trim_post_roll_seconds,
    }


def _transcript_segments(db: Session, video_id: int) -> list[tuple[float, float, str]]:
    transcript = transcript_service.get_transcript_for_video(db, video_id)
    if transcript is None:
        return []
    return [
        (segment.start_seconds, segment.end_seconds, segment.text)
        for segment in transcript.segments
    ]


def _silence_runs(db: Session, video_id: int) -> list[tuple[float, float]]:
    return [
        (event.start_seconds, event.end_seconds)
        for event in analysis_service.list_events(db, video_id)
        if event.type == "silence"
    ]


def _scene_times(db: Session, video_id: int) -> list[float]:
    return [scene.start_seconds for scene in analysis_service.list_scenes(db, video_id)]


def _emphasis_times(db: Session, video_id: int) -> list[float]:
    """Emphasis moments for dynamic zoom (roadmap 12.2): audio-spike times."""
    return [
        event.start_seconds
        for event in analysis_service.list_events(db, video_id)
        if event.type == "audio_spike"
    ]


def _title_for(candidate: ClipCandidate) -> str:
    reason = (candidate.reason or "").strip()
    if reason:
        return reason[:255]
    category = candidate.category or "Highlight"
    return f"{category} at {candidate.start_seconds:.0f}s"[:255]


def _unique_words(emphases: dict[int, list[str]]) -> list[str]:
    """Emphasised words across cues, de-duplicated, in first-seen order."""
    seen: dict[str, None] = {}
    for words in emphases.values():
        for word in words:
            seen.setdefault(word.lower())
    return list(seen)


def _framing_for_clip(
    profile: EditingProfile,
    video: Video | None,
    settings,
    *,
    start: float,
    end: float,
) -> Framing | DynamicFraming | None:
    """Subject-following crop when a track exists, else a static center crop."""
    if video is None:
        return None
    track = SubjectTrack.from_dict(video.subject_track)
    if settings.smart_reframe_enabled and not track.is_empty:
        dynamic = dynamic_framing(
            profile,
            source_width=video.width,
            source_height=video.height,
            track=track,
            start_seconds=start,
            end_seconds=end,
            smooth_window_seconds=settings.reframe_smooth_window_seconds,
            max_keyframes=settings.reframe_max_keyframes,
        )
        if dynamic is not None:
            return dynamic
    return framing_plan(profile, source_width=video.width, source_height=video.height)


def _zoom_for_clip(
    profile: EditingProfile,
    video: Video | None,
    framing: Framing | DynamicFraming | None,
    settings,
    *,
    start: float,
    end: float,
    emphasis_times: list[float] | None,
) -> ZoomPlan | None:
    """Dynamic zoom around emphasis moments, sized to the framed frame."""
    if video is None or not emphasis_times:
        return None
    target_width = framing.target_width if framing is not None else video.width
    target_height = framing.target_height if framing is not None else video.height
    return zoom_plan(
        profile,
        emphasis_times=emphasis_times,
        start_seconds=start,
        end_seconds=end,
        target_width=target_width,
        target_height=target_height,
        fps=video.fps,
        scale=settings.zoom_scale,
        lead_seconds=settings.zoom_lead_seconds,
        hold_seconds=settings.zoom_hold_seconds,
        max_pulses=settings.zoom_max_pulses,
    )


def list_video_clips(db: Session, video_id: int) -> list[Clip]:
    """Clips of a video, newest first."""
    stmt = (
        select(Clip)
        .where(Clip.video_id == video_id)
        .order_by(Clip.created_at.desc(), Clip.id.desc())
    )
    return list(db.execute(stmt).scalars())


def list_project_clips(db: Session, project_id: str) -> list[Clip]:
    """All clips across a project's videos, newest first."""
    stmt = (
        select(Clip)
        .join(Video, Video.id == Clip.video_id)
        .where(Video.project_id == project_id)
        .order_by(Clip.created_at.desc(), Clip.id.desc())
    )
    return list(db.execute(stmt).scalars())


def get_clip(db: Session, clip_id: int) -> Clip | None:
    """One clip by id, or ``None``."""
    return db.get(Clip, clip_id)


def existing_candidate_ids(db: Session, video_id: int) -> set[int]:
    """Candidate ids already turned into a clip for a video."""
    stmt = select(Clip.candidate_id).where(
        Clip.video_id == video_id, Clip.candidate_id.is_not(None)
    )
    return {row for row in db.execute(stmt).scalars() if row is not None}


def clips_to_render(db: Session, video_id: int) -> list[Clip]:
    """Clips awaiting (or needing a retry of) rendering."""
    stmt = (
        select(Clip)
        .where(Clip.video_id == video_id, Clip.status.in_(RENDERABLE_STATUSES))
        .order_by(Clip.id)
    )
    return list(db.execute(stmt).scalars())


def update_clip(
    db: Session,
    clip_id: int,
    title: str | None,
    *,
    start_seconds: float | None = None,
    end_seconds: float | None = None,
    captions: bool | None = None,
    zoom: bool | None = None,
    pacing: bool | None = None,
    audio_normalization: bool | None = None,
    aspect_ratio: str | None = None,
) -> Clip | None:
    """Update editable clip fields, timeline range, and manual overrides.

    Range edits follow 17.1 (clamp, drop stale sections, pending). Manual
    overrides (17.2) regenerate only the overridden plan sections —
    captions, zoom, pacing, audio, framing — from an effective profile
    built on the clip's profile, preserving every untouched AI decision.
    An actual title, range, or override change is appended to the
    feedback history as an ``edited`` event (roadmap 15.1).
    """
    clip = get_clip(db, clip_id)
    if clip is None:
        return None
    changed = False
    if title is not None:
        new_title = title.strip() or None
        if new_title != clip.title:
            changed = True
            clip.title = new_title
    if start_seconds is not None or end_seconds is not None:
        new_start, new_end = _clamp_range(clip, start_seconds, end_seconds)
        if (new_start, new_end) != (clip.start_seconds, clip.end_seconds):
            changed = True
            clip.start_seconds = new_start
            clip.end_seconds = new_end
            clip.duration_seconds = round(new_end - new_start, 3)
            clip.status = ClipStatus.PENDING
            clip.error = None
            _apply_range_to_plan(clip, new_start, new_end)
    overrides_provided = (
        captions is not None
        or zoom is not None
        or pacing is not None
        or audio_normalization is not None
        or aspect_ratio is not None
    )
    if overrides_provided and _apply_overrides_to_plan(
        db,
        clip,
        captions=captions,
        zoom=zoom,
        pacing=pacing,
        audio_normalization=audio_normalization,
        aspect_ratio=aspect_ratio,
    ):
        changed = True
        clip.status = ClipStatus.PENDING
        clip.error = None
    db.commit()
    db.refresh(clip)
    if changed:
        feedback_service.record_feedback(
            db,
            kind=FeedbackKind.EDITED,
            project_id=clip.video.project_id,
            video_id=clip.video_id,
            clip_id=clip.id,
        )
        db.refresh(clip)
    return clip


def reedit_clip(
    db: Session, clip: Clip, suggestion: ReeditSuggestion
) -> tuple[Clip, list[str], bool]:
    """Apply a parsed AI re-edit suggestion to a clip (roadmap 17.3).

    Builds an effective profile (requested profile + field overrides),
    optionally tightens the range, and regenerates the treatment sections
    for the resulting range. Trim/hook decisions survive when the range
    is untouched. Returns (clip, applied labels, changed). A flipped
    result is marked pending (caller queues the re-render) and recorded
    as ``edited`` feedback.
    """
    video = clip.video
    if video is None:
        return clip, [], False
    settings = get_settings()
    try:
        base_profile = get_profile(suggestion.profile_key or clip.editing_profile)
    except UnknownProfileError:
        base_profile = get_profile(DEFAULT_PROFILE_KEY)
    changes: dict = {}
    if suggestion.aspect_ratio is not None:
        changes["aspect_ratio"] = suggestion.aspect_ratio
    if suggestion.captions is not None:
        changes["captions"] = suggestion.captions
    if suggestion.zoom is not None:
        changes["zoom"] = suggestion.zoom
    if suggestion.audio_normalization is not None:
        changes["audio_normalization"] = suggestion.audio_normalization
    if suggestion.pacing_style is not None:
        changes["pacing"] = suggestion.pacing_style
    effective = replace(base_profile, **changes)

    old_plan = clip.editing_plan or {}
    before = (
        clip.editing_profile,
        clip.start_seconds,
        clip.end_seconds,
        old_plan.get("aspect_ratio"),
        bool(old_plan.get("captions")),
        bool(old_plan.get("zoom")),
        bool(old_plan.get("audio_normalization")),
        "pacing" in old_plan,
        "zoom_pulses" in old_plan,
        "audio" in old_plan,
    )

    new_start, new_end = clip.start_seconds, clip.end_seconds
    duration = new_end - new_start
    delta = min(max(2.0, 0.2 * duration), duration / 2) if duration > 0 else 0.0
    if suggestion.trim_start:
        new_start = new_start + delta
    if suggestion.trim_end:
        new_end = new_end - delta
    range_changed = (new_start, new_end) != (clip.start_seconds, clip.end_seconds)
    if range_changed:
        new_start, new_end = _clamp_range(clip, new_start, new_end)
        if effective.max_duration_seconds is not None and new_end - new_start > (
            effective.max_duration_seconds
        ):
            new_end = new_start + effective.max_duration_seconds
            if video.duration_seconds:
                new_end = min(new_end, video.duration_seconds)
        if new_end <= new_start:
            return clip, [], False
        clip.start_seconds = new_start
        clip.end_seconds = new_end
        clip.duration_seconds = round(new_end - new_start, 3)

    plan = build_editing_plan(
        effective,
        source=f"source/{video.relative_path}",
        start_seconds=clip.start_seconds,
        end_seconds=clip.end_seconds,
    )
    if not range_changed:
        for key in ("trim", "hook"):
            if key in old_plan:
                plan[key] = old_plan[key]

    framing_obj = _framing_for_clip(
        effective, video, settings, start=clip.start_seconds, end=clip.end_seconds
    )
    if framing_obj is not None:
        plan["framing"] = framing_obj.to_dict()

    if effective.audio_normalization:
        audio = audio_processing(
            effective,
            loudness_target_lufs=settings.audio_loudness_target_lufs,
            true_peak_db=settings.audio_true_peak_db,
            loudness_range=settings.audio_loudness_range,
            gate_threshold_db=settings.audio_gate_threshold_db,
        )
        if audio is not None:
            plan["audio"] = audio.to_dict()

    if effective.captions and settings.captions_enabled:
        _regenerate_captions(db, clip, effective, plan)
    elif not effective.captions:
        plan["captions"] = False
        _unlink_captions(clip)

    if effective.zoom:
        pulses = _zoom_for_clip(
            effective,
            video,
            framing_obj,
            settings,
            start=clip.start_seconds,
            end=clip.end_seconds,
            emphasis_times=_emphasis_times(db, video.id),
        )
        if pulses is not None:
            plan["zoom_pulses"] = pulses.to_dict()

    if settings.pacing_enabled and effective.pacing != "relaxed":
        plan_start, plan_end = clamp_duration(effective, clip.start_seconds, clip.end_seconds)
        decision = pacing_plan(
            effective,
            start_seconds=plan_start,
            end_seconds=plan_end,
            segments=_transcript_segments(db, video.id),
            silences=_silence_runs(db, video.id),
            scene_times=_scene_times(db, video.id),
            max_removed_ratio=settings.pacing_max_removed_ratio,
        )
        if decision is not None:
            plan["pacing"] = decision.to_dict()

    after = (
        effective.key,
        clip.start_seconds,
        clip.end_seconds,
        plan.get("aspect_ratio"),
        bool(plan.get("captions")),
        bool(plan.get("zoom")),
        bool(plan.get("audio_normalization")),
        "pacing" in plan,
        "zoom_pulses" in plan,
        "audio" in plan,
    )
    if after == before:
        return clip, [], False

    clip.editing_profile = effective.key
    clip.editing_plan = plan
    clip.status = ClipStatus.PENDING
    clip.error = None
    db.commit()
    db.refresh(clip)
    feedback_service.record_feedback(
        db,
        kind=FeedbackKind.EDITED,
        project_id=video.project_id,
        video_id=video.id,
        clip_id=clip.id,
    )
    db.refresh(clip)
    return clip, list(suggestion.matched), True


def _regenerate_captions(db: Session, clip: Clip, effective: EditingProfile, plan: dict) -> None:
    """(Re)build caption sidecar files for a clip's range into ``plan`` (17.2/17.3).

    Shared by manual overrides and AI re-edit. With no cues in range the
    plan simply records captions off.
    """
    video = clip.video
    if video is None:
        return
    settings = get_settings()
    segments = _transcript_segments(db, video.id)
    cues = split_cues(
        cues_for_range(segments, start=clip.start_seconds, end=clip.end_seconds),
        max_words=settings.caption_max_words,
    )
    if not cues:
        plan["captions"] = False
        plan.pop("caption_cue_count", None)
        plan.pop("caption_emphasis", None)
        return
    emphases: dict[int, list[str]] = {}
    if settings.caption_emphasis_enabled:
        for index, cue in enumerate(cues):
            words = detect_emphasis(cue.text, limit=settings.caption_emphasis_limit)
            if words:
                emphases[index] = words
    write_caption_files(
        video.project_id,
        clip.id,
        srt=build_srt(cues),
        ass=build_ass(cues, style_for_profile(effective), emphases=emphases or None),
    )
    plan["captions"] = True
    plan["caption_cue_count"] = len(cues)
    if emphases:
        plan["caption_emphasis"] = {
            "style": style_for_profile(effective).name,
            "word_count": sum(len(words) for words in emphases.values()),
            "words": _unique_words(emphases),
        }
    else:
        plan.pop("caption_emphasis", None)


def _apply_overrides_to_plan(
    db: Session,
    clip: Clip,
    *,
    captions: bool | None,
    zoom: bool | None,
    pacing: bool | None,
    audio_normalization: bool | None,
    aspect_ratio: str | None,
) -> bool:
    """Regenerate overridden plan sections for the clip's current range (17.2).

    Builds an effective profile from the clip's profile plus the provided
    overrides, then rebuilds only those sections (framing, captions with
    rewritten sidecar files, zoom pulses, pacing, audio). Untouched
    sections — trim, hook, and any non-overridden treatment — are
    preserved exactly. Returns True when a provided field actually
    flipped the plan (no-op overrides report False and change nothing).
    """
    video = clip.video
    if video is None:
        return False
    settings = get_settings()
    try:
        base_profile = get_profile(clip.editing_profile)
    except UnknownProfileError:
        base_profile = get_profile(DEFAULT_PROFILE_KEY)
    changes: dict = {}
    if captions is not None:
        changes["captions"] = captions
    if zoom is not None:
        changes["zoom"] = zoom
    if audio_normalization is not None:
        changes["audio_normalization"] = audio_normalization
    if aspect_ratio is not None:
        changes["aspect_ratio"] = aspect_ratio
    effective = replace(base_profile, **changes)

    plan = dict(clip.editing_plan or {})
    before = {
        "aspect_ratio": plan.get("aspect_ratio"),
        "captions": bool(plan.get("captions")),
        "zoom": bool(plan.get("zoom")),
        "audio_normalization": bool(plan.get("audio_normalization")),
        "pacing": "pacing" in plan,
        "zoom_pulses": "zoom_pulses" in plan,
    }
    start, end = clip.start_seconds, clip.end_seconds
    if aspect_ratio is not None:
        plan["aspect_ratio"] = effective.aspect_ratio
    if zoom is not None:
        plan["zoom"] = effective.zoom
    if audio_normalization is not None:
        plan["audio_normalization"] = effective.audio_normalization

    framing_obj = None
    if aspect_ratio is not None:
        framing_obj = _framing_for_clip(effective, video, settings, start=start, end=end)
        if framing_obj is not None:
            plan["framing"] = framing_obj.to_dict()
        else:
            plan.pop("framing", None)

    if audio_normalization is not None:
        audio = audio_processing(
            effective,
            loudness_target_lufs=settings.audio_loudness_target_lufs,
            true_peak_db=settings.audio_true_peak_db,
            loudness_range=settings.audio_loudness_range,
            gate_threshold_db=settings.audio_gate_threshold_db,
        )
        if audio is not None:
            plan["audio"] = audio.to_dict()
        else:
            plan.pop("audio", None)

    if captions is not None:
        if captions and settings.captions_enabled:
            _regenerate_captions(db, clip, effective, plan)
        else:
            plan["captions"] = False
            plan.pop("caption_cue_count", None)
            plan.pop("caption_emphasis", None)
            _unlink_captions(clip)

    if zoom is not None:
        if zoom:
            pulses = _zoom_for_clip(
                effective,
                video,
                framing_obj,
                settings,
                start=start,
                end=end,
                emphasis_times=_emphasis_times(db, video.id),
            )
            if pulses is not None:
                plan["zoom_pulses"] = pulses.to_dict()
            else:
                plan.pop("zoom_pulses", None)
        else:
            plan.pop("zoom_pulses", None)

    if pacing is not None:
        if pacing:
            plan_start, plan_end = clamp_duration(effective, start, end)
            decision = pacing_plan(
                effective,
                start_seconds=plan_start,
                end_seconds=plan_end,
                segments=_transcript_segments(db, video.id),
                silences=_silence_runs(db, video.id),
                scene_times=_scene_times(db, video.id),
                max_removed_ratio=settings.pacing_max_removed_ratio,
            )
            plan["pacing"] = decision.to_dict()
        else:
            plan.pop("pacing", None)

    clip.editing_plan = plan
    flipped = False
    if aspect_ratio is not None:
        flipped = flipped or plan.get("aspect_ratio") != before["aspect_ratio"]
    if captions is not None:
        flipped = flipped or bool(plan.get("captions")) != before["captions"]
    if zoom is not None:
        flipped = flipped or bool(plan.get("zoom")) != before["zoom"]
        flipped = flipped or ("zoom_pulses" in plan) != before["zoom_pulses"]
    if audio_normalization is not None:
        flipped = flipped or bool(plan.get("audio_normalization")) != before["audio_normalization"]
    if pacing is not None:
        flipped = flipped or ("pacing" in plan) != before["pacing"]
    return flipped


def _clamp_range(
    clip: Clip, start_seconds: float | None, end_seconds: float | None
) -> tuple[float, float]:
    """Validate and clamp a requested timeline range for a clip (17.1)."""
    video = clip.video
    duration = video.duration_seconds if video is not None else None
    new_start = clip.start_seconds if start_seconds is None else float(start_seconds)
    new_end = clip.end_seconds if end_seconds is None else float(end_seconds)
    new_start = max(new_start, 0.0)
    new_end = max(new_end, 0.0)
    if duration:
        new_start = min(new_start, duration)
        new_end = min(new_end, duration)
    try:
        profile = get_profile(clip.editing_profile)
    except UnknownProfileError:
        profile = None
    if (
        profile is not None
        and profile.max_duration_seconds is not None
        and new_end - new_start > profile.max_duration_seconds
    ):
        new_end = new_start + profile.max_duration_seconds
        if duration:
            new_end = min(new_end, duration)
    new_start = round(new_start, 3)
    new_end = round(new_end, 3)
    if new_end <= new_start:
        raise ValueError("Clip end must be after its start")
    return new_start, new_end


def _apply_range_to_plan(clip: Clip, start_seconds: float, end_seconds: float) -> None:
    """Refresh a clip's editing plan after a timeline range edit (17.1).

    Time-derived sections computed for the old range (zoom pulses, pacing,
    hook, trim, caption emphasis/cues) are dropped; framing is recomputed
    for the new range. Full re-planning under manual overrides is 17.2.
    """
    plan = dict(clip.editing_plan or {})
    plan["start"] = round(start_seconds, 3)
    plan["end"] = round(end_seconds, 3)
    for key in ("zoom_pulses", "pacing", "hook", "trim", "caption_emphasis", "caption_cue_count"):
        plan.pop(key, None)
    plan["captions"] = False
    try:
        profile = get_profile(clip.editing_profile)
    except UnknownProfileError:
        profile = None
    if profile is not None and clip.video is not None:
        framing = _framing_for_clip(
            profile, clip.video, get_settings(), start=start_seconds, end=end_seconds
        )
        if framing is not None:
            plan["framing"] = framing.to_dict()
        else:
            plan.pop("framing", None)
    clip.editing_plan = plan
    _unlink_captions(clip)


def delete_clip(db: Session, clip_id: int) -> bool:
    """Delete a clip row and unlink its rendered file."""
    clip = get_clip(db, clip_id)
    if clip is None:
        return False
    _unlink_file(clip)
    _unlink_captions(clip)
    export_service.delete_exports_for_clip(db, clip_id)
    db.delete(clip)
    db.commit()
    return True


def clip_output_path(project_id: str, clip_id: int) -> Path:
    """Absolute path of a clip's rendered MP4."""
    return ensure_subdir(project_id, "clips/generated") / f"{clip_id}.mp4"


def caption_path(project_id: str, clip_id: int, fmt: str) -> Path:
    """Absolute path of a clip's sidecar caption file (``srt`` or ``ass``)."""
    return ensure_subdir(project_id, "clips/captions") / f"{clip_id}.{fmt}"


def relative_caption_path(clip_id: int, fmt: str) -> str:
    """Workspace-relative caption path stored on the editing plan's convention."""
    return f"clips/captions/{clip_id}.{fmt}"


def write_caption_files(project_id: str, clip_id: int, *, srt: str, ass: str) -> None:
    """Write a clip's SRT and ASS caption tracks."""
    caption_path(project_id, clip_id, "srt").write_text(srt, encoding="utf-8")
    caption_path(project_id, clip_id, "ass").write_text(ass, encoding="utf-8")


def delete_files_for_video(db: Session, video_id: int) -> None:
    """Best-effort removal of a video's rendered clip, caption and export files."""
    for clip in list_video_clips(db, video_id):
        _unlink_file(clip)
        _unlink_captions(clip)
    export_service.delete_exports_for_video(db, video_id)


def relative_clip_path(clip_id: int) -> str:
    """Workspace-relative path stored on the clip row."""
    return f"clips/generated/{clip_id}.mp4"


def _unlink_file(clip: Clip) -> None:
    if not clip.file_path:
        return
    try:
        path = asset_path(clip.video.project_id, clip.file_path)
    except WorkspaceError:
        return
    if path is not None and path.is_file():
        path.unlink()


def _unlink_captions(clip: Clip) -> None:
    for fmt in CAPTION_FORMATS:
        try:
            path = asset_path(clip.video.project_id, relative_caption_path(clip.id, fmt))
        except WorkspaceError:
            continue
        if path is not None and path.is_file():
            path.unlink()
