from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app import visits
from app.api import get_admin_token, get_session
from app.config import KST
from app.main import app
from app.models import Visit
from app.visits import daily_stats, record_visit, summary

NOW = datetime(2026, 11, 3, 12, tzinfo=KST)
CHROME = "Mozilla/5.0 (Linux; Android 14) Chrome/130.0 Mobile Safari/537.36"


def test_same_visitor_counts_once_per_day(session):
    record_visit(session, "1.2.3.4", CHROME, NOW)
    record_visit(session, "1.2.3.4", CHROME, NOW + timedelta(hours=1))
    record_visit(session, "1.2.3.4", "Edge/130", NOW)  # 같은 IP라도 브라우저가 다르면 다른 방문자
    record_visit(session, "5.6.7.8", CHROME, NOW)
    assert summary(session, NOW.date()) == {"today": 3, "total": 3}
    assert daily_stats(session, NOW.date(), 1) == [{"date": "2026-11-03", "visitors": 3, "views": 4}]


def test_next_day_counts_again_with_new_salt(session):
    record_visit(session, "1.2.3.4", CHROME, NOW)
    record_visit(session, "1.2.3.4", CHROME, NOW + timedelta(days=1))
    hashes = session.scalars(select(Visit.visitor_hash)).all()
    # 날짜마다 salt가 달라서 같은 사람의 해시를 이어 붙일 수 없다.
    assert len(set(hashes)) == 2
    assert summary(session, (NOW + timedelta(days=1)).date()) == {"today": 1, "total": 2}


def test_ip_is_not_stored(session):
    record_visit(session, "1.2.3.4", CHROME, NOW)
    row = session.scalars(select(Visit)).one()
    assert "1.2.3.4" not in row.visitor_hash and len(row.visitor_hash) == 64


@pytest.mark.parametrize("ua", ["", "Googlebot/2.1", "facebookexternalhit preview", "HeadlessChrome/130"])
def test_bots_are_not_counted(session, ua):
    record_visit(session, "1.2.3.4", ua, NOW)
    assert summary(session, NOW.date())["total"] == 0


def test_daily_stats_fills_empty_days_newest_first(session):
    record_visit(session, "1.2.3.4", CHROME, NOW - timedelta(days=2))
    stats = daily_stats(session, NOW.date(), 3)
    assert [d["date"] for d in stats] == ["2026-11-03", "2026-11-02", "2026-11-01"]
    assert [d["visitors"] for d in stats] == [0, 0, 1]


def test_salt_changes_with_date():
    day = NOW.date()
    assert visits.daily_salt(day) == visits.daily_salt(day)
    assert visits.daily_salt(day) != visits.daily_salt(day + timedelta(days=1))


@pytest.fixture
def client(session):
    app.dependency_overrides[get_session] = lambda: session
    yield TestClient(app)
    app.dependency_overrides.clear()


def test_visit_api(client):
    headers = {"User-Agent": CHROME}
    assert client.post("/api/visits", headers=headers).json() == {"today": 1, "total": 1}
    assert client.post("/api/visits", headers=headers).json() == {"today": 1, "total": 1}


def test_admin_stats_requires_token(client):
    assert client.get("/api/admin/stats").status_code == 404  # 토큰을 정하지 않으면 닫혀 있다.

    app.dependency_overrides[get_admin_token] = lambda: "secret"
    assert client.get("/api/admin/stats").status_code == 403
    assert client.get("/api/admin/stats", headers={"X-Admin-Token": "wrong"}).status_code == 403

    client.post("/api/visits", headers={"User-Agent": CHROME})
    body = client.get("/api/admin/stats", params={"days": 7}, headers={"X-Admin-Token": "secret"}).json()
    assert body["date"] == body["days"][0]["date"] and body["today"] == 1
    assert (body["total"], body["active_alerts"], body["alert_devices"]) == (1, 0, 0)
    assert len(body["days"]) == 7 and body["days"][0]["views"] == 1
