"""Pydantic schemas for closed helper calls in the Coach agent."""

from __future__ import annotations

from pydantic import BaseModel, Field


class Guess(BaseModel):
    guess: str = Field(max_length=80)


class ChatSummary(BaseModel):
    summary: str


class ThreadTitle(BaseModel):
    title: str
