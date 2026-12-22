set windows-shell := ["pwsh", "-NoLogo", "-Command"]

# Everything CI runs.
check: lint typecheck test

install:
    uv sync
    npm --prefix web ci

lint:
    uv run ruff format --check .
    uv run ruff check .
    npm --prefix web run lint

format:
    uv run ruff format .
    uv run ruff check --fix .
    npm --prefix web run format

typecheck:
    uv run ty check falousi function_app.py
    npm --prefix web run typecheck

test:
    uv run pytest

build-web:
    npm --prefix web run build

quality:
    uv run python scripts/crap.py --min 10 --dup 0.8

eval-categories:
    uv run python scripts/eval_categorizer.py --offline

func:
    func start
