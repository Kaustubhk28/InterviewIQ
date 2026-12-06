"""
Tests for the story bank seed validation (Stage 2, Evening 2).

Pure unit tests — no DB needed. The shipped draft2 seed file gets a
schema-drift test so an invalid edit fails fast.
"""

from pathlib import Path

import pytest

from app.services.story_service import (
    StoryBankError,
    load_story_bank,
    to_story_kwargs,
    validate_story_bank,
)

SEED_FILE = Path(__file__).resolve().parents[1] / "seed_data" / "draft2_story_bank.json"


def _mini_bank(**overrides):
    bank = {
        "version": "test",
        "canonical_facts": {"f1": "10 things"},
        "ratings_scale": ["Shaky", "Solid", "Nailed it"],
        "stories": [
            {
                "id": "S1",
                "title": "Did a thing",
                "competencies": ["Impact"],
                "facts_used": ["f1"],
                "initial_rating": "Solid",
                "full_version": "A long enough story version with specifics here.",
            }
        ],
    }
    bank.update(overrides)
    return bank


def test_valid_mini_bank_passes_and_maps_kwargs():
    data = validate_story_bank(_mini_bank())
    kwargs = to_story_kwargs(data["stories"][0], user_id="u1", source="draft2")
    assert kwargs["title"] == "Did a thing"
    assert kwargs["current_rating"] == "Solid"
    assert kwargs["source"] == "draft2"
    assert kwargs["facts_used"] == ["f1"]


def test_rejects_unknown_rating():
    bank = _mini_bank()
    bank["stories"][0]["initial_rating"] = "Legendary"
    with pytest.raises(StoryBankError, match="initial_rating"):
        validate_story_bank(bank)


def test_rejects_unknown_competency():
    bank = _mini_bank()
    bank["stories"][0]["competencies"] = ["Mind reading"]
    with pytest.raises(StoryBankError, match="competency"):
        validate_story_bank(bank)


def test_rejects_unknown_fact_key():
    bank = _mini_bank()
    bank["stories"][0]["facts_used"] = ["nope"]
    with pytest.raises(StoryBankError, match="unknown fact"):
        validate_story_bank(bank)


def test_rejects_duplicate_ids():
    bank = _mini_bank()
    bank["stories"].append(dict(bank["stories"][0]))
    with pytest.raises(StoryBankError, match="duplicates id"):
        validate_story_bank(bank)


def test_rejects_empty_full_version():
    bank = _mini_bank()
    bank["stories"][0]["full_version"] = "too short"
    with pytest.raises(StoryBankError, match="full_version"):
        validate_story_bank(bank)


def test_shipped_draft2_seed_validates():
    data = load_story_bank(SEED_FILE)
    assert len(data["stories"]) == 20
