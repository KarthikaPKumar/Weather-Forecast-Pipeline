{#- Fails when any combination of the given columns appears more than once. -#}
{% test unique_combination(model, combination_of_columns) %}
select {{ combination_of_columns | join(', ') }}, count(*) as n
from {{ model }}
group by {{ combination_of_columns | join(', ') }}
having count(*) > 1
{% endtest %}


{#- Fails for non-null values outside [min_value, max_value]. -#}
{% test value_between(model, column_name, min_value, max_value) %}
select {{ column_name }}
from {{ model }}
where {{ column_name }} is not null
  and ({{ column_name }} < {{ min_value }} or {{ column_name }} > {{ max_value }})
{% endtest %}


{#- Fails when the model has fewer than min_rows rows. -#}
{% test min_row_count(model, min_rows) %}
select n from (select count(*) as n from {{ model }}) where n < {{ min_rows }}
{% endtest %}
