"""Dagster definitions: the whole medallion pipeline as one asset graph.

    bronze/landing_*  (Python: call Open-Meteo, write raw JSON files)
        -> bronze/*   (dbt views over the raw files)
        -> silver/*   (dbt: typed, unpivoted, deduplicated)
        -> gold/*     (dbt: marts)

dbt tests are surfaced as Dagster asset checks automatically.

Run locally:  uv run dagster dev   ->  http://localhost:3000
"""

import os
from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any

from dagster import (
    AssetExecutionContext,
    AssetKey,
    AssetSelection,
    AssetSpec,
    Backoff,
    DefaultScheduleStatus,
    Definitions,
    MaterializeResult,
    MetadataValue,
    RetryPolicy,
    ScheduleDefinition,
    asset,
    define_asset_job,
)
from dagster_dbt import DagsterDbtTranslator, DbtCliResource, DbtProject, dbt_assets

from weather_pipeline.bronze import land_source, new_run_id
from weather_pipeline.client import OpenMeteoClient
from weather_pipeline.config import PROJECT_ROOT, Settings, load_locations
from weather_pipeline.sources import SOURCES

SETTINGS = Settings()

# dbt runs as a subprocess and reads these via env_var(); pin them to absolute paths.
os.environ.setdefault("WEATHER_BRONZE_DIR", str(SETTINGS.bronze_dir))
os.environ.setdefault("WEATHER_DUCKDB_PATH", str(SETTINGS.duckdb_path))
os.environ.setdefault("DBT_SEND_ANONYMOUS_USAGE_STATS", "false")
SETTINGS.duckdb_path.parent.mkdir(parents=True, exist_ok=True)

DBT_DIR = PROJECT_ROOT / "dbt"
dbt_project = DbtProject(project_dir=DBT_DIR, profiles_dir=DBT_DIR)
dbt_project.prepare_if_dev()

INGEST_RETRY = RetryPolicy(max_retries=2, delay=30, backoff=Backoff.EXPONENTIAL)

# dbt needs DuckDB's single write lock. A dashboard query that happens to hold the file
# when dbt starts makes the build fail to open it; retrying after a short wait is safe
# because every model is idempotent (tables are rebuilt, the incremental model skips
# runs it has already loaded).
DBT_RETRY = RetryPolicy(max_retries=3, delay=20, backoff=Backoff.EXPONENTIAL)


# --------------------------------------------------------------------------- bronze landing
def _landing_asset(source_name: str):
    @asset(
        name=f"landing_{source_name}",
        key_prefix=["bronze"],
        group_name="bronze",
        kinds={"python", "json"},
        retry_policy=INGEST_RETRY,
        description=f"Raw Open-Meteo '{source_name}' responses landed as immutable JSON files.",
    )
    def _landing(context: AssetExecutionContext) -> MaterializeResult:
        locations = load_locations(SETTINGS.locations_file)
        now = datetime.now(UTC)
        run_id = new_run_id(now)
        landed = land_source(
            SOURCES[source_name], locations, SETTINGS, OpenMeteoClient(), run_id, now
        )
        context.log.info("Landed %d files for %s", len(landed), source_name)
        return MaterializeResult(
            metadata={
                "run_id": run_id,
                "files": len(landed),
                "hourly_rows": sum(f.rows for f in landed),
                "locations": ", ".join(f.location for f in landed),
                "path": MetadataValue.path(str(SETTINGS.bronze_dir / source_name)),
            }
        )

    return _landing


landing_assets = [_landing_asset(name) for name in SOURCES]


# --------------------------------------------------------------------------- dbt layers
class MedallionTranslator(DagsterDbtTranslator):
    """Key dbt models as <layer>/<model> and group them by layer (bronze/silver/gold)."""

    def get_asset_spec(
        self, manifest: Mapping[str, Any], unique_id: str, project: DbtProject | None
    ) -> AssetSpec:
        spec = super().get_asset_spec(manifest, unique_id, project)
        node = manifest["nodes"].get(unique_id)
        if node is None or node["resource_type"] not in ("model", "seed", "snapshot"):
            return spec
        layer = node["config"].get("schema") or "silver"
        return spec.replace_attributes(key=AssetKey([layer, node["name"]]), group_name=layer)


@dbt_assets(
    manifest=dbt_project.manifest_path,
    project=dbt_project,
    dagster_dbt_translator=MedallionTranslator(),
    retry_policy=DBT_RETRY,
)
def weather_dbt_models(context: AssetExecutionContext, dbt: DbtCliResource):
    yield from dbt.cli(["build"], context=context).stream()


# --------------------------------------------------------------------------- jobs & schedules
full_refresh_job = define_asset_job(
    "daily_full_pipeline",
    selection=AssetSelection.all(),
    description="Land all sources (forecast, actuals, previous runs) and rebuild every layer.",
)

forecast_snapshot_job = define_asset_job(
    "forecast_snapshot",
    selection=AssetSelection.assets(AssetKey(["bronze", "landing_forecast"])).downstream(),
    description="Take a new forecast snapshot and refresh everything downstream of it.",
)

daily_schedule = ScheduleDefinition(
    job=full_refresh_job,
    cron_schedule="15 6 * * *",
    execution_timezone="Australia/Melbourne",
    default_status=DefaultScheduleStatus.STOPPED,
)

forecast_schedule = ScheduleDefinition(
    job=forecast_snapshot_job,
    cron_schedule="40 */6 * * *",
    execution_timezone="Australia/Melbourne",
    default_status=DefaultScheduleStatus.STOPPED,
)

defs = Definitions(
    assets=[*landing_assets, weather_dbt_models],
    jobs=[full_refresh_job, forecast_snapshot_job],
    schedules=[daily_schedule, forecast_schedule],
    resources={"dbt": DbtCliResource(project_dir=dbt_project)},
)
