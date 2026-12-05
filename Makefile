# Quality gate and common tasks. Uses uv (https://docs.astral.sh/uv/).
UV ?= uv
RUN := $(UV) run

.PHONY: install dev check lint format format-check typecheck test test-pg e2e docker-up smoke-deploy smoke-live

install:
	$(UV) sync --all-extras

dev:
	$(RUN) uvicorn kaam_saathi.main:app --reload --port 8080

## Quality gate: ruff lint, ruff format check, mypy, pytest.
check: lint format-check typecheck test

lint:
	$(RUN) ruff check .

format:
	$(RUN) ruff format .
	$(RUN) ruff check --fix .

format-check:
	$(RUN) ruff format --check .

typecheck:
	$(RUN) mypy

test:
	$(RUN) pytest -q

## The same suite on PostgreSQL (needs a server; see README "Production data and deployment").
TEST_PG_URL ?= postgresql+psycopg://kaam:kaam@localhost:5432/kaam_test
test-pg:
	TEST_DATABASE_URL=$(TEST_PG_URL) $(RUN) pytest -q

## Deployed-service checks: make smoke-deploy URL=https://... ; make smoke-live URL=https://...
smoke-deploy:
	scripts/smoke_deploy.sh $(URL)

smoke-live:
	$(RUN) python scripts/smoke_live.py $(URL)

## Browser end-to-end tests (Playwright + Chromium, axe accessibility checks).
e2e:
	$(RUN) pytest -q -m e2e -p no:cacheprovider

docker-up:
	GIT_SHA=$$(git rev-parse HEAD) docker compose up --build
