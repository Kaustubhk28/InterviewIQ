{{ config(materialized="view") }}

-- Every attempt with the rating that came before it on the same story.
select
    story_id,
    lag(rating_after) over (partition by story_id order by attempted_at) as from_rating,
    rating_after as to_rating,
    attempted_at as changed_at
from {{ ref("stg_story_attempts") }}
