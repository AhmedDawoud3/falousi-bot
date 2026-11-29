"""Coach agent toolbox and exports."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from typing import Any

from falousi.agent.tools.read_ops import QUERY_LIMIT, ReadOpsMixin, _receipt_view
from falousi.agent.tools.schemas import (
    ACCESS,
    CHAT_TOOLS,
    INCOME_TOOLS,
    READ_TOOLS,
    WRITE_TOOLS,
    Accounts,
    AddTransaction,
    AgentNotes,
    BillPayment,
    BillShare,
    CancelFollowUp,
    Categories,
    CreateProposal,
    DeleteNote,
    DeleteTransaction,
    EditTransaction,
    FollowUp,
    FollowUps,
    GoalsAndPlan,
    GoalShare,
    Holdings,
    IncomePaths,
    Lessons,
    MergeCategories,
    MonthSummary,
    People,
    Profile,
    QueryTransactions,
    Repaid,
    RestructureCategories,
    SendMessage,
    SpendingBy,
    SplitBill,
    SplitEntryCategories,
    SplitSlice,
    WhatIf,
    WriteNote,
    tools_for,
)
from falousi.agent.tools.write_ops import (
    ASK_FIRST,
    MAX_UNASKED_CHANGES,
    Guard,
    WriteOpsMixin,
    _NoGuard,
)
from falousi.domain import policy


class Toolbox(ReadOpsMixin, WriteOpsMixin):
    def __init__(
        self,
        core: Any,
        audit: Any,
        send_limited: Callable[[str, datetime], bool],
    ) -> None:
        self.core = core
        self.store = core.store
        self.audit = audit
        self.send_limited = send_limited
        self._guards: dict[str, Any] = {}

    def call(
        self,
        model: type[Any],
        args: Any,
        run_id: str,
        now: datetime,
        guard: Any = None,
    ) -> Any:
        self._guards[run_id] = guard or _NoGuard()
        try:
            return getattr(self, f"_tool_{model.__name__}")(args, run_id, now)
        finally:
            self._guards.pop(run_id, None)

    def _guard(self, run_id: str) -> Any:
        return self._guards[run_id]

    def _input_key(self, label: str) -> str:
        key = policy.category_key(label)
        return (
            key
            if self.store.get("categories", key)
            else policy.category_key(policy.category_path(label))
        )


__all__ = [
    "ACCESS",
    "ASK_FIRST",
    "CHAT_TOOLS",
    "INCOME_TOOLS",
    "MAX_UNASKED_CHANGES",
    "QUERY_LIMIT",
    "READ_TOOLS",
    "WRITE_TOOLS",
    "Accounts",
    "AddTransaction",
    "AgentNotes",
    "BillPayment",
    "BillShare",
    "CancelFollowUp",
    "Categories",
    "CreateProposal",
    "DeleteNote",
    "DeleteTransaction",
    "EditTransaction",
    "FollowUp",
    "FollowUps",
    "GoalShare",
    "GoalsAndPlan",
    "Guard",
    "Holdings",
    "IncomePaths",
    "Lessons",
    "MergeCategories",
    "MonthSummary",
    "People",
    "Profile",
    "QueryTransactions",
    "Repaid",
    "RestructureCategories",
    "SendMessage",
    "SpendingBy",
    "SplitBill",
    "SplitEntryCategories",
    "SplitSlice",
    "Toolbox",
    "WhatIf",
    "WriteNote",
    "_receipt_view",
    "tools_for",
]
