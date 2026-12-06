"""
Story bank service — validation and mapping for Stage 2 seed imports.

The JSON seed files (backend/seed_data/*.json) are the source of truth for
canonical facts and story content. Validation lives here so the CLI importer
and any future API endpoints share one contract.
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path
from typing import TYPE_CHECKING, Any

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

if TYPE_CHECKING:
    from app.models.story import StoryAttempt

BACKEND_ROOT = Path(__file__).resolve().parents[2]
DRAFT2_SEED_FILE = BACKEND_ROOT / "seed_data" / "draft2_story_bank.json"

# Rank order for weak-spot sorting: lower is weaker.
RATING_RANK = {"Shaky": 0, "Solid": 1, "Nailed it": 2}

ALLOWED_COMPETENCIES = frozenset(
    {
        "Ambiguity",
        "Impact",
        "Execution & Delivering Results",
        "Scope & Influence",
        "Communication",
    }
)
ALLOWED_RATINGS = ("Shaky", "Solid", "Nailed it")


class StoryBankError(ValueError):
    """Raised when a story bank seed file fails validation."""


def load_story_bank(path: str | Path) -> dict[str, Any]:
    """Read a seed file from disk and return the validated payload."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        raise StoryBankError(f"Cannot read story bank file {path}: {e}") from e
    return validate_story_bank(data)


def validate_story_bank(data: dict[str, Any]) -> dict[str, Any]:
    """Validate the parsed seed payload; return it unchanged when valid."""
    if not isinstance(data, dict):
        raise StoryBankError("Story bank root must be a JSON object")
    if not isinstance(data.get("version"), str) or not data["version"]:
        raise StoryBankError("Story bank needs a non-empty string 'version'")
    facts = data.get("canonical_facts")
    if not isinstance(facts, dict) or not facts:
        raise StoryBankError("Story bank needs a non-empty 'canonical_facts' object")
    for key, value in facts.items():
        if not isinstance(value, str) or not value.strip():
            raise StoryBankError(f"canonical_facts[{key!r}] must be a non-empty string")
    if set(data.get("ratings_scale", [])) != set(ALLOWED_RATINGS):
        raise StoryBankError(f"'ratings_scale' must be exactly {list(ALLOWED_RATINGS)}")
    stories = data.get("stories")
    if not isinstance(stories, list) or not stories:
        raise StoryBankError("Story bank needs a non-empty 'stories' list")

    seen_ids: set[str] = set()
    for i, entry in enumerate(stories):
        _validate_story_entry(entry, facts, seen_ids, i)

    return data


def _validate_story_entry(
    entry: dict[str, Any],
    facts: dict[str, Any],
    seen_ids: set[str],
    index: int,
) -> None:
    where = f"stories[{index}]"
    if not isinstance(entry, dict):
        raise StoryBankError(f"{where} must be an object")
    story_id = entry.get("id")
    if not isinstance(story_id, str) or not story_id.strip():
        raise StoryBankError(f"{where} needs a non-empty string 'id'")
    if story_id in seen_ids:
        raise StoryBankError(f"{where} duplicates id {story_id!r}")
    seen_ids.add(story_id)
    if not isinstance(entry.get("title"), str) or not entry["title"].strip():
        raise StoryBankError(f"{where} ({story_id}) needs a non-empty 'title'")
    competencies = entry.get("competencies")
    if not isinstance(competencies, list) or not (1 <= len(competencies) <= 2):
        raise StoryBankError(f"{where} ({story_id}) needs 1-2 'competencies'")
    for comp in competencies:
        if comp not in ALLOWED_COMPETENCIES:
            raise StoryBankError(f"{where} ({story_id}) has unknown competency {comp!r}")
    facts_used = entry.get("facts_used", [])
    if not isinstance(facts_used, list):
        raise StoryBankError(f"{where} ({story_id}) 'facts_used' must be a list")
    for key in facts_used:
        if key not in facts:
            raise StoryBankError(f"{where} ({story_id}) references unknown fact {key!r}")
    if entry.get("initial_rating") not in ALLOWED_RATINGS:
        raise StoryBankError(f"{where} ({story_id}) has invalid 'initial_rating'")
    full = entry.get("full_version")
    if not isinstance(full, str) or len(full.strip()) < 20:
        raise StoryBankError(f"{where} ({story_id}) needs a 'full_version' of 20+ chars")


def to_story_kwargs(entry: dict[str, Any], user_id: Any, source: str) -> dict[str, Any]:
    """Map one validated seed entry to Story ORM constructor kwargs."""
    return {
        "user_id": user_id,
        "title": entry["title"].strip(),
        "competencies": list(entry["competencies"]),
        "full_version": entry["full_version"].strip(),
        "facts_used": list(entry.get("facts_used", [])),
        "current_rating": entry["initial_rating"],
        "source": source,
    }


# =============================================================================
# Evening 3 — fact-consistency check on practice attempts
# =============================================================================

_NUMBER_RE = re.compile(r"\d+(?:,\d{3})*(?:\.\d+)?")


def extract_numbers(text: str) -> set[str]:
    """Return normalized number tokens found in text (commas stripped)."""
    return {_normalize_number(tok) for tok in _NUMBER_RE.findall(text or "")}


def _normalize_number(token: str) -> str:
    cleaned = token.replace(",", "")
    try:
        return str(float(cleaned))
    except ValueError:
        return cleaned


def check_fact_consistency(
    attempt_text: str,
    facts_used: list[str],
    canonical_facts: dict[str, str],
) -> list[str]:
    """Return the fact keys whose numbers are entirely absent from the attempt.

    A fact counts as consistent when at least one of its canonical numbers
    appears in the attempt text. An empty facts_used list is always consistent.
    Unknown fact keys raise StoryBankError — facts are validated at import,
    so an unknown key here means the seed file changed without a re-import.

    Known limitation: word-form numbers ("ten thousand") do not match digits.
    The flag is advisory, so a false positive costs a glance, not a verdict.
    """
    for key in facts_used:
        if key not in canonical_facts:
            raise StoryBankError(f"Unknown canonical fact {key!r}")
    attempt_numbers = extract_numbers(attempt_text)
    mismatched = []
    for key in facts_used:
        fact_numbers = extract_numbers(canonical_facts[key])
        if fact_numbers and fact_numbers.isdisjoint(attempt_numbers):
            mismatched.append(key)
    return mismatched


async def record_story_attempt(
    db: AsyncSession,
    story_id: Any,
    attempt_text: str,
    rating_after: str,
    canonical_facts: dict[str, str],
    session_id: Any | None = None,
    answer_id: Any | None = None,
    score: float | None = None,
    feedback: str | None = None,
    duration_seconds: float | None = None,
) -> StoryAttempt:
    """Persist a practice attempt with the consistency flag computed.

    The attempt text, score, feedback, delivery metrics, and any mismatched
    fact keys are kept in score_snapshot so later sessions can read the full
    history. The story's current_rating moves to rating_after; per-attempt
    history stays in story_attempts.
    """
    from app.models.story import Story, StoryAttempt
    from app.services.delivery_service import compute_delivery_metrics

    if rating_after not in ALLOWED_RATINGS:
        raise StoryBankError(f"Invalid rating_after {rating_after!r}")
    story = (await db.execute(select(Story).where(Story.id == story_id))).scalar_one_or_none()
    if story is None:
        raise StoryBankError(f"No story found with id {story_id!r}")

    mismatched = check_fact_consistency(attempt_text, story.facts_used, canonical_facts)
    delivery = compute_delivery_metrics(attempt_text, duration_seconds)
    attempt = StoryAttempt(
        story_id=story.id,
        session_id=session_id,
        answer_id=answer_id,
        rating_after=rating_after,
        score_snapshot={
            "attempt_text": (attempt_text or "")[:2000],
            "mismatched_facts": mismatched,
            "score": score,
            "feedback": (feedback or "")[:2000] if feedback else None,
            "wpm": delivery["wpm"],
            "filler_count": delivery["filler_count"],
            "fillers": delivery["fillers"],
        },
        consistency_flagged=bool(mismatched),
    )
    story.current_rating = rating_after
    db.add(attempt)
    await db.flush()
    return attempt


@lru_cache(maxsize=1)
def get_canonical_facts() -> dict[str, str]:
    """Canonical fact values from the Draft 2 seed file (server-side copy)."""
    return load_story_bank(DRAFT2_SEED_FILE)["canonical_facts"]


async def _load_story_history(db: AsyncSession, user_id: Any) -> list[dict[str, Any]]:
    """All user stories ranked weakest-first with attempt history attached."""
    from app.models.story import Story, StoryAttempt

    stories = (await db.execute(select(Story).where(Story.user_id == user_id).order_by(Story.title))).scalars().all()
    attempts = []
    if stories:
        attempts = (
            (
                await db.execute(
                    select(StoryAttempt)
                    .where(StoryAttempt.story_id.in_([s.id for s in stories]))
                    .order_by(StoryAttempt.created_at)
                )
            )
            .scalars()
            .all()
        )
    by_story: dict[Any, list[StoryAttempt]] = {s.id: [] for s in stories}
    for attempt in attempts:
        by_story.setdefault(attempt.story_id, []).append(attempt)

    ranked = []
    for story in stories:
        story_attempts = by_story.get(story.id, [])
        effective = story_attempts[-1].rating_after if story_attempts else story.current_rating
        ranked.append(
            {
                "story_id": story.id,
                "title": story.title,
                "competencies": list(story.competencies),
                "full_version": story.full_version,
                "effective_rating": effective,
                "attempts": len(story_attempts),
                "flags": sum(1 for a in story_attempts if a.consistency_flagged),
                "last_practiced_at": story_attempts[-1].created_at if story_attempts else None,
            }
        )
    ranked.sort(key=lambda s: (RATING_RANK.get(s["effective_rating"], 0), -s["flags"]))
    return ranked


async def get_weak_spots(db: AsyncSession, user_id: Any, story_limit: int = 5) -> dict[str, Any]:
    """Rank a user's weakest stories and competencies over full history.

    Story rank comes from the latest attempt rating (falling back to the
    story's current rating when never practiced); ties break toward more
    consistency flags. Competency rank averages the effective rank of every
    story carrying that competency.
    """
    ranked_stories = await _load_story_history(db, user_id)
    if not ranked_stories:
        return {"stories": [], "competencies": []}

    weak_stories = ranked_stories[: max(story_limit, 0)]

    comp_stats: dict[str, dict[str, Any]] = {}
    for entry in ranked_stories:
        for comp in entry["competencies"]:
            stats = comp_stats.setdefault(comp, {"stories": 0, "rank_total": 0, "flags": 0})
            stats["stories"] += 1
            stats["rank_total"] += RATING_RANK.get(entry["effective_rating"], 0)
            stats["flags"] += entry["flags"]
    competencies = [
        {
            "competency": comp,
            "stories": stats["stories"],
            "avg_rank": round(stats["rank_total"] / stats["stories"], 2),
            "flags": stats["flags"],
        }
        for comp, stats in comp_stats.items()
    ]
    competencies.sort(key=lambda c: (c["avg_rank"], -c["flags"]))

    return {"stories": weak_stories, "competencies": competencies}


# =============================================================================
# Evening 2 — adaptive tonight's set
# =============================================================================

STALE_AFTER = timedelta(days=7)

_GAP_STOPWORDS = frozenset(
    {
        "and",
        "for",
        "the",
        "with",
        "from",
        "into",
        "your",
        "you",
        "that",
        "this",
        "role",
        "skill",
        "skills",
        "knowledge",
        "experience",
        "ability",
        "strong",
    }
)


def _tokens(text: str) -> set[str]:
    return {t for t in re.findall(r"[a-z0-9]+", (text or "").lower()) if len(t) >= 2} - _GAP_STOPWORDS


def _story_gap_score(entry: dict[str, Any], gap_tokens: set[str]) -> int:
    if not gap_tokens:
        return 0
    story_tokens = _tokens(entry["title"]) | _tokens(entry.get("full_version", ""))
    return len(gap_tokens & story_tokens)


def _stale_days(entry: dict[str, Any], now: datetime) -> int | None:
    last = entry["last_practiced_at"]
    if last is None:
        return None
    if last.tzinfo is None:
        last = last.replace(tzinfo=timezone.utc)  # noqa: UP017 — datetime.UTC missing in this runtime
    return (now - last).days


async def build_tonights_set(
    db: AsyncSession,
    user_id: Any,
    jd_id: Any | None = None,
    set_size: int = 4,
) -> dict[str, Any]:
    """Build tonight's practice set: weakest stories, role gaps, one stale story.

    Each pick carries a one-line reason. Stories are never repeated within a
    set; when jd_id is given, gap picks name the skill and the role.
    """
    from app.models.job_description import JobDescription
    from app.models.skill_gap import SkillGap

    history = await _load_story_history(db, user_id)
    if not history:
        return {"picks": [], "role_title": None}

    role_title: str | None = None
    gap_picks: list[dict[str, Any]] = []
    if jd_id is not None:
        jd = (await db.execute(select(JobDescription).where(JobDescription.id == jd_id))).scalar_one_or_none()
        if jd is None:
            raise StoryBankError(f"No job description found with id {jd_id!r}")
        role_title = jd.role_title or "this role"
        gaps = (
            (
                await db.execute(
                    select(SkillGap).where(
                        SkillGap.job_description_id == jd_id,
                        SkillGap.user_id == user_id,
                        SkillGap.match_type.in_(["gap", "partial"]),
                    )
                )
            )
            .scalars()
            .all()
        )
        gaps.sort(key=lambda g: (0 if g.match_type == "gap" else 1, -(g.confidence_score or 0)))
        taken: set[Any] = set()
        for gap in gaps:
            best = None
            best_score = 0
            for entry in history:
                if entry["story_id"] in taken:
                    continue
                score = _story_gap_score(entry, _tokens(gap.skill_name))
                if score > best_score:
                    best, best_score = entry, score
            if best is not None:
                taken.add(best["story_id"])
                gap_picks.append(
                    {
                        "story_id": best["story_id"],
                        "title": best["title"],
                        "competencies": best["competencies"],
                        "effective_rating": best["effective_rating"],
                        "reason": f"Targets your '{gap.skill_name}' gap for {role_title}.",
                    }
                )
            if len(gap_picks) >= 2:
                break

    picks: list[dict[str, Any]] = []
    picked: set[Any] = set()

    def _add(entry: dict[str, Any], reason: str) -> None:
        picks.append(
            {
                "story_id": entry["story_id"],
                "title": entry["title"],
                "competencies": entry["competencies"],
                "effective_rating": entry["effective_rating"],
                "reason": reason,
            }
        )
        picked.add(entry["story_id"])

    if history:
        _add(history[0], f"Your lowest-rated story (currently {history[0]['effective_rating']}).")

    gap_justifications = 0
    for gap_pick in gap_picks:
        if gap_justifications >= 2:
            break
        existing = next((p for p in picks if p["story_id"] == gap_pick["story_id"]), None)
        if existing is not None:
            if not existing["reason"].startswith("Targets your"):
                existing["reason"] = gap_pick["reason"]
                gap_justifications += 1
        elif len(picks) < max(set_size, 0):
            picks.append(gap_pick)
            picked.add(gap_pick["story_id"])
            gap_justifications += 1

    now = datetime.now(tz=timezone.utc)  # noqa: UP017 — datetime.UTC missing in this runtime
    stale_candidates = [
        e
        for e in history
        if e["story_id"] not in picked and (_stale_days(e, now) is None or _stale_days(e, now) > STALE_AFTER.days)
    ]
    stale_candidates.sort(
        key=lambda e: (
            _stale_days(e, now) is not None,
            -(_stale_days(e, now) or 0),
            RATING_RANK.get(e["effective_rating"], 0),
        )
    )
    if stale_candidates and len(picks) < max(set_size, 0):
        stale = stale_candidates[0]
        days = _stale_days(stale, now)
        _add(stale, "Never practiced." if days is None else f"Untouched for {days} days.")

    for entry in history:
        if len(picks) >= max(set_size, 0):
            break
        if entry["story_id"] not in picked:
            _add(entry, f"Next weakest remaining (currently {entry['effective_rating']}).")

    return {"picks": picks[: max(set_size, 0)], "role_title": role_title}


# =============================================================================
# Evening 3 — delivery trends
# =============================================================================


async def get_delivery_trend(db: AsyncSession, story_id: Any) -> dict[str, Any]:
    """Pace and filler history for one story, oldest first, with averages.

    Trends, not one-off judgments: every attempt contributes, flagged or not.
    """
    from app.models.story import Story, StoryAttempt

    story = (await db.execute(select(Story).where(Story.id == story_id))).scalar_one_or_none()
    if story is None:
        raise StoryBankError(f"No story found with id {story_id!r}")

    attempts = (
        (
            await db.execute(
                select(StoryAttempt).where(StoryAttempt.story_id == story.id).order_by(StoryAttempt.created_at)
            )
        )
        .scalars()
        .all()
    )
    points = []
    for attempt in attempts:
        snapshot = attempt.score_snapshot or {}
        points.append(
            {
                "attempted_at": attempt.created_at,
                "rating_after": attempt.rating_after,
                "consistency_flagged": attempt.consistency_flagged,
                "wpm": snapshot.get("wpm"),
                "filler_count": snapshot.get("filler_count"),
            }
        )
    wpms = [p["wpm"] for p in points if p["wpm"] is not None]
    filler_counts = [p["filler_count"] for p in points if p["filler_count"] is not None]
    return {
        "story_id": story.id,
        "title": story.title,
        "attempts": points,
        "avg_wpm": round(sum(wpms) / len(wpms), 1) if wpms else None,
        "avg_filler_count": round(sum(filler_counts) / len(filler_counts), 1) if filler_counts else None,
    }


# =============================================================================
# Evening 3 — in-app nudge
# =============================================================================

EVENING_HOUR = 18


async def build_nudge(
    db: AsyncSession,
    user_id: Any,
    jd_id: Any | None = None,
    current_hour: int | None = None,
) -> dict[str, Any]:
    """In-app evening nudge naming tonight's story.

    offered is True from 6 PM server-local time. The story is tonight's top
    pick so the nudge never names anything the set wouldn't.
    """
    if current_hour is None:
        current_hour = datetime.now().hour
    tonight = await build_tonights_set(db, user_id, jd_id=jd_id, set_size=1)
    top = tonight["picks"][0] if tonight["picks"] else None
    return {
        "offered": current_hour >= EVENING_HOUR,
        "story_title": top["title"] if top else None,
        "reason": top["reason"] if top else None,
        "role_title": tonight["role_title"],
    }
