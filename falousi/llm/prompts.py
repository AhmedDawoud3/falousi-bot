"""Sandboxed Jinja2 YAML prompt loader and renderer."""

from __future__ import annotations

from functools import cache
from pathlib import Path
from typing import Any

import yaml
from jinja2 import FileSystemLoader, StrictUndefined
from jinja2.sandbox import SandboxedEnvironment

SHARED_PROMPTS_DIR = Path(__file__).resolve().parent / "prompts"


@cache
def _environment(search_paths: tuple[str, ...]) -> SandboxedEnvironment:
    return SandboxedEnvironment(
        loader=FileSystemLoader(list(search_paths)),
        undefined=StrictUndefined,
        trim_blocks=True,
        lstrip_blocks=True,
    )


def _paths_for(prompts_dir: Path | None) -> tuple[str, ...]:
    paths: list[str] = []
    if prompts_dir is not None:
        paths.append(str(Path(prompts_dir).resolve()))
    shared = str(SHARED_PROMPTS_DIR)
    if shared not in paths:
        paths.append(shared)
    return tuple(paths)


@cache
def load_yaml(path: Path) -> dict[str, Any]:
    """Load a YAML mapping from `path` ({} when empty)."""
    with open(path, encoding="utf-8") as file:
        data = yaml.safe_load(file) or {}
    if not isinstance(data, dict):
        raise TypeError(f"Prompt YAML must be a mapping: {path}")
    return data


def load_prompt(prompts_dir: Path, name: str) -> str:
    """Load the `prompt` template string from `<prompts_dir>/<name>.yml`."""
    data = load_yaml(Path(prompts_dir) / f"{name}.yml")
    return str(data.get("prompt", ""))


def render_text(template: str, *, prompts_dir: Path | None = None, **variables: Any) -> str:
    """Render one Jinja2 template string with StrictUndefined checking."""
    env = _environment(_paths_for(prompts_dir))
    return env.from_string(template).render(**variables).strip()


def render_prompt(prompts_dir: Path, name: str, **variables: Any) -> str:
    """Load `<prompts_dir>/<name>.yml` and render its `prompt` via Jinja2."""
    template = load_prompt(prompts_dir, name)
    return render_text(template, prompts_dir=prompts_dir, **variables)
