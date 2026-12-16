{{ config(meta={'dagster': {'ref': {'name': 'fct_forecast_hourly_latest'}}}) }}

-- Every known location should have a forward-looking forecast in gold.
select l.location_slug
from {{ ref('slv_locations') }} l
left join (
    select distinct location_slug from {{ ref('fct_forecast_hourly_latest') }}
) f using (location_slug)
where f.location_slug is null
