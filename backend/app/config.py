import os
from dataclasses import dataclass
from datetime import datetime
from zoneinfo import ZoneInfo

KST = ZoneInfo("Asia/Seoul")


def now_kst() -> datetime:
    return datetime.now(KST)


@dataclass(frozen=True)
class Settings:
    base_url: str = os.getenv("YEYAK_BASE_URL", "https://yeyak.hscity.go.kr")
    db_url: str = os.getenv("DB_URL", "sqlite:///./data/tennis.db")
    user_agent: str = os.getenv(
        "COLLECTOR_USER_AGENT", "hwaseong-tennis-viewer/0.1 (unofficial availability viewer)"
    )
    request_delay_sec: float = float(os.getenv("REQUEST_DELAY_SEC", "1.0"))
    request_timeout_sec: float = float(os.getenv("REQUEST_TIMEOUT_SEC", "15"))
    max_retries: int = int(os.getenv("MAX_RETRIES", "3"))

    # 수집 주기 (분)
    fetch_interval_min: int = int(os.getenv("FETCH_INTERVAL_MIN", "10"))
    burst_interval_min: int = int(os.getenv("BURST_INTERVAL_MIN", "3"))
    burst_duration_min: int = int(os.getenv("BURST_DURATION_MIN", "60"))

    # 다음 달 예약 오픈: 매월 open_day일 open_hour시 (KST)
    open_day: int = int(os.getenv("OPEN_DAY", "27"))
    open_hour: int = int(os.getenv("OPEN_HOUR", "10"))

    # 평일에 조회할 슬롯의 최소 시작 시각
    weekday_min_begin: str = os.getenv("WEEKDAY_MIN_BEGIN", "18:00")


settings = Settings()
