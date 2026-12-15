-- Observed (reanalysis) hourly weather. Each run re-loads a rolling window, and
-- reanalysis values can be revised, so we keep the most recently ingested value
-- for every (location, hour).

{% set vars = [
    'temperature_2m', 'relative_humidity_2m', 'apparent_temperature', 'precipitation',
    'weather_code', 'cloud_cover', 'wind_speed_10m', 'wind_gusts_10m', 'wind_direction_10m'
] %}

with typed as (
    select
        run_id,
        location_slug,
        location_timezone,
        ingested_at_utc,
        from_json(payload -> '$.hourly', {{ hourly_struct(vars) }}) as h
    from {{ ref('brz_archive_responses') }}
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
),

latest as (
    select *
    from unnested
    -- Reanalysis sometimes returns trailing nulls for the most recent hours; ignore them
    -- so they never overwrite a real value loaded earlier.
    where temperature_2m is not null
    qualify row_number() over (
        partition by location_slug, time_raw
        order by ingested_at_utc desc, run_id desc
    ) = 1
)

select
    location_slug,
    {{ parse_api_time('time_raw') }}                                     as valid_at_utc,
    {{ to_local(parse_api_time('time_raw'), 'location_timezone') }}      as valid_at_local,
    temperature_2m                                                       as temperature_c,
    apparent_temperature                                                 as apparent_temperature_c,
    relative_humidity_2m                                                 as relative_humidity_pct,
    precipitation                                                        as precipitation_mm,
    weather_code::integer                                                as weather_code,
    cloud_cover                                                          as cloud_cover_pct,
    wind_speed_10m                                                       as wind_speed_kmh,
    wind_gusts_10m                                                       as wind_gusts_kmh,
    wind_direction_10m                                                   as wind_direction_deg,
    run_id                                                               as loaded_by_run_id,
    ingested_at_utc                                                      as loaded_at_utc
from latest
