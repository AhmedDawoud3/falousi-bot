import csv
import gzip
import io
import json
from datetime import UTC, datetime

from helpers import add, result

from falousi.storage import export

COLUMNS = "id,date,time_cairo,amount_egp,note,raw_text,source,kind,category,account,estimated,my_share_egp,people,merchant"


def read_csv(document):
    assert document.startswith(b"\xef\xbb\xbf")
    return list(csv.reader(io.StringIO(document.decode("utf-8-sig"), newline="")))


def test_export_has_bom_columns_and_arabic(bot):
    bot.say("قهوة بخمسين", add(50, category="قهوة"))
    reply = bot.command("/export")
    assert reply.filename == "falousi-2026-10.csv"
    header, row = read_csv(reply.document)
    assert ",".join(header) == COLUMNS
    assert row[1:] == [
        "2026-10-15",
        "15:00",
        "50.00",
        "قهوة",
        "قهوة بخمسين",
        "text",
        "free",
        "قهوة",
        "cash",
        "False",
        "50.00",
        "",
        "",
    ]


def test_export_defaults_to_the_current_month_and_excludes_deleted(bot):
    bot.say("قديم", add(10, "قديم"), at=datetime(2026, 9, 15, 12, tzinfo=UTC))
    bot.say("قهوة", add(50))
    bot.say("ميه", add(5, "ميه"))
    bot.say("امسح", result("undo"))
    rows = read_csv(bot.command("/export").document)
    assert [row[4] for row in rows[1:]] == ["قهوة"]


def test_export_all_and_named_month_are_oldest_first(bot):
    bot.say("قديم", add(10, "قديم"), at=datetime(2026, 9, 15, 12, tzinfo=UTC))
    bot.say("قهوة", add(50))
    assert [row[4] for row in read_csv(bot.command("/export all").document)[1:]] == ["قديم", "قهوة"]
    assert [row[4] for row in read_csv(bot.command("/export 2026-09").document)[1:]] == ["قديم"]
    assert bot.command("/export 2026-09").filename == "falousi-2026-09.csv"


def test_entry_dated_back_lands_in_the_earlier_month_export(bot):
    bot.say("امبارح", add(10, "امبارح", offset=-1), at=datetime(2026, 11, 1, 10, tzinfo=UTC))
    assert [row[4] for row in read_csv(bot.command("/export 2026-10").document)[1:]] == ["امبارح"]


def test_export_empty_and_invalid(bot):
    assert bot.command("/export").text == "مفيش مصاريف في الفترة دي."
    assert bot.command("/export all").text == "مفيش مصاريف في الفترة دي."
    for period in ("2026-13", "2026", "soon"):
        assert bot.command(f"/export {period}").text == "اكتبها كده: /export all أو /export 2026-10"


def snapshot(store):
    return {
        table: sorted((dict(row) for row in rows), key=lambda row: row["RowKey"])
        for table, rows in json.loads(gzip.decompress(export.dump(store)))["tables"].items()
    }


def test_backup_restores_into_empty_storage_and_matches(bot, store):
    bot.say("قهوة", add(50, category="قهوة"))
    bot.say(
        "اشتريت",
        result("trade", trade={"side": "buy", "ticker": "X", "quantity": 1.5, "price": 200}),
    )
    bot.say("أيوه")
    bot.say("شحن", add(2200, "شحن"))
    store.claim("telegram", 77)
    bot.command("/budget 9000")
    backup = export.dump(store)
    source = snapshot(store)
    assert not export.is_empty(store)

    for table in store.tables.values():
        for row in table.list_entities():
            table.delete_entity(row)
    assert export.is_empty(store)

    export.restore(store, backup)
    assert snapshot(store) == source
    assert not store.claim("telegram", 77)
    assert bot.command("/month").text.startswith("الشهر ده: صرفت 50 ج من 9,000 ج.")
    assert "2,200" in bot.say("أيوه")
