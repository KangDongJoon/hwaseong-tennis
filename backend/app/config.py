import os
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

KST = ZoneInfo("Asia/Seoul")

# 실행 위치(cwd)와 관계없이 항상 backend/data를 쓰도록 이 파일 기준으로 경로를 잡는다.
BACKEND_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BACKEND_DIR / "data"


def now_kst() -> datetime:
    return datetime.now(KST)


@dataclass(frozen=True)
class Settings:
    base_url: str = os.getenv("YEYAK_BASE_URL", "https://yeyak.hscity.go.kr")
    db_url: str = os.getenv("DB_URL", f"sqlite:///{(DATA_DIR / 'tennis.db').as_posix()}")
    user_agent: str = os.getenv(
        "COLLECTOR_USER_AGENT", "hwaseong-tennis-viewer/0.1 (unofficial availability viewer)"
    )
    request_delay_sec: float = float(os.getenv("REQUEST_DELAY_SEC", "1.0"))
    request_timeout_sec: float = float(os.getenv("REQUEST_TIMEOUT_SEC", "15"))
    max_retries: int = int(os.getenv("MAX_RETRIES", "3"))

    # 수집 주기 (분)
    fetch_interval_min: int = int(os.getenv("FETCH_INTERVAL_MIN", "5"))
    burst_interval_min: int = int(os.getenv("BURST_INTERVAL_MIN", "3"))
    burst_duration_min: int = int(os.getenv("BURST_DURATION_MIN", "60"))

    # 다음 달 예약 오픈: 매월 open_day일 open_hour시 (KST)
    open_day: int = int(os.getenv("OPEN_DAY", "27"))
    open_hour: int = int(os.getenv("OPEN_HOUR", "10"))

    # 평일에 조회할 슬롯의 최소 시작 시각
    weekday_min_begin: str = os.getenv("WEEKDAY_MIN_BEGIN", "18:00")

    # 알림: 푸시 구독 정보 암호화 키(Fernet). 비어 있으면 data/secret.key를 만들어 쓴다.
    alert_secret_key: str = os.getenv("ALERT_SECRET_KEY", "")
    notify_timeout_sec: float = float(os.getenv("NOTIFY_TIMEOUT_SEC", "5"))

    # 웹 푸시: VAPID 개인키(base64url). 비어 있으면 data/vapid_private.pem을 만들어 쓴다.
    vapid_private_key: str = os.getenv("VAPID_PRIVATE_KEY", "")
    # 푸시 서버가 문제가 있을 때 연락할 운영자 주소. 애플은 형식이 올바르지 않으면 거부한다.
    vapid_subject: str = os.getenv("VAPID_SUBJECT", "mailto:admin@example.com")
    # 기기가 꺼져 있을 때 푸시 서버가 보관하는 시간. 빈자리는 금방 사라지므로 지난 알림은 버리게 한다.
    push_ttl_sec: int = int(os.getenv("PUSH_TTL_SEC", "1800"))
    # 계속 비어 있는 자리를 다시 알리는 간격(분). 새로 빈 자리는 이와 관계없이 바로 알린다.
    renotify_min: int = int(os.getenv("RENOTIFY_MIN", "30"))

    # 운영자 통계 API(/api/admin/stats)용 토큰. 비어 있으면 그 API를 닫는다.
    admin_token: str = os.getenv("ADMIN_TOKEN", "")

    # 챗봇: 규칙 해석기가 알아듣지 못한 문장을 넘길 같은 서버의 Ollama 주소. 비어 있으면 LLM을 쓰지 않는다.
    llm_url: str = os.getenv("OLLAMA_URL", "")
    llm_model: str = os.getenv("OLLAMA_MODEL", "qwen2.5:3b")
    llm_timeout_sec: float = float(os.getenv("LLM_TIMEOUT_SEC", "20"))


settings = Settings()
