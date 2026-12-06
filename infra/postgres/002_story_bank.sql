-- ==============================================================================
-- InterviewIQ — Story Bank migration (Stage 2, Evening 1)
--
-- Applies on fresh `docker compose up` (runs alphabetically after
-- 001_initial_schema.sql). For databases created before this file existed,
-- apply by hand:
--   docker compose exec -T postgres psql -U interviewiq -d interviewiq \
--     -f /docker-entrypoint-initdb.d/002_story_bank.sql
-- (CREATE TYPE / CREATE TABLE use IF NOT EXISTS so re-runs are safe.)
-- ==============================================================================

-- Rating each story carries; updated after every attempt, history kept in
-- story_attempts rather than overwritten.
DO $$ BEGIN
    CREATE TYPE story_rating AS ENUM ('Shaky', 'Solid', 'Nailed it');
EXCEPTION
    WHEN duplicate_object THEN NULL;
END $$;

-- -----------------------------------------------------------------------------
-- stories
-- One row per user story. facts_used holds keys into the canonical facts file
-- in the repo (backend/seed_data/pilot_story_bank.json until Draft 2 lands),
-- so a resume change updates every check at once.
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS stories (
    id               UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id          UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    title            VARCHAR(255) NOT NULL,
    competencies     JSONB DEFAULT '[]'::jsonb,       -- e.g. ["Ambiguity", "Impact"]
    full_version     TEXT NOT NULL,                    -- flowing narrative, no STAR labels
    facts_used       JSONB DEFAULT '[]'::jsonb,        -- ["etl_monthly", ...]
    current_rating   story_rating NOT NULL DEFAULT 'Shaky',
    source           VARCHAR(50) NOT NULL DEFAULT 'pilot', -- pilot | draft2
    created_at       TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at       TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_stories_user_id ON stories(user_id);
CREATE INDEX IF NOT EXISTS idx_stories_user_rating ON stories(user_id, current_rating);

-- -----------------------------------------------------------------------------
-- story_attempts
-- One row per practice attempt against a story — append-only history.
-- session_id / answer_id link into the existing session tables; SET NULL so
-- deleting a session never destroys practice history.
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS story_attempts (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    story_id            UUID NOT NULL REFERENCES stories(id) ON DELETE CASCADE,
    session_id          UUID REFERENCES sessions(id) ON DELETE SET NULL,
    answer_id           UUID REFERENCES answers(id) ON DELETE SET NULL,
    rating_after        story_rating NOT NULL,
    score_snapshot      JSONB,                            -- scoring output at attempt time
    consistency_flagged BOOLEAN DEFAULT FALSE,           -- fact mismatch flagged (Evening 3)
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_story_attempts_story ON story_attempts(story_id);
CREATE INDEX IF NOT EXISTS idx_story_attempts_session ON story_attempts(session_id);
