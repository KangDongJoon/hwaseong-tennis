"""챗봇 입력 문장을 조회 조건으로 바꾸는 규칙 해석기.

날짜는 언제나 오늘(today)을 기준으로 코드가 계산한다. 규칙으로 다루지 않는 표현("다다음 주", "3일 뒤" 등)이
섞여 있으면 날짜를 잘못 고르지 않도록 unsupported로 표시하고, 호출하는 쪽이 LLM에 넘긴다.
"""

import re
from dataclasses import dataclass, field
from datetime import date, timedelta

from app.schedule import add_month

WEEKDAY_IDX = {c: i for i, c in enumerate("월화수목금토일")}

# 긴 이름부터 찾고 찾은 부분은 지워서, "금반저류지"가 "저류지"로 한 번 더 잡히지 않게 한다.
FACILITY_ALIASES = {
    "금반저류지": "금반저류지",
    "여울공원": "여울공원",
    "왕배산": "왕배산",
    "돌모루": "돌모루",
    "저류지": "금반저류지",
    "금반": "금반저류지",
    "여울": "여울공원",
    "왕배": "왕배산",
    "중동": "중동",
}
ALL_FACILITY_WORDS = ("전체", "아무데나", "아무곳", "어디든", "어디나", "모든곳")

UNSUPPORTED = re.compile(r"다다음|글피|보름|초순|중순|하순|말일|월말|월초|달초|달말|주초|마지막|첫째|첫주|둘째|셋째|넷째|뒤|\d+\s*(?:일|주|달|개월)\s*후")

OPEN_HOUR, CLOSE_HOUR = 6, 22  # 코트 운영 시간. 슬롯은 06:00~20:00에 2시간 단위로 시작한다.

# 시각 없이 시간대만 말했을 때 쓰는 슬롯 시작 시각 범위 (양 끝 포함)
PERIODS = {
    "새벽": ("06:00", "06:00"),
    "아침": ("06:00", "08:00"),
    "오전": ("06:00", "11:00"),
    "점심": ("11:00", "13:00"),
    "오후": ("12:00", None),
    "저녁": ("18:00", None),
    "퇴근": ("18:00", None),
    "밤": ("20:00", None),
}
AM_WORDS = ("새벽", "아침", "오전")
PM_WORDS = ("점심", "오후", "저녁", "퇴근", "밤")

HOUR = r"(\d{1,2})(?::\d{2}|시(?:반)?)"
TIME_RANGE = re.compile(HOUR + r"(?:~|-|부터|에서)" + HOUR + r"(?:까지|사이)?")
TIME_SINGLE = re.compile(HOUR + r"(이후|부터|넘어서|넘어|이상|후|이전|전|까지|쯤|정도)?")
FROM_MODS = ("이후", "부터", "넘어서", "넘어", "이상", "후")
TO_MODS = ("이전", "전", "까지")

# 날짜 조각: "11월8일", "11/8", "11.8", "8일". 코트 번호("2번")나 인원("4명")은 날짜가 아니다.
DATE_ATOM = re.compile(r"(?:(\d{1,2})(?:월|[/.]))?(\d{1,2})(일(?!요))?(?![\d번명면개])")
RANGE_SEP = re.compile(r"(?:~|-|부터|에서)")


class ChatError(Exception):
    """입력을 해석했지만 쓸 수 없는 조건이다(없는 날짜, 운영 시간 밖 등). 메시지는 사용자에게 그대로 보여준다."""


@dataclass
class Parsed:
    ranges: list[tuple[date, date]] = field(default_factory=list)
    facilities: list[str] = field(default_factory=list)  # 비어 있으면 전체
    day_type: str = "all"
    time_from: str | None = None
    time_to: str | None = None
    notes: list[str] = field(default_factory=list)
    matched: bool = False  # 무엇이든 하나라도 알아들었는지
    unsupported: bool = False  # 규칙으로 다루지 않는 날짜 표현이 있는지

    @property
    def date_from(self) -> date | None:
        return min(r[0] for r in self.ranges) if self.ranges else None

    @property
    def date_to(self) -> date | None:
        return max(r[1] for r in self.ranges) if self.ranges else None


def _cut(text: str, m: re.Match) -> str:
    # 지운 자리에 구분자를 넣어 앞뒤 글자가 이어 붙어 새 표현이 되지 않게 한다.
    return text[: m.start()] + "|" + text[m.end():]


def _hhmm(hour: int) -> str:
    return f"{hour:02d}:00"


def _to_24h(hour: int, ampm: str | None, p: Parsed, until: bool = False) -> int:
    """until: "10시까지"처럼 끝 시각이다. 밤 10시(코트가 닫는 시각)까지가 자연스럽다."""
    if ampm == "am":
        h = hour
    elif ampm == "pm":
        h = hour + 12 if hour < 12 else hour
    elif hour in (10, 11) and not until:
        # 밤 10·11시에 시작하는 코트는 없으므로 오전으로 본다.
        h = hour
        p.notes.append(f"{hour}시는 오전 {hour}시로 봤어요. 밤이면 '밤 {hour}시'처럼 적어 주세요.")
    elif 1 <= hour <= 11:
        # 오전·오후를 말하지 않으면 오후로 본다. 평일은 저녁 슬롯만 보여주고, 저녁에 찾는 사람이 많다.
        h = hour + 12
        if hour >= OPEN_HOUR:
            p.notes.append(f"{hour}시는 오후 {hour}시로 봤어요. 오전이면 '오전 {hour}시'처럼 적어 주세요.")
    else:
        h = hour
    if not OPEN_HOUR <= h <= CLOSE_HOUR:
        raise ChatError(f"코트는 {OPEN_HOUR:02d}시~{CLOSE_HOUR}시에 운영해요")
    return h


def _parse_time(text: str, p: Parsed) -> str:
    ampm = "am" if any(w in text for w in AM_WORDS) else "pm" if any(w in text for w in PM_WORDS) else None

    if m := TIME_RANGE.search(text):
        a = _to_24h(int(m[1]), ampm, p)
        b = _to_24h(int(m[2]), ampm, p, until=True)
        if b <= a and b + 12 <= CLOSE_HOUR:  # "10시~2시"는 오전 10시~오후 2시
            b += 12
        if b <= a:
            raise ChatError("시간 범위가 올바르지 않아요. 예: 18시~22시")
        # "18시~22시"는 그 사이에 시작하는 슬롯이다(22시 시작은 없으므로 21시까지).
        p.time_from, p.time_to = _hhmm(a), _hhmm(b - 1)
        p.matched = True
        text = _cut(text, m)
    elif m := TIME_SINGLE.search(text):
        mod = m[2] or ""
        h = _to_24h(int(m[1]), ampm, p, until=mod in TO_MODS)
        if mod in FROM_MODS:
            p.time_from = _hhmm(h)
        elif mod in TO_MODS:
            # "9시 전/까지"는 그 전에 시작하는 슬롯이다.
            if h - 1 < OPEN_HOUR:
                raise ChatError(f"그 시간 전에는 코트가 열지 않아요. 코트는 {OPEN_HOUR:02d}시에 열어요")
            p.time_to = _hhmm(h - 1)
        else:
            # "7시"만 말하면 그 시각에 치고 있을 슬롯(2시간짜리)을 찾는다: 18:00~20:00이 19시를 포함한다.
            p.time_from, p.time_to = _hhmm(max(h - 1, OPEN_HOUR)), _hhmm(h)
        p.matched = True
        text = _cut(text, m)
    else:
        for word, (start, end) in PERIODS.items():
            if word in text:
                p.time_from, p.time_to = start, end
                p.matched = True
                break
    return text


def _saturday(today: date) -> date:
    return today + timedelta(days=5 - today.weekday())  # 일요일이면 어제가 토요일


def _this_weekend(today: date) -> tuple[date, date]:
    sat = _saturday(today)
    return max(sat, today), sat + timedelta(days=1)


def _resolve(month: int | None, day: int, today: date) -> date:
    if month is None:
        # 날짜만 말하면 이번 달, 이미 지났으면 다음 달
        y, mo = (today.year, today.month) if day >= today.day else add_month(today.year, today.month)
    else:
        # 이번 달보다 앞선 달이면 내년 (12월에 "1월 3일")
        y, mo = (today.year + 1 if month < today.month else today.year), month
    try:
        d = date(y, mo, day)
    except ValueError:
        raise ChatError(f"{mo}월 {day}일은 없는 날짜예요") from None
    if d < today:
        raise ChatError(f"{mo}월 {day}일은 이미 지난 날짜예요")
    return d


def _parse_absolute_dates(text: str, today: date, p: Parsed) -> str:
    # 일 없이 "12월"만 말하면 그 달 전체(이번 달이면 오늘부터)
    for m in list(re.finditer(r"(\d{1,2})월(?!\d)", text)):
        month = int(m[1])
        if not 1 <= month <= 12:
            raise ChatError(f"{month}월은 없는 달이에요")
        year = today.year + 1 if month < today.month else today.year
        first = max(date(year, month, 1), today)
        p.ranges.append((first, date(*add_month(year, month), 1) - timedelta(days=1)))
    text = re.sub(r"(\d{1,2})월(?!\d)", "|", text)

    atoms = list(DATE_ATOM.finditer(text))
    i = 0
    while i < len(atoms):
        a = atoms[i]
        b = atoms[i + 1] if i + 1 < len(atoms) else None
        # "8~10일", "11/8부터 11/10까지"처럼 구분자 하나를 사이에 둔 두 조각은 기간이다.
        if b and RANGE_SEP.fullmatch(text[a.end(): b.start()]) and (b[1] or b[3]):
            start = _resolve(int(a[1]) if a[1] else (int(b[1]) if b[1] else None), int(a[2]), today)
            if b[1]:
                end_month = int(b[1])
            else:
                # "30일~2일"처럼 끝 날이 더 작으면 다음 달이다.
                end_month = start.month if int(b[2]) >= start.day else add_month(start.year, start.month)[1]
            end = _resolve(end_month, int(b[2]), start)
            p.ranges.append((start, end))
            i += 2
            continue
        if a[1] or a[3]:  # 월이나 '일'이 붙어야 날짜로 본다. 숫자만 있으면 무시한다.
            d = _resolve(int(a[1]) if a[1] else None, int(a[2]), today)
            p.ranges.append((d, d))
        i += 1
    if atoms:
        text = DATE_ATOM.sub("|", text)
    return text


def _parse_relative_dates(text: str, today: date, p: Parsed) -> str:
    monday = today - timedelta(days=today.weekday())
    sat, sun = _this_weekend(today)
    next_sat = _saturday(today) + timedelta(days=7)  # 일요일에도 오늘로 당기기 전의 토요일 기준

    fixed = [
        (r"내일모레|모레", (today + timedelta(days=2),) * 2),
        (r"내일", (today + timedelta(days=1),) * 2),
        (r"오늘", (today, today)),
        (r"(?:다음|담)주(?:주말|말)", (next_sat, next_sat + timedelta(days=1))),
        (r"이번주(?:주말|말)", (sat, sun)),
    ]
    for pattern, rng in fixed:
        if m := re.search(pattern, text):
            p.ranges.append(rng)
            text = _cut(text, m)

    for m in list(re.finditer(r"(이번주|다음주|담주)?([월화수목금토일])(?:요일|욜)", text)):
        idx = WEEKDAY_IDX[m[2]]
        if m[1] == "이번주":
            d = monday + timedelta(days=idx)
            if d < today:
                raise ChatError(f"이번 주 {m[2]}요일은 이미 지났어요")
        elif m[1]:
            d = monday + timedelta(days=7 + idx)
        else:
            d = today + timedelta(days=(idx - today.weekday()) % 7)  # 가장 가까운 그 요일(오늘 포함)
        p.ranges.append((d, d))
    text = re.sub(r"(이번주|다음주|담주)?([월화수목금토일])(?:요일|욜)", "|", text)

    weeks_months = [
        (r"(?:다음|담)주", (monday + timedelta(days=7), monday + timedelta(days=13))),
        (r"이번주", (today, monday + timedelta(days=6))),
        (r"다음달", (date(*add_month(today.year, today.month), 1),
                    date(*add_month(today.year, today.month, 2), 1) - timedelta(days=1))),
        (r"이번달", (today, date(*add_month(today.year, today.month), 1) - timedelta(days=1))),
    ]
    for pattern, rng in weeks_months:
        if m := re.search(pattern, text):
            p.ranges.append(rng)
            text = _cut(text, m)
    return text


def _parse_day_type(text: str, today: date, p: Parsed) -> None:
    if "평일" in text or "주중" in text:
        p.day_type = "weekday"
        p.matched = True
    elif "주말" in text or "휴일" in text:
        if p.ranges:
            p.day_type = "weekend"  # "다음 달 주말" → 다음 달 중 주말·공휴일만
        else:
            p.ranges.append(_this_weekend(today))  # 그냥 "주말"은 이번 주말
        p.matched = True


def _parse_facilities(text: str, p: Parsed) -> str:
    for alias, name in FACILITY_ALIASES.items():
        if alias in text:
            if name not in p.facilities:
                p.facilities.append(name)
            text = text.replace(alias, "|")
            p.matched = True
    if any(w in text for w in ALL_FACILITY_WORDS):
        p.facilities = []
        p.matched = True
    return text


def parse_rule(message: str, today: date) -> Parsed:
    """문장을 해석한다. 띄어쓰기가 제각각이라 공백을 모두 지운 뒤 찾는다."""
    text = re.sub(r"\s+", "", message)
    p = Parsed()
    if UNSUPPORTED.search(text):
        p.unsupported = True
        return p

    text = _parse_facilities(text, p)
    text = _parse_time(text, p)  # 시각("7시")을 먼저 지워야 날짜 조각으로 잘못 읽지 않는다.
    text = _parse_relative_dates(text, today, p)
    text = _parse_absolute_dates(text, today, p)
    _parse_day_type(text, today, p)
    if p.ranges:
        p.matched = True
    return p
