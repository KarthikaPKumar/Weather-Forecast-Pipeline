{{ config(severity='warn') }}

-- Freshness check: warn if the newest forecast snapshot is more than 36 hours old,
-- i.e. the daily schedule has probably stopped running.
select max(forecast_issued_at_utc) as newest_snapshot
from {{ ref('slv_forecast_hourly') }}
having max(forecast_issued_at_utc) < (now() at time zone 'UTC') - interval 36 hour
