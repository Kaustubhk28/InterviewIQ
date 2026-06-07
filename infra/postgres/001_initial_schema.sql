-- ==============================================================================
-- InterviewIQ — Initial Database Schema
-- Phase 0: All 15 tables, enums, indexes, triggers
--
-- This file runs automatically on first `docker compose up` because it's
-- mounted into Postgres's /docker-entrypoint-initdb.d/ directory.
--
-- To re-run after changes: docker compose down -v && docker compose up --build
-- (Phase 1 introduces Alembic migrations for non-destructive changes)
-- ==============================================================================

-- Extensions
CREATE EXTENSION IF NOT EXISTS "pgcrypto"; -- for gen_random_uuid()

-- ==============================================================================
-- ENUMS
-- Postgres native enums enforce valid values at the DB level, not just the app.
-- ==============================================================================

CREATE TYPE confidence_level AS ENUM ('1', '2', '3', '4', '5');

CREATE TYPE session_status AS ENUM (
    'setup',       -- session created, not started
    'warmup',      -- warm-up questions phase
    'active',      -- interview in progress
    'paused',      -- user paused mid-session
    'completed',   -- session finished normally
    'abandoned'    -- user left without completing
);

CREATE TYPE interview_type AS ENUM (
    'behavioral',
    'resume_deep_dive',
    'sql',
    'python_dsa',
    'ml_concepts',
    'statistics',
    'system_design',
    'case_study',
    'data_modeling'
);

CREATE TYPE persona_type AS ENUM (
    'alex',    -- The Coach: warm, leads with strengths
    'jordan',  -- The Professional: balanced, realistic
    'morgan'   -- The Bar Raiser: demanding, high bar
);

CREATE TYPE skill_match_type AS ENUM ('strong', 'partial', 'gap');

CREATE TYPE question_source AS ENUM ('static', 'generated');

CREATE TYPE question_category AS ENUM (
    'behavioral_universal',
    'behavioral_company_lp',
    'technical_sql',
    'technical_python_dsa',
    'technical_ml',
    'technical_statistics',
    'technical_system_design',
    'technical_data_modeling',
    'case_study',
    'resume_deep_dive'
);

CREATE TYPE mentorship_status AS ENUM ('pending', 'active', 'ended');

CREATE TYPE assignment_status AS ENUM ('assigned', 'in_progress', 'completed', 'overdue');


-- ==============================================================================
-- CORE TABLES
-- ==============================================================================

-- -----------------------------------------------------------------------------
-- users
-- Auth, profile, extracted resume skills, preferences, mentor flag.
-- -----------------------------------------------------------------------------
CREATE TABLE users (
    id               UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    email            VARCHAR(255) NOT NULL UNIQUE,
    display_name     VARCHAR(100) NOT NULL,
    password_hash    VARCHAR(255) NOT NULL,
    avatar_url       TEXT,
    resume_text      TEXT,                            -- extracted resume content
    resume_s3_key    VARCHAR(512),                    -- S3 path to original PDF
    skills           JSONB DEFAULT '[]'::jsonb,       -- extracted skills array
    experience_years SMALLINT,
    preferences      JSONB DEFAULT '{}'::jsonb,       -- UI prefs, default persona, etc.
    is_mentor        BOOLEAN DEFAULT FALSE,
    is_active        BOOLEAN DEFAULT TRUE,
    last_login_at    TIMESTAMPTZ,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at       TIMESTAMPTZ NOT NULL DEFAULT NOW()
);


-- -----------------------------------------------------------------------------
-- job_descriptions
-- Parsed JD data: raw text, extracted skills, tech stack, interview weights.
-- -----------------------------------------------------------------------------
CREATE TABLE job_descriptions (
    id                       UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id                  UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    raw_text                 TEXT NOT NULL,
    source_url               VARCHAR(2048),            -- URL if user provided one
    company_name             VARCHAR(255),
    role_title               VARCHAR(255),
    seniority_level          VARCHAR(50),               -- junior, mid, senior, staff
    required_skills          JSONB DEFAULT '[]'::jsonb,
    tech_stack               JSONB DEFAULT '[]'::jsonb,
    interview_focus_weights  JSONB DEFAULT '{}'::jsonb, -- {"behavioral": 0.4, "sql": 0.3}
    is_active                BOOLEAN DEFAULT TRUE,
    created_at               TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at               TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_job_descriptions_user_id ON job_descriptions(user_id);


-- -----------------------------------------------------------------------------
-- skill_gaps
-- Per-JD-skill classification: strong / partial / gap with bridge suggestions.
-- UNIQUE constraint prevents duplicate skill entries per JD.
-- -----------------------------------------------------------------------------
CREATE TABLE skill_gaps (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    job_description_id  UUID NOT NULL REFERENCES job_descriptions(id) ON DELETE CASCADE,
    user_id             UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    skill_name          VARCHAR(255) NOT NULL,
    match_type          skill_match_type NOT NULL,
    confidence_score    REAL,                          -- 0.0-1.0 from LLM analysis
    bridge_suggestion   TEXT,                          -- 1-2 sentence honest bridging answer
    evidence            TEXT,                          -- what in the resume matched
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE(job_description_id, skill_name)
);

CREATE INDEX idx_skill_gaps_jd_id ON skill_gaps(job_description_id);
CREATE INDEX idx_skill_gaps_user_id ON skill_gaps(user_id);


-- -----------------------------------------------------------------------------
-- sessions
-- Interview session metadata: type, confidence level, persona, scores.
-- -----------------------------------------------------------------------------
CREATE TABLE sessions (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id             UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    job_description_id  UUID REFERENCES job_descriptions(id) ON DELETE SET NULL,
    interview_type      interview_type NOT NULL,
    confidence_level    confidence_level NOT NULL DEFAULT '1',
    persona             persona_type NOT NULL DEFAULT 'alex',
    status              session_status NOT NULL DEFAULT 'setup',
    started_at          TIMESTAMPTZ,
    completed_at        TIMESTAMPTZ,
    total_questions     SMALLINT DEFAULT 0,
    overall_score       REAL,                          -- 0-100 readiness score
    executive_summary   JSONB,                         -- {strengths: [...], improvements: [...]}
    duration_seconds    INTEGER,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_sessions_user_id ON sessions(user_id);
CREATE INDEX idx_sessions_status ON sessions(status);
CREATE INDEX idx_sessions_user_created ON sessions(user_id, created_at DESC);


-- -----------------------------------------------------------------------------
-- questions
-- Question bank: static curated + LLM-generated.
-- Categories, difficulty, company/LP tags, expected format.
-- -----------------------------------------------------------------------------
CREATE TABLE questions (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    category        question_category NOT NULL,
    subcategory     VARCHAR(100),                     -- e.g. 'ambiguity', 'amazon_lp', 'joins'
    difficulty      SMALLINT NOT NULL DEFAULT 3 CHECK (difficulty BETWEEN 1 AND 5),
    question_text   TEXT NOT NULL,
    source          question_source NOT NULL DEFAULT 'static',
    company_tag     VARCHAR(100),                     -- 'amazon', 'google', etc.
    lp_tag          VARCHAR(100),                     -- leadership principle name
    expected_format TEXT,                              -- 'STAR', 'code', 'sql', 'explanation'
    sample_answer   TEXT,                              -- reference answer for scoring
    metadata        JSONB DEFAULT '{}'::jsonb,
    is_active       BOOLEAN DEFAULT TRUE,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_questions_category ON questions(category);
CREATE INDEX idx_questions_category_difficulty ON questions(category, difficulty);


-- -----------------------------------------------------------------------------
-- session_questions
-- Questions used in a session, with ordering and follow-up chains.
-- parent_question_id is a self-referential FK for follow-up conversations.
-- -----------------------------------------------------------------------------
CREATE TABLE session_questions (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    session_id          UUID NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    question_id         UUID NOT NULL REFERENCES questions(id) ON DELETE RESTRICT,
    position            SMALLINT NOT NULL,
    is_followup         BOOLEAN DEFAULT FALSE,
    parent_question_id  UUID REFERENCES session_questions(id),
    asked_at            TIMESTAMPTZ,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE(session_id, position)
);

CREATE INDEX idx_session_questions_session ON session_questions(session_id);


-- -----------------------------------------------------------------------------
-- answers
-- User responses with behavioral 5-dimension scores (int 1-5),
-- technical scores (float 0-1), STAR detection, and agent feedback.
-- Supports multiple attempts per question (attempt_number).
-- -----------------------------------------------------------------------------
CREATE TABLE answers (
    id                      UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    session_question_id     UUID NOT NULL REFERENCES session_questions(id) ON DELETE CASCADE,
    user_id                 UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    answer_text             TEXT,
    answer_mode             VARCHAR(20) NOT NULL DEFAULT 'text', -- text, voice, video

    duration_seconds        INTEGER,

    -- Behavioral scoring: 5-dimension competency model (each 1-5)
    score_ambiguity         SMALLINT CHECK (score_ambiguity BETWEEN 1 AND 5),
    score_scope_influence   SMALLINT CHECK (score_scope_influence BETWEEN 1 AND 5),
    score_execution         SMALLINT CHECK (score_execution BETWEEN 1 AND 5),
    score_communication     SMALLINT CHECK (score_communication BETWEEN 1 AND 5),
    score_impact            SMALLINT CHECK (score_impact BETWEEN 1 AND 5),

    -- Technical scoring: percentage-based (stored as 0.0 - 1.0)
    score_correctness       REAL CHECK (score_correctness BETWEEN 0 AND 1),
    score_approach          REAL CHECK (score_approach BETWEEN 0 AND 1),
    score_cleanliness       REAL CHECK (score_cleanliness BETWEEN 0 AND 1),
    score_complexity_aware  REAL CHECK (score_complexity_aware BETWEEN 0 AND 1),

    -- Aggregated score
    total_score             REAL,

    -- STAR structure detection
    star_detected           BOOLEAN DEFAULT FALSE,
    star_quality            JSONB,  -- {situation: bool, task: bool, action: bool, result: bool}

    -- Agent-generated feedback
    feedback_text           TEXT,
    improvement_suggestion  TEXT,
    rewrite_example         TEXT,

    attempt_number          SMALLINT DEFAULT 1,
    submitted_at            TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    created_at              TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_answers_session_question ON answers(session_question_id);
CREATE INDEX idx_answers_user_id ON answers(user_id);


-- ==============================================================================
-- SIGNAL TABLES
-- ==============================================================================

-- -----------------------------------------------------------------------------
-- facial_metrics
-- Per-answer facial analysis data from MediaPipe.js (processed client-side).
-- Video never leaves the device unless user explicitly consents.
-- -----------------------------------------------------------------------------
CREATE TABLE facial_metrics (
    id                UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    answer_id         UUID NOT NULL REFERENCES answers(id) ON DELETE CASCADE,
    eye_contact_pct   REAL CHECK (eye_contact_pct BETWEEN 0 AND 100),
    nervousness_score REAL CHECK (nervousness_score BETWEEN 0 AND 1),
    smile_frequency   REAL,
    head_movement_score REAL,
    engagement_score  REAL CHECK (engagement_score BETWEEN 0 AND 1),
    raw_landmarks     JSONB,                           -- optional raw MediaPipe data
    frame_count       INTEGER,
    created_at        TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_facial_metrics_answer ON facial_metrics(answer_id);


-- -----------------------------------------------------------------------------
-- vocal_metrics
-- Per-answer vocal analysis: WPM, filler words, pauses, voice steadiness.
-- -----------------------------------------------------------------------------
CREATE TABLE vocal_metrics (
    id                     UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    answer_id              UUID NOT NULL REFERENCES answers(id) ON DELETE CASCADE,
    words_per_minute       REAL,
    filler_word_count      INTEGER DEFAULT 0,
    filler_word_rate       REAL,                       -- fillers per minute
    filler_words_detail    JSONB DEFAULT '[]'::jsonb,  -- [{"word": "um", "count": 3}, ...]
    pause_count            INTEGER DEFAULT 0,
    avg_pause_duration_ms  INTEGER,
    longest_pause_ms       INTEGER,
    voice_steadiness       REAL CHECK (voice_steadiness BETWEEN 0 AND 1),
    speech_pace_variance   REAL,
    total_speaking_seconds REAL,
    created_at             TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_vocal_metrics_answer ON vocal_metrics(answer_id);


-- -----------------------------------------------------------------------------
-- code_submissions
-- Python/DSA code submissions executed in Docker sandbox.
-- -----------------------------------------------------------------------------
CREATE TABLE code_submissions (
    id                   UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    answer_id            UUID NOT NULL REFERENCES answers(id) ON DELETE CASCADE,
    language             VARCHAR(20) NOT NULL DEFAULT 'python',
    source_code          TEXT NOT NULL,
    stdin_input          TEXT,
    stdout_output        TEXT,
    stderr_output        TEXT,
    exit_code            SMALLINT,
    execution_time_ms    INTEGER,
    memory_usage_kb      INTEGER,
    test_cases_passed    SMALLINT,
    test_cases_total     SMALLINT,
    sandbox_container_id VARCHAR(64),
    created_at           TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_code_submissions_answer ON code_submissions(answer_id);


-- -----------------------------------------------------------------------------
-- sql_submissions
-- SQL query submissions executed against DuckDB datasets.
-- -----------------------------------------------------------------------------
CREATE TABLE sql_submissions (
    id                UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    answer_id         UUID NOT NULL REFERENCES answers(id) ON DELETE CASCADE,
    query_text        TEXT NOT NULL,
    expected_query    TEXT,                             -- reference solution
    result_preview    JSONB,                            -- first N rows of result
    row_count         INTEGER,
    is_correct        BOOLEAN,
    execution_time_ms INTEGER,
    error_message     TEXT,
    dataset_name      VARCHAR(100),                     -- which DuckDB dataset was used
    created_at        TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_sql_submissions_answer ON sql_submissions(answer_id);


-- ==============================================================================
-- PROGRESS TABLES
-- ==============================================================================

-- -----------------------------------------------------------------------------
-- user_progress
-- Aggregated progress metrics per user per interview type.
-- UNIQUE(user_id, interview_type) = exactly one row per combination.
-- Updated after each session — this is the source for the Streamlit dashboard.
-- -----------------------------------------------------------------------------
CREATE TABLE user_progress (
    id                       UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id                  UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    interview_type           interview_type NOT NULL,
    sessions_completed       INTEGER DEFAULT 0,
    avg_readiness_score      REAL DEFAULT 0,
    highest_score            REAL DEFAULT 0,
    total_questions_answered INTEGER DEFAULT 0,

    -- Behavioral dimension averages
    avg_ambiguity            REAL,
    avg_scope_influence      REAL,
    avg_execution            REAL,
    avg_communication        REAL,
    avg_impact               REAL,

    -- Confidence signal averages
    avg_eye_contact          REAL,
    avg_wpm                  REAL,
    avg_filler_rate          REAL,
    avg_voice_steadiness     REAL,

    last_session_at          TIMESTAMPTZ,
    predicted_readiness_msg  TEXT,                      -- "~2 sessions away from ready"
    updated_at               TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE(user_id, interview_type)
);

CREATE INDEX idx_user_progress_user ON user_progress(user_id);


-- -----------------------------------------------------------------------------
-- streaks
-- Practice streak tracking. One row per user (UNIQUE constraint).
-- -----------------------------------------------------------------------------
CREATE TABLE streaks (
    id                 UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id            UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    current_streak     INTEGER DEFAULT 0,
    longest_streak     INTEGER DEFAULT 0,
    last_practice_date DATE,
    streak_history     JSONB DEFAULT '[]'::jsonb,      -- [{date, sessions_count}, ...]
    updated_at         TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE(user_id)
);


-- ==============================================================================
-- MENTOR TABLES
-- ==============================================================================

-- -----------------------------------------------------------------------------
-- mentorships
-- Mentor-mentee relationships. CHECK constraint prevents self-mentoring.
-- -----------------------------------------------------------------------------
CREATE TABLE mentorships (
    id         UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    mentor_id  UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    mentee_id  UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    status     mentorship_status NOT NULL DEFAULT 'pending',
    started_at TIMESTAMPTZ,
    ended_at   TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE(mentor_id, mentee_id),
    CHECK (mentor_id != mentee_id)
);

CREATE INDEX idx_mentorships_mentor ON mentorships(mentor_id);
CREATE INDEX idx_mentorships_mentee ON mentorships(mentee_id);


-- -----------------------------------------------------------------------------
-- annotations
-- Mentor comments on specific answers. Supports text highlights and
-- timestamp positioning for voice/video answers.
-- -----------------------------------------------------------------------------
CREATE TABLE annotations (
    id                UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    mentor_id         UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    answer_id         UUID NOT NULL REFERENCES answers(id) ON DELETE CASCADE,
    comment_text      TEXT NOT NULL,
    timestamp_seconds REAL,                            -- position in voice/video answer
    highlight_range   JSONB,                           -- {start: int, end: int} for text
    created_at        TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at        TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_annotations_answer ON annotations(answer_id);
CREATE INDEX idx_annotations_mentor ON annotations(mentor_id);


-- -----------------------------------------------------------------------------
-- assignments
-- Mentor-assigned practice questions with due dates and status tracking.
-- Links to the session where the mentee completed it.
-- -----------------------------------------------------------------------------
CREATE TABLE assignments (
    id            UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    mentorship_id UUID NOT NULL REFERENCES mentorships(id) ON DELETE CASCADE,
    question_id   UUID NOT NULL REFERENCES questions(id) ON DELETE RESTRICT,
    assigned_by   UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    assigned_to   UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    status        assignment_status NOT NULL DEFAULT 'assigned',
    due_date      DATE,
    notes         TEXT,                                -- mentor instructions
    completed_at  TIMESTAMPTZ,
    session_id    UUID REFERENCES sessions(id),        -- session where it was done
    created_at    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at    TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_assignments_mentorship ON assignments(mentorship_id);
CREATE INDEX idx_assignments_assigned_to ON assignments(assigned_to);
CREATE INDEX idx_assignments_status ON assignments(status);


-- ==============================================================================
-- AUTO-UPDATE TRIGGER
-- Automatically sets updated_at = NOW() on every UPDATE.
-- Your app code never needs to remember to set it.
-- ==============================================================================

CREATE OR REPLACE FUNCTION update_updated_at_column()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

-- Apply trigger to every table that has an updated_at column
CREATE TRIGGER trg_users_updated_at
    BEFORE UPDATE ON users
    FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();

CREATE TRIGGER trg_job_descriptions_updated_at
    BEFORE UPDATE ON job_descriptions
    FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();

CREATE TRIGGER trg_sessions_updated_at
    BEFORE UPDATE ON sessions
    FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();

CREATE TRIGGER trg_user_progress_updated_at
    BEFORE UPDATE ON user_progress
    FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();

CREATE TRIGGER trg_streaks_updated_at
    BEFORE UPDATE ON streaks
    FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();

CREATE TRIGGER trg_annotations_updated_at
    BEFORE UPDATE ON annotations
    FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();

CREATE TRIGGER trg_assignments_updated_at
    BEFORE UPDATE ON assignments
    FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();


-- ==============================================================================
-- DONE
-- 15 tables, 9 enums, 17 indexes, 7 triggers, 1 function
-- ==============================================================================
