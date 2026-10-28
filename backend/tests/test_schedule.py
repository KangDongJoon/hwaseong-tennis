from datetime import date, datetime

from app.config import KST
from app.schedule import add_month, in_burst_window, is_date_open, next_open_time, target_months


def kst(*args):
    return datetime(*args, tzinfo=KST)


def test_add_month_wraps_year():
    assert add_month(2026, 12) == (2027, 1)
    assert add_month(2027, 1, -1) == (2026, 12)


def test_next_month_opens_on_27th_10am():
    assert not is_date_open(date(2026, 11, 5), kst(2026, 10, 27, 9, 59))
    assert is_date_open(date(2026, 11, 5), kst(2026, 10, 27, 10, 0))
    assert not is_date_open(date(2026, 12, 1), kst(2026, 10, 30, 12, 0))


def test_target_months():
    assert target_months(kst(2026, 10, 20, 12)) == [(2026, 10)]
    assert target_months(kst(2026, 10, 27, 10, 5)) == [(2026, 10), (2026, 11)]
    assert target_months(kst(2026, 12, 28, 0)) == [(2026, 12), (2027, 1)]


def test_next_open_time():
    assert next_open_time(kst(2026, 10, 20)) == kst(2026, 10, 27, 10)
    assert next_open_time(kst(2026, 10, 28)) == kst(2026, 11, 27, 10)


def test_burst_window():
    assert in_burst_window(kst(2026, 10, 27, 10, 30))
    assert not in_burst_window(kst(2026, 10, 27, 11, 0))
    assert not in_burst_window(kst(2026, 10, 27, 9, 59))
