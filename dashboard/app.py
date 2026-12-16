"""Streamlit dashboard over the gold layer.

Run:  uv run streamlit run dashboard/app.py   ->  http://localhost:8501
"""

import os
import time
from pathlib import Path

import altair as alt
import duckdb
import pandas as pd
import streamlit as st

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DB_PATH = Path(os.environ.get("WEATHER_DUCKDB_PATH", "data/warehouse.duckdb"))
if not DB_PATH.is_absolute():
    DB_PATH = PROJECT_ROOT / DB_PATH

KIND_COLORS = alt.Scale(
    domain=["observed", "recent", "forecast"], range=["#1f6feb", "#6e7781", "#c2410c"]
)

st.set_page_config(page_title="Weather Forecast Pipeline", page_icon="🌦", layout="wide")


@st.cache_data(ttl=60)
def query(sql: str, params: tuple = ()) -> pd.DataFrame:
    # DuckDB allows one writer at a time: retry briefly if a pipeline run holds the lock.
    for attempt in range(5):
        try:
            with duckdb.connect(str(DB_PATH), read_only=True) as con:
                return con.execute(sql, list(params)).df()
        except duckdb.IOException:
            if attempt == 4:
                raise
            time.sleep(1.5)
    raise RuntimeError("unreachable")


if not DB_PATH.exists():
    st.error(f"No warehouse found at `{DB_PATH}`. Run `make run` first.")
    st.stop()

st.title("🌦 Weather Forecast Pipeline")
st.caption("Gold layer of the Open-Meteo medallion pipeline · DuckDB + dbt + Dagster")

locations = query("select location_slug, location_name from silver.slv_locations order by 2")
names = dict(zip(locations.location_name, locations.location_slug, strict=True))
city = st.sidebar.selectbox("City", list(names))
slug = names[city]
issued = query(
    "select max(forecast_issued_at_utc) as t from gold.fct_forecast_hourly_latest "
    "where location_slug = ?",
    (slug,),
).t.iloc[0]
st.sidebar.markdown(f"**Latest forecast issued:** {issued:%Y-%m-%d %H:%M} UTC")

tab_daily, tab_hourly, tab_accuracy, tab_league = st.tabs(
    ["Daily", "Next 48 hours", "Forecast accuracy", "City league table"]
)

# --------------------------------------------------------------------------- daily
with tab_daily:
    daily = query(
        "select * from gold.fct_daily_weather where location_slug = ? order by local_date",
        (slug,),
    )
    today = daily[daily.data_kind == "forecast"].head(1)
    if not today.empty:
        r = today.iloc[0]
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Today max / min", f"{r.temperature_max_c:.0f}° / {r.temperature_min_c:.0f}°")
        c2.metric("Rain", f"{r.precipitation_sum_mm:.1f} mm")
        c3.metric("Max gust", f"{r.wind_gusts_max_kmh:.0f} km/h")
        c4.metric("Conditions", r.weather_description or "—")

    base = alt.Chart(daily).encode(x=alt.X("local_date:T", title=None))
    band = base.mark_area(opacity=0.25).encode(
        y=alt.Y("temperature_min_c:Q", title="Temperature (°C)"),
        y2="temperature_max_c:Q",
        color=alt.Color("data_kind:N", scale=KIND_COLORS, title="Source"),
    )
    mean = base.mark_line(point=True).encode(
        y="temperature_mean_c:Q",
        color=alt.Color("data_kind:N", scale=KIND_COLORS),
        tooltip=[
            "local_date:T",
            "data_kind",
            "temperature_min_c",
            "temperature_max_c",
            "precipitation_sum_mm",
            "weather_description",
        ],
    )
    st.altair_chart((band + mean).properties(height=320), width="stretch")

    rain = base.mark_bar().encode(
        y=alt.Y("precipitation_sum_mm:Q", title="Precipitation (mm)"),
        color=alt.Color("data_kind:N", scale=KIND_COLORS, legend=None),
    )
    st.altair_chart(rain.properties(height=180), width="stretch")
    st.caption(
        "observed = reanalysis actuals · recent = model estimate bridging the ~5 day "
        "archive delay · forecast = latest forecast snapshot"
    )

# --------------------------------------------------------------------------- hourly
with tab_hourly:
    hourly = query(
        """
        select valid_at_local, temperature_c, apparent_temperature_c, precipitation_mm,
               precipitation_probability_pct, wind_speed_kmh, weather_description
        from gold.fct_forecast_hourly_latest
        where location_slug = ? and lead_hours < 48
        order by valid_at_local
        """,
        (slug,),
    )
    temp = (
        alt.Chart(
            hourly.melt(
                id_vars="valid_at_local",
                value_vars=["temperature_c", "apparent_temperature_c"],
                var_name="measure",
                value_name="°C",
            )
        )
        .mark_line()
        .encode(x=alt.X("valid_at_local:T", title="Local time"), y="°C:Q", color="measure:N")
    )
    prob = (
        alt.Chart(hourly)
        .mark_bar(opacity=0.5)
        .encode(
            x="valid_at_local:T",
            y=alt.Y("precipitation_probability_pct:Q", title="Rain probability (%)"),
        )
    )
    st.altair_chart(temp.properties(height=280), width="stretch")
    st.altair_chart(prob.properties(height=160), width="stretch")
    st.dataframe(hourly, hide_index=True, width="stretch")

# --------------------------------------------------------------------------- accuracy
with tab_accuracy:
    acc = query("select * from gold.agg_forecast_accuracy order by location_name, lead_days")
    if acc.empty:
        st.info("No overlap between forecasts and actuals yet.")
    else:
        st.markdown(
            "How far off was the forecast, depending on **how many days ahead** it was made? "
            "Compares forecasts issued 1-7 days ahead with observed reanalysis values. "
            "Skill vs persistence: 1 = perfect, 0 = no better than \"same as N days ago\"."
        )
        metric = st.radio(
            "Metric",
            [
                "temperature_mae_c",
                "temperature_skill_vs_persistence",
                "temperature_bias_c",
                "wet_dry_accuracy_pct",
                "wind_speed_mae_kmh",
            ],
            horizontal=True,
        )
        chart = (
            alt.Chart(acc)
            .mark_line(point=True)
            .encode(
                x=alt.X("lead_days:O", title="Forecast lead time (days)"),
                y=alt.Y(f"{metric}:Q"),
                color=alt.Color("location_name:N", title="City"),
                strokeWidth=alt.condition(
                    alt.datum.location_name == city, alt.value(4), alt.value(1.5)
                ),
                tooltip=["location_name", "lead_days", "hours_compared", metric],
            )
        )
        st.altair_chart(chart.properties(height=360), width="stretch")
        st.dataframe(acc[acc.location_slug == slug], hide_index=True, width="stretch")

# --------------------------------------------------------------------------- league table
with tab_league:
    weeks = query(
        "select distinct week_start from gold.mart_city_weekly_summary order by 1 desc"
    ).week_start
    weeks = list(weeks)
    this_week = pd.Timestamp.today().normalize() - pd.Timedelta(days=pd.Timestamp.today().weekday())
    default = next((i for i, w in enumerate(weeks) if pd.Timestamp(w) == this_week), 0)
    week = st.selectbox(
        "Week starting", weeks, index=default, format_func=lambda d: f"{d:%a %d %b %Y}"
    )
    league = query(
        """
        select location_name as city, days_covered, forecast_days, avg_daily_max_c,
               avg_daily_min_c, total_precipitation_mm, rainy_days, max_gust_kmh,
               warmest_rank, wettest_rank, windiest_rank
        from gold.mart_city_weekly_summary where week_start = ? order by warmest_rank
        """,
        (week,),
    )
    st.dataframe(league, hide_index=True, width="stretch")
