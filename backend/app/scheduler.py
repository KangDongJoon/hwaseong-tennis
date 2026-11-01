"""1분마다 깨어나 수집 주기가 지났으면 수집을 실행한다."""

import logging
import threading
from datetime import datetime, timedelta

from apscheduler.schedulers.background import BackgroundScheduler
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.alerts import alert_targets, check_alerts
from app.collector import collect_all, make_client
from app.config import KST, now_kst, settings
from app.db import SessionLocal
from app.models import FetchLog
from app.schedule import in_burst_window, target_months

log = logging.getLogger(__name__)


class CollectState:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.running = False
        self.last_run_at: datetime | None = None
        self.last_result: dict | None = None
        self.last_error: str | None = None


state = CollectState()


def current_interval(now: datetime) -> timedelta:
    minutes = settings.burst_interval_min if in_burst_window(now) else settings.fetch_interval_min
    return timedelta(minutes=minutes)


def is_due(now: datetime, last_run_at: datetime | None) -> bool:
    return last_run_at is None or now - last_run_at >= current_interval(now)


def run_collection(force: bool = False) -> None:
    now = now_kst()
    if not force and not is_due(now, state.last_run_at):
        return
    if not state.lock.acquire(blocking=False):
        return
    state.running = True
    state.last_run_at = now
    try:
        with SessionLocal() as session, make_client() as client:
            priority = alert_targets(session, target_months(now), now.date())
            state.last_result = collect_all(session, client, now, priority, start_alert_check)
        state.last_error = None
        log.info("수집 완료: %s", state.last_result)
    except Exception as e:  # 스케줄러 스레드가 죽지 않도록 모두 잡는다.
        state.last_error = repr(e)
        log.exception("수집 중 오류")
    finally:
        state.running = False
        state.lock.release()


def run_alert_check() -> None:
    try:
        with SessionLocal() as session:
            log.info("알림 확인: %s", check_alerts(session))
    except Exception:  # 알림 오류는 수집 상태와 따로 기록한다.
        log.exception("알림 확인 중 오류")


def start_alert_check() -> None:
    # 수집 스레드를 붙잡지 않도록 따로 돌린다. 디스코드가 느려도 수집 주기가 밀리지 않는다.
    threading.Thread(target=run_alert_check, name="alert-check", daemon=True).start()


def last_fetch_at(session: Session) -> datetime | None:
    """DB에 남은 마지막 수집 시각(KST)."""
    last = session.scalar(select(func.max(FetchLog.fetched_at)))
    return last.replace(tzinfo=KST) if last else None


def start_scheduler() -> BackgroundScheduler:
    # 마지막 수집 시각을 DB에서 이어받는다. 메모리에만 두면 재시작(--reload 포함)할 때마다
    # 곧바로 다시 수집해서 공식 서버에 주기보다 자주 요청하게 된다.
    with SessionLocal() as session:
        state.last_run_at = last_fetch_at(session)
    scheduler = BackgroundScheduler(timezone="Asia/Seoul")
    scheduler.add_job(run_collection, "interval", minutes=1, next_run_time=datetime.now(),
                      max_instances=1, coalesce=True, id="collect")
    scheduler.start()
    return scheduler
