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
    ok = SimpleNamespace(
        choices=[SimpleNamespace(finish_reason="stop", message=SimpleNamespace(refusal=None))]
    )
    raise_if_refused(ok)

    filtered = SimpleNamespace(
        choices=[SimpleNamespace(finish_reason="content_filter", message=SimpleNamespace())]
    )
    with pytest.raises(ContentRefusedError):
        raise_if_refused(filtered)

    refused_msg = SimpleNamespace(
        choices=[SimpleNamespace(finish_reason="stop", message=SimpleNamespace(refusal="no"))]
    )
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
                choices=[
                    SimpleNamespace(
                        finish_reason="stop",
                        message=SimpleNamespace(parsed=_SampleOut(value=42), refusal=None),
                    )
                ],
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
    rendered = llm_prompts.render_prompt(
        ROOT / "llm" / "prompts", "translate", target_language="English"
    )
    assert "English" in rendered
    assert "Falousi" in rendered


def test_all_capture_yaml_prompts_render():
    cap_prompts = ROOT / "capture" / "prompts"
    vars_by_prompt = {
        "parse_text": {
            "categories": "أكل",
            "goals": "(none)",
            "accounts": "فلوس",
            "people": "أحمد",
            "examples": "(none)",
            "known_merchants": "Seoudi / سعودي",
        },
        "categorize_entry": {"examples": "(none)"},
        "fit_category": {"tree": "أكل (3)"},
        "tidy_categories": {"tree": "أكل (3)"},
        "categorize_lines": {"examples": "(none)"},
        "estimate_price": {"city": "Cairo"},
        "budget_split": {},
        "match_merchant": {},
        "dedup_merchants": {},
        "match_sms": {},
        "read_email": {},
        "read_screenshot": {"categories": "أكل", "accounts": "فلوس: cash", "examples": "(none)"},
        "read_sms": {"accounts": "فلوس: cash", "categories": "أكل", "examples": "(none)"},
        "read_mapping": {},
    }
    yml_names = {p.stem for p in cap_prompts.glob("*.yml")}
    assert yml_names == set(vars_by_prompt)
    for name, kwargs in vars_by_prompt.items():
        rendered = llm_prompts.render_prompt(cap_prompts, name, **kwargs)
        assert rendered, f"{name}.yml rendered empty"


def test_all_categories_yaml_prompts_render():
    cat_prompts = ROOT / "categories" / "prompts"
    assert {p.stem for p in cat_prompts.glob("*.yml")} == {"decide", "decide_lines", "command"}
    plain = llm_prompts.render_prompt(cat_prompts, "decide", violations=[])
    assert "<critique_feedback>\n" not in plain
    with_critique = llm_prompts.render_prompt(
        cat_prompts, "decide", violations=["must stay inside allowed_root"]
    )
    assert "<critique_feedback>\n" in with_critique
    assert "must stay inside allowed_root" in with_critique
    assert llm_prompts.render_prompt(cat_prompts, "decide_lines")
    assert llm_prompts.render_prompt(cat_prompts, "command")


def test_all_agent_yaml_prompts_render():
    agent_prompts = ROOT / "agent" / "prompts"
    assert {p.stem for p in agent_prompts.glob("*.yml")} == {
        "run_system",
        "chat_system",
        "guess_unlogged",
        "title_thread",
        "summarize_chat",
    }
    run_txt = llm_prompts.render_prompt(
        agent_prompts,
        "run_system",
        guide="",
        profile="AI engineer",
        notes="(none)",
        lessons="(none)",
        today="2026-11-28",
    )
    assert "2026-11-28" in run_txt
    chat_txt = llm_prompts.render_prompt(
        agent_prompts,
        "chat_system",
        summary="",
        receipt_id="tx1",
        receipt_minutes=10,
        where="Telegram",
    )
    assert "tx1" in chat_txt and "Telegram" in chat_txt
    for name in ("guess_unlogged", "title_thread", "summarize_chat"):
        assert llm_prompts.render_prompt(agent_prompts, name)


def test_all_memory_yaml_prompts_render():
    mem_prompts = ROOT / "memory" / "prompts"
    assert {p.stem for p in mem_prompts.glob("*.yml")} == {"suggest_entry"}
    plain = llm_prompts.render_prompt(
        mem_prompts,
        "suggest_entry",
        entry_json="{}",
        similar_entries_json="[]",
        examples="(none)",
        violations=[],
    )
    assert "<entry>" in plain and "<critique_feedback>\n" not in plain
    with_critique = llm_prompts.render_prompt(
        mem_prompts,
        "suggest_entry",
        entry_json="{}",
        similar_entries_json="[]",
        examples="(none)",
        violations=["do not overwrite owner note"],
    )
    assert "<critique_feedback>\n" in with_critique
    assert "do not overwrite owner note" in with_critique
