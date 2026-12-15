-- Location dimension, derived from the envelope metadata of the most recent
-- response for each location (config/locations.yml is the upstream source of truth).
-- Grid-cell coordinates/elevation come from the API payload itself.

with all_responses as (
    select location_slug, location_name, country, location_timezone,
           requested_latitude, requested_longitude, payload, ingested_at_utc
    from {{ ref('brz_forecast_responses') }}
    union all
    select location_slug, location_name, country, location_timezone,
           requested_latitude, requested_longitude, payload, ingested_at_utc
    from {{ ref('brz_archive_responses') }}
    union all
    select location_slug, location_name, country, location_timezone,
           requested_latitude, requested_longitude, payload, ingested_at_utc
    from {{ ref('brz_previous_runs_responses') }}
)

select
    location_slug,
    location_name,
    country,
    location_timezone,
    requested_latitude                          as latitude,
    requested_longitude                         as longitude,
    (payload ->> '$.latitude')::double          as grid_latitude,
    (payload ->> '$.longitude')::double         as grid_longitude,
    (payload ->> '$.elevation')::double         as elevation_m,
    ingested_at_utc                             as last_seen_at_utc
from all_responses
qualify row_number() over (partition by location_slug order by ingested_at_utc desc) = 1
