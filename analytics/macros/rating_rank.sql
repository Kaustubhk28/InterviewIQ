{% macro rating_rank(column) %}
    case {{ column }}
        when 'Shaky' then 0
        when 'Solid' then 1
        when 'Nailed it' then 2
    end
{% endmacro %}
