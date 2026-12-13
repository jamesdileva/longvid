"""Narrative detection (roadmap 16.3): units with a complete story arc.

Roles are classified deterministically from signals the pipeline already
has — reveal/payoff wording in the transcript, audio-spike events for
reactions, and setup wording early in the video — following the same
lexicon pattern as content profiles (Phase 13). Roles are then grouped
into narrative units: a setup opens a unit, neutral windows build it up,
reactions attach to it, and a payoff closes it. Only a unit containing
both setup and payoff is *complete*; candidates inside complete units
are extended to the unit's bounds so clips carry their full story.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.analysis.windowing import SemanticWindow

ROLE_SETUP = "setup"
ROLE_PAYOFF = "payoff"
ROLE_REACTION = "reaction"
ROLE_NEUTRAL = "neutral"

_PAYOFF_MARKERS = (
    "finally",
    "turns out",
    "it turns out",
    "the answer is",
    "in the end",
    "at last",
    "and the result",
    "revealed",
    "surprise",
    "payoff",
)

_SETUP_MARKERS = (
    "today",
    "let's",
    "let us",
    "what if",
    "how to",
    "in this video",
    "we're going to",
    "we are going to",
    "first we",
)


@dataclass(frozen=True)
class NarrativeUnit:
    """A run of windows forming (part of) one narrative arc."""

    start_seconds: float
    end_seconds: float
    roles: tuple[str, ...]

    @property
    def complete(self) -> bool:
        """True when the unit holds both a setup and a payoff."""
        return ROLE_SETUP in self.roles and ROLE_PAYOFF in self.roles

    @property
    def has_reaction(self) -> bool:
        return ROLE_REACTION in self.roles


def classify_window_narrative(window: SemanticWindow) -> str:
    """Classify one window's narrative role: setup / payoff / reaction / neutral.

    Priority is payoff > reaction > setup: a reveal that also spikes the
    audio is a payoff first; an audio spike with no reveal language is a
    reaction; setup language only counts in the first half of the video.
    """
    text = window.transcript.lower()
    if any(marker in text for marker in _PAYOFF_MARKERS):
        return ROLE_PAYOFF
    if any(event.type == "audio_spike" for event in window.events):
        return ROLE_REACTION
    early = window.position_percent is None or window.position_percent < 50
    if early and any(marker in text for marker in _SETUP_MARKERS):
        return ROLE_SETUP
    return ROLE_NEUTRAL


def detect_narrative_units(windows: list[SemanticWindow]) -> list[NarrativeUnit]:
    """Group windows into narrative units in timeline order.

    A setup opens a unit; neutral and reaction windows attach to the open
    unit; a payoff closes it. Payoffs and reactions with no open unit form
    standalone (incomplete) units so their windows still map to something.
    A unit left open at the end is incomplete (no payoff found).
    """
    units: list[NarrativeUnit] = []
    open_roles: list[str] = []
    open_start: float | None = None

    def close(end_seconds: float) -> None:
        nonlocal open_roles, open_start
        if open_start is not None:
            units.append(
                NarrativeUnit(
                    start_seconds=open_start,
                    end_seconds=end_seconds,
                    roles=tuple(open_roles),
                )
            )
        open_roles = []
        open_start = None

    for window in windows:
        role = window.narrative_role or classify_window_narrative(window)
        if role == ROLE_PAYOFF:
            if open_start is None:
                units.append(NarrativeUnit(window.start_seconds, window.end_seconds, (role,)))
            else:
                open_roles.append(role)
                close(window.end_seconds)
        elif role == ROLE_SETUP and open_start is None:
            open_start = window.start_seconds
            open_roles = [role]
        elif open_start is not None:
            open_roles.append(role)
        else:
            units.append(NarrativeUnit(window.start_seconds, window.end_seconds, (role,)))

    if open_start is not None:
        close(windows[-1].end_seconds)
    return units


def unit_containing(units: list[NarrativeUnit], at_seconds: float) -> NarrativeUnit | None:
    """The narrative unit covering a timestamp, if any."""
    for unit in units:
        if unit.start_seconds <= at_seconds < unit.end_seconds:
            return unit
    return None


def extend_to_narrative_unit(
    start_seconds: float,
    end_seconds: float,
    unit: NarrativeUnit | None,
    *,
    max_seconds: float,
) -> tuple[float, float, bool]:
    """Widen a candidate range to its complete narrative unit, when sane.

    Returns (start, end, extended). Incomplete units and units that would
    exceed ``max_seconds`` leave the range untouched — stretching a clip
    across an unresolved arc would make it worse, not more complete.
    """
    if unit is None or not unit.complete:
        return start_seconds, end_seconds, False
    new_start = min(start_seconds, unit.start_seconds)
    new_end = max(end_seconds, unit.end_seconds)
    if new_end - new_start > max_seconds:
        return start_seconds, end_seconds, False
    return new_start, new_end, True
