.PHONY: install lint format typecheck test run worker migrate docker

install:
	uv venv && uv pip install -e ".[dev]"
	pre-commit install

lint:
	ruff check src tests
	ruff format --check src tests
	mypy src
	python scripts/export_openapi.py --check

format:
	ruff check --fix src tests
	ruff format src tests

test:
	pytest --cov --cov-report=term-missing

run:
	uvicorn ledgerly.main:app --reload

worker:
	arq ledgerly.workers.tasks.WorkerSettings

migrate:
	alembic upgrade head

docker:
	docker compose up --build
