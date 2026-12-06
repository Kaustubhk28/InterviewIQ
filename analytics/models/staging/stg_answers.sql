{{ config(materialized="view") }}

-- One row per scored answer: content scores, feedback, and delivery metrics.
select
    id::uuid as answer_id,
    session_question_id::uuid as session_question_id,
    user_id::uuid as user_id,
    answer_mode::text as answer_mode,
    score_ambiguity::int as score_ambiguity,
    score_scope_influence::int as score_scope_influence,
    score_execution::int as score_execution,
    score_communication::int as score_communication,
    score_impact::int as score_impact,
    total_score::float as total_score,
    star_detected::boolean as star_detected,
    feedback_text::text as feedback_text,
    improvement_suggestion::text as improvement_suggestion,
    rewrite_example::text as rewrite_example,
    wpm::float as wpm,
    filler_count::int as filler_count,
    filler_counts as filler_counts,
    submitted_at::timestamptz as submitted_at
from {{ source("ratings", "answers") }}
