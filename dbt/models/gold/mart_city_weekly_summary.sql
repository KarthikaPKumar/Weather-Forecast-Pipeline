-- Weekly city league table: which city was (or will be) warmest, wettest, windiest?

with weekly as (
    select
        location_slug,
        location_name,
        date_trunc('week', local_date)::date                    as week_start,
        count(*)                                                as days_covered,
        count(*) filter (where data_kind = 'forecast')          as forecast_days,
        round(avg(temperature_max_c), 1)                        as avg_daily_max_c,
        round(avg(temperature_min_c), 1)                        as avg_daily_min_c,
        max(temperature_max_c)                                  as hottest_c,
        min(temperature_min_c)                                  as coldest_c,
        round(sum(precipitation_sum_mm), 1)                     as total_precipitation_mm,
        count(*) filter (where precipitation_sum_mm >= 1)       as rainy_days,
        max(wind_gusts_max_kmh)                                 as max_gust_kmh
    from {{ ref('fct_daily_weather') }}
    group by all
)

select
    *,
    rank() over (partition by week_start order by avg_daily_max_c desc)        as warmest_rank,
    rank() over (partition by week_start order by total_precipitation_mm desc) as wettest_rank,
    rank() over (partition by week_start order by max_gust_kmh desc)           as windiest_rank
from weekly
