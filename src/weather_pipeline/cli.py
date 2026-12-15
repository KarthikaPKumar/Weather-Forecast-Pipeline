"""Command line entry point.

uv run weather-pipeline ingest                 # all sources
uv run weather-pipeline ingest -s forecast     # one source
uv run weather-pipeline transform              # dbt build (bronze -> silver -> gold)
uv run weather-pipeline run                    # ingest + transform
"""

from __future__ import annotations

import argparse
import logging
import os
import subprocess
import sys

from weather_pipeline.bronze import ingest
from weather_pipeline.config import PROJECT_ROOT, Settings, load_locations
from weather_pipeline.sources import SOURCES

DBT_DIR = PROJECT_ROOT / "dbt"


def dbt_env(settings: Settings) -> dict[str, str]:
    env = dict(os.environ)
    env["WEATHER_BRONZE_DIR"] = str(settings.bronze_dir)
    env["WEATHER_DUCKDB_PATH"] = str(settings.duckdb_path)
    env.setdefault("DBT_PROFILES_DIR", str(DBT_DIR))
    return env


def run_dbt(settings: Settings, args: list[str]) -> int:
    settings.duckdb_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = ["dbt", *args, "--project-dir", str(DBT_DIR)]
    logging.info("running: %s", " ".join(cmd))
    return subprocess.call(cmd, cwd=DBT_DIR, env=dbt_env(settings))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="weather-pipeline")
    sub = parser.add_subparsers(dest="command", required=True)

    p_ingest = sub.add_parser("ingest", help="Land raw API responses into bronze")
    p_ingest.add_argument(
        "-s", "--source", action="append", choices=sorted(SOURCES), help="Repeatable; default all"
    )
    sub.add_parser("transform", help="Run dbt build (models + tests)")
    p_run = sub.add_parser("run", help="Ingest all sources, then transform")
    p_run.add_argument("-s", "--source", action="append", choices=sorted(SOURCES))

    args = parser.parse_args(argv)
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    settings = Settings()

    if args.command in ("ingest", "run"):
        locations = load_locations(settings.locations_file)
        landed = ingest(args.source or list(SOURCES), settings, locations)
        logging.info("landed %d files, %d hourly rows", len(landed), sum(f.rows for f in landed))
    if args.command in ("transform", "run"):
        return run_dbt(settings, ["build"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
