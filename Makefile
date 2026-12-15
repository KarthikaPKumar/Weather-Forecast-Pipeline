.DEFAULT_GOAL := help
export DBT_SEND_ANONYMOUS_USAGE_STATS := false
export DAGSTER_HOME := $(CURDIR)/.dagster_home

.PHONY: help setup ingest transform run dagster dashboard test lint format docs up down clean

help: ## Show available commands
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-11s\033[0m %s\n", $$1, $$2}'

setup: ## Install dependencies into .venv (requires uv)
	uv sync
	mkdir -p $(DAGSTER_HOME) data

ingest: ## Land all Open-Meteo sources into bronze
	uv run weather-pipeline ingest

transform: ## dbt build: bronze -> silver -> gold, with data tests
	uv run weather-pipeline transform

run: ## Full pipeline once: ingest + transform
	uv run weather-pipeline run

dagster: ## Start Dagster UI + scheduler at http://localhost:3000
	mkdir -p $(DAGSTER_HOME)
	uv run dagster dev -h 127.0.0.1 -p 3000

dashboard: ## Start the Streamlit dashboard at http://localhost:8501
	uv run streamlit run dashboard/app.py

test: ## Unit tests + end-to-end test on fixture data (no network needed)
	uv run pytest

lint: ## Ruff lint + format check
	uv run ruff check .
	uv run ruff format --check .

format: ## Auto-format Python code
	uv run ruff format .
	uv run ruff check --fix .

docs: ## Generate and serve dbt docs (lineage graph) at http://localhost:8080
	cd dbt && uv run dbt docs generate && uv run dbt docs serve --port 8080

up: ## Run everything in Docker (pipeline once, then Dagster + dashboard)
	docker compose up --build

down: ## Stop Docker services
	docker compose down

clean: ## Delete local data, warehouse and build artefacts
	rm -rf data dbt/target dbt/logs logs .dagster_home .pytest_cache .ruff_cache
