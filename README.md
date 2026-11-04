# 화성 테니스코트 잔여현황 (비공식)

화성특례시 통합예약시스템의 테니스코트 예약 현황을 모아 보여주는 비공식 조회 서비스입니다.
원하는 조건에 빈자리가 생기면 웹 푸시로 휴대폰·PC에 알려 줍니다. "이번 주말 저녁 왕배산"처럼 문장으로 물어봐도 빈 코트를 찾아 줍니다. 예약은 공식 사이트(https://yeyak.hscity.go.kr)에서 직접 진행합니다.

## 백엔드

```bash
cd backend
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt

.venv/bin/python -m pytest -q             # 테스트
.venv/bin/python -m app.collector         # 수집 1회만 실행
.venv/bin/uvicorn app.main:app --port 8000  # API 서버 + 자동 수집 (개발 중에는 --reload)
```

- 서버를 켜 두는 동안 스케줄러가 공식 사이트를 수집합니다(평소 5분, 매월 27일 10:00부터 1시간은 3분 간격). 재시작해도 DB의 마지막 수집 시각을 이어받습니다.
- 서버가 시작할 때 DB 스키마를 Alembic 마이그레이션으로 최신까지 올립니다. 모델을 바꿨다면 `.venv/bin/alembic revision --autogenerate -m "설명"`으로 마이그레이션을 추가하세요.
- 알림 푸시 구독 정보는 암호화해서 저장합니다. 키를 `ALERT_SECRET_KEY`로 주지 않으면 `data/secret.key`를 만들어 씁니다. 이 파일을 잃으면 기존 알림을 복호화할 수 없습니다(그 알림은 자동 삭제됩니다).
- 웹 푸시 서명용 VAPID 키를 `VAPID_PRIVATE_KEY`로 주지 않으면 `data/vapid_private.pem`을 만들어 씁니다. 이 키가 바뀌면 기존 구독은 모두 못 쓰게 됩니다.
- 웹 푸시는 HTTPS에서만 동작합니다. 개발 중에는 `localhost`가 예외라서 http로도 확인할 수 있습니다.
- 챗봇은 규칙 해석기(`app/chat_rules.py`)로 먼저 해석하고, 알아듣지 못한 문장만 같은 서버의 LLM(Ollama)에 넘깁니다. 어느 쪽 결과든 알림 등록과 같은 검증을 거친 뒤 조회합니다. `OLLAMA_URL`이 없으면 규칙 해석기만 씁니다. 입력 문장은 저장하지 않고 서버 밖으로 보내지 않습니다.
- 해석 정확도 평가: `.venv/bin/python -m scripts.eval_chat` (규칙과 LLM을 같은 문장 22개로 비교. LLM은 `OLLAMA_URL`이 있을 때만)

| API | 설명 |
|---|---|
| `GET /api/courts` | 시설별 코트 목록 |
| `GET /api/availability?date_from=&date_to=&facility=&only_available=&apply_time_rule=` | 잔여 슬롯 조회 (기본: 오늘부터 14일, 최대 62일) |
| `GET /api/status` | 마지막 수집 시각, 갱신 지연 여부, 다음 달 오픈 시각 |
| `GET /api/push/public-key` | 브라우저가 푸시 구독을 만들 때 쓰는 VAPID 공개키 |
| `POST /api/alerts` | 빈자리 알림 등록. 본문: `subscription`(브라우저 `PushSubscription.toJSON()`, 알려진 푸시 서비스만), `date_from`, `date_to`, `facilities`, `day_type`, `time_from`, `time_to`. 관리용 `token`을 돌려줌. IP당 10분에 10번 |
| `GET /api/alerts?token=` | 토큰으로 내 알림 조회 (구독 정보는 응답에 없음) |
| `DELETE /api/alerts/{token}` | 알림 삭제 |
| `POST /api/chat` | 문장으로 빈 코트 찾기. 본문: `{"message": "이번 주말 저녁 왕배산"}`(최대 200자). 해석한 조건·빈 코트(최대 30건)·안내를 돌려줌. IP당 5분에 20번 |
| `POST /api/visits` | 방문 기록(화면을 열 때 한 번). 오늘·누적 방문자를 돌려줌. 원래 IP는 저장하지 않음 |
| `GET /api/admin/stats?days=30` | 운영자 통계(날짜별 방문자·조회수, 알림 수). `X-Admin-Token` 헤더 필요 |

API 문서: http://localhost:8000/docs

## 프론트엔드

Node.js 20 이상이 필요합니다. 개발 서버가 `/api` 요청을 백엔드(localhost:8000)로 넘겨주므로, 백엔드를 먼저 켜 두세요.

```bash
cd frontend
npm install
npm run dev     # http://localhost:5173
npm test        # 유틸 함수 테스트
npm run build   # 타입 검사 + 배포용 빌드 (dist/)
```

## Windows 11에서 실행하기

### 1. 도구 설치 (PowerShell, 한 번만)

```powershell
winget install Git.Git
winget install Python.Python.3.13
winget install OpenJS.NodeJS.LTS
```

설치한 뒤에는 PowerShell 창을 새로 열어야 `git`, `py`, `node` 명령이 인식됩니다.

```powershell
git config --global core.autocrlf false   # 줄바꿈은 .gitattributes 설정(LF)을 따른다
git config --global core.quotepath false  # 한글 파일명이 깨져 보이지 않게
```

### 2. 백엔드

```powershell
cd backend
py -3.13 -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt

.venv\Scripts\python -m pytest -q
.venv\Scripts\uvicorn app.main:app --port 8000
```

- `Activate.ps1`로 가상환경을 활성화할 필요 없이, 위처럼 `.venv\Scripts\python`을 직접 호출하면 됩니다. 활성화하려면 PowerShell 실행 정책 변경이 필요합니다.
- Windows에는 시간대 데이터가 없어서 `tzdata` 패키지가 필요합니다. `requirements.txt`에 들어 있습니다.

### 3. 프론트엔드

```powershell
cd frontend
npm install
npm run dev
```

- 서버를 끌 때는 각 창에서 `Ctrl+C`를 누릅니다.

## 백엔드 환경변수

| 이름 | 기본값 | 설명 |
|---|---|---|
| `DB_URL` | `backend/data/tennis.db` (실행 위치와 무관) | 캐시 DB |
| `ALERT_SECRET_KEY` | 없음 → `data/secret.key` 자동 생성 | 푸시 구독 정보 암호화 키 (Fernet). 운영에서는 꼭 지정 |
| `VAPID_PRIVATE_KEY` | 없음 → `data/vapid_private.pem` 자동 생성 | 웹 푸시 서명 키(base64url). 운영에서는 꼭 지정 |
| `VAPID_SUBJECT` | `mailto:admin@example.com` | 푸시 서버에 알리는 운영자 연락처. 운영에서는 실제 주소로 지정 |
| `PUSH_TTL_SEC` | `1800` | 기기가 꺼져 있을 때 푸시 서버가 알림을 보관하는 시간(초) |
| `ADMIN_TOKEN` | 없음 → 통계 API 닫힘 | 운영자 통계 API 토큰 |
| `RENOTIFY_MIN` | `30` | 계속 비어 있는 자리를 다시 알리는 간격(분). 새 빈자리는 바로 알린다 |
| `NOTIFY_TIMEOUT_SEC` | `5` | 푸시 발송 타임아웃(초) |
| `OLLAMA_URL` | 없음 → LLM 안 씀 | 챗봇이 규칙으로 못 알아들은 문장을 넘길 Ollama 주소 (예: `http://127.0.0.1:11434`) |
| `OLLAMA_MODEL` / `LLM_TIMEOUT_SEC` | `qwen2.5:3b` / `20` | 챗봇 LLM 모델과 응답 제한 시간(초) |
| `SCHEDULER_ENABLED` | `true` | `false`면 자동 수집 끔 |
| `FETCH_INTERVAL_MIN` / `BURST_INTERVAL_MIN` | `5` / `3` | 수집 주기(분) |
| `OPEN_DAY` / `OPEN_HOUR` | `27` / `10` | 다음 달 예약 오픈 일·시 |
| `CORS_ORIGINS` | `http://localhost:5173` | 프론트엔드 주소 |
