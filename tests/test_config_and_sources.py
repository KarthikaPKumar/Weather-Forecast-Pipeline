from datetime import date

import pytest

from weather_pipeline.config import Location, Settings, load_locations
from weather_pipeline.sources import (
    ARCHIVE_DELAY_DAYS,
    PREVIOUS_RUNS_HOURLY,
    SOURCES,
)

TODAY = date(2026, 12, 15)


def test_repo_locations_file_is_valid():
    locations = load_locations(Settings().locations_file)
    assert len(locations) >= 1
    assert len({loc.slug for loc in locations}) == len(locations)


def test_duplicate_slugs_rejected(tmp_path):
    f = tmp_path / "locs.yml"
    entry = "  - {slug: a, name: A, country: AU, latitude: 1, longitude: 1, timezone: UTC}\n"
    f.write_text("locations:\n" + entry + entry)
    with pytest.raises(ValueError, match="Duplicate"):
        load_locations(f)


@pytest.mark.parametrize(
    "kwargs, match",
    [
        ({"slug": "Bad Slug"}, "slug"),
        ({"latitude": 91}, "latitude"),
        ({"longitude": -181}, "longitude"),
    ],
)
def test_invalid_location_rejected(kwargs, match):
    base = dict(slug="ok", name="Ok", country="AU", latitude=0, longitude=0, timezone="UTC")
    with pytest.raises(ValueError, match=match):
        Location(**{**base, **kwargs})


def test_settings_bounds(monkeypatch):
    monkeypatch.setenv("WEATHER_FORECAST_DAYS", "17")
    with pytest.raises(ValueError):
        Settings()


def test_archive_window_respects_delay_and_lookback(settings, locations):
    params = SOURCES["archive"].build_params(locations[0], settings, TODAY)
    end = date.fromisoformat(params["end_date"])
    start = date.fromisoformat(params["start_date"])
    assert (TODAY - end).days == ARCHIVE_DELAY_DAYS
    assert (end - start).days + 1 == settings.lookback_days
    assert params["timezone"] == "GMT"


def test_forecast_bridges_archive_delay(settings, locations):
    params = SOURCES["forecast"].build_params(locations[0], settings, TODAY)
    assert params["past_days"] > ARCHIVE_DELAY_DAYS
    assert params["forecast_days"] == settings.forecast_days
    assert "precipitation_probability" in params["hourly"]


def test_previous_runs_requests_every_lead_day(settings, locations):
    params = SOURCES["previous_runs"].build_params(locations[0], settings, TODAY)
    requested = params["hourly"].split(",")
    assert requested == PREVIOUS_RUNS_HOURLY
    assert {v.rsplit("previous_day", 1)[1] for v in requested} == {str(n) for n in range(1, 8)}
