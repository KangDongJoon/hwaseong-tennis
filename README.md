# 화성 테니스코트 잔여현황 (비공식)

화성특례시 통합예약시스템의 테니스코트 예약 현황을 모아 보여주는 비공식 조회 서비스입니다.
예약은 공식 사이트(https://yeyak.hscity.go.kr)에서 직접 진행합니다.

기획·설계: [docs/01_기획설계.md](docs/01_기획설계.md)

## 백엔드

```bash
cd backend
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt

.venv/bin/python -m pytest -q             # 테스트
.venv/bin/python -m app.collector         # 수집 1회만 실행
.venv/bin/uvicorn app.main:app --port 8000  # API 서버 + 자동 수집
```

서버를 켜 두는 동안 스케줄러가 공식 사이트를 수집합니다(평소 10분, 매월 27일 10:00부터 1시간은 3분 간격).

| API | 설명 |
|---|---|
| `GET /api/courts` | 시설별 코트 목록 |
| `GET /api/availability?date_from=&date_to=&facility=&only_available=&apply_time_rule=` | 잔여 슬롯 조회 (기본: 오늘부터 14일, 최대 62일) |
| `GET /api/status` | 마지막 수집 시각, 갱신 지연 여부, 다음 달 오픈 시각 |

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
| `DB_URL` | `sqlite:///./data/tennis.db` | 캐시 DB |
| `SCHEDULER_ENABLED` | `true` | `false`면 자동 수집 끔 |
| `FETCH_INTERVAL_MIN` / `BURST_INTERVAL_MIN` | `10` / `3` | 수집 주기(분) |
| `OPEN_DAY` / `OPEN_HOUR` | `27` / `10` | 다음 달 예약 오픈 일·시 |
| `CORS_ORIGINS` | `http://localhost:5173` | 프론트엔드 주소 |
