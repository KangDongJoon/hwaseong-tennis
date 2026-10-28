from datetime import date, datetime

from app.availability import is_weekend_or_holiday, matches_time_rule, query_availability
from app.config import KST
from app.models import Slot

NOW = datetime(2026, 10, 30, 19, 0, tzinfo=KST)  # 금요일 19:00


def add(session, court_id, d, begin, end, status="available"):
    session.add(Slot(court_id=court_id, date=d, begin=begin, end=end, status=status,
                     fetched_at=datetime(2026, 10, 30, 18, 50)))


def test_weekend_and_holiday():
    assert is_weekend_or_holiday(date(2026, 10, 31))  # 토
    assert not is_weekend_or_holiday(date(2026, 11, 2))  # 월
    assert is_weekend_or_holiday(date(2026, 12, 25))  # 성탄절(금)


def test_time_rule():
    assert matches_time_rule(date(2026, 11, 2), "18:00")
    assert not matches_time_rule(date(2026, 11, 2), "16:00")
    assert matches_time_rule(date(2026, 10, 31), "06:00")


def test_query_filters(session):
    add(session, 246, date(2026, 10, 30), "18:00", "20:00")  # 이미 시작한 슬롯
    add(session, 246, date(2026, 10, 30), "20:00", "22:00")
    add(session, 246, date(2026, 10, 31), "06:00", "08:00")  # 토요일 아침
    add(session, 246, date(2026, 11, 2), "08:00", "10:00")  # 평일 아침 → 제외
    add(session, 246, date(2026, 11, 2), "20:00", "22:00", status="reserved")
    add(session, 230, date(2026, 11, 2), "18:00", "20:00")
    session.commit()

    result = query_availability(session, date(2026, 10, 30), date(2026, 11, 2), now=NOW)
    by_date = {d["date"]: d for d in result["days"]}

    assert [s["begin"] for s in by_date["2026-10-30"]["slots"]] == ["20:00"]
    assert [s["begin"] for s in by_date["2026-10-31"]["slots"]] == ["06:00"]
    assert by_date["2026-10-31"]["weekday"] == "토"
    nov2 = by_date["2026-11-02"]["slots"]
    assert [(s["facility"], s["begin"]) for s in nov2] == [("왕배산", "18:00")]
    assert nov2[0]["reserve_url"].endswith("stadiumIdx=230")
    assert result["updated_at"] == "2026-10-30T18:50:00"


def test_query_facility_and_flags(session):
    add(session, 246, date(2026, 11, 2), "08:00", "10:00")
    add(session, 230, date(2026, 11, 2), "20:00", "22:00", status="reserved")
    session.commit()

    only_wangbae = query_availability(session, date(2026, 11, 2), date(2026, 11, 2),
                                      facilities=["왕배산"], only_available=False, now=NOW)
    assert [s["status"] for s in only_wangbae["days"][0]["slots"]] == ["reserved"]

    no_rule = query_availability(session, date(2026, 11, 2), date(2026, 11, 2),
                                 apply_time_rule=False, now=NOW)
    assert [s["begin"] for s in no_rule["days"][0]["slots"]] == ["08:00"]


def test_day_type(session):
    add(session, 246, date(2026, 10, 31), "06:00", "08:00")  # 토
    add(session, 246, date(2026, 11, 2), "20:00", "22:00")  # 월
    session.commit()

    def dates(day_type):
        r = query_availability(session, date(2026, 10, 31), date(2026, 11, 2), day_type=day_type, now=NOW)
        return [d["date"] for d in r["days"]]

    assert dates("all") == ["2026-10-31", "2026-11-01", "2026-11-02"]
    assert dates("weekday") == ["2026-11-02"]
    assert dates("weekend") == ["2026-10-31", "2026-11-01"]


def test_unopened_month_hides_slots(session):
    add(session, 246, date(2026, 12, 5), "06:00", "08:00")
    session.commit()
    result = query_availability(session, date(2026, 12, 5), date(2026, 12, 5), now=NOW)
    day = result["days"][0]
    assert day["is_open"] is False
    assert day["slots"] == []
