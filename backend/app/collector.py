"""통합예약시스템에서 코트별 월간 예약 현황을 수집해 캐시 DB에 저장한다."""

import logging
import time
from dataclasses import dataclass
from datetime import date, datetime

import httpx
from sqlalchemy import delete, extract
from sqlalchemy.orm import Session

from app.config import now_kst, settings
from app.courts import COURTS
from app.models import FetchLog, Slot
from app.schedule import target_months

log = logging.getLogger(__name__)

RESERVE_USE_PATH = "/stadium/stadiumReserveUseList.do"


class CollectorError(Exception):
    pass


@dataclass(frozen=True)
class SlotRecord:
    date: date
    begin: str
    end: str
    status: str


def map_status(apply_status_cd: str | None, pay_div_cd: str | None) -> str:
    # 공식 상세 페이지 JS(reserveStatus)의 범례 판정과 동일하게 매핑한다.
    if apply_status_cd is None:
        return "available"
    if apply_status_cd == "AP":
        return "reserved" if pay_div_cd in ("PC", "EC") else "pending"
    if apply_status_cd == "DE":
        return "hold"
    if apply_status_cd == "CLOSE":
        return "closed"
    return "unavailable"


def parse_month(payload: dict) -> list[SlotRecord]:
    items = payload.get("useCntList")
    if not isinstance(items, list):
        raise CollectorError("응답에 useCntList 배열이 없습니다")
    records = []
    for item in items:
        try:
            records.append(
                SlotRecord(
                    date=date.fromisoformat(item["sorDate"]),
                    begin=item["stadiumBeginHm"],
                    end=item["stadiumEndHm"],
                    # 신청자명(applicantNm)은 개인정보라 읽지 않는다.
                    status=map_status(item.get("applyStatusCd"), item.get("payDivCd")),
                )
            )
        except (KeyError, TypeError, ValueError) as e:
            raise CollectorError(f"슬롯 항목 형식이 올바르지 않습니다: {e!r}") from e
    return records


def make_client() -> httpx.Client:
    return httpx.Client(
        base_url=settings.base_url,
        timeout=settings.request_timeout_sec,
        headers={"User-Agent": settings.user_agent, "X-Requested-With": "XMLHttpRequest"},
    )


def fetch_month(client: httpx.Client, court_id: int, year: int, month: int) -> list[SlotRecord]:
    data = {"stadiumIdx": str(court_id), "searchYear": str(year), "searchMonth": f"{month:02d}"}
    last_error: Exception | None = None
    for attempt in range(settings.max_retries):
        try:
            res = client.post(RESERVE_USE_PATH, data=data)
            res.raise_for_status()
            return parse_month(res.json())
        except (httpx.HTTPError, ValueError) as e:
            last_error = e
            time.sleep(settings.request_delay_sec * 2**attempt)
        except CollectorError:
            raise
    raise CollectorError(f"요청 실패 ({settings.max_retries}회 시도): {last_error!r}")


def save_month(session: Session, court_id: int, year: int, month: int, records: list[SlotRecord], fetched_at: datetime) -> None:
    # 해당 코트·월의 슬롯을 통째로 교체해서, 사라진 슬롯이 남지 않게 한다.
    session.execute(
        delete(Slot).where(
            Slot.court_id == court_id,
            extract("year", Slot.date) == year,
            extract("month", Slot.date) == month,
        )
    )
    session.add_all(
        Slot(court_id=court_id, date=r.date, begin=r.begin, end=r.end, status=r.status, fetched_at=fetched_at)
        for r in records
        if (r.date.year, r.date.month) == (year, month)
    )


def collect_all(session: Session, client: httpx.Client, now: datetime | None = None) -> dict:
    now = now or now_kst()
    fetched_at = now.replace(tzinfo=None)
    ok = failed = 0
    first = True
    for year, month in target_months(now):
        for court in COURTS:
            if not first:
                time.sleep(settings.request_delay_sec)
            first = False
            ym = f"{year}-{month:02d}"
            try:
                records = fetch_month(client, court.id, year, month)
                save_month(session, court.id, year, month, records, fetched_at)
                session.add(FetchLog(court_id=court.id, year_month=ym, ok=True, fetched_at=fetched_at))
                ok += 1
            except CollectorError as e:
                log.warning("수집 실패 court=%s %s: %s", court.id, ym, e)
                session.add(FetchLog(court_id=court.id, year_month=ym, ok=False, error=str(e), fetched_at=fetched_at))
                failed += 1
            session.commit()
    return {"ok": ok, "failed": failed, "fetched_at": fetched_at.isoformat()}


if __name__ == "__main__":
    from app.db import SessionLocal, init_db

    logging.basicConfig(level=logging.INFO)
    init_db()
    with SessionLocal() as s, make_client() as c:
        print(collect_all(s, c))
