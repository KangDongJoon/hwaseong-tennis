from datetime import date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app.api import get_session
from app.config import KST
from app.main import app
from app.models import FetchLog, Slot
from app.scheduler import current_interval, is_due, last_fetch_at


@pytest.fixture
def client(session):
    app.dependency_overrides[get_session] = lambda: session
    # with 블록 없이 만들어 lifespan(스케줄러·실제 DB 초기화)을 실행하지 않는다.
    yield TestClient(app)
    app.dependency_overrides.clear()


def test_courts(client):
    body = client.get("/api/courts").json()
    assert [g["facility"] for g in body] == ["돌모루", "중동", "금반저류지", "여울공원", "왕배산"]
    assert sum(len(g["courts"]) for g in body) == 14


def test_availability(client, session):
    far = date.today() + timedelta(days=3)
    session.add(Slot(court_id=246, date=far, begin="20:00", end="22:00", status="available",
                     fetched_at=datetime.now()))
    session.commit()
    body = client.get("/api/availability", params={"date_from": far.isoformat(), "date_to": far.isoformat(),
                                                    "facility": ["중동"]}).json()
    assert body["days"][0]["slots"][0]["court_id"] == 246


@pytest.mark.parametrize("params", [
    {"facility": "없는공원"},
    {"date_from": "2026-11-10", "date_to": "2026-11-01"},
    {"date_from": "2026-11-01", "date_to": "2027-02-01"},
    {"day_type": "holiday"},
])
def test_availability_rejects_bad_params(client, params):
    assert client.get("/api/availability", params=params).status_code == 422


def test_status(client, session):
    body = client.get("/api/status").json()
    assert body["last_success_at"] is None
    assert body["delayed"] is True

    session.add(FetchLog(court_id=246, year_month="2026-10", ok=True,
                         fetched_at=datetime.now(KST).replace(tzinfo=None)))
    session.commit()
    body = client.get("/api/status").json()
    assert body["delayed"] is False
    assert body["next_open_at"].endswith("10:00:00+09:00")


def test_collection_interval():
    normal = datetime(2026, 10, 20, 12, tzinfo=KST)
    burst = datetime(2026, 10, 27, 10, 0, tzinfo=KST)
    assert current_interval(normal) == timedelta(minutes=5)
    assert current_interval(burst) == timedelta(minutes=3)
    assert is_due(normal, None)
    assert not is_due(normal, normal - timedelta(minutes=4))
    assert is_due(normal, normal - timedelta(minutes=5))
    # 오픈 직전 9:57에 수집했어도 10:00에는 집중 주기(3분)라 바로 다시 수집한다.
    assert is_due(burst, burst - timedelta(minutes=3))


def test_last_fetch_at_restores_schedule(session):
    assert last_fetch_at(session) is None
    session.add_all([
        FetchLog(court_id=246, year_month="2026-10", ok=True, fetched_at=datetime(2026, 10, 28, 20, 26)),
        FetchLog(court_id=246, year_month="2026-10", ok=False, fetched_at=datetime(2026, 10, 28, 20, 36)),
    ])
    session.commit()
    restored = last_fetch_at(session)
    # 실패한 수집도 공식 서버에 요청한 것이므로 주기 계산에 넣는다.
    assert restored == datetime(2026, 10, 28, 20, 36, tzinfo=KST)
    # 재시작 직후(3분 뒤)에는 바로 수집하지 않는다.
    assert not is_due(restored + timedelta(minutes=3), restored)
