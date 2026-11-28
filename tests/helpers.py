from datetime import UTC, datetime, timedelta
from itertools import count

from falousi.capture.parser import UNKNOWN, ParseResult
from falousi.core import Core, Settings

NOW = datetime(2026, 10, 15, 12, 0, tzinfo=UTC)


def item(amount, note="", kind="free", category="", goal=None):
    return {"amount": amount, "note": note, "kind": kind, "category": category, "goal": goal}


def result(
    intent="add", items=(), confidence="high", offset=0, account=None, to_account=None, trade=None
):
    return ParseResult(
        intent=intent,
        items=list(items),
        account=account,
        to_account=to_account,
        trade=trade,
        date_offset_days=offset,
        confidence=confidence,
    )


def add(amount, note="قهوة", kind="free", category="", confidence="high", offset=0, goal=None):
    return result(
        items=[item(amount, note, kind, category, goal)], confidence=confidence, offset=offset
    )


class Bot:
    """Talks to the real core and real storage. Only the model is scripted, per message."""

    def __init__(self, store, **settings):
        self.store = store
        self.scripted = None
        self.model_calls = 0
        self.labels = {}
        self.ids = count(1)
        self.core = Core(store, self._parse, Settings(**settings))

    def _parse(self, text, **labels):
        self.model_calls += 1
        self.labels = labels
        return self.scripted or UNKNOWN

    def say(self, text, parsed=None, at=None, source="text"):
        self.scripted = parsed
        number = next(self.ids)
        # Real messages never share a millisecond, and "newest" depends on that.
        at = at or NOW + timedelta(milliseconds=10 * (number - 1))
        return self.core.handle_text(text, source, "telegram", number, at)

    def command(self, text, at=NOW):
        return self.core.command(text, at)

    def saved(self):
        """Non-deleted transactions, newest first."""
        return self.store.rows("transactions", "deleted eq false")

    def pending(self):
        return self.store.get("state", "pending")
