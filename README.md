# Weather Forecast Pipeline

An end-to-end, locally runnable data pipeline that ingests weather data from the
[Open-Meteo API](https://open-meteo.com/en/docs) and models it through a
**Medallion Architecture** (Bronze → Silver → Gold).

Beyond "today's forecast", the gold layer answers a real analytical question:
**how accurate is the forecast, and how quickly does accuracy decay the further
ahead it is made?** It also tracks how our own forecast snapshots get revised as the
target hour approaches.

| Layer | Tech |
|---|---|
| Ingestion | Python (`requests` + `tenacity` retries), config-driven locations |
| Storage / engine | Raw JSON files + **DuckDB** warehouse (single local file) |
| Transformation & data quality | **dbt Core** (`dbt-duckdb`), 79 data tests |
| Orchestration | **Dagster** (software-defined assets, schedules, dbt tests as asset checks) |
| Serving | **Streamlit** dashboard on the gold layer |
| Packaging / CI | `uv`, Makefile, Docker Compose, GitHub Actions |

---

## Quick start

### Prerequisites

* macOS or Linux (on Windows, use WSL2 or Option B with Docker)
* `git` and `make` (preinstalled on macOS with the Xcode command line tools)
* [uv](https://docs.astral.sh/uv/), the Python package manager. If you don't have a
  suitable Python, uv downloads one automatically.

  ```bash
  brew install uv
  # or
  curl -LsSf https://astral.sh/uv/install.sh | sh && source $HOME/.local/bin/env
  ```
* Internet access to `*.open-meteo.com` (free, no API key needed)

### Option A: local Python (recommended)

```bash
git clone https://github.com/KarthikaPKumar/Weather-Forecast-Pipeline.git
cd Weather-Forecast-Pipeline

make setup        # install dependencies into .venv
make run          # ingest all sources + dbt build (models and tests), about 1 minute
```

`make run` should finish with a dbt summary like `Done. PASS=93 WARN=0 ERROR=0`.
Then start each UI in **its own terminal tab** (each keeps running until Ctrl+C):

```bash
make dashboard    # http://localhost:8501  (Streamlit, gold-layer dashboard)
make dagster      # http://localhost:3000  (asset lineage, runs, checks, schedules)
```

In Dagster, run the pipeline from **Jobs → `daily_full_pipeline` → Materialize all**.
To run it automatically, switch the schedules on under **Automation**. They only fire
while `make dagster` is running.

`make help` lists every command. Without `make`, use the commands it wraps:
`uv sync`, `uv run weather-pipeline run`, `uv run streamlit run dashboard/app.py`,
`uv run dagster dev`.

### Option B: Docker

```bash
make up           # or: docker compose up --build
```

This runs the pipeline once (`pipeline-init`) and then starts Dagster on
<http://localhost:3000> and the dashboard on <http://localhost:8501>. Data is stored in
`./data` on the host.

### Tests (no network needed)

```bash
make test         # unit tests + an end-to-end run against a fake Open-Meteo API
make lint
```

### Troubleshooting

| Symptom | Fix |
|---|---|
| `make: uv: No such file or directory` | Install uv (see Prerequisites), then open a new terminal. |
| `Address already in use` on 3000 / 8501 | Another instance is running. Stop it, or use `uv run dagster dev -p 3001` / `uv run streamlit run dashboard/app.py --server.port 8502`. |
| `IO Error: Could not set lock on file ... warehouse.duckdb` | DuckDB allows one writer at a time. Wait for the running pipeline to finish; the dashboard retries automatically. |
| Dashboard says "No warehouse found" | Run `make run` first. |
| HTTP 429 from Open-Meteo | Free-tier rate limit. The client retries with backoff; wait a minute and rerun. |
| Start again from scratch | `make clean && make run` |

---

## Architecture

```mermaid
flowchart LR
    subgraph API[Open-Meteo]
        F[Forecast API]
        A[Archive API<br/>observed / ERA5]
        P[Previous Runs API<br/>forecasts made 1-7 days earlier]
    end

    subgraph BR[Bronze]
        L[(Raw JSON files<br/>data/bronze/source/ingest_date=/location=/run_id.json)]
        BV[brz_*_responses<br/>dbt views: 1 row = 1 API call]
    end

    subgraph SI[Silver]
        SF[slv_forecast_hourly<br/>incremental, every snapshot]
        SA[slv_actuals_hourly]
        SP[slv_previous_run_forecasts_hourly]
        SD[slv_locations · wmo_weather_codes]
    end

    subgraph GO[Gold]
        G1[fct_forecast_hourly_latest]
        G2[fct_daily_weather]
        G3[fct_forecast_error_hourly → agg_forecast_accuracy]
        G4[fct_forecast_revisions]
        G5[mart_city_weekly_summary]
    end

    F & A & P -->|Python ingestion<br/>retries, validation, atomic writes| L --> BV
    BV --> SF & SA & SP & SD
    SF --> G1 & G4
    SA & SF --> G2 --> G5
    SA & SP --> G3
    GO --> D[Streamlit dashboard]
```

All three layers live in one DuckDB file (`data/warehouse.duckdb`) as the schemas
`bronze`, `silver` and `gold`. The raw files under `data/bronze/` are the system of
record. The whole warehouse can be dropped and rebuilt from them.

### Data sources

| Source | Endpoint | Why |
|---|---|---|
| `forecast` | `api.open-meteo.com/v1/forecast` | Hourly forecast for the next 7 days, plus the last 6 days of model estimates (`past_days`). Every run is kept as a new **snapshot**. |
| `archive` | `archive-api.open-meteo.com/v1/archive` | Observed (reanalysis) weather, used as **actuals**. It runs about 5 days behind, so each run reloads a rolling window. |
| `previous_runs` | `previous-runs-api.open-meteo.com/v1/forecast` | What the model predicted 1 to 7 days **before** each hour. This lets the accuracy mart work on the first run, instead of waiting a week for our own snapshots to mature. |

Locations are configured in [`config/locations.yml`](config/locations.yml) (five
Australian capitals by default). Add a city there and it flows through every layer.
All requests use `timezone=GMT`, so timestamps are UTC end to end. Local time is derived
in silver from each location's IANA timezone, which handles daylight saving correctly.

### Bronze: raw and immutable

* **Landing files** (`src/weather_pipeline/bronze.py`): each API response is stored
  as written, wrapped in an envelope with lineage metadata:
  `{"_meta": {run_id, source, ingested_at, location, request params, http status}, "payload": <response as received>}`.
* Path layout is Hive-style partitioned:
  `data/bronze/<source>/ingest_date=YYYY-MM-DD/location=<slug>/<run_id>.json`.
* Files are **append-only and written atomically** (temp file + rename), so a crashed
  run can never leave a half-written file. Reruns never overwrite earlier data.
* Responses are **validated before landing**: JSON object, no API error flag, a
  non-empty `hourly.time`, and all hourly arrays the same length.
* **dbt bronze views** (`brz_*_responses`) expose one row per API call, reading the files
  in place with DuckDB's `read_json_objects`. Tests check that every file has a
  `run_id`, a location, a payload and HTTP 200.

### Silver: cleaned, typed and conformed

* **Explicit schema contract.** Open-Meteo returns columnar arrays. Silver parses them
  with a declared JSON structure (`from_json(..., '{"time":["VARCHAR"], "temperature_2m":["DOUBLE"], ...}')`)
  rather than relying on schema inference. It then unnests them into one row per hour,
  renames columns with units (`temperature_c`, `wind_speed_kmh`, …), and adds UTC
  and local timestamps.
* `slv_forecast_hourly` is an **incremental** model keyed on
  `(run_id, location, hour)`. It only processes new runs and never overwrites history,
  which is what makes forecast-revision analysis possible.
* `slv_actuals_hourly` and `slv_previous_run_forecasts_hourly` **deduplicate**
  overlapping reloads. They keep the latest-ingested value per key, because reanalysis
  can be revised. Trailing nulls never overwrite real values.
* `slv_previous_run_forecasts_hourly` reshapes the wide `<var>_previous_dayN` columns
  into long format (`lead_days` 1–7).
* Dimensions: `slv_locations` (from the envelope metadata and API grid info) and the
  `wmo_weather_codes` seed, which maps WMO codes to text such as "Slight rain showers".
* Tests: uniqueness of grain, not-null keys, physical ranges (temperature −90..60 °C,
  humidity 0..100 %, …), referential integrity to locations and weather codes, and
  "no actuals in the future".

### Gold: business-ready marts

| Model | Grain | Answers |
|---|---|---|
| `fct_forecast_hourly_latest` | location × hour (from now) | What does the latest forecast say? |
| `fct_daily_weather` | location × local day | Daily min/max/mean, rain, gusts and the most severe condition of the day. Stitches **observed → recent → forecast** into one gap-free series, with observed data taking priority. Only complete days are kept. |
| `fct_forecast_error_hourly` | location × hour × lead days | Forecast minus actual, for temperature, precipitation and wind |
| `agg_forecast_accuracy` | location × lead days | MAE, bias, RMSE, % within 2 °C, wet/dry hit rate, wind MAE, and **skill vs a persistence baseline** (1 − model error ÷ error of "same as N days ago"), showing how accuracy and real skill decay with lead time |
| `fct_forecast_revisions` | location × hour | How much our own snapshots changed for the same hour (grows richer the longer the pipeline runs) |
| `mart_city_weekly_summary` | city × week | Weekly league table: warmest, wettest and windiest city |

---

## Orchestration

`orchestration/definitions.py` models the pipeline as **one Dagster asset graph**:

```
bronze/landing_forecast ─► bronze/brz_forecast_responses ─► silver/slv_forecast_hourly ─► gold/...
bronze/landing_archive  ─► bronze/brz_archive_responses  ─► silver/slv_actuals_hourly  ─► gold/...
bronze/landing_previous_runs ─► ...
```

* The landing assets are Python (with retry policy). The dbt models are loaded through
  `dagster-dbt` and grouped by layer, and every dbt test shows up as an **asset check**.
* **One run at a time.** DuckDB allows a single writer, so the instance config in
  [`dagster_home/dagster.yaml`](dagster_home/dagster.yaml) queues runs
  (`max_concurrent_runs: 1`): an overlapping schedule or a manual run waits instead of
  failing on the write lock. The dbt step also retries (3 times, backing off from 20 s)
  in case a dashboard query briefly holds the file.
* Jobs and schedules (Australia/Melbourne time, off by default; switch them on in the
  UI under *Automation*):
  * `daily_full_pipeline`: 06:15 daily. Lands all three sources and rebuilds everything.
  * `forecast_snapshot`: every 6 hours. Takes a new forecast snapshot and refreshes
    everything downstream of it, which builds up revision history.

The same pipeline also runs without Dagster via the CLI (`weather-pipeline run`), which
is what `make run`, Docker's init step and the tests use.

---

## Repository layout

```
config/locations.yml          Locations to ingest
src/weather_pipeline/         Ingestion package (config, sources, HTTP client, bronze writer, CLI)
dbt/                          dbt project: models/{bronze,silver,gold}, seeds, macros, tests
orchestration/definitions.py  Dagster assets, jobs and schedules
dagster_home/dagster.yaml     Dagster instance config (one run at a time)
dashboard/app.py              Streamlit dashboard over gold
tests/                        pytest: unit tests + end-to-end run on a fake API
Dockerfile, docker-compose.yml, Makefile, .github/workflows/ci.yml
```

## Configuration

All settings are optional environment variables (see [`.env.example`](.env.example)):

| Variable | Default | Meaning |
|---|---|---|
| `WEATHER_BRONZE_DIR` | `data/bronze` | Landing zone for raw files |
| `WEATHER_DUCKDB_PATH` | `data/warehouse.duckdb` | Warehouse file |
| `WEATHER_LOCATIONS_FILE` | `config/locations.yml` | Locations config |
| `WEATHER_LOOKBACK_DAYS` | `30` | Window of actuals / previous-run forecasts reloaded per run (7–92) |
| `WEATHER_FORECAST_DAYS` | `7` | Forecast horizon (1–16) |

Exploring the warehouse directly:

```bash
uv run python -c "import duckdb; print(duckdb.connect('data/warehouse.duckdb', read_only=True).sql('select * from gold.agg_forecast_accuracy order by location_slug, lead_days'))"
make docs   # dbt docs with the full lineage graph at http://localhost:8080
```

---

## Testing and data quality

* **dbt data tests (79)**: grain uniqueness, not-nulls, accepted values, physical value
  ranges, referential integrity, and singular tests (no future actuals, every location
  has a current forecast, and a freshness warning if the newest snapshot is over 36 h
  old). They run on every `dbt build` and show up as Dagster asset checks.
* **pytest (27 tests)**:
  * unit tests for config validation, request building (archive delay window,
    lead days), the HTTP client (retries on 429/5xx, no retry on 4xx, payload
    validation) and the bronze writer (partitioned paths, envelope contents, no
    overwrites, no temp files left behind);
  * an **end-to-end test** that ingests three days of snapshots from a deterministic fake
    Open-Meteo (`tests/fake_openmeteo.py`, same response shape as the real API), runs
    `dbt build` **twice** to prove idempotency, and asserts on the outputs: every layer
    populated, snapshots accumulate without duplicates, a gap-free daily series, accuracy
    degrading with lead time, and correct UTC→local conversion.
* **CI** (GitHub Actions): ruff lint and format check, pytest, and Dagster definition
  validation on every push.

---

## Design decisions and trade-offs

* **DuckDB + files instead of Spark/Delta or a database server.** The data volume is
  small (a few hundred thousand rows a month), and the brief asks for a fully local
  setup. DuckDB gives warehouse-grade SQL with nothing to run. The layer boundaries and
  dbt models would carry over to Snowflake, BigQuery or Databricks largely unchanged.
* **Raw JSON in bronze, not Parquet.** Bronze is the replayable system of record, so it
  stores exactly what the API returned. Any silver bug can be fixed and rebuilt from
  bronze without calling the API again.
* **Snapshots over overwrites.** Forecasts change constantly. Keeping every snapshot
  costs little and enables revision and accuracy analysis that an "upsert the latest
  forecast" design would lose.
* **Previous Runs API for accuracy.** It provides a full accuracy history from the
  first run. Our own snapshots complement it with revision tracking.
* **UTC everywhere, local time derived.** This avoids DST bugs. Daily aggregation is by
  local calendar day, and the minimum hours check (23) allows for DST transition days.
* **One request per location** rather than a multi-location request. This keeps failure
  handling simple, gives each file a single location, and stays well within the free
  tier for a handful of cities.
* **DuckDB single-writer.** Dagster runs are queued one at a time and the dbt step
  retries; the dashboard opens short read-only connections and retries if a build
  holds the write lock. More concurrent writers (several pipelines, a shared team
  warehouse) is the point to move to Postgres or MotherDuck.
* **Schema evolution.** The incremental forecast model uses
  `on_schema_change='append_new_columns'`: a newly requested variable becomes a new
  column, and older snapshots keep NULL there instead of being reprocessed.
* **Skill, not just error.** A temperature MAE means little on its own, so accuracy is
  also scored against persistence ("same hour, N days earlier"), on the same hours.
  Persistence uses actuals that in reality arrive ~5 days late; this follows the
  standard verification convention and is noted in the model.

## What I would add for production

* Object storage (S3/ADLS/GCS) for bronze, and a cloud warehouse or lakehouse for
  silver and gold.
* Partition-aware incremental models for actuals and previous runs, instead of
  rebuilding the rolling window.
* Dagster sensors or alerts on failed runs and failed checks (Slack/email), plus
  freshness policies.
* A climatology baseline (1991–2020 from the archive API, smoothed by day of year) to
  score longer lead times, plus bootstrap confidence intervals by day, since hours
  within a day are strongly correlated.
* Versioned actuals with as-of joins, so a reported accuracy number stays
  reproducible when reanalysis values are revised.
* Schema-drift detection on landing (alert when the API adds or removes fields) and
  a data contract on the gold marts.
* Secrets and API keys for the commercial Open-Meteo tier, plus rate-limit budgeting
  if the location list grows.
