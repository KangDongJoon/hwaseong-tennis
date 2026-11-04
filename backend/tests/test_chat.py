from dataclasses import replace
from datetime import date, datetime

import httpx
import pytest
from fastapi.testclient import TestClient

from app import llm as llm_mod
from app.api import get_llm, get_session
from app.chat import answer, interpret
from app.chat_rules import ChatError, parse_rule
from app.config import KST
from app.llm import LLMError, ask_llm, build_prompt
from app.main import app
from app.models import Slot

WED = date(2026, 11, 4)  # 수요일


def cond_of(message, today=WED, llm=None):
    cond, source, _ = interpret(message, today, llm)
    return cond, source


# ── 날짜: 오늘을 기준으로 코드가 계산한다 ─────────────────────────────

@pytest.mark.parametrize("message, today, expected", [
    ("오늘", WED, ("2026-11-04", "2026-11-04")),
    ("내일", WED, ("2026-11-05", "2026-11-05")),
    ("모레", WED, ("2026-11-06", "2026-11-06")),
    ("내일모레", WED, ("2026-11-06", "2026-11-06")),
    # 이번 주말: 수요일 → 토·일, 토요일 → 오늘·내일, 일요일 → 오늘 하루
    ("이번 주말", WED, ("2026-11-07", "2026-11-08")),
    ("이번주말", date(2026, 11, 7), ("2026-11-07", "2026-11-08")),
    ("이번 주말", date(2026, 11, 8), ("2026-11-08", "2026-11-08")),
    ("주말", WED, ("2026-11-07", "2026-11-08")),
    ("다음 주말", WED, ("2026-11-14", "2026-11-15")),
    ("담주말", date(2026, 11, 8), ("2026-11-14", "2026-11-15")),
    # 요일: 가장 가까운 그 요일(오늘 포함), 다음 주는 다음 월요일부터
    ("토요일", WED, ("2026-11-07", "2026-11-07")),
    ("수요일", WED, ("2026-11-04", "2026-11-04")),
    ("화요일", WED, ("2026-11-10", "2026-11-10")),
    ("다음 주 토요일", WED, ("2026-11-14", "2026-11-14")),
    ("다음 주 월욜", date(2026, 11, 8), ("2026-11-09", "2026-11-09")),
    ("이번 주", WED, ("2026-11-04", "2026-11-08")),
    ("다음 주", WED, ("2026-11-09", "2026-11-15")),
    # 달 경계
    ("이번 달", WED, ("2026-11-04", "2026-11-30")),
    ("다음 달", WED, ("2026-12-01", "2026-12-31")),
    ("12월", WED, ("2026-12-01", "2026-12-31")),
    ("다음 주", date(2026, 11, 26), ("2026-11-30", "2026-12-06")),
    # 날짜 직접 입력
    ("11월 15일", WED, ("2026-11-15", "2026-11-15")),
    ("11/15", WED, ("2026-11-15", "2026-11-15")),
    ("11.15", WED, ("2026-11-15", "2026-11-15")),
    ("15일", WED, ("2026-11-15", "2026-11-15")),
    ("3일", WED, ("2026-12-03", "2026-12-03")),  # 이미 지난 날이면 다음 달
    ("11/8~11/10", WED, ("2026-11-08", "2026-11-10")),
    ("8~10일", WED, ("2026-11-08", "2026-11-10")),
    ("11월 28일부터 12월 2일까지", WED, ("2026-11-28", "2026-12-02")),
    # 연도 경계: 12월에 "1월 3일"은 내년
    ("1월 3일", date(2026, 12, 28), ("2027-01-03", "2027-01-03")),
    ("30일~2일", date(2026, 12, 28), ("2026-12-30", "2027-01-02")),
    # 날짜를 말하지 않으면 오늘부터 일주일
    ("왕배산", WED, ("2026-11-04", "2026-11-10")),
])
def test_dates(message, today, expected):
    cond, source = cond_of(message, today)
    assert (cond.date_from.isoformat(), cond.date_to.isoformat()) == expected
    assert source == "rule"


@pytest.mark.parametrize("message, error", [
    ("11/31", "11월 31일은 없는 날짜예요"),
    ("2월 30일", "2월 30일은 없는 날짜예요"),
    ("11/2", "이미 지난 날짜"),
    ("13월", "13월은 없는 달이에요"),
    ("이번 주 월요일", "이미 지났어요"),
    ("2월 1일", "62일 안의 날짜만"),  # 조회·알림 가능 범위 밖
])
def test_bad_dates(message, error):
    with pytest.raises(ChatError, match=error):
        interpret(message, WED, None)


# ── 시간: 슬롯은 06:00~20:00에 2시간 단위로 시작한다 ──────────────────

@pytest.mark.parametrize("message, expected", [
    ("저녁", ("18:00", None)),
    ("오전", ("06:00", "11:00")),
    ("밤", ("20:00", None)),
    ("7시 이후", ("19:00", None)),          # 오전·오후가 없으면 오후
    ("오전 7시 이후", ("07:00", None)),
    ("19:00부터", ("19:00", None)),
    ("9시 전", (None, "20:00")),            # 9시 전에 시작
    ("10시까지", (None, "21:00")),          # 끝 시각이면 밤 10시
    ("7시", ("18:00", "19:00")),            # 19시에 치고 있을 슬롯 = 18:00 시작
    ("10시", ("09:00", "10:00")),           # 밤 10시 시작은 없으므로 오전
    ("18시~22시", ("18:00", "21:00")),
    ("10시~2시", ("10:00", "13:00")),       # 오전 10시~오후 2시
    ("저녁 8시", ("19:00", "20:00")),
    ("퇴근 후", ("18:00", None)),
    ("퇴근하고 7시", ("18:00", "19:00")),
])
def test_times(message, expected):
    cond, _ = cond_of(message)
    assert (cond.time_from, cond.time_to) == expected


@pytest.mark.parametrize("message", ["새벽 3시", "오전 5시 전", "9시~7시"])
def test_bad_times(message):
    with pytest.raises(ChatError):
        interpret(message, WED, None)


def test_ambiguous_hour_is_explained():
    _, _, notes = interpret("7시 이후", WED, None)
    assert "오후 7시로 봤어요" in notes[0]


# ── 시설·요일 구분 ─────────────────────────────────────────────────

@pytest.mark.parametrize("message, facilities", [
    ("왕배산", ["왕배산"]),
    ("왕배", ["왕배산"]),
    ("금반저류지", ["금반저류지"]),   # "저류지"로 한 번 더 잡히지 않는다
    ("저류지", ["금반저류지"]),
    ("여울이나 중동", ["중동", "여울공원"]),  # 순서는 시설 목록 순
    ("전체 시설 내일", []),
    ("내일", []),
])
def test_facilities(message, facilities):
    cond, _ = cond_of(message)
    assert cond.facilities == facilities


@pytest.mark.parametrize("message, day_type", [
    ("다음 주 평일 저녁", "weekday"),
    ("12월 주말", "weekend"),
    ("이번 주말", "all"),  # 날짜가 이미 주말이다
])
def test_day_type(message, day_type):
    cond, _ = cond_of(message)
    assert cond.day_type == day_type


def test_numbers_that_are_not_dates():
    # 코트 번호, 인원, 시각은 날짜로 읽지 않는다.
    cond, _ = cond_of("왕배산 2번 4명 7시")
    assert (cond.date_from, cond.date_to) == (WED, date(2026, 11, 10))


def test_combined_sentence():
    cond, _ = cond_of("이번 주말 저녁 왕배산")
    assert cond.label() == "11/7(토)~11/8(일) · 왕배산 · 18:00~ 시작"


# ── LLM 보조: 규칙이 못 알아들은 문장만 넘기고, 답은 검증한다 ─────────

def fake_llm(out=None, error=None):
    calls = []

    def llm(message, today):
        calls.append(message)
        if error:
            raise error
        return out

    llm.calls = calls
    return llm


GOOD = {"understood": True, "date_from": "2026-11-21", "date_to": "2026-11-21", "facilities": ["왕배산"],
        "day_type": "all", "time_from": "18:00", "time_to": ""}


def test_rule_sentence_does_not_call_llm():
    llm = fake_llm(GOOD)
    _, source = cond_of("이번 주말 왕배산", llm=llm)
    assert source == "rule" and llm.calls == []


@pytest.mark.parametrize("message", ["다다음주 토요일 왕배산", "3일 뒤", "보름 뒤 쯤 저녁에 칠 데",
                                     "11월 마지막 주말", "다음 달 초 평일", "글피"])
def test_unsupported_or_unknown_goes_to_llm(message):
    llm = fake_llm(GOOD)
    cond, source = cond_of(message, llm=llm)
    assert source == "llm" and llm.calls == [message]
    assert cond.label() == "11/21(토) · 왕배산 · 18:00~ 시작"


def test_unsupported_is_not_guessed_by_rules():
    # "다다음주 토요일"을 규칙으로 읽으면 이번 토요일이 된다. LLM이 없으면 모른다고 답한다.
    assert cond_of("다다음주 토요일") == (None, None)


@pytest.mark.parametrize("out", [
    {**GOOD, "understood": False},
    {**GOOD, "date_from": "2026-11-31", "date_to": "2026-11-31"},  # 없는 날짜
    {**GOOD, "date_from": "11월 21일"},                            # 형식 틀림
    {**GOOD, "date_from": "2026-10-01", "date_to": "2026-10-01"},  # 지난 날짜
    {**GOOD, "date_from": "2027-03-01", "date_to": "2027-03-01"},  # 범위 밖
    {**GOOD, "facilities": ["없는공원"]},
    {**GOOD, "facilities": "왕배산"},
    {**GOOD, "time_from": "7시"},
    {**GOOD, "time_from": "18:30"},
    {**GOOD, "day_type": "holiday"},
])
def test_invalid_llm_output_is_rejected(out):
    assert cond_of("다다음주 토요일", llm=fake_llm(out)) == (None, None)


def test_llm_failure_is_not_understood():
    assert cond_of("다다음주 토요일", llm=fake_llm(error=LLMError("timeout"))) == (None, None)


def test_prompt_has_calendar_from_today():
    prompt = build_prompt(WED)
    assert "오늘: 2026-11-04(수)" in prompt
    assert "2026-11-07(토)" in prompt and "2026-12-08(화)" in prompt  # 35일치


def test_ask_llm_parses_ollama_response(monkeypatch):
    monkeypatch.setattr(llm_mod, "settings", replace(llm_mod.settings, llm_url="http://127.0.0.1:11434"))
    sent = {}

    def post(url, json, timeout):
        sent.update(url=url, body=json)
        return httpx.Response(200, json={"message": {"content": '{"understood": true}'}},
                              request=httpx.Request("POST", url))

    assert ask_llm("다다음주", WED, post=post) == {"understood": True}
    assert sent["url"] == "http://127.0.0.1:11434/api/chat"
    assert sent["body"]["format"]["properties"]["facilities"]["items"]["enum"][0] == "돌모루"
    assert sent["body"]["options"]["temperature"] == 0


@pytest.mark.parametrize("response", [
    httpx.Response(500, text="error"),
    httpx.Response(200, json={"message": {"content": "토요일 왕배산입니다"}}),  # JSON이 아님
    httpx.Response(200, json={"message": {"content": "[1, 2]"}}),
    httpx.Response(200, json={"error": "model not found"}),
])
def test_ask_llm_bad_responses(monkeypatch, response):
    monkeypatch.setattr(llm_mod, "settings", replace(llm_mod.settings, llm_url="http://127.0.0.1:11434"))
    response.request = httpx.Request("POST", "http://127.0.0.1:11434/api/chat")
    with pytest.raises(LLMError):
        ask_llm("다다음주", WED, post=lambda *a, **k: response)


def test_ask_llm_timeout(monkeypatch):
    monkeypatch.setattr(llm_mod, "settings", replace(llm_mod.settings, llm_url="http://127.0.0.1:11434"))

    def post(*a, **k):
        raise httpx.ReadTimeout("timeout")

    with pytest.raises(LLMError):
        ask_llm("다다음주", WED, post=post)
    assert llm_mod._busy.acquire(blocking=False)  # 실패해도 잠금을 풀었다
    llm_mod._busy.release()


# ── 조회 결과 ──────────────────────────────────────────────────────

NOW = datetime(2026, 11, 4, 12, 0, tzinfo=KST)


def add_slot(session, d, begin, court_id=231, status="available"):
    end = f"{int(begin[:2]) + 2:02d}:00"
    session.add(Slot(court_id=court_id, date=d, begin=begin, end=end, status=status, fetched_at=datetime(2026, 11, 4)))
    session.commit()


def test_answer_finds_matching_slots(session):
    add_slot(session, date(2026, 11, 7), "18:00")           # 왕배산 2번, 맞음
    add_slot(session, date(2026, 11, 7), "10:00")           # 저녁 아님
    add_slot(session, date(2026, 11, 8), "20:00", court_id=246)  # 중동
    add_slot(session, date(2026, 11, 8), "20:00", status="reserved")
    body = answer(session, "이번 주말 저녁 왕배산", None, NOW)
    assert body["understood"] and body["source"] == "rule"
    assert [(s["date"], s["begin"], s["facility"]) for s in body["slots"]] == [("2026-11-07", "18:00", "왕배산")]
    assert body["condition"] == {"date_from": "2026-11-07", "date_to": "2026-11-08", "facilities": ["왕배산"],
                                 "day_type": "all", "time_from": "18:00", "time_to": None,
                                 "label": "11/7(토)~11/8(일) · 왕배산 · 18:00~ 시작"}


def test_answer_no_slots_suggests_alert(session):
    body = answer(session, "내일 왕배산", None, NOW)
    assert body["slots"] == [] and "알림" in body["reply"]
    assert body["condition"]["date_from"] == "2026-11-05"


def test_answer_explains_unopened_month(session):
    body = answer(session, "12월 5일", None, NOW)
    assert "12월 예약은 11/27(금) 10:00에 열려요." in body["notes"]


def test_answer_explains_weekday_rule(session):
    body = answer(session, "내일 오전", None, NOW)
    assert "평일은 18:00 이후 슬롯만 보여 드려요." in body["notes"]


def test_answer_not_understood_gives_examples(session):
    body = answer(session, "안녕하세요", None, NOW)
    assert body["understood"] is False and body["examples"]


def test_answer_error_message(session):
    body = answer(session, "11/31", None, NOW)
    assert body["reply"] == "11월 31일은 없는 날짜예요" and body["condition"] is None


@pytest.fixture
def client(session):
    app.dependency_overrides[get_session] = lambda: session
    app.dependency_overrides[get_llm] = lambda: None
    yield TestClient(app)
    app.dependency_overrides.clear()


def test_chat_api(client):
    body = client.post("/api/chat", json={"message": "이번 주말 왕배산"}).json()
    assert body["understood"] is True and body["condition"]["facilities"] == ["왕배산"]


@pytest.mark.parametrize("message", ["", "가" * 201])
def test_chat_api_rejects_bad_length(client, message):
    assert client.post("/api/chat", json={"message": message}).status_code == 422


def test_chat_api_rate_limit(client):
    for _ in range(20):
        assert client.post("/api/chat", json={"message": "내일"}).status_code == 200
    assert client.post("/api/chat", json={"message": "내일"}).status_code == 429


def test_parse_rule_marks_unsupported():
    assert parse_rule("2주 후 토요일", WED).unsupported is True
