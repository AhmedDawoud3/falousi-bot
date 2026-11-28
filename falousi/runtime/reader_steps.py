"""Lazy tracked reader, translation, and budget suggestion step builders for WebApi."""

from __future__ import annotations

import os
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any, Literal

from falousi import trace
from falousi.llm import usage
from falousi.llm.factory import FoundryConfig, tracked_step


def build_reader_steps(
    cfg: FoundryConfig,
    foundry: Callable[[], Any],
    store: Any,
    core: Any,
    counted: Any,
) -> dict[str, Any]:
    """Return tracked screenshot, SMS, mapping, email, translate, and budget suggestion steps."""
    deployment = cfg.parse_deployment
    analysis = cfg.analysis_deployment
    vision = cfg.vision_deployment
    translator = cfg.translate_deployment

    def active_accounts() -> list[str]:
        return [
            f"{row['name']}: {row['type']}"
            for row in core.read_accounts()
            if not row.get("archived")
        ]

    read_photo = None
    if vision:

        def read_photo(image: bytes, media_type: str) -> Any:
            from falousi.capture import readers

            return tracked_step(
                "read_screenshot",
                vision,
                trace.Media(image, media_type),
                lambda: readers.read_screenshot(
                    foundry(),
                    vision,
                    image,
                    media_type,
                    counted(vision),
                    core.category_tree(),
                    core.examples(""),
                    active_accounts(),
                ),
                is_unknown=lambda out: out.doc_type == "unknown",
            )

    def read_sms(text: str) -> Any:
        from falousi.capture import readers

        accounts = active_accounts()
        categories = core.category_tree()
        examples = core.examples(text)
        return tracked_step(
            "read_sms",
            deployment,
            {"text": text, "accounts": accounts, "examples": examples},
            lambda: readers.read_sms(
                foundry(), deployment, text, accounts, counted(deployment), categories, examples
            ),
            is_unknown=lambda out: out.kind == "unknown",
        )

    def read_mapping(columns: list[str], rows: list[list[str]]) -> Any:
        from falousi.capture import readers

        return tracked_step(
            "read_mapping",
            deployment,
            {"columns": columns, "rows": rows},
            lambda: readers.read_mapping(foundry(), deployment, columns, rows, counted(deployment)),
        )

    read_email = None
    if analysis and os.environ.get("THNDR_READER_ENABLED") == "1":

        def read_email(subject: str, body: str) -> Any:
            from falousi.capture import readers

            trace.searchable(subject)
            return tracked_step(
                "read_email",
                analysis,
                {"subject": subject, "body": body},
                lambda: readers.read_email(foundry(), analysis, subject, body, counted(analysis)),
            )

    def translate(texts: list[str], target: Literal["en", "ar"]) -> dict[str, str]:
        from falousi.llm import translate as tr_mod

        with trace.step(
            "translate", "model", input={"texts": texts, "target": target}, deployment=translator
        ) as step:
            if usage.over_cap(store, datetime.now(UTC)):
                step.output = tr_mod.translate_texts(None, "", texts, target, store=store)
            else:
                step.output = tr_mod.translate_texts(
                    foundry(), translator, texts, target, store=store, on_usage=counted(translator)
                )
            return step.output

    def suggest_budget(ctx: dict[str, Any], *, lang: str = "ar") -> Any:
        from falousi.capture import parser as parser_mod

        budget_model = analysis or deployment
        trace.searchable(ctx.get("note", ""))
        return tracked_step(
            "suggest_budget",
            budget_model,
            {"income_pt": ctx["income_pt"], "mode": ctx["mode"], "note": ctx.get("note", "")},
            lambda: parser_mod.suggest_budget_split(
                foundry(),
                budget_model,
                ctx,
                lang=lang,
                on_usage=counted(budget_model),
            ),
        )

    return {
        "read_photo": read_photo,
        "read_sms": read_sms,
        "read_mapping": read_mapping,
        "read_email": read_email,
        "translate": translate,
        "suggest_budget": suggest_budget,
    }
