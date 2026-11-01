"""통합예약시스템에서 코트별 월간 예약 현황을 수집해 캐시 DB에 저장한다."""

import logging
import time
from collections.abc import Callable, Collection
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
            records = parse_month(res.json())
            if not records:
                # 점검 중 등으로 빈 목록이 오면 정상 응답처럼 저장하면 안 된다.
                # 저장하면 그 코트가 화면에서 사라지고, 돌아올 때 빈자리 알림이 한꺼번에 다시 나간다.
                raise CollectorError("빈 응답: 기존 데이터를 유지합니다")
            return records
        except (httpx.HTTPError, ValueError) as e:
            last_error = e
            if attempt < settings.max_retries - 1:  # 마지막 시도 뒤에는 기다릴 필요가 없다.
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


def collect_all(
    session: Session,
    client: httpx.Client,
    now: datetime | None = None,
    priority: Collection[tuple[int, int, int]] = (),
    on_priority_done: Callable[[], None] | None = None,
) -> dict:
    """priority에 든 (court_id, year, month)를 먼저 수집하고 on_priority_done을 부른다.

    요청 수와 간격은 그대로이고 순서만 바꾼다. 알림이 걸린 코트를 먼저 받아 알림을 빨리 보내기 위해서다.
    """
    now = now or now_kst()
    fetched_at = now.replace(tzinfo=None)
    jobs = [(court.id, year, month) for year, month in target_months(now) for court in COURTS]
    jobs.sort(key=lambda job: job not in priority)  # 안정 정렬이라 그룹 안의 순서는 유지된다.
    n_priority = sum(job in priority for job in jobs)
    ok = failed = 0
    for i, (court_id, year, month) in enumerate(jobs):
        if i == n_priority and n_priority and on_priority_done:
            on_priority_done()
        if i:
            time.sleep(settings.request_delay_sec)
        ym = f"{year}-{month:02d}"
        try:
            records = fetch_month(client, court_id, year, month)
            save_month(session, court_id, year, month, records, fetched_at)
            session.add(FetchLog(court_id=court_id, year_month=ym, ok=True, fetched_at=fetched_at))
            ok += 1
        except CollectorError as e:
            log.warning("수집 실패 court=%s %s: %s", court_id, ym, e)
            session.add(FetchLog(court_id=court_id, year_month=ym, ok=False, error=str(e), fetched_at=fetched_at))
            failed += 1
        session.commit()
    # 우선 수집이 없었거나 전부가 우선이었으면 마지막에 부른다.
    if on_priority_done and n_priority in (0, len(jobs)):
        on_priority_done()
    return {"ok": ok, "failed": failed, "fetched_at": fetched_at.isoformat()}


if __name__ == "__main__":
    from app.db import SessionLocal, init_db

    logging.basicConfig(level=logging.INFO)
    init_db()
    with SessionLocal() as s, make_client() as c:
        print(collect_all(s, c))
