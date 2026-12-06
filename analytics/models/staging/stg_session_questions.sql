{{ config(materialized="view") }}

-- One row per session question, renamed and cast consistently.
select
    id::uuid as session_question_id,
    session_id::uuid as session_id,
    question_id::uuid as question_id,
    position::int as position,
    asked_at::timestamptz as asked_at,
    created_at::timestamptz as created_at
from {{ source("sessions", "session_questions") }}
