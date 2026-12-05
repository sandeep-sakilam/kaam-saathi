# Quality gate and common tasks. Uses uv (https://docs.astral.sh/uv/).
UV ?= uv
RUN := $(UV) run

.PHONY: install dev check lint format format-check typecheck test e2e docker-up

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

## Browser end-to-end tests (Playwright + Chromium, axe accessibility checks).
e2e:
	$(RUN) pytest -q -m e2e -p no:cacheprovider

docker-up:
	GIT_SHA=$$(git rev-parse HEAD) docker compose up --build
