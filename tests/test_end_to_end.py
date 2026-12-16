"""Drive the whole pipeline (ingest -> dbt build) against the fake API, no network."""

from datetime import UTC, datetime, timedelta

import duckdb
import pytest

from weather_pipeline.bronze import ingest
from weather_pipeline.cli import run_dbt

pytestmark = pytest.mark.e2e


@pytest.fixture(scope="module")
def warehouse(tmp_path_factory):
    """Build the warehouse once for every test in this module."""
    mp = pytest.MonkeyPatch()
    root = tmp_path_factory.mktemp("e2e")
    mp.setenv("WEATHER_BRONZE_DIR", str(root / "bronze"))
    mp.setenv("WEATHER_DUCKDB_PATH", str(root / "warehouse.duckdb"))
    mp.setenv("WEATHER_LOOKBACK_DAYS", "21")
    mp.setenv("DBT_SEND_ANONYMOUS_USAGE_STATS", "false")

    import re

    import responses
    from fake_openmeteo import responses_callback

    from weather_pipeline.config import Location, Settings

    settings = Settings()
    locations = [
        Location("melbourne", "Melbourne", "AU", -37.8136, 144.9631, "Australia/Melbourne"),
        Location("perth", "Perth", "AU", -31.9505, 115.8605, "Australia/Perth"),
    ]
    now = datetime.now(UTC).replace(minute=5, second=0, microsecond=0)
    pattern = re.compile(r"https://[a-z-]*\.?open-meteo\.com/.*")

    # Two days of forecast snapshots, then a full load today.
    for days_ago, sources in (
        (2, ["forecast"]),
        (1, ["forecast"]),
        (0, ["forecast", "archive", "previous_runs"]),
    ):
        t = now - timedelta(days=days_ago)
        with responses.RequestsMock() as rs:
            rs.add_callback(responses.GET, pattern, callback=responses_callback(t.date()))
            ingest(sources, settings, locations, now=t)

    assert run_dbt(settings, ["build"]) == 0, "dbt build (models + data tests) failed"
    # Re-running must be idempotent (incremental model + rebuilt tables).
    assert run_dbt(settings, ["build"]) == 0, "second dbt build failed"

    con = duckdb.connect(str(settings.duckdb_path), read_only=True)
    yield con
    con.close()
    mp.undo()


def scalar(con, sql):
    return con.execute(sql).fetchone()[0]


def test_every_layer_populated(warehouse):
    for table in [
        "bronze.brz_forecast_responses",
        "silver.slv_forecast_hourly",
        "silver.slv_actuals_hourly",
        "silver.slv_previous_run_forecasts_hourly",
        "gold.fct_daily_weather",
        "gold.fct_forecast_hourly_latest",
        "gold.agg_forecast_accuracy",
        "gold.fct_forecast_revisions",
        "gold.mart_city_weekly_summary",
    ]:
        assert scalar(warehouse, f"select count(*) from {table}") > 0, table


def test_forecast_snapshots_accumulate_without_duplicates(warehouse):
    assert scalar(warehouse, "select count(distinct run_id) from silver.slv_forecast_hourly") == 3
    assert scalar(warehouse, "select count(*) from bronze.brz_forecast_responses") == 6


def test_daily_series_is_continuous(warehouse):
    gaps = warehouse.execute(
        """
        select location_slug, count(*) as days,
               date_diff('day', min(local_date), max(local_date)) + 1 as span
        from gold.fct_daily_weather group by 1
        """
    ).fetchall()
    for slug, days, span in gaps:
        assert days == span, f"{slug}: gap in daily series"
    kinds = {
        r[0]
        for r in warehouse.execute(
            "select distinct data_kind from gold.fct_daily_weather"
        ).fetchall()
    }
    assert kinds == {"observed", "recent", "forecast"}


def test_accuracy_degrades_with_lead_time(warehouse):
    mae = [
        r[0]
        for r in warehouse.execute(
            "select avg(temperature_mae_c) from gold.agg_forecast_accuracy "
            "group by lead_days order by lead_days"
        ).fetchall()
    ]
    assert len(mae) == 7
    assert mae == sorted(mae), "fake API error grows with lead time; mart must reflect that"


def test_local_time_conversion(warehouse):
    offset = scalar(
        warehouse,
        "select distinct date_diff('hour', valid_at_utc, valid_at_local) "
        "from silver.slv_actuals_hourly where location_slug = 'perth'",
    )
    assert offset == 8  # Perth has no DST


def test_skill_vs_persistence_is_computed(warehouse):
    rows = warehouse.execute(
        "select lead_days, hours_with_persistence, temperature_skill_vs_persistence "
        "from gold.agg_forecast_accuracy order by location_slug, lead_days"
    ).fetchall()
    assert rows
    for lead, n, skill in rows:
        assert n > 0, f"lead {lead}: no hours with a persistence baseline"
        assert skill is not None and skill <= 1
