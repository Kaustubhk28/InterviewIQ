"""
Tests for the Evening 3 fact-consistency check.

Pure unit tests plus one live-DB test proving record_story_attempt
persists the consistency_flagged value end to end.
"""

import uuid

import pytest

from app.database import async_session_factory
from app.models.story import Story
from app.models.user import User
from app.services.story_service import (
    StoryBankError,
    check_fact_consistency,
    extract_numbers,
    record_story_attempt,
)

FACTS = {
    "resp_time": "response time cut from 60+ seconds to 7 seconds",
    "letters": "1,350+ letters since June 2026",
}


def test_extract_numbers_normalizes_commas():
    assert extract_numbers("1,350+ letters, 99% clean") == {"1350.0", "99.0"}


def test_matching_numbers_are_consistent():
    assert check_fact_consistency("Cut response time from 60 seconds to 7.", ["resp_time"], FACTS) == []


def test_absent_numbers_are_flagged():
    assert check_fact_consistency("Made everything much faster.", ["resp_time"], FACTS) == ["resp_time"]


def test_partial_overlap_counts_as_consistent():
    assert check_fact_consistency("Down to 7 seconds now.", ["resp_time"], FACTS) == []


def test_empty_facts_used_is_consistent():
    assert check_fact_consistency("Anything at all.", [], FACTS) == []


def test_unknown_fact_key_raises():
    with pytest.raises(StoryBankError, match="Unknown canonical fact"):
        check_fact_consistency("7 seconds.", ["nope"], FACTS)


@pytest.mark.asyncio
async def test_record_story_attempt_flags_mismatch_live():
    """End to end against real Postgres: clean attempt unflagged, drift flagged."""
    async with async_session_factory() as db:
        user = User(
            email=f"consistency_{uuid.uuid4().hex[:8]}@example.com",
            display_name="Consistency Probe",
            password_hash="",
        )
        db.add(user)
        await db.flush()
        story = Story(
            user_id=user.id,
            title="Response time story",
            competencies=["Impact"],
            full_version="Cut response time from 60 seconds to 7 seconds.",
            facts_used=["resp_time"],
            current_rating="Solid",
            source="test",
        )
        db.add(story)
        await db.flush()
        try:
            clean = await record_story_attempt(
                db, story.id, "I cut response time from 60 seconds to 7 seconds.", "Nailed it", FACTS
            )
            assert clean.consistency_flagged is False
            assert clean.score_snapshot["mismatched_facts"] == []

            drifted = await record_story_attempt(
                db, story.id, "I made the dashboard much faster for everyone.", "Solid", FACTS
            )
            assert drifted.consistency_flagged is True
            assert drifted.score_snapshot["mismatched_facts"] == ["resp_time"]
            await db.commit()
        finally:
            await db.delete(story)
            await db.delete(user)
            await db.commit()
