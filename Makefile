.DEFAULT_GOAL := help
export DBT_SEND_ANONYMOUS_USAGE_STATS := false
export DAGSTER_HOME := $(CURDIR)/dagster_home

.PHONY: help check-uv setup ingest transform run dagster dashboard test lint format docs up down clean

help: ## Show available commands
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-11s\033[0m %s\n", $$1, $$2}'

check-uv:
	@command -v uv >/dev/null 2>&1 || { \
		echo "uv is not installed. Install it with one of:"; \
		echo "  brew install uv"; \
		echo "  curl -LsSf https://astral.sh/uv/install.sh | sh"; \
		echo "then open a new terminal (or run: source \$$HOME/.local/bin/env) and retry."; \
		exit 1; }

setup: check-uv ## Install dependencies into .venv (requires uv)
	uv sync
	mkdir -p $(DAGSTER_HOME) data

ingest: check-uv ## Land all Open-Meteo sources into bronze
	uv run weather-pipeline ingest

transform: check-uv ## dbt build: bronze -> silver -> gold, with data tests
	uv run weather-pipeline transform

run: check-uv ## Full pipeline once: ingest + transform
	uv run weather-pipeline run

dagster: check-uv ## Start Dagster UI + scheduler at http://localhost:3000
	mkdir -p $(DAGSTER_HOME)
	uv run dagster dev -h 127.0.0.1 -p 3000

dashboard: check-uv ## Start the Streamlit dashboard at http://localhost:8501
	uv run streamlit run dashboard/app.py

test: check-uv ## Unit tests + end-to-end test on fixture data (no network needed)
	uv run pytest

lint: check-uv ## Ruff lint + format check
	uv run ruff check .
	uv run ruff format --check .

format: check-uv ## Auto-format Python code
	uv run ruff format .
	uv run ruff check --fix .

docs: check-uv ## Generate and serve dbt docs (lineage graph) at http://localhost:8080
	cd dbt && uv run dbt docs generate && uv run dbt docs serve --port 8080

up: ## Run everything in Docker (pipeline once, then Dagster + dashboard)
	docker compose up --build

down: ## Stop Docker services
	docker compose down

clean: ## Delete local data, warehouse and build artefacts
	rm -rf data dbt/target dbt/logs logs .pytest_cache .ruff_cache
	find dagster_home -mindepth 1 ! -name dagster.yaml -exec rm -rf {} +
