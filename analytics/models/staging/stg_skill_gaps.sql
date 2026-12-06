{{ config(materialized="view") }}

-- One row per skill gap finding, backing role-tailored prep.
select
    id::uuid as gap_id,
    job_description_id::uuid as job_description_id,
    user_id::uuid as user_id,
    skill_name::text as skill_name,
    match_type::text as match_type,
    confidence_score::float as confidence_score,
    bridge_suggestion::text as bridge_suggestion,
    created_at::timestamptz as created_at
from {{ source("feedback", "skill_gaps") }}
