-- Forecast vs actual for every (location, hour, lead time) where both exist.
-- Error convention: forecast - actual (positive = forecast too high).
--
-- Persistence baseline: "the weather will be what it was at the same hour, lead_days
-- earlier". A forecast is only skilful if it beats this naive guess, so the actual from
-- 24 x lead_days hours before each target hour is carried alongside it. Same hour of day
-- keeps the daily temperature cycle aligned.
-- Caveat: archive actuals arrive ~5 days late, so strictly this is the standard
-- verification convention (observation at issue time assumed available), not a
-- baseline that was literally available to a forecaster at the time.

{% set wet = var('wet_hour_threshold_mm') %}

select
    f.location_slug,
    f.valid_at_utc,
    f.valid_at_local,
    f.lead_days,
    f.temperature_c                                      as forecast_temperature_c,
    a.temperature_c                                      as actual_temperature_c,
    f.temperature_c - a.temperature_c                    as temperature_error_c,
    f.precipitation_mm                                   as forecast_precipitation_mm,
    a.precipitation_mm                                   as actual_precipitation_mm,
    f.precipitation_mm - a.precipitation_mm              as precipitation_error_mm,
    (f.precipitation_mm >= {{ wet }}) = (a.precipitation_mm >= {{ wet }})
                                                         as wet_dry_correct,
    f.wind_speed_kmh                                     as forecast_wind_speed_kmh,
    a.wind_speed_kmh                                     as actual_wind_speed_kmh,
    f.wind_speed_kmh - a.wind_speed_kmh                  as wind_speed_error_kmh,
    p.temperature_c                                      as persistence_temperature_c,
    p.temperature_c - a.temperature_c                    as persistence_temperature_error_c
from {{ ref('slv_previous_run_forecasts_hourly') }} f
join {{ ref('slv_actuals_hourly') }} a
  on a.location_slug = f.location_slug
 and a.valid_at_utc = f.valid_at_utc
left join {{ ref('slv_actuals_hourly') }} p
  on p.location_slug = f.location_slug
 and p.valid_at_utc = f.valid_at_utc - to_hours(24 * f.lead_days)
