-- Forecasts issued N days (1..7) before each hour, reshaped from wide
-- "<var>_previous_dayN" arrays into one row per (location, hour, lead_days).

{% set base_vars = ['temperature_2m', 'precipitation', 'wind_speed_10m'] %}
{% set lead_days = range(1, 8) %}
{% set wide_vars = [] %}
{% for v in base_vars %}{% for n in lead_days %}{% do wide_vars.append(v ~ '_previous_day' ~ n) %}{% endfor %}{% endfor %}

with typed as (
    select
        run_id,
        location_slug,
        location_timezone,
        ingested_at_utc,
        from_json(payload -> '$.hourly', {{ hourly_struct(wide_vars) }}) as h
    from {{ ref('brz_previous_runs_responses') }}
),

wide as (
    select
        run_id,
        location_slug,
        location_timezone,
        ingested_at_utc,
        unnest(h.time) as time_raw,
        {% for v in wide_vars %}
        unnest(h.{{ v }}) as {{ v }}{{ "," if not loop.last }}
        {% endfor %}
    from typed
),

long as (
    {% for n in lead_days %}
    select
        run_id,
        location_slug,
        location_timezone,
        ingested_at_utc,
        time_raw,
        {{ n }} as lead_days,
        temperature_2m_previous_day{{ n }}  as temperature_c,
        precipitation_previous_day{{ n }}   as precipitation_mm,
        wind_speed_10m_previous_day{{ n }}  as wind_speed_kmh
    from wide
    {{ "union all" if not loop.last }}
    {% endfor %}
),

latest as (
    select *
    from long
    where temperature_c is not null
       or precipitation_mm is not null
       or wind_speed_kmh is not null
    qualify row_number() over (
        partition by location_slug, time_raw, lead_days
        order by ingested_at_utc desc, run_id desc
    ) = 1
)

select
    location_slug,
    {{ parse_api_time('time_raw') }}                                     as valid_at_utc,
    {{ to_local(parse_api_time('time_raw'), 'location_timezone') }}      as valid_at_local,
    lead_days,
    temperature_c,
    precipitation_mm,
    wind_speed_kmh,
    run_id                                                               as loaded_by_run_id,
    ingested_at_utc                                                      as loaded_at_utc
from latest
