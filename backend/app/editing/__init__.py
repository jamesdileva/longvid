"""Editing engine: reusable editing profiles and deterministic editing plans.

A profile (implementation-guide §16) is a named bundle of editing settings
(Clean / YouTube / Shorts / TikTok). The engine turns a profile + a clip range
into a deterministic editing plan (§21) that later render stages execute, and
trims the range to natural sentence/silence boundaries first (roadmap 10.2).
"""

from app.editing.audio import AudioProcessing, audio_processing
from app.editing.captions import (
    CaptionCue,
    CaptionStyle,
    build_ass,
    build_srt,
    cues_for_range,
    split_cues,
    style_for_profile,
)
from app.editing.exports import (
    DEFAULT_EXPORT_PRESET_KEY,
    EXPORT_PRESETS,
    ExportPreset,
    UnknownExportPresetError,
    get_export_preset,
    list_export_presets,
)
from app.editing.framing import ASPECT_TARGETS, Framing, framing_plan
from app.editing.hooks import HookPlan, select_hook
from app.editing.pacing import PACING_STYLES, PacingDecision, pacing_plan
from app.editing.plan import build_editing_plan, clamp_duration
from app.editing.profiles import (
    DEFAULT_PROFILE_KEY,
    PROFILES,
    SUPPORTED_ASPECT_RATIOS,
    EditingProfile,
    UnknownProfileError,
    get_profile,
    list_profiles,
)
from app.editing.reedit import ReeditSuggestion, parse_reedit_request
from app.editing.reframing import DynamicFraming, dynamic_framing
from app.editing.trimming import TrimResult, trim_clip_range
from app.editing.zoom import ZoomPlan, ZoomPulse, zoom_plan

__all__ = [
    "ASPECT_TARGETS",
    "DEFAULT_EXPORT_PRESET_KEY",
    "DEFAULT_PROFILE_KEY",
    "EXPORT_PRESETS",
    "PACING_STYLES",
    "PROFILES",
    "SUPPORTED_ASPECT_RATIOS",
    "AudioProcessing",
    "CaptionCue",
    "CaptionStyle",
    "DynamicFraming",
    "EditingProfile",
    "ExportPreset",
    "Framing",
    "HookPlan",
    "PacingDecision",
    "ReeditSuggestion",
    "TrimResult",
    "UnknownExportPresetError",
    "UnknownProfileError",
    "ZoomPlan",
    "ZoomPulse",
    "audio_processing",
    "build_ass",
    "build_editing_plan",
    "build_srt",
    "clamp_duration",
    "cues_for_range",
    "dynamic_framing",
    "framing_plan",
    "get_export_preset",
    "get_profile",
    "list_export_presets",
    "list_profiles",
    "pacing_plan",
    "parse_reedit_request",
    "select_hook",
    "split_cues",
    "style_for_profile",
    "trim_clip_range",
    "zoom_plan",
]
