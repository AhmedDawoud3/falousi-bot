"""Tests for YAML/Jinja2 prompt rendering, refusal detection, and structured retries."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest
from jinja2 import UndefinedError
from pydantic import BaseModel

from falousi.llm import prompts as llm_prompts
from falousi.llm.refusal import ContentRefusedError, raise_if_refused
from falousi.llm.structured import parse_structured

ROOT = Path(__file__).resolve().parent.parent / "falousi"


def test_render_prompt_supports_strict_undefined_and_partials(tmp_path: Path):
    partial = tmp_path / "rules.jinja2"
    partial.write_text("- Always use EGP", encoding="utf-8")
    yml = tmp_path / "sample.yml"
    yml.write_text(
        "prompt: |\n  Hello {{ user }}\n  {% include 'rules.jinja2' %}\n",
        encoding="utf-8",
    )

    rendered = llm_prompts.render_prompt(tmp_path, "sample", user="Ahmed")
    assert rendered == "Hello Ahmed\n- Always use EGP"

    with pytest.raises(UndefinedError):
        llm_prompts.render_prompt(tmp_path, "sample")


def test_raise_if_refused_handles_openai_and_metadata():
    ok = SimpleNamespace(choices=[SimpleNamespace(finish_reason="stop", message=SimpleNamespace(refusal=None))])
    raise_if_refused(ok)

    filtered = SimpleNamespace(choices=[SimpleNamespace(finish_reason="content_filter", message=SimpleNamespace())])
    with pytest.raises(ContentRefusedError):
        raise_if_refused(filtered)

    refused_msg = SimpleNamespace(choices=[SimpleNamespace(finish_reason="stop", message=SimpleNamespace(refusal="no"))])
    with pytest.raises(ContentRefusedError):
        raise_if_refused(refused_msg)


class _SampleOut(BaseModel):
    value: int


def test_parse_structured_retries_with_validation_feedback():
    seen_messages: list[list[dict[str, str]]] = []
    calls = 0

    class _Completions:
        def parse(self, **kwargs):
            nonlocal calls
            calls += 1
            seen_messages.append(kwargs["messages"])
            if calls == 1:
                _SampleOut.model_validate({"value": "bad"})
            return SimpleNamespace(
                choices=[SimpleNamespace(finish_reason="stop", message=SimpleNamespace(parsed=_SampleOut(value=42), refusal=None))],
                usage=SimpleNamespace(prompt_tokens=3, completion_tokens=2),
            )

    client = SimpleNamespace(chat=SimpleNamespace(completions=_Completions()))
    usages = []
    out = parse_structured(
        client,
        "dep",
        messages=[{"role": "system", "content": "sys"}, {"role": "user", "content": "hi"}],
        response_format=_SampleOut,
        max_retries=1,
        on_usage=usages.append,
        subject="sample",
    )
    assert out == _SampleOut(value=42)
    assert len(usages) == 1
    assert calls == 2
    assert "<validation_error>" in seen_messages[1][-1]["content"]


def test_parse_structured_returns_fallback_after_validation_exhausted():
    class _Completions:
        def parse(self, **_kwargs):
            _SampleOut.model_validate({"value": "bad"})

    client = SimpleNamespace(chat=SimpleNamespace(completions=_Completions()))
    fallback = _SampleOut(value=0)
    out = parse_structured(
        client,
        "dep",
        messages=[{"role": "user", "content": "hi"}],
        response_format=_SampleOut,
        fallback=fallback,
        max_retries=1,
    )
    assert out == fallback


def test_all_llm_yaml_prompts_render():
    rendered = llm_prompts.render_prompt(ROOT / "llm" / "prompts", "translate", target_language="English")
    assert "English" in rendered
    assert "Falousi" in rendered
