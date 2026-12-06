-- ==============================================================================
-- InterviewIQ — Delivery metrics on answers (Stage 5, Evening 3)
--
-- Applies on fresh `docker compose up` (runs alphabetically after
-- 003_ladder.sql). For databases created before this file existed,
-- apply by hand:
--   docker compose exec -T postgres psql -U interviewiq -d interviewiq \
--     -f /docker-entrypoint-initdb.d/004_answers_delivery.sql
-- (ADD COLUMN IF NOT EXISTS so re-runs are safe.)
-- ==============================================================================

ALTER TABLE answers ADD COLUMN IF NOT EXISTS wpm FLOAT;
ALTER TABLE answers ADD COLUMN IF NOT EXISTS filler_count INTEGER;
ALTER TABLE answers ADD COLUMN IF NOT EXISTS filler_counts JSONB;
