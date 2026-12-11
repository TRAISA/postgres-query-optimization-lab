# MapleCart PostgreSQL query optimization lab. Run `make help` for the targets.
# Recipes are single commands so they work in both sh (Linux/macOS, CI) and cmd (Windows).

PY = uv run python -m query_lab

.PHONY: help setup data bench run top refresh report test lint format down clean

help:
	@echo setup    - install Python dependencies and start the tuned PostgreSQL in Docker
	@echo data     - build the MapleCart warehouse inside PostgreSQL (about 1.6M order lines, 4M events)
	@echo bench    - benchmark every case before and after its fix; writes results/ and docs/cases/
	@echo run      - data, bench, then report: the whole study from scratch (about 3 minutes)
	@echo top      - list the slowest queries from pg_stat_statements
	@echo refresh  - refresh the case 1 materialized view without blocking readers
	@echo report   - build the public case study: site/index.html and its PDF (needs Chrome or Edge)
	@echo test     - run tests, including before/after result checks on a tiny dataset
	@echo lint     - check code style with ruff
	@echo down     - stop the database container
	@echo clean    - delete caches

setup:
	uv sync --all-groups
	docker compose up -d --wait

data:
	$(PY).generate --seed 42 --scale 1.0

bench:
	$(PY).bench

run: data bench report

top:
	$(PY).top_queries

refresh:
	$(PY).refresh

report:
	$(PY).report

test:
	uv run pytest

lint:
	uv run ruff check .
	uv run ruff format --check .

format:
	uv run ruff format .
	uv run ruff check --fix .

down:
	docker compose down

clean:
	$(PY).clean
