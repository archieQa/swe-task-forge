# One entry point for humans and CI. `make check` is exactly what CI runs.
.PHONY: install fmt lint typecheck test test-fast test-docker check demo clean

install:            ## dev environment + git hooks
	uv sync
	uv run pre-commit install || true

fmt:                ## rewrite files to the house style
	uv run ruff format .
	uv run ruff check --fix .

lint:
	uv run ruff format --check .
	uv run ruff check .

typecheck:
	uv run mypy src tests

test:               ## full suite with the 85% coverage gate
	uv run pytest

test-fast:          ## unit tests only, no coverage gate (~2 s)
	uv run pytest tests/unit --no-cov -q

test-docker:        ## container sandbox tests (needs a Docker daemon)
	uv run pytest -m docker --no-cov

check: lint typecheck test

demo:               ## run the whole pipeline on this repo's own toy fixture
	./scripts/run.sh

clean:
	rm -rf .coverage coverage.xml htmlcov .mypy_cache .ruff_cache .pytest_cache
