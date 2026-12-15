-- Forecast vs actual for every (location, hour, lead time) where both exist.
-- Error convention: forecast - actual (positive = forecast too high).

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
    f.wind_speed_kmh - a.wind_speed_kmh                  as wind_speed_error_kmh
from {{ ref('slv_previous_run_forecasts_hourly') }} f
join {{ ref('slv_actuals_hourly') }} a
  on a.location_slug = f.location_slug
 and a.valid_at_utc = f.valid_at_utc
