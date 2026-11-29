"""TDD tests for Slice 2: FriendDirectory, friend matching, disambiguation, and split proposals."""

import json
from datetime import UTC, datetime
from types import SimpleNamespace

import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from helpers import UNKNOWN, result

from falousi import webapi
from falousi.core import Core, Settings
from falousi.domain import messages
from falousi.runtime.wiring import _friend_hooks
from falousi.storage.friends import FriendDirectory
from falousi.storage.users import UserDirectory
from falousi.telegram import handle_update

NOW = datetime(2026, 11, 29, 14, 0, tzinfo=UTC)


def test_friend_directory_connect_requests_and_remove(service):
    users = UserDirectory(service)
    owner = users.ensure_owner("admin@example.com", 111, NOW)
    users.claim_handle("owner", "ahmed", "Ahmed", NOW)
    sara = users.create_invite("sara@example.com", NOW)
    sara = users.claim_handle(sara["id"], "sara", "Sara Ali", NOW)
    omar = users.create_invite("omar@example.com", NOW)
    omar = users.claim_handle(omar["id"], "omar", "Omar Hassan", NOW)

    friends = FriendDirectory(service)
    # Self-friend refused
    with pytest.raises(ValueError, match="self_friend"):
        friends.create_request(owner, owner, "p0", NOW)

    # Create friend request owner -> sara
    req = friends.create_request(owner, sara, "prop_1", NOW)
    assert req["from_user_id"] == "owner"
    assert req["to_user_id"] == sara["id"]
    assert req["proposal_id"] == "prop_1"
    assert len(friends.list_incoming(sara["id"])) == 1
    assert len(friends.list_outgoing("owner")) == 1

    # Duplicate or reverse request refused
    with pytest.raises(ValueError, match="already_requested"):
        friends.create_request(owner, sara, "prop_dup", NOW)
    with pytest.raises(ValueError, match="already_requested"):
        friends.create_request(sara, owner, "prop_rev", NOW)

    # Accept request establishes bidirectional friendship and cleans up requests
    accepted = friends.accept_request(sara["id"], "owner", users, NOW)
    assert accepted is not None and accepted["proposal_id"] == "prop_1"
    assert friends.is_friend("owner", sara["id"])
    assert friends.is_friend(sara["id"], "owner")
    assert friends.list_incoming(sara["id"]) == []
    assert friends.list_outgoing("owner") == []

    # Already friends refused
    with pytest.raises(ValueError, match="already_friends"):
        friends.create_request(owner, sara, "prop_2", NOW)

    # Link people_key and verify handle refresh from users directory
    friends.link_people_key("owner", sara["id"], "سارة")
    users.claim_handle(sara["id"], "sara_new", "Sara Updated", NOW)
    owner_friends = friends.list_friends("owner", users=users)
    assert len(owner_friends) == 1
    assert owner_friends[0]["handle"] == "sara_new"
    assert owner_friends[0]["display_name"] == "Sara Updated"
    assert owner_friends[0]["people_key"] == "سارة"

    # Reject cleans up without connecting
    friends.create_request(omar, owner, "prop_omar", NOW)
    rejected = friends.reject_request("owner", omar["id"])
    assert rejected is not None and rejected["proposal_id"] == "prop_omar"
    assert not friends.is_friend("owner", omar["id"])
    assert friends.list_incoming("owner") == []

    # Remove friend deletes both sides
    friends.remove_friend("owner", sara["id"])
    assert not friends.is_friend("owner", sara["id"])
    assert not friends.is_friend(sara["id"], "owner")


def test_match_friend_resolution_and_disambiguation():
    from falousi.domain.friends_match import (
        extract_mentions,
        friend_choice_label,
        match_friend,
        pick_friend_choice,
    )

    assert extract_mentions("150 غدا مع @Sara_EG و @ahmed و@Sara_EG") == ["sara_eg", "ahmed"]

    friends = [
        {
            "friend_id": "u_sara",
            "handle": "sara_ali",
            "display_name": "سارة علي",
            "people_key": "",
        },
        {
            "friend_id": "u_ahmed_s",
            "handle": "ahmed_s",
            "display_name": "أحمد سمير",
            "people_key": "",
        },
        {
            "friend_id": "u_ahmed_a",
            "handle": "ahmed_a",
            "display_name": "أحمد علي",
            "people_key": "احمد الشغل",
        },
    ]
    people_rows = [
        {"RowKey": "احمد الشغل", "name": "أحمد الشغل", "friend_user_id": "u_ahmed_a"},
    ]

    # 1. Explicit @handle resolves unambiguously
    hit, cands = match_friend("@ahmed_s", friends, people_rows)
    assert hit is not None and hit["friend_id"] == "u_ahmed_s" and cands == []

    # 2. Linked People alias resolves unambiguously
    hit, cands = match_friend("احمد الشغل", friends, people_rows)
    assert hit is not None and hit["friend_id"] == "u_ahmed_a" and cands == []

    # 3. Unique normalized Arabic name (alef without hamza / ta-marbuta) resolves
    hit, cands = match_friend("ساره", friends, people_rows)
    assert hit is not None and hit["friend_id"] == "u_sara" and cands == []

    # 4. Ambiguous first name ("أحمد") returns multiple candidates for disambiguation
    hit, cands = match_friend("أحمد", friends, people_rows)
    assert hit is None and [c["friend_id"] for c in cands] == ["u_ahmed_s", "u_ahmed_a"]

    # 5. Unknown local person returns None, []
    assert match_friend("كريم", friends, people_rows) == (None, [])

    # 6. pick_friend_choice supports ordinals, labels, and @handles
    choices = [
        {
            "id": f["friend_id"],
            "handle": f["handle"],
            "display_name": f["display_name"],
            "label": friend_choice_label(f),
        }
        for f in cands
    ]
    assert pick_friend_choice("الأول", choices)["id"] == "u_ahmed_s"
    assert pick_friend_choice("2", choices)["id"] == "u_ahmed_a"
    assert pick_friend_choice(choices[1]["label"], choices)["id"] == "u_ahmed_a"
    assert pick_friend_choice("@ahmed_s", choices)["id"] == "u_ahmed_s"
    assert pick_friend_choice("أحمد", choices) is None


class _FakeTelegram:
    def __init__(self):
        self.sent = []

    def call(self, method, **kwargs):
        self.sent.append((method, kwargs))
        return {"message_id": len(self.sent)}


def _build_multi_friend_env(store, traces):
    priv = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pub_pem = (
        priv.public_key()
        .public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
        .decode("ascii")
    )
    users = UserDirectory(store.service)
    users.ensure_owner("admin@example.com", 111, NOW)
    users.claim_handle("owner", "admin_u", "Admin User", NOW)
    friends = FriendDirectory(store.service)
    tg = _FakeTelegram()
    scripted = {"parsed": UNKNOWN}

    def notify_user(uid, text, reply_markup=None):
        prof = users.get(uid)
        cid = (prof or {}).get("telegram_chat_id") or ""
        if cid:
            tg.call(
                "sendMessage",
                chat_id=int(cid),
                text=text,
                **({"reply_markup": reply_markup} if reply_markup else {}),
            )

    cores = {}

    def make_rt(uid):
        if uid in cores:
            return cores[uid]
        u_store = store if uid == "owner" else store.for_user(uid)
        prov, on_split, on_req = _friend_hooks(uid, users, friends, store, notify_user)
        core = Core(
            u_store,
            lambda text, **kw: scripted["parsed"],
            Settings(),
            seed=(uid == "owner"),
            friends_provider=prov,
            on_friend_split=on_split,
            on_friend_request_decision=on_req,
        )
        rt = SimpleNamespace(
            user_id=uid,
            store=u_store,
            core=core,
            agent=None,
            read_photo=None,
            read_sms=None,
            suggest_budget=None,
            notify=lambda text, reply_markup=None: notify_user(uid, text, reply_markup),
        )
        cores[uid] = rt
        return rt

    make_rt("owner")
    base = "https://falousi.example"
    api = webapi.WebApi(
        cores["owner"].core,
        "",
        base,
        lambda *a: "",
        traces=traces,
        clerk_jwt_key=pub_pem,
        super_admin_email="admin@example.com",
        allowed_chat_id=111,
        bot_username="falousi_bot",
        users=users,
        friends=friends,
        notify_user=notify_user,
        user_runtime=make_rt,
    )

    def tok(sub, email):
        return jwt.encode(
            {
                "sub": sub,
                "email": email,
                "azp": base,
                "iat": int(NOW.timestamp()),
                "exp": int(NOW.timestamp()) + 3600,
            },
            priv,
            algorithm="RS256",
        )

    def call(method, path, data=None, token=None):
        hdrs = {"origin": base}
        if token:
            hdrs["authorization"] = f"Bearer {token}"
        return api.handle(
            method, path, {}, hdrs, json.dumps(data).encode() if data is not None else b"", NOW
        )

    return SimpleNamespace(
        store=store,
        users=users,
        friends=friends,
        tg=tg,
        scripted=scripted,
        api=api,
        call=call,
        tok=tok,
        make_rt=make_rt,
    )


def test_auto_friend_and_disambiguation_split_sync_end_to_end(store, traces):
    env = _build_multi_friend_env(store, traces)
    # 1. Owner invites Ahmed Samir (auto_friend=True) and Ahmed Ali (auto_friend=False)
    inv_samir = env.users.create_invite("samir@example.com", NOW, auto_friend_by="owner")
    inv_ali = env.users.create_invite("ali@example.com", NOW, auto_friend_by="")
    tok_samir = env.tok("ck_samir", "samir@example.com")
    tok_ali = env.tok("ck_ali", "ali@example.com")
    tok_owner = env.tok("ck_owner", "admin@example.com")

    # Samir onboards -> auto_friend_by connects him to owner automatically
    res_onb = env.call(
        "POST",
        "/api/me/onboard",
        {"handle": "ahmed_s", "display_name": "أحمد سمير"},
        token=tok_samir,
    )
    assert res_onb.status == 200
    assert env.friends.is_friend("owner", inv_samir["id"])

    # Link Samir's Telegram chat_id for push notification check
    link_tok = env.users.create_telegram_link_token(inv_samir["id"], NOW)
    env.users.consume_telegram_link_token(link_tok, 777_001, NOW, allowed_chat_id=111)

    # Ali onboards -> requests friendship via API -> owner approves
    assert (
        env.call(
            "POST",
            "/api/me/onboard",
            {"handle": "ahmed_a", "display_name": "أحمد علي"},
            token=tok_ali,
        ).status
        == 200
    )
    assert not env.friends.is_friend("owner", inv_ali["id"])
    req_res = env.call("POST", "/api/friends/request", {"handle": "@admin_u"}, token=tok_ali)
    assert req_res.status == 200
    assert (
        env.call("POST", f"/api/friends/requests/{inv_ali['id']}/accept", token=tok_owner).status
        == 200
    )
    assert env.friends.is_friend("owner", inv_ali["id"])

    # Owner's /api/home includes both friends for @ autocomplete
    home = json.loads(env.call("GET", "/api/home", token=tok_owner).body)
    assert sorted(f["handle"] for f in home["friends"]) == ["ahmed_a", "ahmed_s"]

    # 2. Ambiguous voice/text log: "150 غدا مع أحمد" -> disambiguates between the two Ahmeds
    env.scripted["parsed"] = result(
        intent="add",
        items=[
            {
                "amount": 150,
                "note": "غدا",
                "kind": "free",
                "category": "",
                "goal": None,
                "others": [{"person": "أحمد", "amount": 75, "paid": False}],
            }
        ],
        confidence="high",
    )
    first_reply = env.make_rt("owner").core.handle_text(
        "150 غدا معايا ومع أحمد", "text", "web", "m1", NOW
    )
    assert "أحمد سمير (@ahmed_s)" in first_reply and "أحمد علي (@ahmed_a)" in first_reply
    meta = env.make_rt("owner").core.pending_question_meta(NOW)
    assert meta is not None and meta["type"] == "friend" and len(meta["choices"]) == 2

    # User picks "1" (أحمد سمير) -> proceeds to standard people confirmation prompt ("صح؟")
    pick_reply = env.make_rt("owner").core.handle_text("1", "text", "web", "m2", NOW)
    assert "صح؟" in pick_reply
    assert env.make_rt("owner").core.pending_question_meta(NOW)["type"] == "confirm"

    # Confirm "أيوه" -> saves owner's tx AND creates friend_split proposal + Telegram push for Samir!
    env.tg.sent.clear()
    commit_reply = env.make_rt("owner").core.handle_text("أيوه", "text", "web", "m3", NOW)
    assert "سجلت" in commit_reply
    samir_store = env.store.for_user(inv_samir["id"])
    samir_props = samir_store.rows("proposals", "status eq 'open'")
    assert len(samir_props) == 1
    assert samir_props[0]["type"] == "friend_split"
    prop_payload = json.loads(samir_props[0]["payload"])
    assert prop_payload["share_pt"] == 7500
    assert prop_payload["total_pt"] == 15000
    assert any(
        m == "sendMessage"
        and kw.get("chat_id") == 777_001
        and "prop_yes:" in json.dumps(kw.get("reply_markup", {}))
        for m, kw in env.tg.sent
    )

    # 3. Samir accepts via Telegram inline button prop_yes:<id>
    pid = samir_props[0]["RowKey"]
    handle_update(
        {
            "callback_query": {
                "id": "cb1",
                "message": {"chat": {"id": 777_001}, "message_id": 10},
                "data": f"prop_yes:{pid}",
            }
        },
        env.make_rt("owner").core,
        env.tg,
        lambda *a: "",
        111,
        NOW,
        users=env.users,
        resolve_user=env.make_rt,
    )
    assert samir_store.get("proposals", pid)["status"] == "approved"
    samir_txs = samir_store.rows("transactions", "deleted eq false")
    assert len(samir_txs) == 1
    tx = samir_txs[0]
    assert tx["amount_pt"] == 0
    assert tx["my_share_pt"] == 7500
    assert tx["source"] == "friend_split"
    assert json.loads(tx["shares"])[0]["pt"] == -7500
    assert messages.FRIEND_SPLIT_SAVED.format(share="75") in env.tg.sent[-1][1]["text"]

    # Samir's People page shows Admin User linked with -75 EGP owed to Admin User
    samir_people = json.loads(env.call("GET", "/api/people", token=tok_samir).body)
    assert samir_people["summary"]["i_owe_pt"] == 7500
    assert samir_people["people"][0]["friend_handle"] == "admin_u"

    # Double-applying same split is idempotent (no duplicate transaction)
    assert env.make_rt(inv_samir["id"]).core.apply_friend_split(prop_payload, NOW) is None
    assert len(samir_store.rows("transactions", "deleted eq false")) == 1

    # 4. Web Entry Form @handle split -> creates proposal for Ali; Ali rejects via API
    form_res = env.call(
        "POST",
        "/api/entries",
        {
            "amount": 200,
            "note": "سينما",
            "kind": "free",
            "others": [{"person": "@ahmed_a", "amount": 100, "paid": False}],
        },
        token=tok_owner,
    )
    assert form_res.status == 200
    ali_inbox = json.loads(env.call("GET", "/api/inbox", token=tok_ali).body)
    assert len(ali_inbox["proposals"]) == 1
    ali_pid = ali_inbox["proposals"][0]["id"]
    assert env.call("POST", f"/api/proposals/{ali_pid}/reject", token=tok_ali).status == 200
    assert env.store.for_user(inv_ali["id"]).rows("transactions", "deleted eq false") == []

    # 5. Link local People contact -> Friend, then remove friend cleans link
    owner_core = env.make_rt("owner").core
    owner_core._person("زميلي علي")
    link_res = env.call(
        "POST",
        "/api/people/زميلي علي/link",
        {"friend_id": inv_ali["id"]},
        token=tok_owner,
    )
    assert link_res.status == 200
    assert env.call("DELETE", f"/api/friends/{inv_ali['id']}", token=tok_owner).status == 200
    assert not env.friends.is_friend("owner", inv_ali["id"])
    assert env.store.get("people", "زميلي علي").get("friend_user_id") == ""
