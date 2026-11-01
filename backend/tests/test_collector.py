from datetime import date, datetime
from urllib.parse import parse_qs

import httpx
import pytest
from sqlalchemy import select

from app import collector
from app.collector import CollectorError, collect_all, fetch_month, map_status, parse_month
from app.config import KST, settings
from app.courts import COURTS
from app.models import FetchLog, Slot

from .conftest import make_item


def test_map_status():
    assert map_status(None, None) == "available"
    assert map_status("AP", "PC") == "reserved"
    assert map_status("AP", "EC") == "reserved"
    assert map_status("AP", "WT") == "pending"
    assert map_status("DE", None) == "hold"
    assert map_status("CLOSE", None) == "closed"
    assert map_status("RC", None) == "unavailable"


def test_parse_month_ignores_applicant_name():
    records = parse_month({"useCntList": [make_item("2026-11-01", "08:00", "10:00", "AP", "PC")]})
    assert records[0].date == date(2026, 11, 1)
    assert records[0].status == "reserved"
    assert not hasattr(records[0], "applicant")


def test_parse_month_rejects_unexpected_shape():
    with pytest.raises(CollectorError):
        parse_month({"foo": []})
    with pytest.raises(CollectorError):
        parse_month({"useCntList": [{"sorDate": "2026-11-01"}]})


def fake_client(handler):
    return httpx.Client(base_url="https://example.test", transport=httpx.MockTransport(handler))


def test_fetch_month_retries_then_succeeds():
    calls = []

    def handler(request):
        calls.append(request)
        if len(calls) == 1:
            return httpx.Response(503)
        return httpx.Response(200, json={"useCntList": [make_item("2026-11-01", "06:00", "08:00")]})

    with fake_client(handler) as c:
        records = fetch_month(c, 246, 2026, 11)
    assert len(calls) == 2
    assert parse_qs(calls[1].content.decode()) == {
        "stadiumIdx": ["246"], "searchYear": ["2026"], "searchMonth": ["11"]
    }
    assert records[0].status == "available"


def test_fetch_month_gives_up(monkeypatch):
    sleeps = []
    monkeypatch.setattr(collector.time, "sleep", sleeps.append)
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(500)

    with fake_client(handler) as c, pytest.raises(CollectorError):
        fetch_month(c, 246, 2026, 11)
    # 시도 사이에만 백오프하고, 마지막 실패 뒤에는 기다리지 않는다.
    assert len(calls) == settings.max_retries
    assert sleeps == [settings.request_delay_sec * 2**i for i in range(settings.max_retries - 1)]


def test_collect_all_replaces_month_and_logs(session):
    def handler(request):
        form = parse_qs(request.content.decode())
        if form["stadiumIdx"] == ["212"]:
            return httpx.Response(200, text="<html>error</html>")
        ym = f"{form['searchYear'][0]}-{form['searchMonth'][0]}"
        return httpx.Response(200, json={"useCntList": [make_item(f"{ym}-01", "18:00", "20:00")]})

    # 기존 데이터는 새 수집 결과로 교체되어야 한다.
    session.add(Slot(court_id=246, date=date(2026, 10, 1), begin="06:00", end="08:00",
                     status="reserved", fetched_at=datetime(2026, 1, 1)))
    session.commit()

    with fake_client(handler) as c:
        result = collect_all(session, c, now=datetime(2026, 10, 27, 12, tzinfo=KST))

    assert result["ok"] == 2 * len(COURTS) - 2
    assert result["failed"] == 2
    slots = session.scalars(select(Slot).where(Slot.court_id == 246)).all()
    assert {(s.date, s.begin) for s in slots} == {(date(2026, 10, 1), "18:00"), (date(2026, 11, 1), "18:00")}
    fails = session.scalars(select(FetchLog).where(FetchLog.ok.is_(False))).all()
    assert {f.court_id for f in fails} == {212}


def test_fetch_month_treats_empty_list_as_failure():
    with fake_client(lambda r: httpx.Response(200, json={"useCntList": []})) as c, pytest.raises(CollectorError):
        fetch_month(c, 246, 2026, 11)


def test_collect_all_keeps_data_on_empty_response(session):
    session.add(Slot(court_id=246, date=date(2026, 10, 30), begin="20:00", end="22:00",
                     status="available", fetched_at=datetime(2026, 1, 1)))
    session.commit()
    with fake_client(lambda r: httpx.Response(200, json={"useCntList": []})) as c:
        collect_all(session, c, now=datetime(2026, 10, 20, 12, tzinfo=KST))
    assert session.scalars(select(Slot).where(Slot.court_id == 246)).one().status == "available"


def test_collect_all_fetches_priority_first(session):
    order, events = [], []

    def handler(request):
        form = parse_qs(request.content.decode())
        order.append(int(form["stadiumIdx"][0]))
        ym = f"{form['searchYear'][0]}-{form['searchMonth'][0]}"
        return httpx.Response(200, json={"useCntList": [make_item(f"{ym}-01", "18:00", "20:00")]})

    priority = {(230, 2026, 10), (231, 2026, 10)}
    with fake_client(handler) as c:
        collect_all(session, c, now=datetime(2026, 10, 20, 12, tzinfo=KST), priority=priority,
                    on_priority_done=lambda: events.append(len(order)))
    assert order[:2] == [230, 231]
    assert sorted(order) == sorted(court.id for court in COURTS)  # 요청 수는 그대로다.
    assert events == [2]  # 우선 수집 2건이 끝난 직후 한 번 부른다.


def test_collect_all_calls_callback_at_end_without_priority(session):
    events = []

    def ok(request):
        return httpx.Response(200, json={"useCntList": [make_item("2026-10-01", "18:00", "20:00")]})

    with fake_client(ok) as c:
        collect_all(session, c, now=datetime(2026, 10, 20, 12, tzinfo=KST), on_priority_done=lambda: events.append(1))
    assert events == [1]
