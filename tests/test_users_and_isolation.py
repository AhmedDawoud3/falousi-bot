"""TDD tests for UserDirectory, multi-user Store partition isolation, and shared catalog."""

from datetime import UTC, datetime, timedelta

import pytest

from falousi.core import Core, Settings
from falousi.domain import prices
from falousi.storage.users import UserDirectory

NOW = datetime(2026, 11, 29, 12, 0, tzinfo=UTC)
LARGE_CHAT_ID = 6_500_123_456  # > 2**31: verifies no 32-bit Table Storage int overflow


def test_owner_bootstraps_as_immutable_super_admin_with_64bit_chat_id(service):
    users = UserDirectory(service)
    owner = users.ensure_owner("Admin@Example.com", LARGE_CHAT_ID, NOW)
    assert owner["id"] == "owner"
    assert owner["role"] == "super_admin"
    assert owner["status"] == "active"
    assert owner["email"] == "admin@example.com"
    assert owner["telegram_chat_id"] == str(LARGE_CHAT_ID)

    # First Clerk sign-in binds clerk_id to owner
    bound = users.resolve_clerk_login(
        "user_clerk_owner",
        "ADMIN@example.com",
        NOW,
        super_admin_email="admin@example.com",
        allowed_chat_id=LARGE_CHAT_ID,
    )
    assert bound is not None
    assert bound["id"] == "owner"
    assert bound["role"] == "super_admin"
    assert bound["clerk_id"] == "user_clerk_owner"

    # Lookup by 64-bit Telegram chat_id resolves to owner
    by_tg = users.by_telegram_chat(LARGE_CHAT_ID, allowed_chat_id=LARGE_CHAT_ID)
    assert by_tg is not None and by_tg["id"] == "owner"

    # Super admin cannot be suspended, demoted, or revoked
    with pytest.raises(ValueError, match="super_admin"):
        users.update_user("owner", status="suspended", now=NOW)
    with pytest.raises(ValueError, match="super_admin"):
        users.revoke_invite("owner")


def test_uninvited_clerk_user_is_rejected_and_invited_user_onboards_unique_handle(service):
    users = UserDirectory(service)
    users.ensure_owner("admin@example.com", 111, NOW)
    users.claim_handle("owner", "ahmed", "Ahmed", NOW)

    # Uninvited outsider cannot sign in even with a valid Clerk token
    assert (
        users.resolve_clerk_login(
            "user_stranger",
            "stranger@example.com",
            NOW,
            super_admin_email="admin@example.com",
        )
        is None
    )

    # Super admin invites Sara
    invite = users.create_invite(
        "Sara@Example.com",
        NOW,
        ai_cap_usd=7.5,
        auto_friend_by="owner",
        clerk_invitation_id="inv_123",
    )
    assert invite["status"] == "invited"
    assert invite["role"] == "user"
    assert invite["ai_cap_usd"] == 7.5
    assert invite["auto_friend_by"] == "owner"

    # Sara signs in via Clerk -> transitions to active, needs_onboarding until handle is set
    sara = users.resolve_clerk_login(
        "user_sara_clerk",
        "sara@example.com",
        NOW,
        super_admin_email="admin@example.com",
    )
    assert sara is not None
    assert sara["id"] == invite["id"]
    assert sara["status"] == "active"
    assert sara["handle"] == ""

    # Invalid handle shapes and already-taken handles are rejected
    with pytest.raises(ValueError, match="invalid_handle"):
        users.claim_handle(sara["id"], "ab", "Sara", NOW)
    with pytest.raises(ValueError, match="invalid_handle"):
        users.claim_handle(sara["id"], "bad-dash", "Sara", NOW)
    with pytest.raises(ValueError, match="handle_taken"):
        users.claim_handle(sara["id"], "ahmed", "Sara", NOW)

    # Valid unique handle succeeds and can later be renamed cleanly
    updated = users.claim_handle(sara["id"], "sara_eg", "Sara Ali", NOW)
    assert updated["handle"] == "sara_eg"
    assert updated["display_name"] == "Sara Ali"
    assert users.by_handle("sara_eg")["id"] == sara["id"]

    renamed = users.claim_handle(sara["id"], "sara", "Sara Ali", NOW)
    assert renamed["handle"] == "sara"
    assert users.by_handle("sara_eg") is None
    assert users.by_handle("sara")["id"] == sara["id"]


def test_telegram_deep_link_binds_single_use_and_protects_owner_chat(service):
    users = UserDirectory(service)
    users.ensure_owner("admin@example.com", LARGE_CHAT_ID, NOW)
    inv = users.create_invite("omar@example.com", NOW)
    omar = users.resolve_clerk_login("clerk_omar", "omar@example.com", NOW)
    assert omar is not None and omar["id"] == inv["id"]

    token = users.create_telegram_link_token(omar["id"], NOW)
    # Expired token fails
    assert (
        users.consume_telegram_link_token(token, 9_876_543_210, NOW + timedelta(minutes=11)) is None
    )

    # Fresh token binds chat_id once, then replay fails
    token2 = users.create_telegram_link_token(omar["id"], NOW)
    # Owner's ALLOWED_CHAT_ID can never be hijacked by another user's link token
    assert (
        users.consume_telegram_link_token(token2, LARGE_CHAT_ID, NOW, allowed_chat_id=LARGE_CHAT_ID)
        is None
    )

    linked = users.consume_telegram_link_token(
        token2, 9_876_543_210, NOW, allowed_chat_id=LARGE_CHAT_ID
    )
    assert linked is not None
    assert linked["id"] == omar["id"]
    assert linked["telegram_chat_id"] == "9876543210"
    assert users.by_telegram_chat(9_876_543_210)["id"] == omar["id"]

    # Single-use: consuming the same token again returns None
    assert users.consume_telegram_link_token(token2, 9_999_999_999, NOW) is None

    # Suspending Omar blocks Telegram resolution immediately
    users.update_user(omar["id"], status="suspended", now=NOW)
    assert users.by_telegram_chat(9_876_543_210) is None


def test_store_isolates_partitions_per_user_and_wipes_only_target_user(store):
    owner_store = store  # default user_id="owner" uses legacy partitions ("t", "a", "s", ...)
    sara_store = store.for_user("usr_sara")

    owner_store.add_transactions(
        [
            {
                "RowKey": "9999999999999-own1",
                "id": "own1",
                "created_utc": NOW.isoformat(),
                "date": "2026-11-29",
                "amount_pt": 5000,
                "kind": "free",
                "note": "قهوة المالك",
                "account": "cash",
                "deleted": False,
            }
        ]
    )
    sara_store.add_transactions(
        [
            {
                "RowKey": "9999999999998-sar1",
                "id": "sar1",
                "created_utc": NOW.isoformat(),
                "date": "2026-11-29",
                "amount_pt": 12000,
                "kind": "free",
                "note": "غدا سارة",
                "account": "cash",
                "deleted": False,
            }
        ]
    )

    assert [r["id"] for r in owner_store.rows("transactions")] == ["own1"]
    assert [r["id"] for r in sara_store.rows("transactions")] == ["sar1"]
    assert [r["id"] for r in owner_store.newest_transactions(5)] == ["own1"]
    assert [r["id"] for r in sara_store.newest_transactions(5)] == ["sar1"]

    # Message dedupe claims do not collide across users
    assert owner_store.claim("web", "m1") is True
    assert sara_store.claim("web", "m1") is True
    assert sara_store.claim("web", "m1") is False

    # Wiping Sara's ledger leaves Owner's data completely untouched
    sara_store.wipe()
    assert sara_store.rows("transactions") == []
    assert sara_store.has_rows("transactions") is False
    assert [r["id"] for r in owner_store.rows("transactions")] == ["own1"]


def test_shared_merchant_and_price_catalog_shares_facts_without_leaking_personal_rules(store):
    owner_core = Core(store, lambda *a, **k: None, Settings())
    sara_store = store.for_user("usr_sara")
    sara_core = Core(sara_store, lambda *a, **k: None, Settings())

    # Owner records a receipt at Seoudi with personal category/rule/note and printed item price
    receipt = {
        "v": 2,
        "merchant": "سعودي ماركت",
        "store_type": "supermarket",
        "lines": [
            {
                "id": "l1",
                "name": "لبن جهينة",
                "item_key": "لبن جهينة",
                "qty": 1,
                "unit": "pcs",
                "unit_pt": 4500,
                "pt": 4500,
                "price_source": "printed",
            }
        ],
    }
    owner_core.learn_prices(receipt, "2026-11-29", row_key="tx_owner_1")
    owner_core.record_merchant(receipt, "2026-11-29", category="مقاضي البيت", row_key="tx_owner_1")
    owner_core.set_merchant_rule(
        "سعودي ماركت", "always", category="مقاضي البيت", kind="free", note="ملاحظة سرية"
    )

    # Sara immediately gets median item price intelligence from the shared prices catalog
    unit_pt, src = prices.lookup(sara_store, "لبن جهينة")
    assert unit_pt == 4500
    assert src in ("any_merchant", "merchant_history")
    from falousi.domain import policy

    assert any(
        policy.is_canonical_id(m["RowKey"]) and "سعودي" in m.get("aliases", "")
        for m in sara_core.catalog_merchants()
    )

    # Sara's private merchant rules table starts empty (none of Owner's rules/notes/categories leak!)
    assert sara_store.rows("merchants") == []

    # Yet shared store catalog gives Sara canonical store_type & aliases without leaking rules
    shared = sara_store.shared_merchants()
    seoudi = next((m for m in shared if "سعودي" in m.get("aliases", "")), None)
    assert seoudi is not None
    assert seoudi["store_type"] == "supermarket"
    assert "مقاضي البيت" not in str(seoudi)
    assert "ملاحظة سرية" not in str(seoudi)
    assert "rule_mode" not in seoudi

    # And Sara's wipe() never deletes shared item prices or shared store catalog!
    sara_store.wipe()
    assert prices.lookup(owner_core.store, "لبن جهينة")[0] == 4500
    assert sara_store.shared_merchants() != []
