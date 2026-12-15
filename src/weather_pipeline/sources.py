"""Definitions of the three Open-Meteo endpoints the pipeline lands into bronze.

* ``forecast``       – the live forecast. Every run is kept as a new snapshot so we can
                       see how forecasts for the same hour evolve over time.
* ``archive``        – observed/reanalysis weather (ERA5 family). Used as "actuals".
                       Has a few days of delay, so each run re-loads a rolling window.
* ``previous_runs``  – what the model predicted 1..7 days before each hour. Lets the
                       accuracy mart be backfilled immediately instead of waiting a week
                       for our own forecast snapshots to mature.

All requests use ``timezone=GMT`` so timestamps are UTC end to end; local time is
derived in silver from the location's configured IANA timezone.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

from weather_pipeline.config import Location, Settings

FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
ARCHIVE_URL = "https://archive-api.open-meteo.com/v1/archive"
PREVIOUS_RUNS_URL = "https://previous-runs-api.open-meteo.com/v1/forecast"

# Hourly variables. Keep in sync with the typed schemas in the dbt silver models.
FORECAST_HOURLY = [
    "temperature_2m",
    "relative_humidity_2m",
    "apparent_temperature",
    "precipitation",
    "precipitation_probability",
    "weather_code",
    "cloud_cover",
    "wind_speed_10m",
    "wind_gusts_10m",
    "wind_direction_10m",
]

ARCHIVE_HOURLY = [v for v in FORECAST_HOURLY if v != "precipitation_probability"]

PREVIOUS_RUN_BASE_VARS = ["temperature_2m", "precipitation", "wind_speed_10m"]
PREVIOUS_RUN_LEAD_DAYS = range(1, 8)
PREVIOUS_RUNS_HOURLY = [
    f"{var}_previous_day{n}" for var in PREVIOUS_RUN_BASE_VARS for n in PREVIOUS_RUN_LEAD_DAYS
]

# ERA5-based archive data is typically ~5 days behind real time.
ARCHIVE_DELAY_DAYS = 5


@dataclass(frozen=True)
class Source:
    name: str
    url: str
    build_params: Callable[[Location, Settings, date], dict[str, Any]]


def _base_params(location: Location) -> dict[str, Any]:
    return {
        "latitude": location.latitude,
        "longitude": location.longitude,
        "timezone": "GMT",
    }


def _forecast_params(location: Location, settings: Settings, today: date) -> dict[str, Any]:
    return {
        **_base_params(location),
        "hourly": ",".join(FORECAST_HOURLY),
        "forecast_days": settings.forecast_days,
        # Also return the model's best estimate for the last few days, so the daily
        # mart has no gap between the end of the (delayed) archive and today.
        "past_days": ARCHIVE_DELAY_DAYS + 1,
    }


def _archive_params(location: Location, settings: Settings, today: date) -> dict[str, Any]:
    end = today - timedelta(days=ARCHIVE_DELAY_DAYS)
    start = end - timedelta(days=settings.lookback_days - 1)
    return {
        **_base_params(location),
        "hourly": ",".join(ARCHIVE_HOURLY),
        "start_date": start.isoformat(),
        "end_date": end.isoformat(),
    }


def _previous_runs_params(location: Location, settings: Settings, today: date) -> dict[str, Any]:
    return {
        **_base_params(location),
        "hourly": ",".join(PREVIOUS_RUNS_HOURLY),
        "past_days": settings.lookback_days,
        "forecast_days": 1,
    }


SOURCES: dict[str, Source] = {
    "forecast": Source("forecast", FORECAST_URL, _forecast_params),
    "archive": Source("archive", ARCHIVE_URL, _archive_params),
    "previous_runs": Source("previous_runs", PREVIOUS_RUNS_URL, _previous_runs_params),
}
