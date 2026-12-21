"""Pydantic v2 boundary schemas for LLM memory suggestions."""

from __future__ import annotations

from pydantic import BaseModel, Field


class SuggestedRuleSpec(BaseModel):
    label: str = ""
    merchant_id: str = ""
    raw_payee_pattern: str = ""
    amount_exact_pt: int | None = None
    set_note: str = ""
    set_category_id: str = ""
    set_kind: str = ""


class MemorySuggestionOutput(BaseModel):
    note: str = ""
    merchant_id: str = ""
    merchant_name_en: str = ""
    merchant_name_ar: str = ""
    category_id: str = ""
    kind: str = ""
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    reasoning: str = ""
    evidence_ids: list[str] = Field(default_factory=list)
    suggested_rule: SuggestedRuleSpec | None = None
