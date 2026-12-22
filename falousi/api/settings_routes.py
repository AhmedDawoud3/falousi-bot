"""Settings, accounts, backups/restore, reset, and people balances/settlement routes."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any
from uuid import uuid4

from falousi import planner
from falousi.api.helpers import Invalid, Response, _ApiHost, _date, _empty, _json, _pt, _text
from falousi.domain import dates, policy
from falousi.storage.parallel import run_parallel


class SettingsRoutesMixin(_ApiHost):
    """Handle household settings, accounts, backups, reset, and people settlements."""

    def _account_views(
        self,
        rows: list[dict[str, Any]] | None = None,
        valuations: list[dict[str, Any]] | None = None,
        trades: list[dict[str, Any]] | None = None,
    ) -> list[dict[str, Any]]:
        accounts = self.core.read_accounts()
        tx_rows = self.store.rows("transactions", "deleted eq false") if rows is None else rows
        vals = self.store.rows("valuations") if valuations is None else valuations
        live_trades = (
            [row for row in self.store.rows("trades") if not row.get("deleted")]
            if trades is None
            else trades
        )
        balances = policy.account_balances(accounts, tx_rows)
        inv_values = planner.account_investment_values(accounts, tx_rows, vals, live_trades)
        views: list[dict[str, Any]] = []
        for row in accounts:
            key = row["RowKey"]
            is_inv = row["type"] == "investment"
            inv_info = inv_values.get(key) if is_inv else None
            has_val = inv_info is not None and inv_info["source"] in ("valuation", "cost")
            balance_pt = (
                inv_info["value_pt"]
                if (is_inv and has_val and inv_info is not None)
                else (0 if is_inv else balances[key])
            )
            views.append(
                {
                    "id": key,
                    "name": row["name"],
                    "type": row["type"],
                    "is_default": row.get("is_default", False),
                    "opening_balance_pt": row.get("opening_balance_pt", 0),
                    "archived": row.get("archived", False),
                    "liquid": not is_inv,
                    "has_valuation": has_val if is_inv else True,
                    "at_cost": bool(inv_info["at_cost"])
                    if (is_inv and has_val and inv_info is not None)
                    else False,
                    "value_pt": (
                        inv_info["value_pt"]
                        if (is_inv and has_val and inv_info is not None)
                        else (None if is_inv else balances[key])
                    ),
                    "as_of": inv_info.get("as_of", "")
                    if (is_inv and has_val and inv_info is not None)
                    else "",
                    "balance_pt": balance_pt,
                }
            )
        return views

    def settings(self, *, now: datetime, **_: Any) -> Response:
        month = dates.current_month(now)
        loaded = run_parallel(
            {
                "config": lambda: self.store.get("state", "config"),
                "rows_live": lambda: self.store.rows("transactions", "deleted eq false"),
                "accounts": lambda: self.store.rows("accounts"),
                "valuations": lambda: self.store.rows("valuations"),
                "trades": lambda: self.store.rows("trades"),
                "categories": lambda: self.store.rows("categories"),
                "plan": lambda: self.store.get("plans", month),
            }
        )
        config = loaded["config"] or {"monthly_budget_pt": self.core.settings.budget_default_pt}
        mode = config.get("budget_mode", "monthly")
        rows_live = loaded["rows_live"]
        trades = [row for row in loaded["trades"] if not row.get("deleted")]
        return _json(
            {
                "budget_pt": None if mode == "income" else self.core.budget(month),
                "budget_mode": mode,
                "pool_start": config.get("pool_start", ""),
                "pace_start": config.get("pace_start", ""),
                "pool_opening_pt": config.get("pool_opening_pt", 0),
                "profile": config.get("profile", ""),
                "sms_notify": self.core.sms_notify_mode(),
                "cat_confidence_threshold": float(config.get("cat_confidence_threshold") or 0.70),
                "cat_max_auto_split": int(config.get("cat_max_auto_split") or 15),
                "cat_rule_suggest_min": int(config.get("cat_rule_suggest_min") or 3),
                "accounts": self._account_views(
                    rows=rows_live, valuations=loaded["valuations"], trades=trades
                ),
                "categories": self.core.category_stats(live_rows=rows_live),
            }
        )

    def _save_categorizer_guardrails(self, data: dict[str, Any]) -> None:
        specs: tuple[tuple[str, Any, float, float, Any], ...] = (
            ("cat_confidence_threshold", float, 0.1, 0.99, lambda v: round(v, 2)),
            ("cat_max_auto_split", int, 1, 100, int),
            ("cat_rule_suggest_min", int, 2, 20, int),
        )
        patch: dict[str, Any] = {}
        for key, cast, lo, hi, norm in specs:
            if key not in data:
                continue
            try:
                val = cast(data[key])
            except (TypeError, ValueError) as err:
                raise Invalid(key) from err
            if not lo <= val <= hi:
                raise Invalid(key)
            patch[key] = norm(val)
        if patch:
            self.store.merge("state", "config", patch)

    def save_settings(self, *, body: bytes, now: datetime, **_: Any) -> Response:
        data = self._body(body)
        self.core._config()
        if "budget" in data:
            amount = _pt(data["budget"], "budget")
            self.store.merge("plans", dates.current_month(now), {"free_pt": amount})
            self.store.merge("state", "config", {"monthly_budget_pt": amount})
        if "profile" in data:
            self.store.merge(
                "state", "config", {"profile": _text(data["profile"], "profile", 4000)}
            )
        if "budget_mode" in data:
            if data["budget_mode"] not in ("monthly", "income"):
                raise Invalid("budget_mode")
            self.core.set_mode(data["budget_mode"], now)
        if "sms_notify" in data:
            if data["sms_notify"] not in ("all", "confirm", "off"):
                raise Invalid("sms_notify")
            self.store.merge("state", "config", {"sms_notify": data["sms_notify"]})
        if "pace_start" in data:
            raw_ps = data["pace_start"]
            if not raw_ps:
                ps = ""
            else:
                ps = _date(raw_ps)
                try:
                    date.fromisoformat(ps)
                except ValueError as err:
                    raise Invalid("pace_start") from err
            self.store.merge("state", "config", {"pace_start": ps})
        self._save_categorizer_guardrails(data)
        return _json({"ok": True})

    def set_pool_start(self, *, body: bytes, now: datetime, **_: Any) -> Response:
        data = self._body(body)
        amount_pt = _pt(data.get("amount"), "amount", 0)
        pool = self.core.set_pool_opening(amount_pt, now)
        return _json(
            {
                "ok": True,
                "pool_opening_pt": amount_pt,
                "budget_pt": pool.budget_pt,
                "remaining_pt": pool.remaining_pt,
            }
        )

    def backup_json(self, *, now: datetime, **_: Any) -> Response:
        filename = f"falousi-backup-{dates.local_date(now)}.json.gz"
        from falousi.storage import export

        return Response(
            200,
            export.dump(self.store, now=now),
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
            content_type="application/octet-stream",
        )

    def send_backup(self, *, now: datetime, **_: Any) -> Response:
        result = self.core.send_backup(now)
        if not result["ok"]:
            status = 413 if result.get("reason") == "too_large" else 502
            return _json(
                {
                    "ok": False,
                    "error": result.get("error") or result.get("reason", "failed"),
                    "reply": result.get("reply", ""),
                },
                status,
            )
        return _json({"ok": True, "file": result["file"], "bytes": result["bytes"]})

    def restore_backup(self, *, body: bytes, **_: Any) -> Response:
        if not body or len(body) > 50 * 1024 * 1024:
            raise Invalid("backup")
        if not self.core.is_empty_for_restore():
            raise Invalid("storage is not empty")
        from falousi.storage import export

        try:
            restored = self.core.restore_backup(body, force=True)
        except export.BackupError as error:
            raise Invalid(str(error)) from error
        running = export.exported_settings()
        diff_settings = [
            {"key": key, "backup": value, "current": running.get(key, "")}
            for key, value in sorted((restored.get("settings") or {}).items())
            if running.get(key, "") != value
        ]
        return _json(
            {
                "ok": True,
                "counts": restored["counts"],
                "app_version": restored.get("app_version", ""),
                "diff_settings": diff_settings,
            }
        )

    def reset_all(self, *, body: bytes, **_: Any) -> Response:
        data = self._body(body)
        if str(data.get("confirm") or "").strip().upper() != "RESET":
            raise Invalid("confirm")
        self.core.wipe()
        if self.traces and self.current_user.get("role") == "super_admin":
            self.traces.wipe()
        return _json({"ok": True})

    def add_account(self, *, body: bytes, **_: Any) -> Response:
        data = self._body(body)
        kind = data.get("type", "cash")
        if kind not in ("cash", "bank", "wallet", "investment"):
            raise Invalid("type")
        self.core._config()
        account_id = uuid4().hex[:8]
        self.store.merge(
            "accounts",
            account_id,
            {
                "name": _text(data.get("name"), "name", 40, True),
                "type": kind,
                "is_default": False,
                "opening_balance_pt": _pt(data.get("opening_balance", 0), "opening_balance", 0),
                "archived": False,
            },
        )
        return _json({"id": account_id})

    def edit_account(self, account_id: str, *, body: bytes, **_: Any) -> Response:
        data = self._body(body)
        self.core._config()
        if not self.store.get("accounts", account_id):
            return _empty(404)
        fields: dict[str, Any] = {}
        if "name" in data:
            fields["name"] = _text(data["name"], "name", 40, True)
        if "opening_balance" in data:
            fields["opening_balance_pt"] = _pt(data["opening_balance"], "opening_balance", 0)
        if "archived" in data:
            fields["archived"] = bool(data["archived"])
        if data.get("is_default"):
            for row in self.store.rows("accounts"):
                self.store.merge(
                    "accounts", row["RowKey"], {"is_default": row["RowKey"] == account_id}
                )
        self.store.merge("accounts", account_id, fields)
        return _json({"ok": True})

    def people(self, **_: Any) -> Response:
        breakdown = policy.person_formula_breakdown(
            self.store.rows("transactions", "deleted eq false")
        )
        return _json(
            {
                "summary": breakdown["summary"],
                "formula": breakdown["people"],
                "friends": self._my_friends(),
                "people": [
                    {
                        "key": row["RowKey"],
                        "name": row["name"],
                        "balance_pt": breakdown["people"]
                        .get(row["RowKey"], {})
                        .get("balance_pt", 0),
                    }
                    | (
                        {
                            "friend_user_id": row["friend_user_id"],
                            "friend_handle": row.get("friend_handle", ""),
                        }
                        if row.get("friend_user_id")
                        else {}
                    )
                    for row in self.store.rows("people")
                ],
            }
        )

    def settle_person(self, key: str, *, body: bytes, now: datetime, **_: Any) -> Response:
        balance = policy.person_balances(self.store.rows("transactions", "deleted eq false")).get(
            key, 0
        )
        if not balance:
            raise Invalid("settled")
        self.core.settle_person(key, balance, now)
        return _json({"ok": True})
