set windows-shell := ["pwsh", "-NoLogo", "-Command"]

# Everything CI runs.
check: lint typecheck test

install:
    uv pip install -p .venv -r requirements-dev.txt
    npm --prefix web ci

lint:
    .venv/Scripts/ruff.exe format --check .
    .venv/Scripts/ruff.exe check .
    npm --prefix web run lint

format:
    .venv/Scripts/ruff.exe format .
    .venv/Scripts/ruff.exe check --fix .
    npm --prefix web run format

typecheck:
    .venv/Scripts/ty.exe check falousi function_app.py

test:
    .venv/Scripts/python.exe -m pytest

build-web:
    npm --prefix web run build

quality:
    .venv/Scripts/python.exe scripts/crap.py --min 10 --dup 0.8

eval-categories:
    .venv/Scripts/python.exe scripts/eval_categorizer.py --offline

func:
    func start
