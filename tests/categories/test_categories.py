"""Categories as a tree of paths: «أكل › قهوة › بن». Old flat labels are one-part paths."""

import json

from helpers import NOW, add
from test_agent import Model, tool_results
from test_web import Client

from falousi import planner, taxonomy
from falousi.agent import Agent
from falousi.domain import policy

BEANS = "أكل › قهوة › بن"
CUP = "أكل › قهوة › كوباية"


def test_paths_are_cleaned_and_capped():
    assert policy.category_path(" أكل>قهوة / بن ") == BEANS
    assert policy.category_path("أكل ›› قهوة") == "أكل › قهوة"
    assert policy.category_parts("a›b›c›d›e") == ["a", "b", "c", "d"]
    assert policy.category_parts("x" * 40) == ["x" * 30]
    assert policy.category_path("") == policy.category_path(" › ") == ""
    assert len(policy.category_path("›".join(["y" * 40] * 6))) == policy.CATEGORY_MAX


def test_flat_labels_keep_their_old_key():
    assert policy.category_key("قهوة") == policy.normalize("قهوة")
    assert policy.category_key("أكل › قهوة") == "اكل›قهوه"
    assert policy.in_category(BEANS, "اكل›قهوه") and policy.in_category("أكل", "اكل")
    assert not policy.in_category("أكلات", "اكل")


def test_a_deep_path_saves_every_parent_and_reuses_stored_spelling(bot, store):
    bot.say("بن", add(200, "بن", category=BEANS))
    nodes = {row["canonical"]: row for row in store.rows("categories")}
    assert {k: (row["parent"], row["name"]) for k, row in nodes.items()} == {
        "أكل": ("", "أكل"),
        "أكل › قهوة": ("أكل", "قهوة"),
        "أكل › قهوة › بن": ("أكل › قهوة", "بن"),
    }
    assert all(taxonomy.is_node_id(row["RowKey"]) for row in nodes.values())
    assert bot.core.category("اكل > قهوه > كوباية") == CUP
    assert bot.saved()[0]["category"] == BEANS


def test_totals_roll_up_and_old_flat_entries_still_count(bot, store):
    for amount, path in ((200, BEANS), (30, CUP), (20, "أكل"), (10, "قهوة")):
        bot.say("x", add(amount, category=path))
    coffee_node = taxonomy.resolve_node(taxonomy.load_nodes(store), "أكل › قهوة")
    store.merge("categories", coffee_node["id"], {"limit_pt": 50000})
    tree = planner.by_category(bot.saved(), store.rows("categories"))
    assert [(node["category"], node["total_pt"]) for node in tree] == [
        ("أكل", 25000),
        ("قهوة", 1000),
    ]
    coffee = tree[0]["children"][0]
    assert (coffee["name"], coffee["total_pt"], coffee["limit_pt"]) == ("قهوة", 23000, 50000)
    assert [(node["name"], node["total_pt"]) for node in coffee["children"]] == [
        ("بن", 20000),
        ("كوباية", 3000),
    ]
    assert len(planner.flat_categories(tree)) == 5


def test_a_limit_on_a_parent_fires_from_a_grandchild(bot, store):
    bot.say("بن", add(50, category=BEANS))
    food_node = taxonomy.resolve_node(taxonomy.load_nodes(store), "أكل")
    store.merge("categories", food_node["id"], {"limit_pt": 10000})
    assert "عدّيت" not in bot.say("كوباية", add(40, category=CUP))
    assert "عدّيت حد «أكل»: صرفت 120 ج من 100 ج." in bot.say("بن", add(30, category=BEANS))
    assert "عدّيت" not in bot.say("بن", add(30, category=BEANS))


def test_the_parser_gets_the_tree_as_deepest_paths(bot):
    bot.say("x", add(10, category=BEANS))
    bot.say("x", add(10, category="مواصلات"))
    bot.say("y")
    assert sorted(bot.labels["categories"]) == sorted([BEANS, "مواصلات"])


def test_merging_moves_a_whole_subtree_and_undo_puts_it_back(bot, store):
    bot.say("x", add(50, category="قهوة › بن"))
    bot.say("x", add(10, category="قهوة"))
    coffee_node = taxonomy.resolve_node(taxonomy.load_nodes(store), "قهوة")
    store.merge("categories", coffee_node["id"], {"limit_pt": 9000})
    model = Model(
        [("MergeCategories", {"from_label": "قهوة", "to_label": "أكل › قهوة", "reason": "ترتيب"})],
        "خلصت",
    )
    agent = Agent(bot.core, model, "parse", lambda _: None)
    agent.run("daily", "job", NOW)
    assert tool_results(model)[0] == {"ok": True, "moved": 2, "into": "أكل › قهوة"}
    assert sorted(row["category"] for row in bot.saved()) == ["أكل › قهوة", BEANS]
    nodes = {row["canonical"]: row for row in store.rows("categories")}
    assert set(nodes) == {"أكل", "أكل › قهوة", "أكل › قهوة › بن"}
    assert nodes["أكل › قهوة"]["limit_pt"] == 9000
    agent.undo_run(store.rows("agentruns")[0]["RowKey"])
    assert sorted(row["category"] for row in bot.saved()) == ["قهوة", "قهوة › بن"]
    assert {row["canonical"] for row in store.rows("categories")} == {"قهوة", "قهوة › بن"}


def test_merging_into_its_own_subtree_is_refused(bot):
    bot.say("x", add(10, category="أكل"))
    model = Model(
        [("MergeCategories", {"from_label": "أكل", "to_label": "أكل › قهوة", "reason": "x"})],
        "خلصت",
    )
    Agent(bot.core, model, "parse", lambda _: None).run("daily", "job", NOW)
    assert "error" in tool_results(model)[0]


def test_categories_tool_lists_every_node_with_rolled_up_totals(bot):
    bot.say("x", add(50, category=BEANS))
    model = Model([("Categories", {})], "خلصت")
    Agent(bot.core, model, "parse", lambda _: None).run("daily", "job", NOW)
    assert tool_results(model)[0]["categories"] == [
        {"category": "أكل", "total": "50", "limit": None},
        {"category": "أكل › قهوة", "total": "50", "limit": None},
        {"category": BEANS, "total": "50", "limit": None},
    ]


def test_web_tree_limits_edits_and_csv(store):
    web = Client(store)
    web.bot.say("x", add(50, category=BEANS))
    web.post("categories/اكل›قهوه", {"limit": 40}, method="PATCH")
    settings = web.get("settings")["categories"]
    assert [(row["name"], row["depth"], row["limit_pt"]) for row in settings] == [
        ("أكل", 0, None),
        ("قهوة", 1, 4000),
        ("بن", 2, None),
    ]
    assert web.get("dashboard")["categories"][0]["children"][0]["limit_pt"] == 4000
    entry = web.bot.saved()[0]["RowKey"]
    web.post(f"entries/{entry}", {"category": "مشروبات > شاي"}, method="PATCH")
    assert web.bot.saved()[0]["category"] == "مشروبات › شاي"
    assert taxonomy.resolve_node(taxonomy.load_nodes(store), "مشروبات")["name"] == "مشروبات"
    csv_text = web.call("GET", "/api/export", query={"month": "all"}).body.decode("utf-8-sig")
    assert "مشروبات › شاي" in csv_text
    assert json.loads(web.call("GET", "/api/home").body)["categories"][0] == "أكل"


# Old flat labels keep their key (review finding 7)

LONG = "مصاريف البيت والفواتير الشهرية كلها"  # 35 characters, from before paths were capped at 30 per part


def test_old_flat_labels_with_slashes_or_over_30_characters_keep_their_key_limit_and_alerts(
    bot, store
):
    assert len(LONG) == 35
    for label in (LONG, "أكل/شرب"):
        store.merge("categories", policy.normalize(label), {"canonical": label, "limit_pt": 10_000})
    reply = bot.say("عشا", add(150, "عشا", category="أكل/شرب"))
    assert "عدّيت حد «أكل/شرب»: صرفت 150 ج من 100 ج." in reply
    reply = bot.say("كهربا", add(120, "كهربا", category=LONG))
    assert f"عدّيت حد «{LONG}»" in reply
    assert {row["category"] for row in bot.saved()} == {"أكل/شرب", LONG}
    assert len(store.rows("categories")) == 2  # no new node was made for either
    tree = planner.by_category(bot.saved(), store.rows("categories"))
    assert {(node["category"], node["limit_pt"], node["children"] == []) for node in tree} == {
        ("أكل/شرب", 10_000, True),
        (LONG, 10_000, True),
    }
    assert bot.core.category("أكل/عشا") == "أكل › عشا"  # a new label is still read as a path
