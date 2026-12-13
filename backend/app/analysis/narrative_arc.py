"""Long-context understanding (roadmap 16.2): whole-video context per window.

Windows are judged with more than their own 30 seconds: where the window
sits in the whole video, what the transcript is about overall (top
topics), and what was said immediately before/after it. Setup -> build-up
-> conflict -> payoff relationships only become visible with this context;
without it a payoff can be clipped without its setup, or an opening hook
mistaken for a standalone moment. All signals are deterministic and
computed offline from data the pipeline already has.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import replace

from app.analysis.windowing import SemanticWindow

DEFAULT_TOPICS = 8
SNIPPET_CHARS = 300

_STOPWORDS = frozenset(
    [
        "the",
        "a",
        "an",
        "and",
        "or",
        "but",
        "if",
        "then",
        "else",
        "of",
        "at",
        "by",
        "for",
        "with",
        "about",
        "into",
        "through",
        "after",
        "over",
        "between",
        "out",
        "against",
        "during",
        "without",
        "before",
        "under",
        "around",
        "among",
        "is",
        "am",
        "are",
        "was",
        "were",
        "be",
        "been",
        "being",
        "have",
        "has",
        "had",
        "do",
        "does",
        "did",
        "will",
        "would",
        "could",
        "should",
        "may",
        "might",
        "must",
        "shall",
        "can",
        "i",
        "you",
        "he",
        "she",
        "it",
        "we",
        "they",
        "me",
        "him",
        "her",
        "us",
        "them",
        "my",
        "your",
        "his",
        "its",
        "our",
        "their",
        "this",
        "that",
        "these",
        "those",
        "there",
        "here",
        "when",
        "where",
        "which",
        "who",
        "whom",
        "what",
        "why",
        "how",
        "all",
        "any",
        "both",
        "each",
        "few",
        "more",
        "most",
        "other",
        "some",
        "such",
        "no",
        "nor",
        "not",
        "only",
        "own",
        "same",
        "so",
        "than",
        "too",
        "very",
        "just",
        "as",
        "in",
        "on",
        "to",
        "from",
        "up",
        "down",
        "off",
        "again",
        "further",
        "once",
        "now",
        "because",
        "while",
        "until",
        "per",
        "really",
        "like",
        "well",
        "yeah",
        "right",
        "actually",
        "just",
        "going",
        "gonna",
        "wanna",
        "got",
        "get",
    ]
)

_WORD_RE = re.compile(r"[a-z][a-z0-9']+")


def video_topics(
    segments: list[tuple[float, float, str]], *, limit: int = DEFAULT_TOPICS
) -> list[str]:
    """Top content words across the whole transcript, frequency-ranked.

    Ties break alphabetically so the digest is deterministic. This is a
    deliberately crude topic sketch — enough for the judge to know what
    the video is about; 16.3's narrative units build on the same segments.
    """
    counts: Counter[str] = Counter()
    for _start, _end, text in segments:
        for word in _WORD_RE.findall(text.lower()):
            word = word.strip("'")
            if len(word) >= 3 and word not in _STOPWORDS:
                counts[word] += 1
    ranked = sorted(counts.items(), key=lambda item: (-item[1], item[0]))
    return [word for word, _count in ranked[:limit]]


def enrich_windows(
    windows: list[SemanticWindow],
    *,
    duration_seconds: float,
    segments: list[tuple[float, float, str]],
) -> list[SemanticWindow]:
    """Attach whole-video context (position, topics, neighbours) to windows."""
    topics = video_topics(segments)
    enriched: list[SemanticWindow] = []
    for index, window in enumerate(windows):
        before = windows[index - 1].transcript if index > 0 else ""
        after = windows[index + 1].transcript if index + 1 < len(windows) else ""
        position = (
            round(100 * window.start_seconds / duration_seconds) if duration_seconds > 0 else 0
        )
        enriched.append(
            replace(
                window,
                context_before=_snippet(before, tail=True),
                context_after=_snippet(after, tail=False),
                video_topics=tuple(topics),
                position_percent=position,
            )
        )
    return enriched


def _snippet(text: str, *, tail: bool) -> str:
    """One-line excerpt: the end of the previous window / start of the next."""
    flat = " ".join(text.split())
    if len(flat) <= SNIPPET_CHARS:
        return flat
    excerpt = flat[-SNIPPET_CHARS:] if tail else flat[:SNIPPET_CHARS]
    return f"...{excerpt}" if tail else f"{excerpt}..."
