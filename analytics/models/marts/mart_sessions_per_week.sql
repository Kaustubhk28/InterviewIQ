{{ config(materialized="table") }}

-- Practice cadence: sessions started and completed per week.
select
    date_trunc('week', created_at)::date as week,
    count(*) as sessions_started,
    sum(case when status = 'completed' then 1 else 0 end) as sessions_completed,
    round(avg(overall_score)::numeric, 1) as avg_overall_score
from {{ ref("stg_sessions") }}
group by 1
order by 1
