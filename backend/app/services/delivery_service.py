"""
Delivery metrics (Stage 5, Evening 3).

Speaking pace and filler words are heuristics, not grades — they are shown
as trends across attempts, never as one-off judgments. Word-form numbers
and legitimate uses ("I like this") can miscount; the flag-free trend view
absorbs that noise over time.
"""

from __future__ import annotations

import re

FILLER_PHRASES: tuple[str, ...] = (
    "um",
    "uh",
    "er",
    "ah",
    "hmm",
    "like",
    "you know",
    "i mean",
    "kind of",
    "sort of",
    "actually",
    "basically",
)

_WORD_RE = re.compile(r"[a-z0-9']+")


def count_fillers(text: str) -> dict[str, int]:
    """Count filler phrases in text, case-insensitive, on word boundaries."""
    lowered = f" {text.lower()} "
    counts: dict[str, int] = {}
    for phrase in FILLER_PHRASES:
        pattern = r"(?<![a-z0-9'])" + re.escape(phrase) + r"(?![a-z0-9'])"
        found = len(re.findall(pattern, lowered))
        if found:
            counts[phrase] = found
    return counts


def compute_delivery_metrics(text: str, duration_seconds: float | None) -> dict[str, object]:
    """Pace and fillers for one transcript.

    wpm is None when no speaking duration is known (e.g. typed answers or a
    transcript delivered in a single frame).
    """
    words = len(_WORD_RE.findall((text or "").lower()))
    fillers = count_fillers(text or "")
    wpm: float | None = None
    if duration_seconds and duration_seconds > 0:
        wpm = round(words / (duration_seconds / 60), 1)
    return {
        "wpm": wpm,
        "filler_count": sum(fillers.values()),
        "fillers": fillers,
        "word_count": words,
    }
