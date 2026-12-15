"""Runtime settings and location configuration.

Everything is driven by environment variables (see ``.env.example``) with defaults
that work out of the box when run from the repository root.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml

PROJECT_ROOT = Path(__file__).resolve().parents[2]

_SLUG_RE = re.compile(r"^[a-z0-9_]+$")


def _path_from_env(var: str, default: str) -> Path:
    raw = os.environ.get(var, default)
    path = Path(raw)
    return path if path.is_absolute() else PROJECT_ROOT / path


@dataclass(frozen=True)
class Location:
    slug: str
    name: str
    country: str
    latitude: float
    longitude: float
    timezone: str

    def __post_init__(self) -> None:
        if not _SLUG_RE.match(self.slug):
            raise ValueError(f"Invalid location slug {self.slug!r}: use lowercase a-z, 0-9, _")
        if not -90 <= self.latitude <= 90:
            raise ValueError(f"{self.slug}: latitude out of range: {self.latitude}")
        if not -180 <= self.longitude <= 180:
            raise ValueError(f"{self.slug}: longitude out of range: {self.longitude}")


@dataclass(frozen=True)
class Settings:
    bronze_dir: Path = field(
        default_factory=lambda: _path_from_env("WEATHER_BRONZE_DIR", "data/bronze")
    )
    duckdb_path: Path = field(
        default_factory=lambda: _path_from_env("WEATHER_DUCKDB_PATH", "data/warehouse.duckdb")
    )
    locations_file: Path = field(
        default_factory=lambda: _path_from_env("WEATHER_LOCATIONS_FILE", "config/locations.yml")
    )
    lookback_days: int = field(
        default_factory=lambda: int(os.environ.get("WEATHER_LOOKBACK_DAYS", "30"))
    )
    forecast_days: int = field(
        default_factory=lambda: int(os.environ.get("WEATHER_FORECAST_DAYS", "7"))
    )

    def __post_init__(self) -> None:
        if not 1 <= self.forecast_days <= 16:
            raise ValueError("WEATHER_FORECAST_DAYS must be between 1 and 16")
        if not 7 <= self.lookback_days <= 92:
            raise ValueError("WEATHER_LOOKBACK_DAYS must be between 7 and 92")


def load_locations(path: Path) -> list[Location]:
    with open(path, encoding="utf-8") as fh:
        doc = yaml.safe_load(fh) or {}
    raw = doc.get("locations") or []
    if not raw:
        raise ValueError(f"No locations defined in {path}")
    locations = [Location(**item) for item in raw]
    slugs = [loc.slug for loc in locations]
    duplicates = {s for s in slugs if slugs.count(s) > 1}
    if duplicates:
        raise ValueError(f"Duplicate location slugs in {path}: {sorted(duplicates)}")
    return locations
