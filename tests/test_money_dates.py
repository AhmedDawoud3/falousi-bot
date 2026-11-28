from datetime import UTC, datetime

import pytest

from falousi.domain import dates
from falousi.domain.money import csv_amount, fmt, to_pt


@pytest.mark.parametrize(
    "amount, pt",
    [
        (50, 5000),
        (5.5, 550),
        (1.25, 125),
        (0.1, 10),
        (19.99, 1999),
        (1.15, 115),
        (1.005, 101),
        ("8000", 800000),
    ],
)
def test_to_pt_has_no_float_drift(amount, pt):
    assert to_pt(amount) == pt


def test_adding_piasters_never_drifts():
    assert sum(to_pt(0.1) for _ in range(1000)) == 10000


@pytest.mark.parametrize(
    "pt, text",
    [
        (123400, "1,234"),
        (550, "5.5"),
        (125, "1.25"),
        (5000, "50"),
        (10000, "100"),
        (100000000, "1,000,000"),
        (-30000, "-300"),
        (0, "0"),
    ],
)
def test_fmt(pt, text):
    assert fmt(pt) == text


def test_csv_amount_keeps_two_places():
    assert csv_amount(5000) == "50.00"
    assert csv_amount(550) == "5.50"
    assert csv_amount(123456) == "1234.56"


@pytest.mark.parametrize(
    "utc, date",
    [
        (datetime(2026, 7, 31, 23, 30, tzinfo=UTC), "2026-08-01"),  # summer, UTC+3
        (datetime(2026, 1, 31, 23, 30, tzinfo=UTC), "2026-02-01"),  # winter, UTC+2
        (datetime(2026, 1, 31, 21, 59, tzinfo=UTC), "2026-01-31"),
        (datetime(2026, 7, 31, 20, 59, tzinfo=UTC), "2026-07-31"),
    ],
)
def test_last_day_of_month_rolls_over_in_cairo(utc, date):
    assert dates.local_date(utc) == date


def test_offset_crosses_month_start():
    assert dates.local_date(datetime(2026, 11, 1, 10, tzinfo=UTC), -1) == "2026-10-31"


def test_dst_changeover_days():
    # Egypt moves to summer time on the last Friday of April and back on the last Thursday of October.
    assert dates.local_date(datetime(2026, 4, 23, 21, 59, tzinfo=UTC)) == "2026-04-23"
    assert dates.local_date(datetime(2026, 4, 23, 22, 0, tzinfo=UTC)) == "2026-04-24"
    assert dates.local_date(datetime(2026, 10, 29, 20, 59, tzinfo=UTC)) == "2026-10-29"
    assert dates.local_date(datetime(2026, 10, 29, 22, 30, tzinfo=UTC)) == "2026-10-30"


def test_month_start_follows_the_local_offset():
    assert dates.month_start_ms("2026-08") == dates.epoch_ms(
        datetime(2026, 7, 31, 21, 0, tzinfo=UTC)
    )
    assert dates.month_start_ms("2026-02") == dates.epoch_ms(
        datetime(2026, 1, 31, 22, 0, tzinfo=UTC)
    )


def test_days_left_counts_today():
    assert dates.days_left(datetime(2026, 10, 31, 12, tzinfo=UTC)) == 1
    assert dates.days_left(datetime(2026, 10, 1, 12, tzinfo=UTC)) == 31
    assert dates.days_left(datetime(2028, 2, 1, 12, tzinfo=UTC)) == 29


def test_local_time_is_cairo():
    assert dates.local_time("2026-07-15T12:30:00+00:00") == "15:30"
    assert dates.local_time("2026-01-15T12:30:00+00:00") == "14:30"
