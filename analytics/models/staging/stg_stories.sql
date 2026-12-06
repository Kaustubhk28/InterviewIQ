{{ config(materialized="view") }}

-- One row per story: text, competencies, current rating, and source file.
select
    id::uuid as story_id,
    user_id::uuid as user_id,
    title::text as title,
    competencies as competencies,
    facts_used as facts_used,
    current_rating::text as current_rating,
    source::text as source,
    created_at::timestamptz as created_at
from {{ source("stories", "stories") }}
