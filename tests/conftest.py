import re
import sys
from pathlib import Path

import pytest
import responses

sys.path.insert(0, str(Path(__file__).parent))

from fake_openmeteo import responses_callback  # noqa: E402

from weather_pipeline.config import Location, Settings  # noqa: E402

OPEN_METEO = re.compile(r"https://[a-z-]*\.?open-meteo\.com/.*")


@pytest.fixture
def settings(tmp_path, monkeypatch) -> Settings:
    monkeypatch.setenv("WEATHER_BRONZE_DIR", str(tmp_path / "bronze"))
    monkeypatch.setenv("WEATHER_DUCKDB_PATH", str(tmp_path / "warehouse.duckdb"))
    monkeypatch.setenv("WEATHER_LOOKBACK_DAYS", "14")
    monkeypatch.setenv("WEATHER_FORECAST_DAYS", "7")
    return Settings()


@pytest.fixture
def locations() -> list[Location]:
    return [
        Location("melbourne", "Melbourne", "AU", -37.8136, 144.9631, "Australia/Melbourne"),
        Location("perth", "Perth", "AU", -31.9505, 115.8605, "Australia/Perth"),
    ]


@pytest.fixture
def fake_api():
    """Serve fake Open-Meteo responses; call ``fake_api(today)`` to set the API's 'today'."""
    with responses.RequestsMock(assert_all_requests_are_fired=False) as rs:

        def _install(today):
            rs.reset()
            rs.add_callback(responses.GET, OPEN_METEO, callback=responses_callback(today))
            return rs

        yield _install
