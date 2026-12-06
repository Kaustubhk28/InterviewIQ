{{ config(materialized="table") }}

-- Scores by story over time: one row per attempt, oldest first.
select
    story_id,
    title,
    attempted_at,
    rating_after,
    total_score,
    wpm,
    filler_count,
    consistency_flagged
from {{ ref("int_attempt_scores") }}
order by story_id, attempted_at
