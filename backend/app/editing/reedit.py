"""AI re-edit intent parsing (roadmap 17.3).

Deterministic-first, like the rest of the editing engine: a free-text
request ("make it faster", "remove the dead space", "more TikTok-style")
is parsed into a structured suggestion of profile/override/range changes
by phrase matching. The multi-modal LLM judges *what* is worth clipping;
re-edit intent is a small, closed vocabulary — parsing it locally keeps
the feature offline, deterministic, and testable. An LLM-based parser can
later sit behind the same suggestion shape.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class ReeditSuggestion:
    """Structured changes parsed from one re-edit request."""

    profile_key: str | None = None
    aspect_ratio: str | None = None
    captions: bool | None = None
    zoom: bool | None = None
    pacing_style: str | None = None
    audio_normalization: bool | None = None
    trim_start: bool = False
    trim_end: bool = False
    matched: tuple[str, ...] = field(default_factory=tuple)

    @property
    def has_intent(self) -> bool:
        return bool(self.matched)


def _any(text: str, phrases: tuple[str, ...]) -> bool:
    return any(phrase in text for phrase in phrases)


def parse_reedit_request(request: str) -> ReeditSuggestion:
    """Parse a free-text re-edit request into structured changes.

    Matching is substring-based on the lowercased request, most specific
    phrases first (e.g. "youtube shorts" before "shorts", caption-off
    before caption-on). Unrecognized text yields an empty suggestion.
    """
    text = " ".join(request.lower().split())
    matched: list[str] = []

    profile_key: str | None = None
    if _any(text, ("tik tok", "tiktok")):
        profile_key = "tiktok"
        matched.append("TikTok profile")
    elif _any(text, ("youtube shorts", "shorts", "short-form")):
        profile_key = "shorts"
        matched.append("Shorts profile")
    elif "youtube" in text:
        profile_key = "youtube"
        matched.append("YouTube profile")

    aspect_ratio: str | None = None
    if _any(text, ("vertical", "9:16", "portrait", "phone")):
        aspect_ratio = "9:16"
        matched.append("9:16 crop")
    elif _any(text, ("square", "1:1")):
        aspect_ratio = "1:1"
        matched.append("1:1 crop")
    elif _any(text, ("landscape", "16:9", "widescreen")):
        aspect_ratio = "16:9"
        matched.append("16:9 crop")

    pacing_style: str | None = None
    if _any(text, ("faster", "punchier", "snappier", "more energy", "speed up", "energetic")):
        pacing_style = "punchy"
        matched.append("faster pacing")
    elif _any(
        text, ("dead space", "dead air", "remove the silence", "cut the silence", "less silence")
    ):
        pacing_style = "standard"
        matched.append("remove dead air")
    elif _any(text, ("slower", "calmer", "calm down", "chill")):
        pacing_style = "relaxed"
        matched.append("calmer pacing")

    captions: bool | None = None
    if _any(text, ("no captions", "without captions", "remove captions", "captions off")):
        captions = False
        matched.append("captions off")
    elif _any(text, ("caption", "subtitle")):
        captions = True
        matched.append("captions on")

    zoom: bool | None = None
    if _any(text, ("no zoom", "remove zoom", "zoom off")):
        zoom = False
        matched.append("zoom off")
    elif _any(text, ("more zoom", "add zoom", "zoom in", "with zoom")):
        zoom = True
        matched.append("zoom on")

    audio_normalization: bool | None = None
    if _any(text, ("no audio normalization", "raw audio")):
        audio_normalization = False
        matched.append("audio normalization off")
    elif _any(
        text,
        ("normalize audio", "audio normalization", "louder", "fix the audio", "balance the audio"),
    ):
        audio_normalization = True
        matched.append("audio normalization on")

    trim_start = _any(
        text,
        (
            "shorten the setup",
            "cut the setup",
            "skip the intro",
            "shorten the intro",
            "trim the start",
            "shorten the beginning",
            "cut the beginning",
        ),
    )
    if trim_start:
        matched.append("shorten start")
    trim_end = _any(
        text,
        ("shorten the ending", "cut the ending", "trim the end", "shorten the end"),
    )
    if trim_end:
        matched.append("shorten end")

    return ReeditSuggestion(
        profile_key=profile_key,
        aspect_ratio=aspect_ratio,
        captions=captions,
        zoom=zoom,
        pacing_style=pacing_style,
        audio_normalization=audio_normalization,
        trim_start=trim_start,
        trim_end=trim_end,
        matched=tuple(matched),
    )
