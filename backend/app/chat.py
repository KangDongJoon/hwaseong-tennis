"""챗봇: 문장 → 조회 조건 → 빈 코트.

1) 규칙 해석기로 먼저 해석한다(즉시, 대부분의 문장).
2) 알아듣지 못했거나 규칙으로 다루지 않는 날짜 표현이 있으면 LLM에 넘긴다.
3) 어느 쪽 결과든 알림 등록과 같은 검증(alerts.validate)을 거친 뒤에만 조회한다.
"""

import logging
import re
from collections.abc import Callable
from dataclasses import asdict
from datetime import date, datetime, timedelta

from sqlalchemy.orm import Session

from app.alerts import AlertError, Condition, day_label, validate
from app.availability import is_weekend_or_holiday, query_availability
from app.chat_rules import ChatError, Parsed, parse_rule
from app.config import now_kst, settings
from app.llm import LLMError
from app.schedule import is_date_open, open_time_for

log = logging.getLogger(__name__)

DEFAULT_DAYS = 7  # 날짜를 말하지 않으면 오늘부터 일주일
MAX_SLOTS = 30
EXAMPLES = ["이번 주말 저녁 왕배산", "내일 7시 이후", "11월 15일 여울공원", "다음 주 평일 저녁 중동"]
HELP = "날짜·장소·시간을 알아듣지 못했어요. 이렇게 물어봐 주세요."
TIME_RE = re.compile(r"^([01]\d|2[0-3]):00$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

Llm = Callable[[str, date], dict]


def from_llm(out: dict) -> Parsed | None:
    """LLM 답을 Parsed로 옮긴다. 형식이 틀린 값은 버리고, 하나라도 틀리면 None."""
    if out.get("understood") is not True:
        return None
    p = Parsed(matched=True)
    df, dt = out.get("date_from") or "", out.get("date_to") or ""
    if df or dt:
        if not (DATE_RE.match(df) and DATE_RE.match(dt or df)):
            return None
        try:
            p.ranges.append((date.fromisoformat(df), date.fromisoformat(dt or df)))
        except ValueError:  # 2026-11-31 같은 없는 날짜
            return None
    facilities = out.get("facilities") or []
    if not isinstance(facilities, list) or not all(isinstance(f, str) for f in facilities):
        return None
    p.facilities = facilities
    p.day_type = out.get("day_type") or "all"
    for key in ("time_from", "time_to"):
        value = out.get(key) or None
        if value is not None and not (isinstance(value, str) and TIME_RE.match(value)):
            return None
        setattr(p, key, value)
    return p


def to_condition(p: Parsed, today: date) -> Condition:
    start = p.date_from or today
    end = p.date_to or start + timedelta(days=DEFAULT_DAYS - 1)
    return validate(Condition(start, end, p.facilities, p.day_type, p.time_from, p.time_to), today)


def interpret(message: str, today: date, llm: Llm | None) -> tuple[Condition | None, str | None, list[str]]:
    """(조건, 해석한 쪽 'rule'/'llm', 안내 문구). 알아듣지 못하면 조건이 None. 쓸 수 없는 조건이면 ChatError."""
    parsed = parse_rule(message, today)
    if parsed.matched and not parsed.unsupported:
        try:
            return to_condition(parsed, today), "rule", parsed.notes
        except AlertError as e:
            raise ChatError(str(e)) from e
    if llm is None:
        return None, None, []
    try:
        llm_parsed = from_llm(llm(message, today))
    except LLMError as e:
        log.warning("llm 실패: %s", e)
        return None, None, []
    if llm_parsed is None:
        log.info("llm 답이 형식에 맞지 않거나 조회 문장이 아님")
        return None, None, []
    try:
        return to_condition(llm_parsed, today), "llm", ["자유 문장이라 AI로 해석했어요. 조건이 맞는지 확인해 주세요."]
    except AlertError:
        # LLM이 범위 밖 날짜나 없는 시설을 만들어 냈다. 사용자 잘못이 아니므로 그대로 보여주지 않는다.
        log.info("llm 답이 검증을 통과하지 못함")
        return None, None, []


def unopened_note(cond: Condition, now: datetime) -> str | None:
    d = cond.date_from
    while d <= cond.date_to:
        if not is_date_open(d, now):
            opens = open_time_for(d.year, d.month)
            return f"{d.month}월 예약은 {day_label(opens.date())} {opens:%H:%M}에 열려요."
        d += timedelta(days=1)
    return None


def weekday_rule_note(cond: Condition) -> str | None:
    """평일은 저녁 슬롯만 보여주므로, 평일 낮을 찾으면 결과가 비는 이유를 알려 준다."""
    if not cond.time_to or cond.time_to >= settings.weekday_min_begin or cond.day_type == "weekend":
        return None
    d = cond.date_from
    while d <= cond.date_to:
        if not is_weekend_or_holiday(d):
            return f"평일은 {settings.weekday_min_begin} 이후 슬롯만 보여 드려요."
        d += timedelta(days=1)
    return None


def answer(session: Session, message: str, llm: Llm | None, now: datetime | None = None) -> dict:
    now = now or now_kst()
    today = now.date()
    try:
        cond, source, notes = interpret(message, today, llm)
    except ChatError as e:
        return {"understood": True, "reply": str(e), "condition": None, "slots": [], "total": 0,
                "notes": [], "examples": [], "source": None}
    if cond is None:
        return {"understood": False, "reply": HELP, "condition": None, "slots": [], "total": 0,
                "notes": [], "examples": EXAMPLES, "source": None}

    days = query_availability(session, cond.date_from, cond.date_to, cond.facilities or None,
                              day_type=cond.day_type, now=now)["days"]
    slots = [
        {**s, "date": d["date"], "weekday": d["weekday"]}
        for d in days
        for s in d["slots"]
        if cond.matches_time(s["begin"])
    ]
    notes = [*notes, *(n for n in (unopened_note(cond, now), weekday_rule_note(cond)) if n)]
    label = cond.label()
    if slots:
        reply = f"{label} 조건으로 빈 코트 {len(slots)}건을 찾았어요."
    else:
        reply = f"{label} 조건에는 지금 빈 코트가 없어요. 알림을 걸어 두면 자리가 생길 때 알려 드려요."
    condition = {k: (v.isoformat() if isinstance(v, date) else v) for k, v in asdict(cond).items()}
    return {
        "understood": True,
        "reply": reply,
        "condition": {**condition, "label": label},
        "slots": slots[:MAX_SLOTS],
        "total": len(slots),
        "notes": notes,
        "examples": [],
        "source": source,
    }
