{{ config(materialized="view") }}

-- One row per tracker role the user interviews for.
select
    id::uuid as jd_id,
    user_id::uuid as user_id,
    company_name::text as company_name,
    role_title::text as role_title,
    seniority_level::text as seniority_level,
    required_skills as required_skills,
    tech_stack as tech_stack,
    is_active::boolean as is_active,
    created_at::timestamptz as created_at
from {{ source("roles", "job_descriptions") }}
