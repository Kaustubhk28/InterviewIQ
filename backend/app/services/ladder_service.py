"""
Confidence ladder service (Stage 5, Evening 1).

Rungs are earned, not assumed: typing → voice requires every story at
Solid or better on content; voice → camera is an explicit user choice
(steadiness auto-checks arrive with the Evening 3 delivery metrics).
Stepping back down is always allowed, without penalty.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

RUNGS = ("typing", "voice", "camera")
ANSWER_MODES = ("text", "voice", "video")

LADDER_CRITERIA: tuple[dict[str, str], ...] = (
    {
        "rung": "typing",
        "changes": "Text answers, as in Phase 2. Focus is content: story structure and correct numbers.",
        "advance_when": "Every story is rated Solid or better on content.",
    },
    {
        "rung": "voice",
        "changes": "Spoken answers, transcribed and scored. Delivery metrics join the feedback: pace and filler words.",
        "advance_when": "You choose to advance, with steady voice scores across three sessions.",
    },
    {
        "rung": "camera",
        "changes": "Video answers with the full session feel of a real interview. Delivery tracking continues over weeks.",
        "advance_when": "Top rung — the goal is a record of improvement, not a finish line.",
    },
)

ALLOWED_MODES: dict[str, tuple[str, ...]] = {
    "typing": ("text",),
    "voice": ("text", "voice"),
    "camera": ("text", "voice", "video"),
}


class LadderError(ValueError):
    """Raised when a ladder move is not allowed."""


def allowed_modes(rung: str) -> tuple[str, ...]:
    """Answer modes unlocked at a rung; lower rungs always stay available."""
    return ALLOWED_MODES.get(rung, ("text",))


def ladder_criteria(current_rung: str) -> list[dict[str, Any]]:
    """Static rung criteria with unlocked flags, shown openly in the interface."""
    current_index = RUNGS.index(current_rung) if current_rung in RUNGS else 0
    return [
        {
            "rung": entry["rung"],
            "changes": entry["changes"],
            "advance_when": entry["advance_when"],
            "unlocked": index <= current_index,
        }
        for index, entry in enumerate(LADDER_CRITERIA)
    ]


async def advance_ladder(
    db: AsyncSession,
    user: Any,
    target_rung: str,
    confirm: bool = False,
) -> Any:
    """Move a user to target_rung, enforcing earned progression.

    Stepping down (or staying) is always allowed. Stepping up must go one
    rung at a time: typing → voice needs all stories at Solid+; voice →
    camera needs an explicit confirm choice.
    """
    from app.services.story_service import RATING_RANK, _load_story_history

    if target_rung not in RUNGS:
        raise LadderError(f"Unknown rung {target_rung!r}. Choose from: {', '.join(RUNGS)}.")
    if target_rung == user.current_rung:
        return user

    current_index = RUNGS.index(user.current_rung)
    target_index = RUNGS.index(target_rung)
    if target_index < current_index:
        user.current_rung = target_rung
        user.rung_advanced_at = datetime.now(tz=timezone.utc)  # noqa: UP017 — datetime.UTC missing in this runtime
        return user
    if target_index != current_index + 1:
        raise LadderError("Advance one rung at a time — stepping back down is always allowed.")

    if target_rung == "voice":
        history = await _load_story_history(db, user.id)
        if not history:
            raise LadderError("Practice a story first — the voice rung needs content to build on.")
        weak = [e for e in history if RATING_RANK.get(e["effective_rating"], 0) < RATING_RANK["Solid"]]
        if weak:
            titles = ", ".join(e["title"] for e in weak[:3])
            raise LadderError(f"{len(weak)} stor{'y' if len(weak) == 1 else 'ies'} still below Solid: {titles}.")
    if target_rung == "camera" and not confirm:
        raise LadderError("The camera rung is your choice — confirm=true to step up.")

    user.current_rung = target_rung
    user.rung_advanced_at = datetime.now(tz=timezone.utc)  # noqa: UP017 — datetime.UTC missing in this runtime
    return user
