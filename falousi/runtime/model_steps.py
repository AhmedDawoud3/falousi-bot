"""Lazy tracked core model step builders and re-exports."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from falousi import trace
from falousi.llm import usage
from falousi.llm.factory import FoundryConfig, count_usage, tracked_step
from falousi.runtime.reader_steps import build_reader_steps


def build_core_steps(
    http: Any,
    cfg: FoundryConfig,
    foundry: Callable[[], Any],
    store: Any,
) -> dict[str, Any]:
    """Return tracked parse, categorize, transcribe, guess, and matching callables for Core."""
    deployment = cfg.parse_deployment
    analysis = cfg.analysis_deployment
    base_url, api_key = cfg.base_url, cfg.api_key

    def counted(name: str) -> Any:
        return count_usage(store, name)

    def parse(text: str, **labels: Any) -> Any:
        from falousi.capture.parser import parse_text

        trace.searchable(text)
        return tracked_step(
            "parse",
            deployment,
            {"text": text, **labels},
            lambda: parse_text(foundry(), deployment, text, on_usage=counted(deployment), **labels),
            is_unknown=lambda out: out.intent == "unknown",
        )

    def fit_category(label: str, tree: Any = (), note: str = "", merchant: str = "") -> Any:
        from falousi.capture.parser import fit_category as fit

        return tracked_step(
            "fit_category",
            deployment,
            {"label": label, "merchant": merchant},
            lambda: fit(
                foundry(),
                deployment,
                label,
                tree=tree,
                note=note,
                merchant=merchant,
                on_usage=counted(deployment),
            ),
            is_unknown=lambda out: not out,
        )

    def tidy_categories(tree: Any = ()) -> Any:
        from falousi.capture.parser import tidy_categories as tidy

        return tracked_step(
            "tidy_categories",
            deployment,
            {"categories": len(tree)},
            lambda: tidy(foundry(), deployment, tree=tree, on_usage=counted(deployment)),
            is_unknown=lambda out: not out,
        )

    def categorize(
        note: str,
        examples: Any = (),
        merchant: str = "",
        kind: str = "free",
        amount: float | None = None,
        items: Any = (),
    ) -> Any:
        from falousi.capture.parser import categorize_entry

        trace.searchable(note)
        return tracked_step(
            "categorize",
            deployment,
            {"note": note, "merchant": merchant, "kind": kind},
            lambda: categorize_entry(
                foundry(),
                deployment,
                note,
                examples=examples,
                merchant=merchant,
                kind=kind,
                amount=amount,
                items=items,
                on_usage=counted(deployment),
            ),
            is_unknown=lambda out: not out,
        )

    def categorize_lines(lines: Any, examples: Any = (), merchant: str = "") -> Any:
        from falousi.capture.parser import categorize_receipt_lines

        return tracked_step(
            "categorize_lines",
            deployment,
            {"count": len(lines), "merchant": merchant},
            lambda: categorize_receipt_lines(
                foundry(),
                deployment,
                lines,
                examples=examples,
                merchant=merchant,
                on_usage=counted(deployment),
            ),
            is_unknown=lambda out: not out,
        )

    def estimate_price(item_name: str, city: str = "Cairo") -> Any:
        from falousi.capture.parser import estimate_unit_price

        return tracked_step(
            "estimate_price",
            deployment,
            {"item": item_name, "city": city},
            lambda: estimate_unit_price(
                foundry(),
                deployment,
                item_name,
                city=city,
                on_usage=counted(deployment),
            ),
            is_unknown=lambda out: out is None,
        )

    def categorize_decision(payload: dict[str, Any]) -> Any:
        from falousi.categories import llm_decide_category

        entry = payload.get("entry") or {}
        trace.searchable(entry.get("note", ""))
        return tracked_step(
            "categorize_decide",
            deployment,
            {
                "note": entry.get("note", ""),
                "merchant": entry.get("merchant", ""),
                "allowed_root_id": payload.get("allowed_root_id", ""),
            },
            lambda: llm_decide_category(
                foundry(), deployment, payload, on_usage=counted(deployment)
            ),
            is_unknown=lambda out: not out or out.get("action") == "uncertain",
        )

    def categorize_lines_v2(payload: dict[str, Any]) -> Any:
        from falousi.categories import llm_decide_lines

        return tracked_step(
            "categorize_lines_v2",
            deployment,
            {"count": len(payload.get("lines") or ()), "merchant": payload.get("merchant", "")},
            lambda: llm_decide_lines(foundry(), deployment, payload, on_usage=counted(deployment)),
            is_unknown=lambda out: not out,
        )

    def plan_category_command(payload: dict[str, Any]) -> Any:
        from falousi.categories import llm_plan_category_command

        trace.searchable(payload.get("instruction", ""))
        return tracked_step(
            "plan_category_command",
            deployment,
            {"instruction": payload.get("instruction", "")},
            lambda: llm_plan_category_command(
                foundry(), deployment, payload, on_usage=counted(deployment)
            ),
            is_unknown=lambda out: not out,
        )

    def suggest_memory(payload: dict[str, Any]) -> Any:
        from falousi.memory import llm_suggest_memory

        entry = payload.get("entry") or {}
        trace.searchable(entry.get("note", ""))
        return tracked_step(
            "suggest_memory",
            deployment,
            {
                "note": entry.get("note", ""),
                "merchant": entry.get("merchant", ""),
                "row_key": entry.get("row_key", ""),
            },
            lambda: llm_suggest_memory(
                foundry(), deployment, payload, on_usage=counted(deployment)
            ),
            is_unknown=lambda out: not out,
        )

    def listen(audio: bytes, content_type: str = "audio/ogg") -> str:
        from falousi.capture.transcribe import transcribe

        with trace.step("speech_to_text", "model", input=trace.Media(audio, content_type)) as step:
            step.output = transcribe(http, base_url, api_key, audio, content_type)
            return step.output

    def guess(notes: list[str], gap: str) -> str:
        if not analysis or usage.over_cap(store, datetime.now(UTC)):
            return ""
        from falousi.agent import guess_unlogged

        return tracked_step(
            "guess_unlogged",
            analysis,
            {"notes": notes, "gap": gap},
            lambda: guess_unlogged(foundry(), analysis, notes, gap, counted(analysis)),
        )

    def _capped_match_step(step_name: str, fn: Any, meta: dict[str, Any], *args: Any) -> Any:
        if usage.over_cap(store, datetime.now(UTC)):
            return None
        return tracked_step(
            step_name,
            deployment,
            meta,
            lambda: fn(foundry(), deployment, *args, on_usage=counted(deployment)),
        )

    def match_merchant_alias(spoken: str, known: list[dict[str, Any]]) -> Any:
        from falousi.capture import parser as parser_mod

        trace.searchable(spoken)
        return _capped_match_step(
            "match_merchant_alias",
            parser_mod.match_merchant_alias,
            {"spoken": spoken, "candidates": len(known)},
            spoken,
            known,
        )

    def dedup_merchants(known: list[dict[str, Any]]) -> Any:
        from falousi.capture.estimators import dedup_merchants as dedup_fn

        return _capped_match_step(
            "dedup_merchants",
            dedup_fn,
            {"candidates": len(known)},
            known,
        )

    def match_sms_candidate(incoming: dict[str, Any], candidates: list[dict[str, Any]]) -> Any:
        from falousi.capture import parser as parser_mod

        return _capped_match_step(
            "match_sms_candidate",
            parser_mod.match_sms_candidate,
            {"incoming": incoming, "candidates": len(candidates)},
            incoming,
            candidates,
        )

    return {
        "counted": counted,
        "parse": parse,
        "fit_category": fit_category,
        "tidy_categories": tidy_categories,
        "categorize": categorize,
        "categorize_lines": categorize_lines,
        "estimate_price": estimate_price,
        "categorize_decision": categorize_decision,
        "categorize_lines_v2": categorize_lines_v2,
        "plan_category_command": plan_category_command,
        "suggest_memory": suggest_memory,
        "listen": listen,
        "guess": guess,
        "match_merchant_alias": match_merchant_alias,
        "dedup_merchants": dedup_merchants,
        "match_sms_candidate": match_sms_candidate,
    }


__all__ = ["build_core_steps", "build_reader_steps"]
