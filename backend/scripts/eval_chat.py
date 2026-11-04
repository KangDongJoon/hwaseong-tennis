"""챗봇 해석 정확도 평가: 같은 문장을 규칙 해석기와 LLM에 각각 넣고 기대 조건과 비교한다.

오늘은 2026-11-04(수)로 고정한다. LLM은 OLLAMA_URL이 있을 때만 평가한다.
    cd backend && OLLAMA_URL=http://127.0.0.1:11434 .venv/bin/python -m scripts.eval_chat
"""

import json
import time
from datetime import date
from pathlib import Path

from app.alerts import AlertError
from app.chat import from_llm, to_condition
from app.chat_rules import ChatError, parse_rule
from app.config import settings
from app.llm import LLMError, ask_llm

TODAY = date(2026, 11, 4)
CASES = json.loads((Path(__file__).parent / "chat_eval_cases.json").read_text(encoding="utf-8"))


def as_tuple(cond) -> list:
    return [cond.date_from.isoformat(), cond.date_to.isoformat(), cond.facilities, cond.day_type,
            cond.time_from, cond.time_to]


def by_rule(message: str):
    p = parse_rule(message, TODAY)
    if not p.matched or p.unsupported:
        return None
    return as_tuple(to_condition(p, TODAY))


def by_llm(message: str):
    p = from_llm(ask_llm(message, TODAY))
    return as_tuple(to_condition(p, TODAY)) if p else None


def run(name: str, fn) -> None:
    ok, unknown, times = 0, 0, []
    print(f"\n== {name} ==")
    for case in CASES:
        started = time.monotonic()
        try:
            got = fn(case["message"])
        except (ChatError, AlertError, LLMError) as e:
            got = f"오류: {e}"
        times.append(time.monotonic() - started)
        if got is None:
            unknown += 1
            mark = "모름"
        elif got == case["expect"]:
            ok += 1
            mark = "정답"
        else:
            mark = "오답"  # 틀린 답을 낸 것. '모름'보다 나쁘다.
        print(f"[{mark}] {case['message']}" + ("" if mark == "정답" else f"\n       기대 {case['expect']}\n       결과 {got}"))
    n = len(CASES)
    print(f"정답 {ok}/{n}, 모름 {unknown}, 오답 {n - ok - unknown} · 평균 {sum(times) / n:.2f}초, 최대 {max(times):.2f}초")


if __name__ == "__main__":
    run("규칙", by_rule)
    if settings.llm_url:
        run(f"LLM ({settings.llm_model})", by_llm)
    else:
        print("\nOLLAMA_URL이 없어 LLM 평가는 건너뜁니다.")
