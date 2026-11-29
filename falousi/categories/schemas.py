"""Pydantic schemas for category decisions, dynamic splits, and NL taxonomy commands."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class NewCategorySpec(BaseModel):
    parent_id: str = ""
    name_en: str = Field(min_length=1, max_length=40)
    name_ar: str = Field(min_length=1, max_length=40)
    description: str = Field(default="", max_length=240)


class SplitChildSpec(BaseModel):
    key: str = Field(min_length=1, max_length=40)
    name_en: str = Field(min_length=1, max_length=40)
    name_ar: str = Field(min_length=1, max_length=40)


class EntryReassignment(BaseModel):
    row_key: str = Field(min_length=1, max_length=80)
    target_child: str = Field(min_length=1, max_length=40)
    reason: str = Field(default="", max_length=200)


class SplitPlan(BaseModel):
    parent_id: str = Field(min_length=1, max_length=80)
    children: list[SplitChildSpec] = Field(min_length=2, max_length=6)
    reassignments: list[EntryReassignment] = Field(default_factory=list)
    new_entry_target_child: str = Field(min_length=1, max_length=40)


class RuleSuggestionSpec(BaseModel):
    match_type: Literal["merchant", "keyword"]
    pattern: str = Field(min_length=1, max_length=80)
    scope: Literal["exact", "subtree"] = "exact"


class CategorizeDecision(BaseModel):
    action: Literal["assign_existing", "create_category", "split_leaf", "uncertain"]
    target_category_id: str = ""
    new_category: NewCategorySpec | None = None
    split_plan: SplitPlan | None = None
    candidate_category_ids: list[str] = Field(default_factory=list)
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    reason: str = Field(default="", max_length=240)
    suggest_rule: RuleSuggestionSpec | None = None


class CategoryCommandOp(BaseModel):
    op: Literal["promote", "reparent", "merge", "rename", "split", "delete", "pin"]
    target_id: str = Field(min_length=1, max_length=80)
    new_parent_id: str = ""
    into_id: str = ""
    name_en: str = ""
    name_ar: str = ""
    pin: bool | None = None
    children: list[SplitChildSpec] = Field(default_factory=list)


class CategoryCommandPlan(BaseModel):
    summary: str = Field(default="", max_length=240)
    operations: list[CategoryCommandOp] = Field(default_factory=list, max_length=10)


class LineCategoryDecision(BaseModel):
    line_id: str = Field(min_length=1, max_length=40)
    action: Literal["assign_existing", "create_category", "uncertain"]
    target_category_id: str = ""
    new_category: NewCategorySpec | None = None
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)


class CategorizeLinesDecision(BaseModel):
    decisions: list[LineCategoryDecision] = Field(default_factory=list, max_length=100)
