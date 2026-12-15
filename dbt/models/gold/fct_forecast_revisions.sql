-- How much did our own forecast snapshots change for the same hour as it approached?
-- Built purely from the snapshots this pipeline has accumulated, so it grows richer
-- the longer the pipeline runs (one snapshot per scheduled run).

with snapshots as (
    select
        location_slug,
        valid_at_utc,
        valid_at_local,
        forecast_issued_at_utc,
        lead_hours,
        temperature_c,
        precipitation_mm
    from {{ ref('slv_forecast_hourly') }}
    where lead_hours >= 0
)

select
    location_slug,
    valid_at_utc,
    valid_at_local,
    count(*)                                                        as snapshot_count,
    max(lead_hours)                                                 as earliest_lead_hours,
    min(lead_hours)                                                 as latest_lead_hours,
    arg_min(temperature_c, forecast_issued_at_utc)                  as first_forecast_temperature_c,
    arg_max(temperature_c, forecast_issued_at_utc)                  as latest_forecast_temperature_c,
    round(arg_max(temperature_c, forecast_issued_at_utc)
        - arg_min(temperature_c, forecast_issued_at_utc), 1)        as temperature_revision_c,
    round(max(temperature_c) - min(temperature_c), 1)               as temperature_spread_c,
    round(arg_max(precipitation_mm, forecast_issued_at_utc)
        - arg_min(precipitation_mm, forecast_issued_at_utc), 1)     as precipitation_revision_mm
from snapshots
group by location_slug, valid_at_utc, valid_at_local
having count(*) >= 2
