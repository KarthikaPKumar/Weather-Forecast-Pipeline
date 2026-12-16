{{
    config(
        materialized='incremental',
        unique_key=['run_id', 'location_slug', 'valid_at_utc'],
        incremental_strategy='delete+insert',
        on_schema_change='append_new_columns'
    )
}}

-- Every forecast snapshot, unpivoted from Open-Meteo's columnar arrays into one row
-- per (run, location, hour). Incremental: only runs not yet loaded are processed,
-- and history is never overwritten, so forecast revisions remain analysable.
--
-- Schema evolution: when a variable is added, dbt adds the column and earlier snapshots
-- keep NULL there (they never requested it), so history is not reprocessed.
-- 'sync_all_columns' is deliberately not used: it would drop a removed column and the
-- history stored in it.

{% set vars = [
    'temperature_2m', 'relative_humidity_2m', 'apparent_temperature', 'precipitation',
    'precipitation_probability', 'weather_code', 'cloud_cover',
    'wind_speed_10m', 'wind_gusts_10m', 'wind_direction_10m'
] %}

with responses as (
    select *
    from {{ ref('brz_forecast_responses') }}
    {% if is_incremental() %}
    where run_id not in (select distinct run_id from {{ this }})
    {% endif %}
),

typed as (
    select
        run_id,
        location_slug,
        location_timezone,
        ingested_at_utc,
        from_json(payload -> '$.hourly', {{ hourly_struct(vars) }}) as h
    from responses
),

unnested as (
    select
        run_id,
        location_slug,
        location_timezone,
        ingested_at_utc,
        unnest(h.time) as time_raw,
        {% for v in vars %}
        unnest(h.{{ v }}) as {{ v }}{{ "," if not loop.last }}
        {% endfor %}
    from typed
)

select
    run_id,
    location_slug,
    {{ parse_api_time('time_raw') }}                                     as valid_at_utc,
    {{ to_local(parse_api_time('time_raw'), 'location_timezone') }}      as valid_at_local,
    ingested_at_utc                                                      as forecast_issued_at_utc,
    date_diff('hour', date_trunc('hour', ingested_at_utc), {{ parse_api_time('time_raw') }})
                                                                         as lead_hours,
    temperature_2m                                                       as temperature_c,
    apparent_temperature                                                 as apparent_temperature_c,
    relative_humidity_2m                                                 as relative_humidity_pct,
    precipitation                                                        as precipitation_mm,
    precipitation_probability                                            as precipitation_probability_pct,
    weather_code::integer                                                as weather_code,
    cloud_cover                                                          as cloud_cover_pct,
    wind_speed_10m                                                       as wind_speed_kmh,
    wind_gusts_10m                                                       as wind_gusts_kmh,
    wind_direction_10m                                                   as wind_direction_deg
from unnested
