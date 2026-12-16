-- How accurate is the forecast, by location and by how far ahead it was made?
-- Answers "can I trust a 5-day forecast for Hobart as much as a 1-day one for Perth?"
--
-- Skill vs persistence = 1 - (model error / persistence error), scored only on hours
-- where both exist so the comparison is like for like. Errors are summed before
-- dividing (a ratio of totals), which stays stable when single-hour errors are near 0.
-- 1 = perfect, 0 = no better than "same as N days ago", negative = worse than it.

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
    round(avg(abs(e.wind_speed_error_kmh)), 2)                  as wind_speed_mae_kmh,
    count(e.persistence_temperature_error_c)                    as hours_with_persistence,
    round(avg(abs(e.persistence_temperature_error_c)), 2)       as persistence_temperature_mae_c,
    round(
        1 - sum(abs(e.temperature_error_c))
                filter (where e.persistence_temperature_error_c is not null)
            / nullif(sum(abs(e.persistence_temperature_error_c)), 0),
        3
    )                                                           as temperature_skill_vs_persistence
from {{ ref('fct_forecast_error_hourly') }} e
join {{ ref('slv_locations') }} l on l.location_slug = e.location_slug
where e.temperature_error_c is not null
group by all
