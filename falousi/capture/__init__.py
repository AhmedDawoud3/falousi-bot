"""Capture subpackage: closed parsers, readers, STT, and tabular/SMS imports."""

from __future__ import annotations

from importlib import import_module
from typing import Any

_SUBMODULES = {
    "schemas": "falousi.capture.schemas",
    "parser": "falousi.capture.parser",
    "readers": "falousi.capture.readers",
    "transcribe": "falousi.capture.transcribe",
    "imports": "falousi.capture.imports",
}


def __getattr__(name: str) -> Any:
    target = _SUBMODULES.get(name)
    if target is not None:
        return import_module(target)
    raise AttributeError(f"module 'falousi.capture' has no attribute {name!r}")
