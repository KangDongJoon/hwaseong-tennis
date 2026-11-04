import hmac
import threading
import time
from collections import deque
from datetime import date, datetime, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.alerts import AlertError, Condition, Sender, create_alert
from app.push import Subscription, public_key, send_webpush
from app.availability import query_availability
from app.chat import Llm, answer
from app.config import KST, now_kst, settings
from app.llm import ask_llm
from app.courts import COURTS, FACILITIES
from app.db import SessionLocal
from app.models import Alert, FetchLog
from app.schedule import next_open_time
from app.scheduler import current_interval, state
from app.visits import daily_stats, record_visit, summary

MAX_RANGE_DAYS = 62

router = APIRouter(prefix="/api")


def get_session():
    with SessionLocal() as session:
        yield session


SessionDep = Annotated[Session, Depends(get_session)]


def get_sender() -> Sender:
    return send_webpush


MAX_TOKENS_PER_QUERY = 50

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


class RateLimiter:
    """키(IP)별로 window_sec 동안 limit번까지만 허용한다.

    프로세스 하나에서 도는 서비스라 메모리로 충분하다. 프로세스를 여러 개 띄우면 Redis 같은 공용 저장소가 필요하다.
    """

    def __init__(self, limit: int, window_sec: float) -> None:
        self.limit = limit
        self.window_sec = window_sec
        self.hits: dict[str, deque[float]] = {}
        self.lock = threading.Lock()

    def allow(self, key: str, now: float | None = None) -> bool:
        now = time.monotonic() if now is None else now
        with self.lock:
            q = self.hits.setdefault(key, deque())
            while q and now - q[0] >= self.window_sec:
                q.popleft()
            if len(q) >= self.limit:
                return False
            q.append(now)
            return True

    def reset(self) -> None:
        with self.lock:
            self.hits.clear()


# 등록은 확인 알림을 푸시 서버로 보내므로, 남용되면 서버가 푸시 서버에 차단될 수 있다.
alert_limiter = RateLimiter(limit=10, window_sec=600)
# 챗봇은 LLM(CPU)을 쓸 수 있어 비싸다. 사람이 묻는 속도면 충분하다.
chat_limiter = RateLimiter(limit=20, window_sec=300)


class SubscriptionKeys(BaseModel):
    p256dh: str
    auth: str


class SubscriptionIn(BaseModel):
    """브라우저 PushSubscription.toJSON()의 모양 그대로 받는다."""

    endpoint: str
    keys: SubscriptionKeys


class AlertIn(BaseModel):
    subscription: SubscriptionIn
    date_from: date
    date_to: date | None = None  # 비우면 date_from 하루
    facilities: list[str] = []
    day_type: Literal["all", "weekday", "weekend"] = "all"
    time_from: str | None = None  # 슬롯 시작 시각 범위 "HH:MM" (양 끝 포함)
    time_to: str | None = None


@router.get("/push/public-key")
def push_public_key():
    """브라우저가 푸시 구독을 만들 때 쓰는 VAPID 공개키."""
    return {"public_key": public_key()}


def alert_out(alert: Alert) -> dict:
    # 구독 정보는 기기를 가리키는 값이라 응답에 다시 내보내지 않는다.
    cond = Condition.of(alert)
    return {
        "token": alert.token,
        "date_from": cond.date_from.isoformat(),
        "date_to": cond.date_to.isoformat(),
        "facilities": cond.facilities,
        "day_type": cond.day_type,
        "time_from": cond.time_from,
        "time_to": cond.time_to,
        "label": cond.label(),
        "created_at": alert.created_at.isoformat(),
    }


@router.post("/alerts", status_code=201)
def post_alert(body: AlertIn, request: Request, session: SessionDep, send: Annotated[Sender, Depends(get_sender)]):
    # 배포 시 리버스 프록시 뒤라면 uvicorn --proxy-headers로 실제 IP가 들어오게 해야 한다.
    if not alert_limiter.allow(request.client.host if request.client else "unknown"):
        raise HTTPException(429, "등록 요청이 너무 많습니다. 잠시 후 다시 시도해 주세요")
    cond = Condition(body.date_from, body.date_to or body.date_from, body.facilities, body.day_type,
                     body.time_from or None, body.time_to or None)
    sub = Subscription(body.subscription.endpoint, body.subscription.keys.p256dh, body.subscription.keys.auth)
    try:
        alert = create_alert(session, sub, cond, send)
    except AlertError as e:
        raise HTTPException(422, str(e)) from e
    return alert_out(alert)


@router.get("/alerts")
def get_alerts(session: SessionDep, token: Annotated[list[str] | None, Query()] = None):
    """브라우저에 저장해 둔 토큰들로 내 알림만 조회한다. 기간이 지난 알림은 지워져서 빠진다."""
    tokens = (token or [])[:MAX_TOKENS_PER_QUERY]
    if not tokens:
        return []
    rows = session.scalars(select(Alert).where(Alert.token.in_(tokens)).order_by(Alert.date_from, Alert.id)).all()
    return [alert_out(a) for a in rows]


@router.delete("/alerts/{token}", status_code=204)
def delete_alert(token: str, session: SessionDep):
    alert = session.scalar(select(Alert).where(Alert.token == token))
    if alert is None:
        raise HTTPException(404, "알림을 찾을 수 없습니다")
    session.delete(alert)
    session.commit()


@router.post("/visits")
def post_visit(request: Request, session: SessionDep):
    """화면을 처음 열 때 한 번 부른다(1분마다 하는 새로고침에서는 부르지 않는다). 오늘·누적 방문자를 돌려준다."""
    # 배포 시 리버스 프록시 뒤라면 uvicorn --proxy-headers로 실제 IP가 들어오게 해야 한다.
    record_visit(session, request.client.host if request.client else "unknown", request.headers.get("user-agent", ""))
    return summary(session, now_kst().date())


def get_admin_token() -> str:
    return settings.admin_token


@router.get("/admin/stats")
def admin_stats(
    session: SessionDep,
    admin_token: Annotated[str, Depends(get_admin_token)],
    x_admin_token: Annotated[str | None, Header()] = None,
    days: Annotated[int, Query(ge=1, le=365)] = 30,
):
    """운영자용 날짜별 방문 통계. X-Admin-Token 헤더가 ADMIN_TOKEN과 같아야 한다."""
    if not admin_token:
        raise HTTPException(404, "Not Found")  # 토큰을 정하지 않은 서버에서는 API가 없는 것처럼 둔다.
    if not x_admin_token or not hmac.compare_digest(x_admin_token, admin_token):
        raise HTTPException(403, "토큰이 올바르지 않습니다")
    today = now_kst().date()
    return {
        "date": today.isoformat(),
        **summary(session, today),  # today(오늘 방문자), total(누적)
        "active_alerts": session.scalar(select(func.count()).select_from(Alert)),
        "alert_devices": session.scalar(select(func.count(func.distinct(Alert.endpoint_hash)))),
        "days": daily_stats(session, today, days),
    }


class ChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=200)


def get_llm() -> Llm | None:
    return ask_llm if settings.llm_url else None


@router.post("/chat")
def post_chat(body: ChatIn, request: Request, session: SessionDep,
              llm: Annotated[Llm | None, Depends(get_llm)]):
    """문장으로 빈 코트를 찾는다. 입력 문장은 저장하지 않는다."""
    if not chat_limiter.allow(request.client.host if request.client else "unknown"):
        raise HTTPException(429, "질문이 너무 많습니다. 잠시 후 다시 시도해 주세요")
    return answer(session, body.message, llm)
