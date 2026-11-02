"""웹 푸시 발송.

브라우저가 알림을 허용하면 구독 정보(endpoint + 암호화 키)를 만들어 준다. 서버는 이 값을 저장해 두었다가
endpoint(구글·애플·모질라·MS의 푸시 서버)로 암호화한 메시지를 보낸다. 사람이 아니라 브라우저(기기) 하나를 가리킨다.
- 보낼 때 우리 VAPID 개인키로 서명한다. 구독이 우리 공개키로 만들어졌으므로 endpoint만으로는 남이 보낼 수 없다.
- 메시지 내용은 구독의 p256dh·auth 키로 암호화되어 푸시 서버도 읽지 못한다.
"""

import base64
import json
import re
from dataclasses import dataclass
from functools import cache
from urllib.parse import urlsplit

import requests
from cryptography.hazmat.primitives import serialization
from py_vapid import Vapid
from pywebpush import WebPushException, webpush

from app.config import DATA_DIR, settings

KEY_FILE = DATA_DIR / "vapid_private.pem"

# 서버가 임의의 주소로 요청을 보내지 않도록 알려진 푸시 서비스의 endpoint만 받는다(SSRF 방지).
PUSH_HOSTS = ("fcm.googleapis.com", "updates.push.services.mozilla.com")
PUSH_HOST_SUFFIXES = (".push.apple.com", ".notify.windows.com")
KEY_RE = re.compile(r"^[A-Za-z0-9_-]+={0,2}$")


class NotifyError(Exception):
    pass


class SubscriptionGone(NotifyError):
    """구독이 만료되었거나 사용자가 알림을 껐다. 다시 보내도 소용없다."""


@dataclass(frozen=True)
class Subscription:
    endpoint: str
    p256dh: str
    auth: str

    def to_json(self) -> str:
        return json.dumps({"endpoint": self.endpoint, "keys": {"p256dh": self.p256dh, "auth": self.auth}})

    @classmethod
    def from_json(cls, text: str) -> "Subscription":
        data = json.loads(text)
        return cls(data["endpoint"], data["keys"]["p256dh"], data["keys"]["auth"])


@dataclass(frozen=True)
class Notice:
    title: str
    body: str
    url: str = "/"  # 알림을 누르면 열 주소
    token: str | None = None  # 알림의 '이 알림 끄기' 버튼이 삭제할 알림의 관리 토큰


def is_push_endpoint(endpoint: str) -> bool:
    try:
        u = urlsplit(endpoint)
        port = u.port
    except ValueError:
        return False
    host = u.hostname or ""
    return (u.scheme == "https" and port is None and not u.username and not u.password
            and (host in PUSH_HOSTS or host.endswith(PUSH_HOST_SUFFIXES)))


def is_valid(sub: Subscription) -> bool:
    return (is_push_endpoint(sub.endpoint) and len(sub.endpoint) <= 1000
            and all(KEY_RE.match(k) and len(k) <= 200 for k in (sub.p256dh, sub.auth)))


@cache
def vapid() -> Vapid:
    if settings.vapid_private_key:
        return Vapid.from_string(settings.vapid_private_key)
    # 개발 환경 편의: 키가 없으면 한 번 만들어 data/(git 제외)에 둔다. 키가 바뀌면 기존 구독은 모두 못 쓰게 된다.
    KEY_FILE.parent.mkdir(parents=True, exist_ok=True)
    return Vapid.from_file(str(KEY_FILE))


def public_key() -> str:
    """브라우저가 구독을 만들 때 쓰는 VAPID 공개키(applicationServerKey)."""
    raw = vapid().public_key.public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def send_webpush(sub: Subscription, notice: Notice) -> None:
    try:
        webpush(
            {"endpoint": sub.endpoint, "keys": {"p256dh": sub.p256dh, "auth": sub.auth}},
            data=json.dumps({"title": notice.title, "body": notice.body, "url": notice.url, "token": notice.token},
                            ensure_ascii=False),
            vapid_private_key=vapid(),
            vapid_claims={"sub": settings.vapid_subject},  # webpush가 aud·exp를 채워 넣으므로 매번 새로 만든다.
            ttl=settings.push_ttl_sec,
            # 빈자리는 금방 사라지는 정보라 휴대폰 절전 중에도 늦지 않게 보낸다.
            headers={"Urgency": "high"},
            timeout=settings.notify_timeout_sec,
        )
    except WebPushException as e:
        if e.status_code in (404, 410):
            raise SubscriptionGone(f"구독이 만료되었습니다 ({e.status_code})") from e
        raise NotifyError(f"푸시 서버 응답 {e.status_code}") from e
    except requests.RequestException as e:
        raise NotifyError(repr(e)) from e
