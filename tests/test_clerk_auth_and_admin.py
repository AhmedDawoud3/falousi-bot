"""TDD suite for Clerk RS256 auth, invite-only gate, multi-user runtime, Telegram linking, and Super Admin."""

import json
from datetime import datetime, timedelta
from types import SimpleNamespace

import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from helpers import NOW, add

from falousi import trace, usage, webapi
from falousi.api import auth
from falousi.core import Core, Settings
from falousi.storage.users import UserDirectory
from falousi.telegram import handle_update

BASE = "https://falousi.example"
OWNER_CHAT_ID = 5_100_200_300


@pytest.fixture(scope="module")
def rsa_keys():
    """Generate an ephemeral RS256 keypair at test runtime so no key text enters git."""
    priv = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pub_pem = (
        priv.public_key()
        .public_bytes(
            serialization.Encoding.PEM,
            serialization.PublicFormat.SubjectPublicKeyInfo,
        )
        .decode("ascii")
    )
    return priv, pub_pem


def mint_jwt(
    priv_key,
    *,
    sub: str,
    email: str = "",
    at: datetime = NOW,
    ttl_seconds: int = 3600,
    azp: str = BASE,
) -> str:
    payload = {
        "sub": sub,
        "iat": int(at.timestamp()),
        "exp": int((at + timedelta(seconds=ttl_seconds)).timestamp()),
        "azp": azp,
    }
    if email:
        payload["email"] = email
    return jwt.encode(payload, priv_key, algorithm="RS256")


class FakeClerk:
    def __init__(self):
        self.created = []
        self.revoked = []
        self.emails = {}

    def create_invitation(self, email: str) -> dict:
        inv_id = f"inv_{len(self.created) + 1}"
        self.created.append((email, inv_id))
        return {"id": inv_id, "email_address": email}

    def revoke_invitation(self, invitation_id: str) -> None:
        self.revoked.append(invitation_id)

    def get_user_email(self, clerk_id: str) -> str:
        return self.emails.get(clerk_id, "")


@pytest.fixture
def multi_env(store, traces, rsa_keys):
    priv, pub_pem = rsa_keys
    users = UserDirectory(store.service)
    users.ensure_owner("ahmed@example.com", OWNER_CHAT_ID, NOW)
    clerk = FakeClerk()
    scripted = {"parsed": add(50, "قهوة")}

    def make_core(user_store):
        return Core(user_store, lambda text, **kw: scripted["parsed"], Settings())

    owner_core = make_core(store)
    api = webapi.WebApi(
        owner_core,
        "",
        BASE,
        lambda audio, content_type: "قهوة بخمسين",
        traces=traces,
        clerk_jwt_key=pub_pem,
        clerk_publishable_key="pk_test_123",
        super_admin_email="ahmed@example.com",
        allowed_chat_id=OWNER_CHAT_ID,
        bot_username="falousi_test_bot",
        users=users,
        clerk_client=clerk,
        core_factory=make_core,
    )

    def call(method, path, data=None, token=None, headers=None, at=NOW):
        hdrs = {"origin": BASE}
        if token:
            hdrs["authorization"] = f"Bearer {token}"
        if headers:
            hdrs.update(headers)
        body = json.dumps(data).encode("utf-8") if data is not None else b""
        return api.handle(method, path, {}, hdrs, body, at)

    return SimpleNamespace(
        store=store,
        traces=traces,
        users=users,
        clerk=clerk,
        priv=priv,
        pub_pem=pub_pem,
        api=api,
        call=call,
        scripted=scripted,
        make_core=make_core,
    )


def test_clerk_jwt_verifies_signature_expiry_azp_and_rejects_forgery(rsa_keys):
    priv, pub_pem = rsa_keys
    other_priv = rsa.generate_private_key(public_exponent=65537, key_size=2048)

    good = mint_jwt(priv, sub="user_1", email="a@b.com", at=NOW)
    claims = auth.verify_clerk_jwt(good, pub_pem, NOW, expected_azp=BASE)
    assert claims == {"clerk_id": "user_1", "email": "a@b.com"}

    # Expired JWT rejected
    assert auth.verify_clerk_jwt(good, pub_pem, NOW + timedelta(hours=2), expected_azp=BASE) is None
    # Wrong signing key rejected
    forged = mint_jwt(other_priv, sub="user_1", email="a@b.com", at=NOW)
    assert auth.verify_clerk_jwt(forged, pub_pem, NOW, expected_azp=BASE) is None
    # Mismatched azp rejected
    bad_azp = mint_jwt(priv, sub="user_1", email="a@b.com", at=NOW, azp="https://evil.example")
    assert auth.verify_clerk_jwt(bad_azp, pub_pem, NOW, expected_azp=BASE) is None


def test_legacy_login_redirects_and_public_auth_config_exposes_safe_keys(multi_env):
    redir = multi_env.call("GET", "/login")
    assert redir.status == 303
    assert redir.headers["Location"] == "/"
    assert "clerk.com" in redir.headers["Content-Security-Policy"]

    cfg_res = multi_env.call("GET", "/api/auth/config")
    assert cfg_res.status == 200
    assert json.loads(cfg_res.body) == {
        "clerk_publishable_key": "pk_test_123",
        "bot_username": "falousi_test_bot",
    }


def test_uninvited_user_gets_403_while_super_admin_invites_onboards_and_isolates_ledgers(multi_env):
    # Stranger with valid Clerk JWT is blocked (403 on API, not_invited in /api/auth/status)
    stranger_tok = mint_jwt(multi_env.priv, sub="clerk_stranger", email="stranger@example.com")
    assert multi_env.call("GET", "/api/home", token=stranger_tok).status == 403
    st = json.loads(multi_env.call("GET", "/api/auth/status", token=stranger_tok).body)
    assert st["authenticated"] is False
    assert st["reason"] == "not_invited"

    # Super Admin signs in (even if Clerk token omits email on subsequent calls after first bind!)
    owner_tok = mint_jwt(multi_env.priv, sub="clerk_ahmed", email="ahmed@example.com")
    me_res = multi_env.call("GET", "/api/me", token=owner_tok)
    assert me_res.status == 200
    me = json.loads(me_res.body)
    assert me["role"] == "super_admin"
    assert me["id"] == "owner"

    # Super Admin invites Sara via /api/admin/invites (triggers Clerk API + local invite)
    inv_res = multi_env.call(
        "POST",
        "/api/admin/invites",
        {"email": "sara@example.com", "ai_cap_usd": 6.0, "auto_friend": True},
        token=owner_tok,
    )
    assert inv_res.status == 200
    inv_data = json.loads(inv_res.body)
    assert inv_data["status"] == "invited"
    assert inv_data["clerk_invitation_id"] == "inv_1"
    assert multi_env.clerk.created == [("sara@example.com", "inv_1")]

    # Sara signs in via Clerk WITHOUT email in JWT (resolved via ClerkClient.get_user_email fallback!)
    multi_env.clerk.emails["clerk_sara"] = "sara@example.com"
    sara_tok = mint_jwt(multi_env.priv, sub="clerk_sara", email="")
    sara_me = json.loads(multi_env.call("GET", "/api/me", token=sara_tok).body)
    assert sara_me["role"] == "user"
    assert sara_me["needs_onboarding"] is True

    # Sara completes @handle onboarding
    onb = multi_env.call(
        "POST",
        "/api/me/onboard",
        {"handle": "@sara", "display_name": "Sara"},
        token=sara_tok,
    )
    assert onb.status == 200
    assert json.loads(onb.body)["handle"] == "sara"
    assert json.loads(onb.body)["needs_onboarding"] is False

    # Owner logs 50 EGP coffee; Sara logs 120 EGP lunch -> 100% isolated ledgers!
    multi_env.scripted["parsed"] = add(50, "قهوة أحمد")
    assert (
        multi_env.call(
            "POST", "/api/message", {"id": "m1", "text": "قهوة بخمسين"}, token=owner_tok
        ).status
        == 200
    )
    multi_env.scripted["parsed"] = add(120, "غدا سارة")
    assert (
        multi_env.call(
            "POST", "/api/message", {"id": "m1", "text": "غدا بمية وعشرين"}, token=sara_tok
        ).status
        == 200
    )

    owner_home = json.loads(multi_env.call("GET", "/api/home", token=owner_tok).body)
    sara_home = json.loads(multi_env.call("GET", "/api/home", token=sara_tok).body)
    assert owner_home["used_pt"] == 5000
    assert [r["note"] for r in owner_home["recent"]] == ["قهوة أحمد"]
    assert sara_home["used_pt"] == 12000
    assert [r["note"] for r in sara_home["recent"]] == ["غدا سارة"]

    # Non-admin Sara gets 403 on Super Admin & system routes (admin, traces, backup, restore)
    for forbidden_method, forbidden_path in (
        ("GET", "/api/admin/users"),
        ("POST", "/api/admin/invites"),
        ("GET", "/api/traces"),
        ("GET", "/api/backup"),
        ("POST", "/api/backup/send"),
        ("POST", "/api/restore"),
    ):
        resp = multi_env.call(forbidden_method, forbidden_path, {}, token=sara_tok)
        assert resp.status == 403, forbidden_path

    # Super Admin suspends Sara -> Sara immediately gets 403 on all API calls
    patch_res = multi_env.call(
        "PATCH",
        f"/api/admin/users/{sara_me['id']}",
        {"status": "suspended", "ai_cap_usd": 9.0},
        token=owner_tok,
    )
    assert patch_res.status == 200
    assert json.loads(patch_res.body)["ai_cap_usd"] == 9.0
    assert multi_env.call("GET", "/api/home", token=sara_tok).status == 403

    # Super Admin lists users and revokes a pending invite
    pending_inv = json.loads(
        multi_env.call(
            "POST", "/api/admin/invites", {"email": "temp@example.com"}, token=owner_tok
        ).body
    )
    listed = json.loads(multi_env.call("GET", "/api/admin/users", token=owner_tok).body)
    assert len(listed["users"]) == 3
    rev = multi_env.call("DELETE", f"/api/admin/invites/{pending_inv['id']}", token=owner_tok)
    assert rev.status == 200
    assert multi_env.clerk.revoked == [pending_inv["clerk_invitation_id"]]


def test_non_admin_traces_are_redacted_and_dual_ai_caps_enforced(multi_env):
    multi_env.users.create_invite("sara@example.com", NOW, ai_cap_usd=0.01)
    sara_tok = mint_jwt(multi_env.priv, sub="clerk_sara", email="sara@example.com")
    sara_id = json.loads(multi_env.call("GET", "/api/me", token=sara_tok).body)["id"]

    # Trace for non-admin Sara redacts media, searchable text, and payload content
    with trace.request(multi_env.traces, "web", "POST /api/voice") as tr_sara:
        trace.redact()
        trace.searchable("مرتبي خمسين ألف جنيه")
        with trace.step("speech_to_text", "model", input=trace.Media(b"voice-bytes", "audio/wav")):
            trace.cost("parse", 100, 20, 0.002)
        sara_store = multi_env.store.for_user(sara_id)
        sara_store.merge("transactions", "rk1", {"note": "سري جدا", "amount_pt": 99900})

    row = multi_env.traces.row(tr_sara.id)
    doc = json.dumps(multi_env.traces.tree(tr_sara.id), ensure_ascii=False)
    blobs = list(multi_env.traces.container.list_blob_names(name_starts_with=f"{tr_sara.id}/"))
    assert row["text"] == ""
    assert row["media"] == 0
    assert round(row["usd"], 4) == 0.002
    assert blobs == [f"{tr_sara.id}/trace.json"]  # no audio blob uploaded!
    assert "سري جدا" not in doc
    assert "99900" not in doc
    assert "مرتبي" not in doc

    # Dual AI cap: recording usage on Sara increments BOTH Sara's cap AND global cap
    sara_store = multi_env.store.for_user(sara_id)
    sara_store.ai_cap_usd = 0.01
    fake_tok = SimpleNamespace(
        prompt_tokens=5000, completion_tokens=500
    )  # > $0.01 at default rates
    usage.record(sara_store, NOW, "default", fake_tok)
    assert usage.month_usd(sara_store, NOW) > 0.01
    assert usage.month_usd(multi_env.store, NOW) == usage.month_usd(sara_store, NOW)
    assert usage.over_cap(sara_store, NOW) is True
    assert usage.over_cap(multi_env.store, NOW) is False  # Owner still well below $75 global cap!


def test_multi_user_telegram_deep_link_routes_messages_to_each_users_own_ledger(multi_env):
    owner_tok = mint_jwt(multi_env.priv, sub="clerk_ahmed", email="ahmed@example.com")
    multi_env.users.create_invite("omar@example.com", NOW)
    omar_tok = mint_jwt(multi_env.priv, sub="clerk_omar", email="omar@example.com")

    # Omar requests a Telegram link from Web Settings
    link_res = multi_env.call("POST", "/api/me/telegram-link", {}, token=omar_tok)
    assert link_res.status == 200
    link_data = json.loads(link_res.body)
    assert link_data["url"].startswith("https://t.me/falousi_test_bot?start=link_")

    sent = []
    tg = SimpleNamespace(
        call=lambda method, **kw: sent.append((method, kw)) or {"message_id": 900},
        send_document=lambda chat_id, fn, data: sent.append(("doc", chat_id, fn)),
        download=lambda file_id: b"",
    )
    runtimes = {}

    def resolve_runtime(uid: str):
        if uid not in runtimes:
            ustore = multi_env.store.for_user(uid)
            runtimes[uid] = SimpleNamespace(core=multi_env.make_core(ustore))
        return runtimes[uid]

    omar_chat = 7_777_888_999

    # Unlinked stranger sending an expense is ignored silently
    handle_update(
        {"message": {"message_id": 1, "chat": {"id": omar_chat}, "text": "قهوة بخمسين"}},
        multi_env.api.core,
        tg,
        lambda b: "",
        OWNER_CHAT_ID,
        NOW,
        users=multi_env.users,
        resolve_user=resolve_runtime,
    )
    assert sent == []

    # Omar sends `/start link_<token>` -> linked!
    handle_update(
        {
            "message": {
                "message_id": 2,
                "chat": {"id": omar_chat},
                "text": f"/start link_{link_data['token']}",
            }
        },
        multi_env.api.core,
        tg,
        lambda b: "",
        OWNER_CHAT_ID,
        NOW,
        users=multi_env.users,
        resolve_user=resolve_runtime,
    )
    assert len(sent) == 1
    assert sent[-1][1]["chat_id"] == omar_chat

    # Now Omar logs an expense on Telegram -> goes ONLY to Omar's ledger, NOT Owner's!
    multi_env.scripted["parsed"] = add(85, "فطار عمر")
    handle_update(
        {"message": {"message_id": 3, "chat": {"id": omar_chat}, "text": "فطار بـ 85"}},
        multi_env.api.core,
        tg,
        lambda b: "",
        OWNER_CHAT_ID,
        NOW,
        users=multi_env.users,
        resolve_user=resolve_runtime,
    )
    assert json.loads(multi_env.call("GET", "/api/home", token=owner_tok).body)["used_pt"] == 0
    assert json.loads(multi_env.call("GET", "/api/home", token=omar_tok).body)["used_pt"] == 8500

    # Omar can unlink Telegram cleanly from Web Settings
    unlinked = multi_env.call("DELETE", "/api/me/telegram-link", token=omar_tok)
    assert unlinked.status == 200
    assert json.loads(unlinked.body)["telegram_linked"] is False


def test_clerk_rest_client_creates_revokes_and_reads_primary_verified_email():
    import httpx

    from falousi.api.clerk_client import ClerkApiError, ClerkClient

    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/v1/invitations" and req.method == "POST":
            body = json.loads(req.content)
            if body["email_address"] == "fail@example.com":
                return httpx.Response(422, json={"errors": []})
            return httpx.Response(
                200, json={"id": "inv_99", "email_address": body["email_address"]}
            )
        if req.url.path == "/v1/invitations/inv_99/revoke":
            return httpx.Response(200, json={"id": "inv_99", "revoked": True})
        if req.url.path == "/v1/users/user_abc":
            return httpx.Response(
                200,
                json={
                    "primary_email_address_id": "idn_2",
                    "email_addresses": [
                        {
                            "id": "idn_1",
                            "email_address": "unverified@example.com",
                            "verification": {"status": "unverified"},
                        },
                        {
                            "id": "idn_2",
                            "email_address": "Sara@Example.com",
                            "verification": {"status": "verified"},
                        },
                    ],
                },
            )
        return httpx.Response(404)

    http = httpx.Client(transport=httpx.MockTransport(handler))
    client = ClerkClient(http, "sk_test_dummy", redirect_url=BASE)
    created = client.create_invitation("sara@example.com")
    assert created["id"] == "inv_99"
    client.revoke_invitation("inv_99")
    client.revoke_invitation("inv_missing")  # 404 ignored gracefully
    assert client.get_user_email("user_abc") == "sara@example.com"
    assert client.get_user_email("user_missing") == ""
    with pytest.raises(ClerkApiError):
        client.create_invitation("fail@example.com")
