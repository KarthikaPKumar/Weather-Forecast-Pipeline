-- Actuals must never be in the future: that would mean a forecast leaked into
-- the "observed" path or a timezone bug shifted timestamps.
select location_slug, valid_at_utc
from {{ ref('slv_actuals_hourly') }}
where valid_at_utc > (now() at time zone 'UTC') + interval 1 hour
