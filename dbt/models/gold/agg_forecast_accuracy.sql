-- How accurate is the forecast, by location and by how far ahead it was made?
-- Answers "can I trust a 5-day forecast for Hobart as much as a 1-day one for Perth?"

select
    e.location_slug,
    l.location_name,
    e.lead_days,
    count(*)                                                    as hours_compared,
    min(e.valid_at_local)::date                                 as period_start_local,
    max(e.valid_at_local)::date                                 as period_end_local,
    round(avg(abs(e.temperature_error_c)), 2)                   as temperature_mae_c,
    round(avg(e.temperature_error_c), 2)                        as temperature_bias_c,
    round(sqrt(avg(e.temperature_error_c ^ 2)), 2)              as temperature_rmse_c,
    round(avg((abs(e.temperature_error_c) <= 2)::int) * 100, 1) as pct_within_2c,
    round(avg(abs(e.precipitation_error_mm)), 3)                as precipitation_mae_mm,
    round(avg(e.wet_dry_correct::int) * 100, 1)                 as wet_dry_accuracy_pct,
    round(avg(abs(e.wind_speed_error_kmh)), 2)                  as wind_speed_mae_kmh
from {{ ref('fct_forecast_error_hourly') }} e
join {{ ref('slv_locations') }} l on l.location_slug = e.location_slug
where e.temperature_error_c is not null
group by all
