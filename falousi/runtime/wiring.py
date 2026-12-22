"""Runtime dependency container and per-user isolated runtime builder."""

from __future__ import annotations

import os
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from falousi import api, trace
    from falousi.agent import Agent
    from falousi.core import Core
    from falousi.storage.friends import FriendDirectory
    from falousi.storage.users import UserDirectory
    from falousi.telegram import Telegram


@dataclass
class UserRuntime:
    """Isolated runtime stack for a single Falousi user."""

    user_id: str
    store: Any
    core: Core
    agent: Agent | None
    read_photo: Any
    read_sms: Any
    suggest_budget: Any
    notify: Callable[..., None]


@dataclass(frozen=True)
class Deps:
    """Initialized runtime dependencies shared across HTTP, webhook, timer, and queue triggers."""

    core: Core
    telegram: Telegram
    listen: object
    chat_id: int
    webhook_secret: str
    web: api.WebApi
    agent: Agent | None
    read_photo: object
    traces: trace.Sink
    read_sms: object
    users: UserDirectory | None = None
    friends: FriendDirectory | None = None
    _build_user: Callable[[str], UserRuntime] | None = None
    _runtimes: dict[str, UserRuntime] = field(default_factory=dict)

    def for_user(self, user_id: str = "owner") -> UserRuntime:
        """Return or lazily construct an isolated `UserRuntime` for `user_id`."""
        target = user_id or "owner"
        rt = self._runtimes.get(target)
        if rt is None and self._build_user is not None:
            rt = self._build_user(target)
            self._runtimes[target] = rt
        if rt is not None and self.users is not None and target != "owner":
            profile = self.users.get(target)
            if profile is not None:
                rt.store.ai_cap_usd = float(profile.get("ai_cap_usd") or 0.0)
        if rt is not None:
            return rt
        return UserRuntime(
            user_id="owner",
            store=self.core.store,
            core=self.core,
            agent=self.agent,
            read_photo=self.read_photo,
            read_sms=self.read_sms,
            suggest_budget=None,
            notify=lambda *a, **k: None,
        )


def _user_chat_id(uid: str, owner_chat_id: int, users: UserDirectory | None) -> int | None:
    if uid == "owner":
        return owner_chat_id
    if users is None:
        return None
    raw_tg = (users.get(uid) or {}).get("telegram_chat_id") or ""
    return int(raw_tg) if str(raw_tg).lstrip("-").isdigit() else None


def _friend_hooks(
    uid: str,
    users: UserDirectory | None,
    friends: FriendDirectory | None,
    root_store: Any,
    notify_user: Callable[..., None],
) -> tuple[
    Callable[[], list[dict[str, Any]]],
    Callable[[dict[str, Any], Any], None],
    Callable[[str, bool, Any], None],
]:
    from falousi import proposals
    from falousi.domain import messages
    from falousi.domain.money import fmt

    def provider() -> list[dict[str, Any]]:
        return friends.list_friends(uid, users=users) if friends else []

    def on_split(split: dict[str, Any], now: Any) -> None:
        to_uid = str(split.get("to_user_id") or "")
        if not friends or not users or not to_uid or not friends.is_friend(uid, to_uid):
            return
        sender = users.get(uid) or {}
        from_handle = str(sender.get("handle") or "")
        from_name = str(sender.get("display_name") or "").strip() or (
            f"@{from_handle}" if from_handle else uid
        )
        payer_label = f"@{from_handle}" if from_handle else from_name
        note = str(split.get("note") or split.get("merchant") or "مصروف")
        reason = messages.FRIEND_SPLIT_PROMPT.format(
            payer=payer_label,
            total=fmt(int(split["total_pt"])),
            note=note,
            share=fmt(int(split["share_pt"])),
        )
        payload = {
            "from_user_id": uid,
            "from_handle": from_handle,
            "from_name": from_name,
            "source_row_key": str(split.get("source_row_key") or ""),
            "date": str(split.get("date") or ""),
            "time": str(split.get("time") or ""),
            "total_pt": int(split["total_pt"]),
            "share_pt": int(split["share_pt"]),
            "note": str(split.get("note") or ""),
            "merchant": str(split.get("merchant") or ""),
            "category": str(split.get("category") or ""),
        }
        pid = proposals.save(root_store.for_user(to_uid), "friend_split", payload, reason, "", now)
        notify_user(to_uid, reason, reply_markup=messages.proposal_buttons(pid))

    def on_request_decision(from_uid: str, approved: bool, now: Any) -> None:
        if not friends or not users:
            return
        if approved:
            friends.accept_request(uid, from_uid, users, now)
        else:
            friends.reject_request(uid, from_uid)

    return provider, on_split, on_request_decision


class _LazyAgent:
    """Defer importing and instantiating Agent until first attribute access."""

    def __init__(self, factory: Callable[[], Any]) -> None:
        self._factory = factory
        self._agent: Any | None = None

    def _get(self) -> Any:
        if self._agent is None:
            self._agent = self._factory()
        return self._agent

    def __bool__(self) -> bool:
        return True

    def __getattr__(self, name: str) -> Any:
        return getattr(self._get(), name)


def build_deps(http: Any) -> Deps:
    """Wire Store, UserDirectory, Trace Sink, Core, Agent, Telegram, and WebApi onto `http`."""
    from falousi import api, trace
    from falousi.api.clerk_client import ClerkClient
    from falousi.core import Core, Settings
    from falousi.llm.factory import FoundryConfig, build_lazy_client
    from falousi.runtime.model_steps import build_core_steps, build_reader_steps
    from falousi.storage import store as store_mod
    from falousi.storage.friends import FriendDirectory
    from falousi.storage.users import UserDirectory
    from falousi.telegram import Telegram

    trace.watch(http)
    cfg = FoundryConfig.from_env()
    foundry, lazy_client = build_lazy_client(http, cfg.base_url, cfg.api_key)

    store = store_mod.connect()
    traces = trace.connect()
    if os.environ.get("TABLES_CONNECTION"):
        store.create_tables()
        traces.create()

    has_service = getattr(store, "service", None) is not None
    users = UserDirectory(store.service) if has_service else None
    friends = FriendDirectory(store.service) if has_service else None
    settings = Settings.from_env()
    chat_id = int(os.environ["ALLOWED_CHAT_ID"])
    telegram = Telegram(os.environ["TELEGRAM_BOT_TOKEN"], http)
    max_steps = int(os.environ.get("AGENT_MAX_STEPS", "20"))
    every_n_entries = int(os.environ.get("AGENT_EVERY_N_ENTRIES", "20"))
    max_messages = int(os.environ.get("AGENT_MAX_MESSAGES_PER_DAY", "3"))
    reasoning_effort = os.environ.get("AGENT_REASONING_EFFORT", "medium")

    def notify_user(target_uid: str, text: str, reply_markup: Any = None) -> None:
        dest = _user_chat_id(target_uid, chat_id, users)
        if dest is None:
            return
        telegram.call(
            "sendMessage",
            chat_id=dest,
            text=text,
            **({"reply_markup": reply_markup} if reply_markup else {}),
        )

    owner_listen: Any = None
    owner_readers: dict[str, Any] = {}

    def make_user_runtime(uid: str) -> UserRuntime:
        nonlocal owner_listen, owner_readers
        u_store = store if uid == "owner" else store.for_user(uid)
        u_steps = build_core_steps(http, cfg, foundry, u_store)

        def send_text(text: str, reply_markup: Any = None) -> None:
            notify_user(uid, text, reply_markup=reply_markup)

        def send_doc(filename: str, data: bytes) -> None:
            dest = _user_chat_id(uid, chat_id, users)
            if dest is not None:
                telegram.send_document(dest, filename, data)

        fr_provider, on_split, on_req_dec = _friend_hooks(uid, users, friends, store, notify_user)
        u_core = Core(
            u_store,
            u_steps["parse"],
            settings,
            u_steps["guess"],
            seed=False,
            send_document=send_doc,
            send_text=send_text,
            categorize=u_steps["categorize"],
            categorize_lines=u_steps["categorize_lines"],
            fit_category=u_steps["fit_category"],
            tidy_categories=u_steps["tidy_categories"],
            estimate_price=u_steps["estimate_price"],
            match_merchant_alias=u_steps["match_merchant_alias"],
            dedup_merchants=u_steps["dedup_merchants"],
            match_sms_candidate=u_steps["match_sms_candidate"],
            categorize_decision=u_steps["categorize_decision"],
            categorize_lines_v2=u_steps["categorize_lines_v2"],
            plan_category_command=u_steps["plan_category_command"],
            suggest_memory=u_steps["suggest_memory"],
            friends_provider=fr_provider,
            on_friend_split=on_split,
            on_friend_request_decision=on_req_dec,
        )
        u_readers = build_reader_steps(cfg, foundry, u_store, u_core, u_steps["counted"])
        if uid == "owner":
            owner_listen = u_steps["listen"]
            owner_readers = u_readers
        u_agent: Any = None
        if cfg.analysis_deployment:

            def build_agent() -> Any:
                from falousi.agent import Agent

                return Agent(
                    u_core,
                    lazy_client,
                    cfg.analysis_deployment,
                    send_text,
                    max_steps=max_steps,
                    every_n_entries=every_n_entries,
                    max_messages=max_messages,
                    reasoning_effort=reasoning_effort,
                )

            u_agent = _LazyAgent(build_agent)
        return UserRuntime(
            user_id=uid,
            store=u_store,
            core=u_core,
            agent=u_agent,
            read_photo=u_readers["read_photo"],
            read_sms=u_readers["read_sms"],
            suggest_budget=u_readers["suggest_budget"],
            notify=send_text,
        )

    owner_rt = make_user_runtime("owner")
    runtimes: dict[str, UserRuntime] = {"owner": owner_rt}

    def get_runtime(uid: str) -> UserRuntime:
        rt = runtimes.get(uid)
        if rt is None:
            rt = make_user_runtime(uid)
            runtimes[uid] = rt
        return rt

    base_url = os.environ.get("WEB_BASE_URL", "")
    clerk_secret = os.environ.get("CLERK_SECRET_KEY", "").strip()
    clerk_client = ClerkClient(http, clerk_secret, redirect_url=base_url) if clerk_secret else None

    web_api = api.WebApi(
        owner_rt.core,
        os.environ.get("WEB_SESSION_SECRET", ""),
        base_url,
        owner_listen,
        owner_rt.agent,
        os.environ.get("INBOUND_EMAIL_SECRET", ""),
        owner_readers["read_email"],
        owner_rt.read_photo,
        owner_rt.notify,
        translate=owner_readers["translate"],
        traces=traces,
        read_sms=owner_rt.read_sms,
        read_mapping=owner_readers["read_mapping"],
        suggest_budget=owner_rt.suggest_budget,
        inbound_sms_secret=os.environ.get("INBOUND_SMS_SECRET", ""),
        clerk_jwt_key=os.environ.get("CLERK_JWT_KEY", ""),
        clerk_publishable_key=os.environ.get("CLERK_PUBLISHABLE_KEY", ""),
        super_admin_email=os.environ.get("SUPER_ADMIN_EMAIL", ""),
        allowed_chat_id=chat_id,
        bot_username=os.environ.get("TELEGRAM_BOT_USERNAME", ""),
        users=users,
        friends=friends,
        notify_user=notify_user,
        clerk_client=clerk_client,
        user_runtime=get_runtime,
    )
    return Deps(
        core=owner_rt.core,
        telegram=telegram,
        listen=web_api.listen,
        web=web_api,
        agent=owner_rt.agent,
        read_photo=owner_rt.read_photo,
        traces=traces,
        read_sms=owner_rt.read_sms,
        chat_id=chat_id,
        webhook_secret=os.environ["TELEGRAM_WEBHOOK_SECRET"],
        users=users,
        friends=friends,
        _build_user=get_runtime,
        _runtimes=runtimes,
    )
