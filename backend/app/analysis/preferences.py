"""Preference model (roadmap 15.2): patterns distilled from feedback history.

Pure functions over resolved samples — the service layer joins feedback
events to their candidate/clip rows, this module only computes. Patterns
are reported only once there are at least ``MIN_POSITIVE_SAMPLES`` positive
samples (accepted candidates + exported clips); below that the profile is
honest about having too little signal instead of guessing.

Output shape (also the API schema): per-kind counts always; duration
median and typical (p25-p75) range, top categories, top editing profiles,
accepted-vs-rejected audio averages, and captions/zoom shares among
exported clips when enough data exists; plus a confidence score that
ramps with the number of resolved samples.
"""

from __future__ import annotations

import statistics
from collections import Counter
from dataclasses import dataclass

MIN_POSITIVE_SAMPLES = 3
CONFIDENCE_FULL_SAMPLES = 20
TOP_N = 5


@dataclass(frozen=True)
class CandidateSample:
    """One accepted/rejected candidate, resolved from its feedback event."""

    duration_seconds: float
    category: str | None
    audio_score: float


@dataclass(frozen=True)
class ClipSample:
    """One exported/edited clip, resolved from its feedback event."""

    duration_seconds: float
    profile: str
    captions: bool
    zoom: bool


def build_preference_profile(
    *,
    accepted: list[CandidateSample],
    rejected: list[CandidateSample],
    exported_clips: list[ClipSample],
    edited_clips: list[ClipSample],
    counts: dict[str, int],
) -> dict:
    """Compute the preference profile dict (schema-shaped) from samples."""
    positive_durations = [sample.duration_seconds for sample in accepted] + [
        clip.duration_seconds for clip in exported_clips
    ]
    resolved = len(accepted) + len(rejected) + len(exported_clips) + len(edited_clips)
    enough_data = len(positive_durations) >= MIN_POSITIVE_SAMPLES

    profile: dict = {
        "accepted": counts.get("accepted", 0),
        "rejected": counts.get("rejected", 0),
        "edited": counts.get("edited", 0),
        "exported": counts.get("exported", 0),
        "total": counts.get("total", 0),
        "enough_data": enough_data,
        "confidence": round(min(resolved / CONFIDENCE_FULL_SAMPLES, 1.0), 4),
        "median_duration_seconds": None,
        "duration_range_seconds": None,
        "preferred_categories": [],
        "preferred_profiles": [],
        "accepted_audio_score": None,
        "rejected_audio_score": None,
        "captions_share": None,
        "zoom_share": None,
    }
    if not enough_data:
        return profile

    ordered = sorted(positive_durations)
    profile["median_duration_seconds"] = round(statistics.median(ordered), 3)
    profile["duration_range_seconds"] = [
        round(_percentile(ordered, 0.25), 3),
        round(_percentile(ordered, 0.75), 3),
    ]
    profile["preferred_categories"] = _top_shares(
        [sample.category for sample in accepted if sample.category],
        key_name="category",
    )
    profile["preferred_profiles"] = _top_shares(
        [clip.profile for clip in exported_clips + edited_clips if clip.profile],
        key_name="profile",
    )
    if accepted:
        profile["accepted_audio_score"] = round(
            statistics.fmean(sample.audio_score for sample in accepted), 4
        )
    if rejected:
        profile["rejected_audio_score"] = round(
            statistics.fmean(sample.audio_score for sample in rejected), 4
        )
    if exported_clips:
        total = len(exported_clips)
        profile["captions_share"] = round(
            sum(1 for clip in exported_clips if clip.captions) / total, 4
        )
        profile["zoom_share"] = round(sum(1 for clip in exported_clips if clip.zoom) / total, 4)
    return profile


def _percentile(ordered: list[float], quantile: float) -> float:
    """Nearest-rank percentile of an already-sorted list."""
    index = max(round(quantile * (len(ordered) - 1)), 0)
    return ordered[index]


def _top_shares(values: list[str], *, key_name: str) -> list[dict]:
    """Most frequent values with counts and shares, ties broken by name."""
    if not values:
        return []
    counts = Counter(values)
    ranked = sorted(counts.items(), key=lambda item: (-item[1], item[0]))[:TOP_N]
    return [
        {key_name: value, "count": count, "share": round(count / len(values), 4)}
        for value, count in ranked
    ]
