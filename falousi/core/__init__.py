"""What happens to a message: policy applied to storage. Imports nothing from any port."""

from __future__ import annotations

from typing import Any

from falousi.core.accounts_backup_flow import AccountsBackupFlowMixin
from falousi.core.budget_flow import BudgetFlowMixin
from falousi.core.capture_flow import CaptureFlowMixin
from falousi.core.categories_flow import CategoriesFlowMixin
from falousi.core.enrichment_flow import EnrichmentFlowMixin
from falousi.core.friends_flow import FriendsFlowMixin
from falousi.core.item_replies import ItemRepliesMixin
from falousi.core.item_saver import ItemSaverMixin
from falousi.core.ledger_flow import LedgerFlowMixin
from falousi.core.media_flow import MediaFlowMixin
from falousi.core.merchants_flow import MerchantsFlowMixin
from falousi.core.merchants_merge import MerchantsMergeMixin
from falousi.core.pending_flow import PendingFlowMixin
from falousi.core.pool_flow import PoolFlowMixin
from falousi.core.reimburse_flow import ReimburseFlowMixin
from falousi.core.shared import (
    CATEGORIZABLE_KINDS,
    EXPORT_MONTH,
    FIRST_ACCOUNTS,
    HABIT_ROWS,
    HABITS_SECONDS,
    INCOME_LOOKBACK_DAYS,
    LAST_COUNT,
    LESSONS_MAX,
    MAX_BUDGET_PT,
    MAX_SPENDING_PT,
    MODES,
    PACE_DAYS,
    PENDING_MINUTES,
    PERSON_KINDS,
    SMS_KINDS,
    SPENDING_KINDS,
    Month,
    Reply,
    Settings,
    _fare_tokens,
    _history_fare_pt,
    _holding_fields,
    _involves_people,
    _new_enrich,
    _new_income,
    _new_spending,
    _pending_what,
    _question,
    _saved_rows,
    _suggest_force_ai,
    _suggest_now,
    _trade_fields,
)
from falousi.core.sms_ingest_flow import SmsIngestFlowMixin
from falousi.core.spoken_receipt_flow import SpokenReceiptFlowMixin


class Core(
    CaptureFlowMixin,
    PendingFlowMixin,
    SpokenReceiptFlowMixin,
    MediaFlowMixin,
    SmsIngestFlowMixin,
    ReimburseFlowMixin,
    LedgerFlowMixin,
    ItemSaverMixin,
    ItemRepliesMixin,
    BudgetFlowMixin,
    PoolFlowMixin,
    AccountsBackupFlowMixin,
    CategoriesFlowMixin,
    FriendsFlowMixin,
    MerchantsFlowMixin,
    MerchantsMergeMixin,
    EnrichmentFlowMixin,
):
    """Application use-cases composed from pure domain policy and storage."""

    def __init__(
        self,
        store: Any,
        parse: Any,
        settings: Settings,
        guess: Any = None,
        seed: bool = True,
        send_document: Any = None,
        send_text: Any = None,
        categorize: Any = None,
        categorize_lines: Any = None,
        fit_category: Any = None,
        tidy_categories: Any = None,
        estimate_price: Any = None,
        match_merchant_alias: Any = None,
        dedup_merchants: Any = None,
        match_sms_candidate: Any = None,
        categorize_decision: Any = None,
        plan_category_command: Any = None,
        categorize_lines_v2: Any = None,
        suggest_memory: Any = None,
        friends_provider: Any = None,
        on_friend_split: Any = None,
        on_friend_request_decision: Any = None,
    ) -> None:
        self.store = store
        self.parse = parse
        self.settings = settings
        self.guess = guess
        self._send_document = send_document
        self._send_text = send_text
        self._categorize = categorize
        self._categorize_lines = categorize_lines
        self._fit_category = fit_category
        self._tidy_categories = tidy_categories
        self._estimate_price = estimate_price
        self._match_merchant_alias = match_merchant_alias
        self._dedup_merchants = dedup_merchants
        self._match_sms_candidate = match_sms_candidate
        self._categorize_decision = categorize_decision
        self._plan_category_command = plan_category_command
        self._categorize_lines_v2 = categorize_lines_v2
        self._suggest_memory = suggest_memory
        self._friends_provider = friends_provider
        self._on_friend_split = on_friend_split
        self._on_friend_request_decision = on_friend_request_decision
        self._pending_restore = None
        self._learned = None
        if seed:
            self._config()


__all__ = [
    "CATEGORIZABLE_KINDS",
    "EXPORT_MONTH",
    "FIRST_ACCOUNTS",
    "HABITS_SECONDS",
    "HABIT_ROWS",
    "INCOME_LOOKBACK_DAYS",
    "LAST_COUNT",
    "LESSONS_MAX",
    "MAX_BUDGET_PT",
    "MAX_SPENDING_PT",
    "MODES",
    "PACE_DAYS",
    "PENDING_MINUTES",
    "PERSON_KINDS",
    "SMS_KINDS",
    "SPENDING_KINDS",
    "Core",
    "Month",
    "Reply",
    "Settings",
    "_fare_tokens",
    "_history_fare_pt",
    "_holding_fields",
    "_involves_people",
    "_new_enrich",
    "_new_income",
    "_new_spending",
    "_pending_what",
    "_question",
    "_saved_rows",
    "_suggest_force_ai",
    "_suggest_now",
    "_trade_fields",
]
