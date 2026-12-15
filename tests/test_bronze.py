import json
from datetime import UTC, datetime

import pytest

from weather_pipeline.bronze import ingest

NOW = datetime(2026, 12, 15, 3, 0, tzinfo=UTC)


def test_ingest_lands_one_envelope_per_source_and_location(settings, locations, fake_api):
    fake_api(NOW.date())
    landed = ingest(["forecast", "archive", "previous_runs"], settings, locations, now=NOW)

    assert len(landed) == 3 * len(locations)
    assert len({f.path for f in landed}) == len(landed)
    run_ids = {f.path.stem for f in landed}
    assert len(run_ids) == 1, "one run_id shared by every file of a run"

    f = next(f for f in landed if f.source == "forecast" and f.location == "perth")
    rel = f.path.relative_to(settings.bronze_dir).as_posix()
    assert rel.startswith("forecast/ingest_date=2026-12-15/location=perth/")

    doc = json.loads(f.path.read_text())
    assert set(doc) == {"_meta", "payload"}
    meta = doc["_meta"]
    assert meta["location_slug"] == "perth"
    assert meta["location_timezone"] == "Australia/Perth"
    assert meta["http_status"] == 200
    assert meta["request_params"]["timezone"] == "GMT"
    assert len(doc["payload"]["hourly"]["time"]) == f.rows


def test_runs_never_overwrite_earlier_files(settings, locations, fake_api):
    fake_api(NOW.date())
    first = ingest(["forecast"], settings, locations, now=NOW)
    second = ingest(["forecast"], settings, locations, now=NOW)
    assert all(f.path.exists() for f in first + second)
    assert not {f.path for f in first} & {f.path for f in second}


def test_no_temp_files_left_behind(settings, locations, fake_api):
    fake_api(NOW.date())
    ingest(["archive"], settings, locations, now=NOW)
    assert not list(settings.bronze_dir.rglob(".tmp_*"))


def test_unknown_source_rejected(settings, locations):
    with pytest.raises(ValueError, match="Unknown source"):
        ingest(["satellite"], settings, locations)
