-- One row per location per local calendar day, stitched from three sources in order
-- of trust:
--   observed : reanalysis actuals (archive API, ~5 days behind real time)
--   recent   : past days covered only by the latest forecast run's past_days estimate
--              (bridges the archive delay so the series has no gap)
--   forecast : days from today onwards, from the latest forecast run
-- Only complete days (>= var('min_hours_per_day') hourly values) are kept, so
-- partial edge days at the start/end of an API window never show misleading totals.

{% set wet = var('wet_hour_threshold_mm') %}

with latest_run as (
    select location_slug, max(forecast_issued_at_utc) as forecast_issued_at_utc
    from {{ ref('slv_forecast_hourly') }}
    group by location_slug
),

hourly as (
    select
        location_slug,
        valid_at_local::date      as local_date,
        'observed'                as source_kind,
        null::integer             as lead_hours,
        temperature_c,
        precipitation_mm,
        wind_speed_kmh,
        wind_gusts_kmh,
        weather_code,
        null::double              as precipitation_probability_pct
    from {{ ref('slv_actuals_hourly') }}

    union all

    select
        f.location_slug,
        f.valid_at_local::date,
        'model',
        f.lead_hours,
        f.temperature_c,
        f.precipitation_mm,
        f.wind_speed_kmh,
        f.wind_gusts_kmh,
        f.weather_code,
        f.precipitation_probability_pct
    from {{ ref('slv_forecast_hourly') }} f
    join latest_run r
      on f.location_slug = r.location_slug
     and f.forecast_issued_at_utc = r.forecast_issued_at_utc
),

daily as (
    select
        location_slug,
        local_date,
        case
            when source_kind = 'observed' then 'observed'
            when max(lead_hours) < 0 then 'recent'
            else 'forecast'
        end                                                 as data_kind,
        count(*)                                            as hours_covered,
        round(min(temperature_c), 1)                        as temperature_min_c,
        round(max(temperature_c), 1)                        as temperature_max_c,
        round(avg(temperature_c), 1)                        as temperature_mean_c,
        round(sum(precipitation_mm), 1)                     as precipitation_sum_mm,
        count(*) filter (where precipitation_mm >= {{ wet }}) as wet_hours,
        max(precipitation_probability_pct)                  as precipitation_probability_max_pct,
        round(avg(wind_speed_kmh), 1)                       as wind_speed_mean_kmh,
        round(max(wind_gusts_kmh), 1)                       as wind_gusts_max_kmh,
        -- Same convention as Open-Meteo's daily weather_code: the most severe
        -- condition of the day (WMO codes increase with severity), so a day with
        -- a heavy shower is not labelled "Clear sky" just because most hours were.
        max(weather_code)                                   as weather_code
    from hourly
    group by location_slug, local_date, source_kind
    having count(*) >= {{ var('min_hours_per_day') }}
),

preferred as (
    select *
    from daily
    qualify row_number() over (
        partition by location_slug, local_date
        order by case data_kind when 'observed' then 0 when 'recent' then 1 else 2 end
    ) = 1
)

select
    p.location_slug,
    l.location_name,
    p.local_date,
    p.data_kind,
    p.hours_covered,
    p.temperature_min_c,
    p.temperature_max_c,
    p.temperature_mean_c,
    p.precipitation_sum_mm,
    p.wet_hours,
    p.precipitation_probability_max_pct,
    p.wind_speed_mean_kmh,
    p.wind_gusts_max_kmh,
    p.weather_code,
    w.description                as weather_description,
    w.category                   as weather_category
from preferred p
join {{ ref('slv_locations') }} l on l.location_slug = p.location_slug
left join {{ ref('wmo_weather_codes') }} w on w.weather_code = p.weather_code
