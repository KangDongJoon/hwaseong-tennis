from datetime import date, datetime, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.availability import query_availability
from app.config import KST, now_kst
from app.courts import COURTS, FACILITIES
from app.db import SessionLocal
from app.models import FetchLog
from app.schedule import next_open_time
from app.scheduler import current_interval, state

MAX_RANGE_DAYS = 62

router = APIRouter(prefix="/api")


def get_session():
    with SessionLocal() as session:
        yield session


SessionDep = Annotated[Session, Depends(get_session)]


@router.get("/courts")
def list_courts():
    return [
        {
            "facility": f,
            "courts": [{"id": c.id, "court_no": c.court_no, "name": c.name} for c in COURTS if c.facility == f],
        }
        for f in FACILITIES
    ]


@router.get("/availability")
def availability(
    session: SessionDep,
    date_from: date | None = None,
    date_to: date | None = None,
    facility: Annotated[list[str] | None, Query()] = None,
    only_available: bool = True,
    apply_time_rule: bool = True,
    day_type: Literal["all", "weekday", "weekend"] = "all",
):
    if facility:
        unknown = set(facility) - set(FACILITIES)
        if unknown:
            raise HTTPException(422, f"알 수 없는 시설: {', '.join(sorted(unknown))}")
    start = date_from or now_kst().date()
    end = date_to or start + timedelta(days=13)
    if end < start:
        raise HTTPException(422, "date_to가 date_from보다 앞섭니다")
    if (end - start).days >= MAX_RANGE_DAYS:
        raise HTTPException(422, f"조회 기간은 최대 {MAX_RANGE_DAYS}일입니다")
    return query_availability(session, start, end, facility, only_available, apply_time_rule, day_type)


@router.get("/status")
def status(session: SessionDep):
    now = now_kst()
    last_ok = session.scalar(select(func.max(FetchLog.fetched_at)).where(FetchLog.ok.is_(True)))
    interval = current_interval(now)
    # 수집 주기의 3배 넘게 성공 기록이 없으면 갱신 지연으로 본다.
    delayed = last_ok is None or now - last_ok.replace(tzinfo=KST) > interval * 3
    return {
        "now": now.isoformat(),
        "last_success_at": last_ok.isoformat() if last_ok else None,
        "delayed": delayed,
        "collecting": state.running,
        "last_result": state.last_result,
        "last_error": state.last_error,
        "interval_min": int(interval.total_seconds() // 60),
        "next_open_at": next_open_time(now).isoformat(),
    }
