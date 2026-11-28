"""Closed voice and text parser: one model call, schema output, no tools (SPEC section 4)."""

from decimal import Decimal
from functools import cache
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, ValidationError, field_validator, model_validator

from falousi import dates, policy
from falousi.money import to_pt

PROMPT_PATH = Path(__file__).resolve().parent.parent / "prompts" / "parse_system.md"
ITEMLESS_INTENTS = {"undo", "remaining", "ask", "request", "unknown", "trade"}


def _is_money(value):
    if value <= 0 or Decimal(str(value)).as_tuple().exponent < -2:
        raise ValueError("amount must be positive with up to 2 decimals")
    return value


class Other(BaseModel):
    """Someone else's part of a purchase. `paid` means the money already came from them; otherwise they owe it."""

    person: str
    amount: float
    paid: bool

    @field_validator("amount")
    @classmethod
    def amount_is_money(cls, value):
        return _is_money(value)

    @field_validator("person")
    @classmethod
    def person_is_named(cls, value):
        if not value.strip():
            raise ValueError("person needs a name")
        return value.strip()[:40]


class SpokenLine(BaseModel):
    """One item mentioned inside a spoken/typed shopping purchase. No totals added here."""

    name: str
    qty: float | None = None
    amount: float | None = None

    @field_validator("name")
    @classmethod
    def line_name_fits(cls, value):
        if not value.strip():
            raise ValueError("line name must be non-empty")
        return value.strip()[:80]

    @field_validator("qty")
    @classmethod
    def qty_positive(cls, value):
        if value is not None and value <= 0:
            raise ValueError("qty must be positive")
        return value

    @field_validator("amount")
    @classmethod
    def line_amount_is_money(cls, value):
        return _is_money(value) if value is not None else None


class Item(BaseModel):
    amount: float | None
    note: str
    kind: Literal["free", "fixed", "goal", "refund", "income", "transfer", "to_person", "from_person"]
    category: str = ""
    goal: str | None
    person: str | None = None
    paid_by: str | None = None
    others: list[Other] = Field(default_factory=list)
    merchant: str | None = None
    lines: list[SpokenLine] = Field(default_factory=list)

    @field_validator("amount")
    @classmethod
    def amount_is_money(cls, value):
        return _is_money(value) if value is not None else None

    @field_validator("note")
    @classmethod
    def note_fits(cls, value):
        return value.strip()[:80]

    @field_validator("merchant")
    @classmethod
    def merchant_fits(cls, value):
        if value is None:
            return None
        stripped = value.strip()[:80]
        return stripped or None

    @model_validator(mode="after")
    def amount_or_lines(self):
        if self.amount is None and not self.lines and not self.note and not self.merchant:
            raise ValueError("amount, note, merchant, or lines required")
        return self


class Trade(BaseModel):
    side: Literal["buy", "sell"]
    ticker: str
    quantity: float
    price: float

    @field_validator("quantity", "price")
    @classmethod
    def is_positive(cls, value):
        if value <= 0:
            raise ValueError("must be positive")
        return value


class ParseResult(BaseModel):
    intent: Literal[
        "add",
        "income",
        "transfer",
        "person",
        "balance_check",
        "trade",
        "correct_last",
        "undo",
        "remaining",
        "ask",
        "request",
        "unknown",
    ]
    items: list[Item]
    account: str | None
    to_account: str | None
    trade: Trade | None
    date_offset_days: int
    time: str | None = None
    confidence: Literal["high", "medium", "low"]

    @model_validator(mode="after")
    def shape_matches_intent(self):
        if not -7 <= self.date_offset_days <= 0:
            raise ValueError("date_offset_days must be from -7 to 0")
        if self.time is not None and not dates.valid_time(self.time):
            raise ValueError("time must be 24-hour HH:MM or None")
        if self.intent in ITEMLESS_INTENTS and self.items:
            raise ValueError(f"{self.intent} takes no items")
        if (self.intent == "trade") != (self.trade is not None):
            raise ValueError("trade data belongs to the trade intent only")
        return self


UNKNOWN = ParseResult(
    intent="unknown",
    items=[],
    account=None,
    to_account=None,
    trade=None,
    date_offset_days=0,
    confidence="low",
)


@cache
def _prompt_template():
    return PROMPT_PATH.read_text(encoding="utf-8").split("\n", 1)[1].strip()


def _system_prompt(categories, goals, accounts, people, examples=()):
    prompt = _prompt_template()
    for name, values in (("categories", categories), ("goals", goals), ("accounts", accounts), ("people", people)):
        prompt = prompt.replace(f"{{{name}}}", ", ".join(values) or "(none)")
    lines = "\n".join(f"- {line}" for line in examples[: policy.EXAMPLES_MAX])
    return prompt.replace("{examples}", lines or "(none)")


def parse_text(
    client, deployment, text, categories=(), goals=(), accounts=(), people=(), examples=(), reasoning_effort="low", on_usage=None
):
    """Return a validated ParseResult. Invalid model output becomes UNKNOWN; transport errors raise."""
    import openai

    options = {"reasoning_effort": reasoning_effort} if reasoning_effort else {}
    try:
        completion = client.chat.completions.parse(
            model=deployment,
            messages=[
                {"role": "system", "content": _system_prompt(categories, goals, accounts, people, examples)},
                {"role": "user", "content": text},
            ],
            response_format=ParseResult,
            timeout=20,
            **options,
        )
    except (ValidationError, openai.LengthFinishReasonError, openai.ContentFilterFinishReasonError):
        return UNKNOWN
    except openai.BadRequestError as error:
        if error.code == "content_filter":
            return UNKNOWN
        raise
    if on_usage:
        on_usage(completion.usage)
    return completion.choices[0].message.parsed or UNKNOWN


class CategoryChoice(BaseModel):
    category: str


def categorize_entry(
    client, deployment, note, examples=(), merchant="", kind="free", amount=None, items=(), on_usage=None
):
    """Step 1: one closed call naming the best Arabic category for an entry, blind to the owner's tree. Invalid output returns ''."""
    import openai

    prompt = (
        "Name the single most accurate Arabic category for one Egyptian household transaction.\n"
        "Format: 1 to 3 short Arabic parts joined by ' › ' "
        "(e.g. 'أكل › قهوة', 'مواصلات › تاكسي', 'فواتير › إنترنت', 'صحة › جيم', 'تسوق › ملابس').\n"
        "Rules:\n"
        "- Judge only what the transaction is. You are not shown any existing categories; a later step fits your answer to them.\n"
        "- Be specific but general enough to hold other similar purchases (a taxi ride is 'مواصلات › تاكسي', not its destination).\n"
        "- Return '' ONLY if the description itself is completely ambiguous/unidentifiable (e.g. a raw unknown bank code).\n"
        "- If matching owner examples appear below, follow them.\n"
        f"Matching owner examples: {'; '.join(examples) or '(none)'}"
    )
    parts = []
    if merchant:
        parts.append(f"Merchant: {merchant}")
    if note:
        parts.append(f"Note: {note}")
    if kind and kind != "free":
        parts.append(f"Kind: {kind}")
    if amount is not None:
        parts.append(f"Amount: {amount} EGP")
    if items:
        item_names = ", ".join(str(x).strip() for x in list(items)[:10] if str(x).strip())
        if item_names:
            parts.append(f"Receipt items: {item_names}")
    user = "\n".join(parts) or "Note: (empty)"
    try:
        completion = client.chat.completions.parse(
            model=deployment,
            messages=[{"role": "system", "content": prompt}, {"role": "user", "content": user}],
            response_format=CategoryChoice,
            timeout=15,
        )
    except (ValidationError, openai.LengthFinishReasonError, openai.ContentFilterFinishReasonError):
        return ""
    except openai.BadRequestError as error:
        if error.code == "content_filter":
            return ""
        raise
    if on_usage:
        on_usage(completion.usage)
    parsed = completion.choices[0].message.parsed
    return (parsed.category or "").strip() if parsed else ""


class CategoryFit(BaseModel):
    path: str


def fit_category(client, deployment, label, tree=(), note="", merchant="", on_usage=None):
    """Step 2: one closed call fitting a proposed label to the owner's tree [(path, entries)]: an existing path, or a new child/top-level path."""
    import openai

    shown = "; ".join(f"{path} ({count})" for path, count in tree) or "(none yet)"
    prompt = (
        "Fit a proposed category label to the owner's existing category tree and answer with one path.\n"
        "Format: 1 to 3 short Arabic parts joined by ' › '.\n"
        "- If an existing path means the same thing as the label, return that exact path (spelling as shown). Prefer the one used more often.\n"
        "- If the label is a more specific kind of an existing parent, return a new path under that parent.\n"
        "- Otherwise return a clean new top-level Arabic path. Never put the label under a parent it does not belong to.\n"
        f"Existing paths (entries each): {shown}"
    )
    user = f"Proposed label: {label}\nNote: {note}\nMerchant: {merchant}"
    try:
        completion = client.chat.completions.parse(
            model=deployment,
            messages=[{"role": "system", "content": prompt}, {"role": "user", "content": user}],
            response_format=CategoryFit,
            timeout=15,
        )
    except (ValidationError, openai.LengthFinishReasonError, openai.ContentFilterFinishReasonError):
        return ""
    except openai.BadRequestError as error:
        if error.code == "content_filter":
            return ""
        raise
    if on_usage:
        on_usage(completion.usage)
    parsed = completion.choices[0].message.parsed
    return (parsed.path or "").strip() if parsed else ""


class TidyMove(BaseModel):
    from_path: str
    to_path: str
    reason: str


class TidyPlan(BaseModel):
    moves: list[TidyMove]


def tidy_categories(client, deployment, tree=(), on_usage=None):
    """One closed call proposing merges, moves and renames for the owner's tree [(path, entries)]. Invalid output returns []."""
    import openai

    shown = "; ".join(f"{path} ({count})" for path, count in tree) or "(none)"
    prompt = (
        "Tidy one person's expense category tree. Propose moves: each is {from_path, to_path, reason}.\n"
        "- Merge near-duplicates and spelling variants into the clearer or more used path (to_path = that existing path).\n"
        "- Move a top-level category under an existing parent only when it clearly belongs there.\n"
        "- Rename only to fix an unclear or wrong name.\n"
        "- Paths are Arabic, 1 to 4 parts joined by ' › '. from_path must be an existing path exactly as shown.\n"
        "- Never move a path into itself. Propose nothing when the tree is already clean. At most 10 moves, each with a short reason.\n"
        f"Paths (entries each): {shown}"
    )
    try:
        completion = client.chat.completions.parse(
            model=deployment,
            messages=[{"role": "system", "content": prompt}, {"role": "user", "content": "Propose the moves."}],
            response_format=TidyPlan,
            timeout=30,
        )
    except (ValidationError, openai.LengthFinishReasonError, openai.ContentFilterFinishReasonError):
        return []
    except openai.BadRequestError as error:
        if error.code == "content_filter":
            return []
        raise
    if on_usage:
        on_usage(completion.usage)
    parsed = completion.choices[0].message.parsed
    return [{"from": move.from_path, "to": move.to_path, "reason": move.reason} for move in parsed.moves] if parsed else []


class LineCategory(BaseModel):
    id: str
    category: str


class ReceiptLinesCategories(BaseModel):
    lines: list[LineCategory]


def categorize_receipt_lines(client, deployment, lines, examples=(), merchant="", on_usage=None):
    """Step 1: one closed call naming the best Arabic category per receipt line, blind to the owner's tree. Invalid output returns {}."""
    import openai

    if not lines:
        return {}
    prompt = (
        "Name the single most accurate Arabic category for each receipt line by id.\n"
        "Format: 1 to 3 short Arabic parts joined by ' › ' "
        "(e.g. 'بقالة › ألبان', 'أكل › قهوة', 'منظفات', 'صحة › صيدلية', 'تسوق › ملابس').\n"
        "Rules:\n"
        "- Judge only what each item is. You are not shown any existing categories; a later step fits your answers to them.\n"
        "- Be specific but general enough to hold other similar items (milk is 'بقالة › ألبان', not the brand).\n"
        "- Return '' ONLY if the item name is completely ambiguous/unidentifiable.\n"
        "- If matching owner examples appear below, follow them.\n"
        f"Matching owner examples: {'; '.join(examples) or '(none)'}"
    )
    compact = [{"id": line.get("id", ""), "name": line.get("name", ""), "original": line.get("original", "")} for line in lines]
    user = f"Merchant: {merchant}\nLines: {compact}"
    try:
        completion = client.chat.completions.parse(
            model=deployment,
            messages=[{"role": "system", "content": prompt}, {"role": "user", "content": user}],
            response_format=ReceiptLinesCategories,
            timeout=20,
        )
    except (ValidationError, openai.LengthFinishReasonError, openai.ContentFilterFinishReasonError):
        return {}
    except openai.BadRequestError as error:
        if error.code == "content_filter":
            return {}
        raise
    if on_usage:
        on_usage(completion.usage)
    parsed = completion.choices[0].message.parsed
    return {item.id: (item.category or "").strip() for item in parsed.lines} if parsed else {}


class UnitPriceEstimate(BaseModel):
    unit_price: float | None


def estimate_unit_price(client, deployment, item_name, city="Cairo", on_usage=None):
    """One closed guess for a single unit price (in piasters) in `city`, or None."""
    import openai

    if not item_name:
        return None
    prompt = (
        f"Give a rough typical retail, fare, or service price in EGP in {city} for one unit or trip of this item. "
        "Respond with null if unknown. Never sum multiple items."
    )
    try:
        completion = client.chat.completions.parse(
            model=deployment,
            messages=[{"role": "system", "content": prompt}, {"role": "user", "content": str(item_name)[:80]}],
            response_format=UnitPriceEstimate,
            timeout=15,
        )
    except (ValidationError, openai.LengthFinishReasonError, openai.ContentFilterFinishReasonError):
        return None
    except openai.BadRequestError as error:
        if error.code == "content_filter":
            return None
        raise
    if on_usage:
        on_usage(completion.usage)
    parsed = completion.choices[0].message.parsed
    if not parsed or parsed.unit_price is None or parsed.unit_price <= 0:
        return None
    return to_pt(round(parsed.unit_price, 2))


class BudgetGoalAlloc(BaseModel):
    id: str
    amount_egp: float


class BudgetSplitSuggestion(BaseModel):
    free_egp: float
    fixed_egp: float
    invest_egp: float
    safety_egp: float
    goals: list[BudgetGoalAlloc]
    explanation: str


BUDGET_SPLIT_PROMPT = (
    "You suggest a practical Egyptian household budget split in EGP across buckets "
    "(free spending, fixed bills, investments, safety buffer) and active savings goals.\n"
    "Rules:\n"
    "- Total of free_egp + fixed_egp + invest_egp + safety_egp + sum(goals) must NOT exceed income_egp.\n"
    "- Base fixed_egp on historical fixed spending if present, or owner guidance.\n"
    "- Never allocate more than a goal's left_egp, and only use goal IDs given in context.\n"
    "- Give a concise 1-2 sentence explanation in the requested language."
)


def _parse_closed(client, deployment, system_prompt, user_payload, schema, *, timeout=15, on_usage=None):
    import json

    import openai

    user_str = user_payload if isinstance(user_payload, str) else json.dumps(user_payload, ensure_ascii=False)
    try:
        completion = client.chat.completions.parse(
            model=deployment,
            messages=[{"role": "system", "content": system_prompt}, {"role": "user", "content": user_str}],
            response_format=schema,
            timeout=timeout,
        )
    except (ValidationError, openai.LengthFinishReasonError, openai.ContentFilterFinishReasonError):
        return None
    except openai.BadRequestError as error:
        if error.code == "content_filter":
            return None
        raise
    if on_usage:
        on_usage(completion.usage)
    parsed = completion.choices[0].message.parsed
    return parsed.model_dump() if parsed else None


def suggest_budget_split(client, deployment, context, *, lang="ar", on_usage=None):
    """One closed call returning a suggested budget allocation dict, or None on model failure."""
    compact_ctx = {
        "income_egp": round(context["income_pt"] / 100, 2),
        "mode": context["mode"],
        "avg_fixed_egp": round(context["avg_fixed_pt"] / 100, 2),
        "avg_free_egp": round(context["avg_free_pt"] / 100, 2),
        "cash_egp": round(context["cash_pt"] / 100, 2),
        "investments_egp": round(context["investments_pt"] / 100, 2),
        "goals": [
            {"id": g["id"], "name": g["name"], "left_egp": round(g["left_pt"] / 100, 2), "priority": g["priority"]}
            for g in context.get("goals", ())
        ],
        "profile": context.get("profile", ""),
        "guidance": context.get("note", ""),
        "explanation_language": "English" if lang == "en" else "Egyptian Arabic",
    }
    return _parse_closed(client, deployment, BUDGET_SPLIT_PROMPT, compact_ctx, BudgetSplitSuggestion, timeout=20, on_usage=on_usage)


class MerchantAliasMatch(BaseModel):
    merchant_key: str
    confidence: Literal["high", "low"]


def match_merchant_alias(client, deployment, spoken, known_merchants, on_usage=None):
    """One closed call matching a raw merchant/payee string (e.g. Latin POS) to a known merchant row key."""
    if not spoken or not known_merchants:
        return None
    prompt = (
        "Match a raw merchant or payment descriptor (which may be transliterated English, truncated, "
        "or prefixed by a payment processor) to one of the known Egyptian merchants below.\n"
        "Return exact merchant_key and confidence='high' ONLY if clearly the same merchant; "
        "otherwise return merchant_key='' and confidence='low'."
    )
    payload = {"spoken": str(spoken)[:80], "known": list(known_merchants[:40])}
    return _parse_closed(client, deployment, prompt, payload, MerchantAliasMatch, on_usage=on_usage)


class SmsMatchDecision(BaseModel):
    match_id: str
    confidence: Literal["high", "low"]


def match_sms_candidate(client, deployment, incoming, candidates, on_usage=None):
    """One closed call deciding if an incoming entry matches an existing approximate candidate."""
    if not candidates:
        return None
    prompt = (
        "Decide if this bank SMS or manual entry refers to one of the candidate transactions logged nearby in time and amount.\n"
        "Return match_id and confidence='high' ONLY if they are clearly the same real-world purchase/transfer; "
        "otherwise return match_id='' and confidence='low'."
    )
    payload = {"incoming": incoming, "candidates": candidates[:5]}
    return _parse_closed(client, deployment, prompt, payload, SmsMatchDecision, on_usage=on_usage)
