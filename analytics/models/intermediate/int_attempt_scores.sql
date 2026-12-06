{{ config(materialized="view") }}

-- Every attempt enriched with its story and its scored answer, if linked.
select
    a.attempt_id,
    a.story_id,
    st.title,
    st.competencies,
    a.attempted_at,
    a.rating_after,
    a.consistency_flagged,
    ans.total_score,
    coalesce(a.wpm, ans.wpm) as wpm,
    coalesce(a.filler_count, ans.filler_count) as filler_count,
    a.answer_id,
    a.session_id
from {{ ref("stg_story_attempts") }} as a
join {{ ref("stg_stories") }} as st on st.story_id = a.story_id
left join {{ ref("stg_answers") }} as ans on ans.answer_id = a.answer_id
