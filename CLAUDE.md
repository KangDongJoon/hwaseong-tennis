# CLAUDE.md

## 응답 규칙
- 모든 답변은 한국어로 한다.
- 사용자는 웹 개발 기초를 이 프로젝트로 익히는 중이고, 포트폴리오 면접 준비도 함께 한다. 개념 설명이 필요하면 [docs/00_기초_개념.md](docs/00_기초_개념.md) 수준으로 쉽게 설명한다.
- 작업 PC가 두 대다: macOS(주 개발), Windows 11(VS Code + PowerShell). 명령어를 안내할 때는 사용 중인 OS에 맞춘다.

## 프로젝트 개요
화성특례시 통합예약시스템(yeyak.hscity.go.kr)의 테니스코트 14개 예약 현황을 모아 보여주는 **비공식 조회 서비스**. 예약은 공식 사이트로 연결만 한다.

- 기획·설계: [docs/01_기획설계.md](docs/01_기획설계.md)
- 포트폴리오 정리(문제→해결, 한계, 고도화): [docs/02_포트폴리오_정리.md](docs/02_포트폴리오_정리.md)
- 코드 흐름: [docs/03_코드_흐름_가이드.md](docs/03_코드_흐름_가이드.md)

## 구조
- `backend/`: Python 3.13, FastAPI, SQLAlchemy 2.0, SQLite, APScheduler, httpx
  - `collector.py` 수집, `scheduler.py` 주기 판단, `schedule.py` 오픈 규칙, `availability.py` 조회 로직, `api.py` 라우터
- `frontend/`: React 19, TypeScript, Vite 6. 개발 중 `/api`는 Vite 프록시로 localhost:8000에 전달
- 흐름은 둘: **수집**(스케줄러 → 공식 사이트 → DB)과 **조회**(브라우저 → API → DB). 둘은 DB에서만 만난다.

## 명령어
| | macOS | Windows (PowerShell) |
|---|---|---|
| 백엔드 테스트 | `cd backend && .venv/bin/python -m pytest -q` | `cd backend; .venv\Scripts\python -m pytest -q` |
| 백엔드 실행 | `.venv/bin/uvicorn app.main:app --port 8000` | `.venv\Scripts\uvicorn app.main:app --port 8000` |
| 프론트 테스트·빌드 | `cd frontend && npm test && npm run build` | 동일 |
| 프론트 실행 | `npm run dev` (localhost:5173) | 동일 |

- macOS의 Node는 `~/.local/node/bin`에 설치되어 있다(Homebrew 빌드 실패로 공식 바이너리 사용). PATH에 없으면 `export PATH=$HOME/.local/node/bin:$PATH`.
- 백엔드를 켜 두면 10분마다 공식 사이트를 수집한다. 확인이 끝나면 끈다.

## 지켜야 할 결정 사항
- **예약 대행(로그인·주민등록번호 처리) 기능은 만들지 않는다.** 조회 + 공식 예약 페이지 딥링크까지만.
- 공식 응답의 신청자명(`applicantNm`)은 읽거나 저장하지 않는다.
- **미오픈 달도 공식 API는 전부 '예약가능(null)'으로 응답한다.** 미오픈 판단은 응답이 아니라 오픈 규칙(매월 27일 10:00 KST에 다음 달 오픈, `schedule.py`)으로만 한다.
- 공식 서버 부하: 요청 간 1초, 평소 10분 주기, 오픈 직후 1시간은 3분. 이보다 더 자주 수집하지 않는다.
- 모든 날짜·시각 판단은 KST 기준. DB에는 KST naive datetime으로 저장한다.
- 조회 시간대 규칙: 평일은 18–22시, 주말·공휴일은 전체. 요일 구분 `day_type`은 all / weekday / weekend.
- 화면에 "비공식" 표시를 유지하고, 화성시 로고·디자인은 쓰지 않는다.

## 현재 상태 (2026-10-28)
- MVP 완료: 수집기, 스케줄러, 조회 API, 달력 기반 프론트. 테스트는 백엔드 25개, 프론트 9개 통과.
- GitHub: https://github.com/KangDongJoon/hwaseong-tennis (main)

## 남은 작업
- [ ] `collector.fetch_month`: 마지막 재시도 실패 후에도 백오프 대기(4초)하는 비효율 수정
- [ ] AI 챗봇(2차): LLM 미정. 도구 호출로 문장 → `search_availability` 조건 변환, 실제 결과는 기존 조회 로직 사용
- [ ] 배포: 후보는 EC2 t4g.micro를 평일 08–18시만 가동 + 프론트는 무료 정적 호스팅, 또는 Oracle Cloud Always Free(서울/춘천)
- [ ] CI(GitHub Actions), FetchLog 정리 작업, holidays 패키지 버전 업
- [ ] README에 화면 캡처 추가
