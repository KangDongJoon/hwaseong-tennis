"""알림 수신처(푸시 구독 정보) 암호화.

구독 정보는 기기를 가리키는 값이라 DB에 평문으로 두지 않는다.
- 저장: Fernet(AES + HMAC)으로 암호화. 같은 값도 매번 다른 값이 된다.
- 비교: 그래서 "같은 기기인지"는 HMAC-SHA256 해시로 따로 비교한다.
"""

import hashlib
import hmac
from functools import cache

from cryptography.fernet import Fernet, InvalidToken

from app.config import DATA_DIR, settings

__all__ = ["InvalidToken", "decrypt", "encrypt", "keyed_hash"]

KEY_FILE = DATA_DIR / "secret.key"


@cache
def _key() -> bytes:
    if settings.alert_secret_key:
        return settings.alert_secret_key.encode()
    # 개발 환경 편의: 키가 없으면 한 번 만들어 data/(git 제외)에 둔다. 운영에서는 환경변수로 넣는다.
    if not KEY_FILE.exists():
        KEY_FILE.parent.mkdir(parents=True, exist_ok=True)
        KEY_FILE.write_bytes(Fernet.generate_key())
    return KEY_FILE.read_bytes().strip()


def encrypt(text: str) -> str:
    return Fernet(_key()).encrypt(text.encode()).decode()


def decrypt(token: str) -> str:
    """키가 바뀌었거나 값이 손상되면 InvalidToken을 낸다."""
    return Fernet(_key()).decrypt(token.encode()).decode()


def keyed_hash(text: str) -> str:
    return hmac.new(_key(), text.encode(), hashlib.sha256).hexdigest()
