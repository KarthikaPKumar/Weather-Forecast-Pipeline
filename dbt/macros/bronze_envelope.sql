{#- Expose one bronze landing file (one API response) as one row: the envelope
    metadata as typed columns plus the untouched payload as JSON. -#}
{% macro bronze_envelope(source_table) %}
select
    json ->> '$._meta.run_id'                                   as run_id,
    json ->> '$._meta.source'                                   as source_name,
    (json ->> '$._meta.ingested_at')::timestamptz at time zone 'UTC'
                                                                as ingested_at_utc,
    json ->> '$._meta.location_slug'                            as location_slug,
    json ->> '$._meta.location_name'                            as location_name,
    json ->> '$._meta.country'                                  as country,
    json ->> '$._meta.location_timezone'                        as location_timezone,
    (json ->> '$._meta.requested_latitude')::double             as requested_latitude,
    (json ->> '$._meta.requested_longitude')::double            as requested_longitude,
    (json ->> '$._meta.http_status')::integer                   as http_status,
    (json ->> '$._meta.envelope_version')::integer              as envelope_version,
    json -> '$._meta.request_params'                            as request_params,
    json -> '$.payload'                                         as payload,
    filename                                                    as source_file
from {{ source_table }}
{% endmacro %}


{#- Typed JSON structure for an Open-Meteo "hourly" block: time + numeric arrays. -#}
{% macro hourly_struct(variables) -%}
'{"time": ["VARCHAR"]{% for v in variables %}, "{{ v }}": ["DOUBLE"]{% endfor %}}'
{%- endmacro %}


{#- Open-Meteo timestamps are "YYYY-MM-DDTHH:MM" in UTC (we request timezone=GMT). -#}
{% macro parse_api_time(col) -%}
strptime({{ col }}, '%Y-%m-%dT%H:%M')
{%- endmacro %}


{#- Convert a naive UTC timestamp into the location's local wall-clock time. -#}
{% macro to_local(ts_utc, tz_col) -%}
timezone({{ tz_col }}, {{ ts_utc }} at time zone 'UTC')
{%- endmacro %}
