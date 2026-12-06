{{ config(materialized="table") }}

-- Rating movement: how often stories move between Shaky, Solid, and Nailed it.
select
    from_rating,
    to_rating,
    count(*) as moves,
    count(distinct story_id) as stories
from {{ ref("int_story_rating_history") }}
where from_rating is not null and from_rating != to_rating
group by 1, 2
order by moves desc
