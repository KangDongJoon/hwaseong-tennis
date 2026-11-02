"""방문자가 등록한 조건(기간·시설·요일·시작 시각)에 빈 코트가 새로 생기면 그 브라우저로 웹 푸시를 보낸다."""

import logging
import re
import secrets
import threading
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.availability import WEEKDAYS_KO, query_availability
from app.config import now_kst, settings
from app.courts import COURTS, FACILITIES
from app.models import Alert
from app.push import Notice, NotifyError, Subscription, SubscriptionGone, is_valid, send_webpush
from app.schedule import add_month
from app.security import InvalidToken, decrypt, encrypt, keyed_hash

log = logging.getLogger(__name__)

TIME_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
MAX_ALERTS_PER_DEVICE = 10
MAX_ALERTS_TOTAL = 2000
MAX_DAYS_AHEAD = 62
MAX_SPAN_DAYS = 31
MAX_LINES = 5  # 알림 창에 보이는 줄 수가 적어서 앞부분만 보이고 나머지는 개수로 알린다.
DAY_TYPE_LABEL = {"all": "", "weekday": "평일", "weekend": "주말·공휴일"}

Sender = Callable[[Subscription, Notice], None]

# 등록 직후 확인(API 스레드)과 수집 후 확인(스케줄러 스레드)이 겹쳐 같은 자리를 두 번 보내지 않게 한다.
check_lock = threading.Lock()


class AlertError(Exception):
    """등록 요청이 올바르지 않다. 메시지는 사용자에게 그대로 보여준다."""


@dataclass(frozen=True)
class Condition:
    date_from: date
    date_to: date
    facilities: list[str]  # 비어 있으면 전체
    day_type: str = "all"
    time_from: str | None = None  # 슬롯 시작 시각 범위 (양 끝 포함)
    time_to: str | None = None

    @classmethod
    def of(cls, alert: Alert) -> "Condition":
        return cls(alert.date_from, alert.date_to, alert.facilities.split(",") if alert.facilities else [],
                   alert.day_type, alert.time_from, alert.time_to)

    def label(self) -> str:
        period = day_label(self.date_from)
        if self.date_to != self.date_from:
            period += f"~{day_label(self.date_to)}"
        parts = [period, DAY_TYPE_LABEL[self.day_type], "·".join(self.facilities) or "전체 시설"]
        if self.time_from or self.time_to:
            parts.append(f"{self.time_from or ''}~{self.time_to or ''} 시작")
        return " · ".join(p for p in parts if p)

    def matches_time(self, begin: str) -> bool:
        return (not self.time_from or begin >= self.time_from) and (not self.time_to or begin <= self.time_to)


def day_label(d: date) -> str:
    return f"{d.month}/{d.day}({WEEKDAYS_KO[d.weekday()]})"


def validate(cond: Condition, today: date) -> Condition:
    """조건을 검사하고 저장할 형태로 정리한다."""
    if cond.date_to < cond.date_from:
        raise AlertError("끝 날짜가 시작 날짜보다 앞섭니다")
    if cond.date_from < today or cond.date_to > today + timedelta(days=MAX_DAYS_AHEAD):
        raise AlertError(f"오늘부터 {MAX_DAYS_AHEAD}일 안의 날짜만 등록할 수 있습니다")
    if (cond.date_to - cond.date_from).days >= MAX_SPAN_DAYS:
        raise AlertError(f"알림 기간은 최대 {MAX_SPAN_DAYS}일입니다")
    if cond.day_type not in DAY_TYPE_LABEL:
        raise AlertError("요일 구분은 all / weekday / weekend 중 하나입니다")
    for t in (cond.time_from, cond.time_to):
        if t is not None and not TIME_RE.match(t):
            raise AlertError("시작 시각은 HH:MM 형식이어야 합니다")
    if cond.time_from and cond.time_to and cond.time_from > cond.time_to:
        raise AlertError("시작 시각 범위가 올바르지 않습니다")
    unknown = set(cond.facilities) - set(FACILITIES)
    if unknown:
        raise AlertError(f"알 수 없는 시설: {', '.join(sorted(unknown))}")
    # 시설 순서를 고정하고, 전부 고르면 '전체'와 같으므로 비운다.
    selected = [f for f in FACILITIES if f in cond.facilities]
    return Condition(cond.date_from, cond.date_to, [] if len(selected) == len(FACILITIES) else selected,
                     cond.day_type, cond.time_from, cond.time_to)


def _eq(column, value):
    # SQL에서 NULL은 = 로 비교되지 않는다.
    return column.is_(None) if value is None else column == value


def create_alert(
    session: Session,
    sub: Subscription,
    cond: Condition,
    send: Sender = send_webpush,
    now: datetime | None = None,
) -> Alert:
    now = now or now_kst()
    if not is_valid(sub):
        raise AlertError("이 브라우저의 알림 구독 정보가 올바르지 않습니다")
    cond = validate(cond, now.date())
    hashed = keyed_hash(sub.endpoint)

    same_device = select(Alert).where(Alert.endpoint_hash == hashed)
    duplicate = same_device.where(
        Alert.date_from == cond.date_from,
        Alert.date_to == cond.date_to,
        Alert.facilities == ",".join(cond.facilities),
        Alert.day_type == cond.day_type,
        _eq(Alert.time_from, cond.time_from),
        _eq(Alert.time_to, cond.time_to),
    )
    if session.scalar(duplicate):
        raise AlertError("이미 같은 조건의 알림이 등록되어 있습니다")
    if session.scalar(select(func.count()).select_from(same_device.subquery())) >= MAX_ALERTS_PER_DEVICE:
        raise AlertError(f"기기 하나에 알림은 {MAX_ALERTS_PER_DEVICE}개까지 등록할 수 있습니다")
    if session.scalar(select(func.count()).select_from(Alert)) >= MAX_ALERTS_TOTAL:
        raise AlertError("등록된 알림이 너무 많아 잠시 새 알림을 받을 수 없습니다")

    # 등록 확인 알림이 실제로 가야 저장한다. 구독이 동작하는지 바로 알 수 있다.
    token = secrets.token_urlsafe(16)
    try:
        send(sub, Notice("🎾 알림 등록", f"{cond.label()}\n빈 코트가 생기면 이 기기로 알려 드립니다.", token=token))
    except NotifyError as e:
        raise AlertError(f"이 기기로 알림을 보내지 못했습니다: {e}") from e

    alert = Alert(
        token=token,
        subscription_enc=encrypt(sub.to_json()),
        endpoint_hash=hashed,
        date_from=cond.date_from,
        date_to=cond.date_to,
        facilities=",".join(cond.facilities),
        day_type=cond.day_type,
        time_from=cond.time_from,
        time_to=cond.time_to,
        created_at=now.replace(tzinfo=None),
    )
    session.add(alert)
    session.commit()
    # 다음 수집(최대 5분 뒤)까지 기다리지 않고, 이미 수집해 둔 데이터로 바로 한 번 확인한다.
    # 스케줄러가 확인 중이면 잠깐 기다리고, 그래도 안 되면 다음 수집에 맡긴다.
    if check_lock.acquire(timeout=10):
        try:
            check_alert(session, alert, send, now)
            session.commit()
        finally:
            check_lock.release()
    return alert


def slot_key(slot: dict) -> str:
    return f"{slot['date']}/{slot['court_id']}/{slot['begin']}"


def matching_slots(session: Session, alert: Alert, now: datetime) -> list[dict]:
    cond = Condition.of(alert)
    days = query_availability(session, cond.date_from, cond.date_to, cond.facilities or None,
                              day_type=cond.day_type, now=now)["days"]
    return [{**s, "date": d["date"]} for d in days for s in d["slots"] if cond.matches_time(s["begin"])]


def make_notice(slots: list[dict], token: str, reminder: bool = False) -> Notice:
    lines = [f"{day_label(date.fromisoformat(s['date']))} {s['begin']}–{s['end']} {s['facility']} {s['court_no']}번"
             for s in slots[:MAX_LINES]]
    if len(slots) > MAX_LINES:
        lines.append(f"외 {len(slots) - MAX_LINES}건")
    # 한 자리면 그 코트의 공식 예약 페이지로, 여러 자리면 우리 사이트 목록으로 연다.
    url = slots[0]["reserve_url"] if len(slots) == 1 else "/"
    title = f"🎾 아직 비어 있는 코트 {len(slots)}건" if reminder else f"🎾 빈 코트 {len(slots)}건"
    # 토큰은 알림의 '이 알림 끄기' 버튼이 삭제 API를 부를 때 쓴다. 이미 이 브라우저가 가진 값이다.
    return Notice(title, "\n".join(lines), url, token)


def check_alert(session: Session, alert: Alert, send: Sender, now: datetime) -> str | None:
    """알림 하나를 확인한다. 결과는 sent / failed / removed / None(보낼 것 없음). 커밋은 호출하는 쪽에서 한다.

    새로 빈 자리는 바로 알린다. 계속 비어 있는 자리는 마지막 발송 뒤 renotify_min이 지나면 다시 알린다.
    """
    slots = matching_slots(session, alert, now)
    notified = set(alert.notified.split(",")) if alert.notified else set()
    new = [s for s in slots if slot_key(s) not in notified]
    now_naive = now.replace(tzinfo=None)
    remind_due = (alert.last_notified_at is None
                  or now_naive - alert.last_notified_at >= timedelta(minutes=settings.renotify_min))
    to_send = new or (slots if remind_due else [])
    result = None
    if to_send:
        try:
            send(Subscription.from_json(decrypt(alert.subscription_enc)),
                 make_notice(to_send, alert.token, reminder=not new))
        except (SubscriptionGone, InvalidToken) as e:
            # 구독이 만료됐거나(알림 끔·사이트 데이터 삭제), 암호화 키가 바뀌어 복원할 수 없으면 다시 보내도 소용없다.
            log.info("알림 삭제 id=%s: %r", alert.id, e)
            session.delete(alert)
            return "removed"
        except NotifyError as e:
            # 기록을 바꾸지 않으므로 다음 수집 때 다시 보낸다.
            log.warning("알림 전송 실패 id=%s: %s", alert.id, e)
            return "failed"
        alert.last_notified_at = now_naive
        result = "sent"
    # 지금 비어 있는 슬롯만 기억한다. 예약됐다가 다시 비면 또 알린다.
    alert.notified = ",".join(sorted(slot_key(s) for s in slots))
    return result


def check_alerts(session: Session, send: Sender = send_webpush, now: datetime | None = None) -> dict:
    """수집 후 호출한다. 알림마다 새로 빈 슬롯이 있으면 한 번에 묶어 보낸다."""
    with check_lock:
        now = now or now_kst()
        # 기간이 지난 알림은 수신처(푸시 구독)를 더 갖고 있을 이유가 없으므로 지운다.
        removed = session.execute(delete(Alert).where(Alert.date_to < now.date())).rowcount
        counts = {"sent": 0, "failed": 0, "removed": removed}
        for alert in session.scalars(select(Alert).order_by(Alert.id)).all():
            result = check_alert(session, alert, send, now)
            if result:
                counts[result] += 1
        session.commit()
    return counts


def alert_targets(session: Session, months: list[tuple[int, int]], today: date) -> set[tuple[int, int, int]]:
    """알림이 걸린 (court_id, year, month). 수집할 때 이것부터 가져와 알림을 빨리 보낸다."""
    targets = set()
    for alert in session.scalars(select(Alert).where(Alert.date_to >= today)).all():
        cond = Condition.of(alert)
        courts = [c.id for c in COURTS if not cond.facilities or c.facility in cond.facilities]
        for year, month in months:
            first = date(year, month, 1)
            last = date(*add_month(year, month), 1) - timedelta(days=1)
            if cond.date_from <= last and cond.date_to >= first:
                targets.update((court, year, month) for court in courts)
    return targets
