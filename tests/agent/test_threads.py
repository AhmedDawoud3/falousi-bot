"""Chat threads: own history and summary per thread, one shared memory, Quick for Telegram and the capture bar."""

import json
from datetime import timedelta
from types import SimpleNamespace

import openai
from helpers import NOW
from test_agent import Model, chat_api
from test_web import BASE, SECRET, Client

from falousi import threads, webapi
from falousi.agent import Agent, ThreadTitle


class Titled(Model):
    """A model that also names threads."""

    def __init__(self, *turns, title="ميزانية العربية"):
        super().__init__(*turns)
        self.titled = []

        def parse(**kwargs):
            self.titled.append(kwargs["messages"][1]["content"])
            assert "tools" not in kwargs
            message = SimpleNamespace(parsed=ThreadTitle(title=title))
            return SimpleNamespace(choices=[SimpleNamespace(message=message)], usage=None)

        self.chat = SimpleNamespace(completions=SimpleNamespace(parse=parse))


def test_threads_keep_their_own_history_but_share_notes(store):
    web = Client(store)
    model = Titled(
        [("WriteNote", {"id": None, "text": "عنده عربية"})],
        "تمام",
        "ده في الخيط السريع",
        "فاكر العربية",
    )
    agent = Agent(web.bot.core, model, "parse", [].append)
    call = chat_api(agent, web.bot.core)
    car = call("POST", "threads")["id"]
    call("POST", "chat", {"text": "عايز أخطط لصيانة العربية", "thread": car})
    agent.chat("صرفت كام النهارده", NOW + timedelta(minutes=1), source="telegram")
    shown = call("POST", "chat", {"text": "والعربية؟", "thread": car}, NOW + timedelta(minutes=2))
    # Only this thread's turns go back to the model; the note made here is shared memory.
    assert [row["content"] for row in model.calls[-1]["input"]] == [
        "عايز أخطط لصيانة العربية",
        "تمام",
        "والعربية؟",
    ]
    assert "عنده عربية" in model.calls[-1]["instructions"]
    assert shown["title"] == "ميزانية العربية" and model.titled == ["عايز أخطط لصيانة العربية"]
    quick = call("GET", "chat")
    assert quick["thread"] == threads.QUICK
    assert [row["text"] for row in quick["messages"]] == ["صرفت كام النهارده", "ده في الخيط السريع"]
    listed = call("GET", "threads")["threads"]
    assert [row["id"] for row in listed] == [car, threads.QUICK]  # newest activity first


def test_threads_can_be_renamed_and_deleted_but_quick_stays(store):
    web = Client(store)
    agent = Agent(web.bot.core, Titled("تمام"), "parse", [].append)
    call = chat_api(agent, web.bot.core)
    thread = call("POST", "threads")["id"]
    call("POST", "chat", {"text": "أهلا", "thread": thread})
    call("PATCH", f"threads/{thread}", {"title": "خطة السفر"})
    assert threads.get(store, thread)["title"] == "خطة السفر"
    call("DELETE", f"threads/{thread}")
    assert not threads.get(store, thread) and not threads.messages(store, thread)
    api = webapi.WebApi(web.bot.core, SECRET, BASE, None, agent)
    headers = {"origin": BASE, "cookie": web.cookie}
    assert api.handle("DELETE", "/api/threads/quick", {}, headers, b"", NOW).status == 400
    assert api.handle("GET", "/api/chat", {"thread": "nope"}, headers, b"", NOW).status == 404
    assert api.handle("GET", "/api/chat", {"thread": "../x"}, headers, b"", NOW).status == 400


def test_the_old_conversation_becomes_the_quick_thread(store):
    web = Client(store)
    store.merge(
        "chat",
        "9999999999990-old",
        {
            "role": "user",
            "text": "قديمة",
            "proposals": "[]",
            "source": "chat",
            "created_utc": NOW.isoformat(),
        },
    )
    store.merge("agentnotes", "chat-summary", {"text": "ملخص قديم"})
    store.merge("state", "chat-summary", {"through": "9999999999990-old"})
    store.merge("state", "ask-first-chat", {"asked": True})
    model = Model("أهلا")
    agent = Agent(web.bot.core, model, "parse", [].append)
    agent.chat("جديدة", NOW)
    assert [row["text"] for row in reversed(threads.messages(store, threads.QUICK))] == [
        "قديمة",
        "جديدة",
        "أهلا",
    ]
    assert threads.get(store, threads.QUICK)["summary"] == "ملخص قديم"
    assert "ملخص قديم" in model.calls[0]["instructions"]
    assert not store.get("agentnotes", "chat-summary") and not store.get("state", "ask-first-chat")


def test_a_new_thread_is_named_from_its_first_message_even_if_naming_fails(store):
    web = Client(store)
    model = Model("تمام")
    model.chat = SimpleNamespace(
        completions=SimpleNamespace(
            parse=lambda **_: (_ for _ in ()).throw(openai.APITimeoutError(request=None))
        )
    )
    agent = Agent(web.bot.core, model, "parse", [].append)
    call = chat_api(agent, web.bot.core)
    thread = call("POST", "threads")["id"]
    long_text = "خطة " * 40
    call("POST", "chat", {"text": long_text, "thread": thread})
    assert threads.get(store, thread)["title"] == long_text[: threads.TITLE_CHARS]
    assert (
        json.loads(json.dumps(call("GET", "threads")))["threads"][0]["title"]
        == long_text[: threads.TITLE_CHARS]
    )
