"""1분마다 깨어나 수집 주기가 지났으면 수집을 실행한다."""

import logging
import threading
from datetime import datetime, timedelta

from apscheduler.schedulers.background import BackgroundScheduler

from app.collector import collect_all, make_client
from app.config import now_kst, settings
from app.db import SessionLocal
from app.schedule import in_burst_window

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
            state.last_result = collect_all(session, client, now)
        state.last_error = None
        log.info("수집 완료: %s", state.last_result)
    except Exception as e:  # 스케줄러 스레드가 죽지 않도록 모두 잡는다.
        state.last_error = repr(e)
        log.exception("수집 중 오류")
    finally:
        state.running = False
        state.lock.release()


def start_scheduler() -> BackgroundScheduler:
    scheduler = BackgroundScheduler(timezone="Asia/Seoul")
    scheduler.add_job(run_collection, "interval", minutes=1, next_run_time=datetime.now(),
                      max_instances=1, coalesce=True, id="collect")
    scheduler.start()
    return scheduler
