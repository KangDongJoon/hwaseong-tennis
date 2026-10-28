"""다음 달 예약 오픈 규칙과 수집 대상 월 계산."""

from datetime import date, datetime, timedelta

from app.config import KST, settings


def add_month(year: int, month: int, delta: int = 1) -> tuple[int, int]:
    idx = year * 12 + (month - 1) + delta
    return idx // 12, idx % 12 + 1


def open_time_for(year: int, month: int) -> datetime:
    """(year, month) 예약이 열리는 시각 = 전월 open_day일 open_hour시."""
    py, pm = add_month(year, month, -1)
    return datetime(py, pm, settings.open_day, settings.open_hour, tzinfo=KST)


def is_month_open(year: int, month: int, now: datetime) -> bool:
    if (year, month) <= (now.year, now.month):
        return True
    return now >= open_time_for(year, month)


def is_date_open(d: date, now: datetime) -> bool:
    return is_month_open(d.year, d.month, now)


def target_months(now: datetime) -> list[tuple[int, int]]:
    months = [(now.year, now.month)]
    nxt = add_month(now.year, now.month)
    if is_month_open(*nxt, now):
        months.append(nxt)
    return months


def next_open_time(now: datetime) -> datetime:
    """아직 열리지 않은 가장 가까운 달의 오픈 시각."""
    y, m = add_month(now.year, now.month)
    while is_month_open(y, m, now):
        y, m = add_month(y, m)
    return open_time_for(y, m)


def in_burst_window(now: datetime) -> bool:
    """오픈 직후 집중 수집 구간인지."""
    opened = open_time_for(*add_month(now.year, now.month))
    return opened <= now < opened + timedelta(minutes=settings.burst_duration_min)
