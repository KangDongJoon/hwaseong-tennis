"""규칙 해석기가 알아듣지 못한 문장을 같은 서버의 LLM(Ollama)으로 조회 조건으로 바꾼다.

LLM은 오늘이 며칠인지 모르고 날짜 계산도 자주 틀린다. 그래서 코드가 만든 달력을 프롬프트에 넣고, 답은 정해진
JSON 형식으로만 받는다. 받은 값은 믿지 않고 호출하는 쪽에서 다시 검증한다.
입력 문장은 서버 밖으로 나가지 않는다(Ollama는 127.0.0.1에서만 받는다).
"""

import json
import logging
import threading
import time
from collections.abc import Callable
from datetime import date, timedelta

import httpx

from app.availability import WEEKDAYS_KO
from app.config import settings
from app.courts import FACILITIES

log = logging.getLogger(__name__)

CALENDAR_DAYS = 35

SCHEMA = {
    "type": "object",
    "properties": {
        "understood": {"type": "boolean"},
        "date_from": {"type": "string"},
        "date_to": {"type": "string"},
        "facilities": {"type": "array", "items": {"type": "string", "enum": FACILITIES}},
        "day_type": {"type": "string", "enum": ["all", "weekday", "weekend"]},
        "time_from": {"type": "string"},
        "time_to": {"type": "string"},
    },
    "required": ["understood", "date_from", "date_to", "facilities", "day_type", "time_from", "time_to"],
}

# CPU로만 돌아서 동시에 여러 개를 처리하면 모두 느려진다. 한 번에 하나만 보낸다.
_busy = threading.Semaphore(1)

Post = Callable[..., httpx.Response]


class LLMError(Exception):
    """LLM을 쓸 수 없거나 답이 형식에 맞지 않는다."""


def build_prompt(today: date) -> str:
    days = [today + timedelta(days=i) for i in range(CALENDAR_DAYS)]
    calendar = " ".join(f"{d.isoformat()}({WEEKDAYS_KO[d.weekday()]})" for d in days)
    return f"""너는 테니스 코트 조회 문장을 JSON 조건으로 바꾸는 변환기다. 설명 없이 JSON만 답한다.
오늘: {today.isoformat()}({WEEKDAYS_KO[today.weekday()]})
달력(이 중에서 고른다): {calendar}
시설: {", ".join(FACILITIES)}
규칙:
- date_from, date_to: 달력에 있는 YYYY-MM-DD. 하루면 둘을 같게 쓴다. 날짜를 말하지 않았으면 빈 문자열.
- 한 주는 월요일에 시작한다. "다음 주"는 다음 월요일부터 일요일까지, "주말"은 토요일과 일요일이다.
- facilities: 말한 시설만. 말하지 않았거나 전체면 빈 배열.
- day_type: 평일만이면 weekday, 주말·공휴일만이면 weekend, 아니면 all.
- time_from, time_to: 코트 사용을 시작할 시각의 범위, 24시간 HH:00. 없으면 빈 문자열. 저녁은 time_from 18:00.
- 테니스 코트 조회와 관계없는 문장이면 understood를 false로 한다."""


def ask_llm(message: str, today: date, post: Post = httpx.post) -> dict:
    """LLM이 만든 조건(dict)을 돌려준다. 값은 검증하지 않았다."""
    if not settings.llm_url:
        raise LLMError("LLM이 설정되지 않았습니다")
    if not _busy.acquire(timeout=settings.llm_timeout_sec):
        raise LLMError("LLM이 다른 요청을 처리 중입니다")
    started = time.monotonic()
    try:
        res = post(
            f"{settings.llm_url}/api/chat",
            json={
                "model": settings.llm_model,
                "messages": [
                    {"role": "system", "content": build_prompt(today)},
                    {"role": "user", "content": message},
                ],
                "format": SCHEMA,
                "stream": False,
                "options": {"temperature": 0},
                "keep_alive": "24h",  # 매번 모델을 다시 올리면 4초 넘게 더 걸린다.
            },
            timeout=settings.llm_timeout_sec,
        )
        res.raise_for_status()
        content = res.json()["message"]["content"]
        out = json.loads(content)
        if not isinstance(out, dict):
            raise LLMError("JSON 객체가 아닙니다")
        return out
    except (httpx.HTTPError, KeyError, TypeError, ValueError) as e:
        raise LLMError(f"{type(e).__name__}: {e}") from e
    finally:
        _busy.release()
        # 입력 문장은 기록하지 않는다. 개인정보가 들어 있을 수 있다.
        log.info("llm %.1fs", time.monotonic() - started)
