-- Total scores live on the 0-100 scale. Any row outside it is bad data.
select answer_id, total_score
from {{ ref("stg_answers") }}
where total_score is not null and (total_score < 0 or total_score > 100)
