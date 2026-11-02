"""방문자 수 집계. 개인정보를 남기지 않고 '하루 단위 고유 방문자'를 센다.

- 원래 IP는 저장하지 않는다. IP + User-Agent를 그날의 무작위 salt와 섞은 해시만 저장한다.
- salt는 날짜가 바뀌면 새로 만들고 이전 것은 버린다. 그래서 같은 사람이라도 날짜를 넘어 이어 붙일 수 없다.
- salt는 메모리에만 있어서, 서버가 재시작한 날에는 같은 사람을 한 번 더 셀 수 있다(조금 많게 센다).
"""

import hashlib
import re
import secrets
import threading
from datetime import date, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.orm import Session

from app.config import now_kst
from app.models import Visit

# 화면을 연 사람만 센다. 자바스크립트를 실행하는 미리보기 봇이 가끔 있어 이름으로 거른다.
BOT_RE = re.compile(r"bot|crawl|spider|slurp|preview|headless", re.IGNORECASE)

_salt_lock = threading.Lock()
_salt: tuple[date, bytes] | None = None


def daily_salt(today: date) -> bytes:
    global _salt
    with _salt_lock:
        if _salt is None or _salt[0] != today:
            _salt = (today, secrets.token_bytes(16))
        return _salt[1]


def visitor_hash(ip: str, user_agent: str, today: date) -> str:
    return hashlib.sha256(daily_salt(today) + f"{ip}|{user_agent}".encode()).hexdigest()


def is_bot(user_agent: str) -> bool:
    return not user_agent or bool(BOT_RE.search(user_agent))


def record_visit(session: Session, ip: str, user_agent: str, now: datetime | None = None) -> None:
    """같은 날 같은 방문자는 한 행으로 두고 조회수(views)만 올린다."""
    if is_bot(user_agent):
        return
    today = (now or now_kst()).date()
    stmt = insert(Visit).values(date=today, visitor_hash=visitor_hash(ip, user_agent, today), views=1)
    session.execute(stmt.on_conflict_do_update(index_elements=["date", "visitor_hash"],
                                               set_={"views": Visit.views + 1}))
    session.commit()


def summary(session: Session, today: date) -> dict:
    """화면 하단에 보여 줄 오늘·누적 방문자. 누적은 날마다 센 고유 방문자의 합이다."""
    return {
        "today": session.scalar(select(func.count()).where(Visit.date == today)),
        "total": session.scalar(select(func.count()).select_from(Visit)),
    }


def daily_stats(session: Session, today: date, days: int) -> list[dict]:
    """최근 days일의 날짜별 방문자·조회수. 방문이 없던 날도 0으로 채운다. 최신 날짜가 먼저."""
    start = today - timedelta(days=days - 1)
    rows = session.execute(
        select(Visit.date, func.count(), func.sum(Visit.views)).where(Visit.date >= start).group_by(Visit.date)
    ).all()
    by_date = {d: (visitors, views) for d, visitors, views in rows}
    return [
        {"date": d.isoformat(), "visitors": by_date.get(d, (0, 0))[0], "views": by_date.get(d, (0, 0))[1]}
        for d in (today - timedelta(days=i) for i in range(days))
    ]
