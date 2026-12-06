{{ config(materialized="table") }}

-- Weak spots by competency: average rank over each competency's stories,
-- using the latest attempt rating (or the story's current rating).
with latest_per_story as (
    select distinct on (story_id)
        story_id,
        rating_after as effective_rating
    from {{ ref("int_attempt_scores") }}
    order by story_id, attempted_at desc
),
story_stats as (
    select
        story_id,
        count(*) as attempts,
        sum(case when consistency_flagged then 1 else 0 end) as flags
    from {{ ref("int_attempt_scores") }}
    group by story_id
),
base as (
    select
        st.story_id,
        jsonb_array_elements_text(st.competencies) as competency,
        coalesce(l.effective_rating, st.current_rating) as effective_rating,
        coalesce(s.attempts, 0) as attempts,
        coalesce(s.flags, 0) as flags
    from {{ ref("stg_stories") }} as st
    left join latest_per_story as l on l.story_id = st.story_id
    left join story_stats as s on s.story_id = st.story_id
)
select
    competency,
    count(*) as stories,
    round(avg({{ rating_rank("effective_rating") }}), 2) as avg_rank,
    sum(flags) as flags
from base
group by competency
order by avg_rank, flags desc
