"""캐시된 슬롯에서 조회 조건(기간·시설·시간대 규칙)에 맞는 잔여 현황을 만든다."""

from datetime import date, datetime, timedelta

import holidays
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import now_kst, settings
from app.courts import COURTS, COURTS_BY_ID, reserve_url
from app.models import Slot
from app.schedule import is_date_open

WEEKDAYS_KO = "월화수목금토일"

_kr_holidays = holidays.country_holidays("KR")


def is_weekend_or_holiday(d: date) -> bool:
    return d.weekday() >= 5 or d in _kr_holidays


def matches_time_rule(d: date, begin: str) -> bool:
    """평일은 저녁 슬롯만, 주말·공휴일은 전체."""
    return is_weekend_or_holiday(d) or begin >= settings.weekday_min_begin


def matches_day_type(d: date, day_type: str) -> bool:
    if day_type == "weekday":
        return not is_weekend_or_holiday(d)
    if day_type == "weekend":
        return is_weekend_or_holiday(d)
    return True


def is_past(d: date, begin: str, now: datetime) -> bool:
    today = now.date()
    return d < today or (d == today and begin <= now.strftime("%H:%M"))


def query_availability(
    session: Session,
    date_from: date | None = None,
    date_to: date | None = None,
    facilities: list[str] | None = None,
    only_available: bool = True,
    apply_time_rule: bool = True,
    day_type: str = "all",
    now: datetime | None = None,
) -> dict:
    """day_type: all(전체) / weekday(평일만) / weekend(주말·공휴일만)."""
    now = now or now_kst()
    date_from = date_from or now.date()
    date_to = date_to or date_from + timedelta(days=13)

    court_ids = [c.id for c in COURTS if not facilities or c.facility in facilities]
    rows = session.scalars(
        select(Slot)
        .where(Slot.court_id.in_(court_ids), Slot.date >= date_from, Slot.date <= date_to)
        .order_by(Slot.date, Slot.begin, Slot.court_id)
    ).all()

    slots_by_date: dict[date, list[dict]] = {}
    for s in rows:
        if is_past(s.date, s.begin, now):
            continue
        if apply_time_rule and not matches_time_rule(s.date, s.begin):
            continue
        if only_available and s.status != "available":
            continue
        court = COURTS_BY_ID[s.court_id]
        slots_by_date.setdefault(s.date, []).append(
            {
                "court_id": court.id,
                "facility": court.facility,
                "court_no": court.court_no,
                "begin": s.begin,
                "end": s.end,
                "status": s.status,
                "reserve_url": reserve_url(settings.base_url, court.id),
            }
        )

    days = []
    d = date_from
    while d <= date_to:
        if not matches_day_type(d, day_type):
            d += timedelta(days=1)
            continue
        is_open = is_date_open(d, now)
        days.append(
            {
                "date": d.isoformat(),
                "weekday": WEEKDAYS_KO[d.weekday()],
                "is_holiday": is_weekend_or_holiday(d),
                "holiday_name": _kr_holidays.get(d),
                # 미오픈 달도 공식 응답은 전부 '예약가능'으로 오므로 슬롯을 내보내지 않는다.
                "is_open": is_open,
                "slots": slots_by_date.get(d, []) if is_open else [],
            }
        )
        d += timedelta(days=1)

    updated_at = max((s.fetched_at for s in rows), default=None)
    return {"updated_at": updated_at.isoformat() if updated_at else None, "days": days}
