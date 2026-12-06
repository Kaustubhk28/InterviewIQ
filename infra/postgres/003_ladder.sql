-- ==============================================================================
-- InterviewIQ — Confidence ladder state (Stage 5, Evening 1)
--
-- Applies on fresh `docker compose up` (runs alphabetically after
-- 002_story_bank.sql). For databases created before this file existed,
-- apply by hand:
--   docker compose exec -T postgres psql -U interviewiq -d interviewiq \
--     -f /docker-entrypoint-initdb.d/003_ladder.sql
-- (ADD COLUMN IF NOT EXISTS so re-runs are safe.)
-- ==============================================================================

ALTER TABLE users ADD COLUMN IF NOT EXISTS current_rung VARCHAR(20) NOT NULL DEFAULT 'typing';
ALTER TABLE users ADD COLUMN IF NOT EXISTS rung_advanced_at TIMESTAMPTZ;
