{{ config(materialized="table") }}

-- Company prep: sessions and scores grouped by the tracker role they prepared for.
select
    j.jd_id,
    j.role_title,
    j.company_name,
    count(distinct s.session_id) as sessions,
    sum(case when s.status = 'completed' then 1 else 0 end) as sessions_completed,
    round(avg(s.overall_score)::numeric, 1) as avg_overall_score,
    coalesce(g.open_gaps, 0) as open_gaps
from {{ ref("stg_job_descriptions") }} as j
left join {{ ref("stg_sessions") }} as s on s.job_description_id = j.jd_id
left join (
    select job_description_id, count(*) filter (where match_type = 'gap') as open_gaps
    from {{ ref("stg_skill_gaps") }}
    group by job_description_id
) as g on g.job_description_id = j.jd_id
group by j.jd_id, j.role_title, j.company_name, g.open_gaps
order by sessions desc
