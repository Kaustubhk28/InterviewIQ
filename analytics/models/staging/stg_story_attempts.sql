{{ config(materialized="view") }}

-- One row per practice attempt, with delivery metrics cast out of the snapshot.
select
    id::uuid as attempt_id,
    story_id::uuid as story_id,
    session_id::uuid as session_id,
    answer_id::uuid as answer_id,
    rating_after::text as rating_after,
    consistency_flagged::boolean as consistency_flagged,
    (score_snapshot ->> 'wpm')::float as wpm,
    (score_snapshot ->> 'filler_count')::int as filler_count,
    created_at::timestamptz as attempted_at
from {{ source("attempts", "story_attempts") }}
