{{ config(materialized="table") }}

-- Delivery trends: weekly pace and filler averages per story.
select
    story_id,
    title,
    date_trunc('week', attempted_at)::date as week,
    count(*) as attempts,
    round(avg(wpm)::numeric, 1) as avg_wpm,
    round(avg(filler_count)::numeric, 1) as avg_fillers
from {{ ref("int_attempt_scores") }}
where wpm is not null
group by 1, 2, 3
order by 1, 3
