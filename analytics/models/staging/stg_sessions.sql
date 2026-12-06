{{ config(materialized="view") }}

-- Trivial proof model (Evening 1): sessions, renamed and cast consistently.
select
    id::uuid as session_id,
    user_id::uuid as user_id,
    job_description_id::uuid as job_description_id,
    interview_type::text as interview_type,
    status::text as status,
    total_questions::int as total_questions,
    overall_score::float as overall_score,
    created_at::timestamptz as created_at
from {{ source("sessions", "sessions") }}
