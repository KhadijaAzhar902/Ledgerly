.PHONY: install lint format typecheck test run worker migrate docs docker

install:
	uv venv && uv pip install -e ".[dev,docs]"
	pre-commit install

lint:
	ruff check src tests scripts migrations
	ruff format --check src tests scripts migrations
	mypy src
	python scripts/export_openapi.py --check

format:
	ruff check --fix src tests scripts migrations
	ruff format src tests scripts migrations

test:
	pytest --cov --cov-report=term-missing

run:
	uvicorn ledgerly.main:app --reload

worker:
	arq ledgerly.workers.tasks.WorkerSettings

migrate:
	alembic upgrade head

docs:
	mkdocs serve

docker:
	docker compose up --build
