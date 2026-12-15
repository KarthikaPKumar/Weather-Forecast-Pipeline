FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

ENV PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    PATH="/opt/venv/bin:$PATH" \
    DBT_SEND_ANONYMOUS_USAGE_STATS=false \
    DAGSTER_HOME=/app/.dagster_home \
    WEATHER_BRONZE_DIR=/app/data/bronze \
    WEATHER_DUCKDB_PATH=/app/data/warehouse.duckdb

WORKDIR /app

# Dependencies first for layer caching
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-dev --no-install-project

COPY . .
RUN uv sync --frozen --no-dev \
    && mkdir -p "$DAGSTER_HOME" /app/data \
    && cd dbt && dbt parse --quiet

EXPOSE 3000 8501
