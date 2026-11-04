"""운영 서버용 비밀 키를 만들어 환경변수 파일 형식으로 출력한다.

한 번 정하면 바꾸지 않는다. ALERT_SECRET_KEY가 바뀌면 저장된 구독 정보를 복호화할 수 없고,
VAPID_PRIVATE_KEY가 바뀌면 브라우저의 기존 구독이 모두 무효가 된다.
"""

import base64
import secrets

from cryptography.fernet import Fernet
from cryptography.hazmat.primitives.asymmetric import ec

raw = ec.generate_private_key(ec.SECP256R1()).private_numbers().private_value.to_bytes(32, "big")
print(f"ALERT_SECRET_KEY={Fernet.generate_key().decode()}")
print(f"VAPID_PRIVATE_KEY={base64.urlsafe_b64encode(raw).rstrip(b'=').decode()}")
print("# 운영자 통계 API(/api/admin/stats)의 X-Admin-Token 헤더 값")
print(f"ADMIN_TOKEN={secrets.token_urlsafe(24)}")
print("# 푸시 서버가 문제가 있을 때 연락할 운영자 주소. 실제 이메일로 바꾼다.")
print("VAPID_SUBJECT=mailto:you@example.com")
print("# 챗봇: 규칙으로 못 알아들은 문장을 넘길 같은 서버의 Ollama. 쓰지 않으면 이 두 줄을 지운다.")
print("OLLAMA_URL=http://127.0.0.1:11434")
print("OLLAMA_MODEL=qwen2.5:3b")
