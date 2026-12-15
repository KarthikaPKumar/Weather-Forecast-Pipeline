"""Bronze landing: write each API response to an immutable, self-describing file.

Layout::

    <bronze_dir>/<source>/ingest_date=YYYY-MM-DD/location=<slug>/<run_id>.json

Each file is an envelope ``{"_meta": {...}, "payload": <response exactly as received>}``.
Files are written atomically (temp file + rename) and never modified afterwards, so a
failed run can never leave a half-written file for downstream layers to read.
"""

from __future__ import annotations

import json
import logging
import os
import tempfile
import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from weather_pipeline.client import OpenMeteoClient
from weather_pipeline.config import Location, Settings
from weather_pipeline.sources import SOURCES, Source

log = logging.getLogger(__name__)

ENVELOPE_VERSION = 1


@dataclass(frozen=True)
class LandedFile:
    source: str
    location: str
    path: Path
    rows: int


def new_run_id(now: datetime) -> str:
    return f"{now.strftime('%Y%m%dT%H%M%SZ')}_{uuid.uuid4().hex[:8]}"


def bronze_path(
    bronze_dir: Path, source: str, ingested_at: datetime, slug: str, run_id: str
) -> Path:
    return (
        bronze_dir
        / source
        / f"ingest_date={ingested_at.date().isoformat()}"
        / f"location={slug}"
        / f"{run_id}.json"
    )


def write_envelope(path: Path, meta: dict[str, Any], payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".tmp_", suffix=".json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump({"_meta": meta, "payload": payload}, fh, separators=(",", ":"))
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def land_source(
    source: Source,
    locations: list[Location],
    settings: Settings,
    client: OpenMeteoClient,
    run_id: str,
    ingested_at: datetime,
    today: date | None = None,
) -> list[LandedFile]:
    today = today or ingested_at.date()
    landed: list[LandedFile] = []
    for loc in locations:
        params = source.build_params(loc, settings, today)
        status, payload, final_url = client.get(source.url, params)
        meta = {
            "envelope_version": ENVELOPE_VERSION,
            "run_id": run_id,
            "source": source.name,
            "ingested_at": ingested_at.isoformat(),
            "location_slug": loc.slug,
            "location_name": loc.name,
            "country": loc.country,
            "location_timezone": loc.timezone,
            "requested_latitude": loc.latitude,
            "requested_longitude": loc.longitude,
            "request_url": source.url,
            "request_params": params,
            "http_status": status,
        }
        path = bronze_path(settings.bronze_dir, source.name, ingested_at, loc.slug, run_id)
        write_envelope(path, meta, payload)
        rows = len(payload["hourly"]["time"])
        log.info("landed %s/%s: %d hourly rows -> %s", source.name, loc.slug, rows, path)
        landed.append(LandedFile(source.name, loc.slug, path, rows))
    return landed


def ingest(
    source_names: list[str],
    settings: Settings,
    locations: list[Location],
    client: OpenMeteoClient | None = None,
    now: datetime | None = None,
) -> list[LandedFile]:
    """Land the requested sources for every location under one shared run_id."""
    unknown = set(source_names) - SOURCES.keys()
    if unknown:
        raise ValueError(f"Unknown source(s): {sorted(unknown)}. Valid: {sorted(SOURCES)}")
    client = client or OpenMeteoClient()
    now = now or datetime.now(UTC)
    run_id = new_run_id(now)
    landed: list[LandedFile] = []
    for name in source_names:
        landed += land_source(SOURCES[name], locations, settings, client, run_id, now)
    return landed
