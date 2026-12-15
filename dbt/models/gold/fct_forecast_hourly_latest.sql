-- The most recent forecast for each location, from the current hour onwards,
-- enriched with weather descriptions. This is what a "weather app" would show.

with latest_run as (
    select location_slug, max(forecast_issued_at_utc) as forecast_issued_at_utc
    from {{ ref('slv_forecast_hourly') }}
    group by location_slug
)

select
    f.location_slug,
    l.location_name,
    f.valid_at_utc,
    f.valid_at_local,
    f.valid_at_local::date                       as local_date,
    f.forecast_issued_at_utc,
    f.lead_hours,
    f.temperature_c,
    f.apparent_temperature_c,
    f.relative_humidity_pct,
    f.precipitation_mm,
    f.precipitation_probability_pct,
    f.weather_code,
    w.description                                as weather_description,
    w.category                                   as weather_category,
    f.cloud_cover_pct,
    f.wind_speed_kmh,
    f.wind_gusts_kmh,
    f.wind_direction_deg,
    f.run_id
from {{ ref('slv_forecast_hourly') }} f
join latest_run r
  on f.location_slug = r.location_slug
 and f.forecast_issued_at_utc = r.forecast_issued_at_utc
join {{ ref('slv_locations') }} l on l.location_slug = f.location_slug
left join {{ ref('wmo_weather_codes') }} w on w.weather_code = f.weather_code
where f.lead_hours >= 0
