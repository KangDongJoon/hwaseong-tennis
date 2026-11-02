from datetime import date, datetime, timedelta

import pytest
import requests
from fastapi.testclient import TestClient
from sqlalchemy import select

from app import alerts, push
from app.alerts import AlertError, Condition, alert_targets, check_alerts, create_alert
from app.api import RateLimiter, get_sender, get_session
from app.config import KST, now_kst
from app.main import app
from app.models import Alert, Slot
from app.push import Notice, NotifyError, Subscription, SubscriptionGone, send_webpush
from app.security import decrypt

NOW = datetime(2026, 11, 2, 12, tzinfo=KST)  # 월요일
SAT = date(2026, 11, 7)
SUN = date(2026, 11, 8)
TUE = date(2026, 11, 3)
ENDPOINT = "https://fcm.googleapis.com/fcm/send/abc123"
SUB = Subscription(ENDPOINT, "BNcRdreALRFXTkOOUHK1EtK2wtaz5Ry4YfYCA_0QTpQtUbVlUls0VJXg7A8u-Ts1XbjhazAkj7I99e8QcYP7DkM",
                   "tBHItJI5svbpez7KI4CCXg")
SUB_JSON = {"endpoint": ENDPOINT, "keys": {"p256dh": SUB.p256dh, "auth": SUB.auth}}


def device(n: int) -> Subscription:
    return Subscription(f"{ENDPOINT}-{n}", SUB.p256dh, SUB.auth)


class FakeSender:
    def __init__(self, error: Exception | None = None):
        self.sent: list[tuple[Subscription, Notice]] = []
        self.error = error

    def __call__(self, sub: Subscription, notice: Notice) -> None:
        if self.error:
            raise self.error
        self.sent.append((sub, notice))

    def text(self, i: int) -> str:
        notice = self.sent[i][1]
        return f"{notice.title}\n{notice.body}"


def add_slot(session, court_id, d, begin, status="available"):
    session.merge(Slot(court_id=court_id, date=d, begin=begin, end=f"{int(begin[:2]) + 2:02d}:00",
                       status=status, fetched_at=NOW.replace(tzinfo=None)))
    session.commit()


def cond(d_from=SAT, d_to=None, facilities=(), **kw):
    return Condition(d_from, d_to or d_from, list(facilities), **kw)


def make_alert(session, c=None, sub=SUB, now=NOW):
    return create_alert(session, sub, c or cond(), FakeSender(), now)


# 등록 검증

@pytest.mark.parametrize("endpoint", [
    "http://fcm.googleapis.com/fcm/send/abc",
    "https://fcm.googleapis.com.evil.test/fcm/send/abc",
    "https://evil.test/.push.apple.com/abc",
    "https://user@fcm.googleapis.com/fcm/send/abc",
    "https://fcm.googleapis.com:8443/fcm/send/abc",
    "https://localhost:8000/api/status",
    "http://127.0.0.1:8000/api/status",
])
def test_create_rejects_unknown_push_endpoint(session, endpoint):
    with pytest.raises(AlertError, match="구독 정보"):
        make_alert(session, sub=Subscription(endpoint, SUB.p256dh, SUB.auth))


@pytest.mark.parametrize("endpoint", [
    ENDPOINT,
    "https://updates.push.services.mozilla.com/wpush/v2/abc",
    "https://web.push.apple.com/QGuQyavXutnMei",
    "https://wns2-par02p.notify.windows.com/w/?token=abc",
])
def test_create_accepts_known_push_services(session, endpoint):
    make_alert(session, sub=Subscription(endpoint, SUB.p256dh, SUB.auth))


def test_create_rejects_bad_keys(session):
    with pytest.raises(AlertError, match="구독 정보"):
        make_alert(session, sub=Subscription(ENDPOINT, "not base64!", SUB.auth))


@pytest.mark.parametrize("c, message", [
    (cond(date(2026, 11, 1)), "62일"),
    (cond(date(2027, 1, 30)), "62일"),
    (cond(SAT, TUE), "앞섭니다"),
    (cond(TUE, TUE + timedelta(days=31)), "최대 31일"),
    (cond(time_from="25:00"), "HH:MM"),
    (cond(time_from="20:00", time_to="18:00"), "범위"),
    (cond(day_type="holiday"), "요일 구분"),
    (cond(facilities=["없는공원"]), "알 수 없는 시설"),
])
def test_create_validates_condition(session, c, message):
    with pytest.raises(AlertError, match=message):
        make_alert(session, c)


def test_create_stores_encrypted_subscription_and_sends_confirmation(session):
    sender = FakeSender()
    alert = create_alert(session, SUB, cond(SAT, SUN, ["여울공원", "왕배산", "여울공원"], day_type="weekend",
                                            time_from="18:00"), sender, NOW)
    assert alert.facilities == "여울공원,왕배산"
    assert ENDPOINT not in alert.subscription_enc
    assert Subscription.from_json(decrypt(alert.subscription_enc)) == SUB
    assert len(alert.token) >= 20
    assert sender.sent[0][0] == SUB
    assert "11/7(토)~11/8(일) · 주말·공휴일 · 여울공원·왕배산 · 18:00~ 시작" in sender.text(0)

    with pytest.raises(AlertError, match="이미 같은 조건"):
        make_alert(session, cond(SAT, SUN, ["왕배산", "여울공원"], day_type="weekend", time_from="18:00"))
    # 조건이 하나라도 다르면 별개의 알림이다.
    make_alert(session, cond(SAT, SUN, ["왕배산", "여울공원"], day_type="weekend"))


def test_create_limits_alerts_per_device(session):
    for i in range(alerts.MAX_ALERTS_PER_DEVICE):
        make_alert(session, cond(SAT + timedelta(days=i)))
    with pytest.raises(AlertError, match="10개까지"):
        make_alert(session, cond(TUE))
    make_alert(session, cond(TUE), sub=device(2))  # 다른 기기는 괜찮다.


def test_create_fails_when_push_does_not_work(session):
    with pytest.raises(AlertError, match="보내지 못했습니다"):
        create_alert(session, SUB, cond(), FakeSender(SubscriptionGone("410")), NOW)
    assert session.scalars(select(Alert)).all() == []


def test_create_notifies_existing_slots_immediately(session):
    add_slot(session, 231, SAT, "12:00")
    sender = FakeSender()
    create_alert(session, SUB, cond(facilities=["왕배산"]), sender, NOW)
    assert len(sender.sent) == 2  # 등록 확인 + 이미 있는 빈자리
    assert "왕배산 2번" in sender.text(1)
    # 다음 수집 때 같은 자리를 또 보내지 않는다.
    check_alerts(session, sender, NOW)
    assert len(sender.sent) == 2


# 확인·발송

def test_check_notifies_only_new_matching_slots(session):
    make_alert(session, cond(facilities=["왕배산"]))
    add_slot(session, 230, SAT, "08:00")  # 왕배산
    add_slot(session, 246, SAT, "08:00")  # 중동: 조건 밖
    add_slot(session, 231, SAT, "10:00", status="reserved")

    sender = FakeSender()
    assert check_alerts(session, sender, NOW) == {"sent": 1, "failed": 0, "removed": 0}
    assert "왕배산 1번" in sender.text(0)
    assert "중동" not in sender.text(0)
    # 한 자리면 그 코트의 공식 예약 페이지를 연다.
    assert sender.sent[0][1].url.endswith("230")

    # 같은 상태로 다시 확인하면 보내지 않는다.
    check_alerts(session, sender, NOW)
    assert len(sender.sent) == 1

    # 새로 빈 자리만 보낸다.
    add_slot(session, 231, SAT, "10:00")
    check_alerts(session, sender, NOW)
    assert len(sender.sent) == 2
    assert "왕배산 2번" in sender.text(1) and "왕배산 1번" not in sender.text(1)

    # 예약됐다가 다시 비면 또 알린다.
    add_slot(session, 230, SAT, "08:00", status="reserved")
    check_alerts(session, sender, NOW)
    add_slot(session, 230, SAT, "08:00")
    check_alerts(session, sender, NOW)
    assert len(sender.sent) == 3


def test_check_reminds_still_empty_slots_every_interval(session):
    alert = make_alert(session, cond(facilities=["왕배산"]))
    add_slot(session, 230, SAT, "08:00")
    sender = FakeSender()
    after = lambda minutes: NOW + timedelta(minutes=minutes)

    check_alerts(session, sender, NOW)
    assert sender.sent[0][1].title == "🎾 빈 코트 1건"
    check_alerts(session, sender, after(25))  # 아직 30분이 안 지났다.
    assert len(sender.sent) == 1

    check_alerts(session, sender, after(30))
    assert sender.sent[1][1].title == "🎾 아직 비어 있는 코트 1건"
    check_alerts(session, sender, after(40))
    assert len(sender.sent) == 2

    # 새 자리는 간격과 관계없이 바로, 새 자리만 보낸다. 재알림 시계도 여기서 다시 시작한다.
    add_slot(session, 231, SAT, "10:00")
    check_alerts(session, sender, after(45))
    assert sender.sent[2][1].title == "🎾 빈 코트 1건" and "왕배산 2번" in sender.text(2)
    check_alerts(session, sender, after(70))
    assert len(sender.sent) == 3
    check_alerts(session, sender, after(75))
    assert sender.sent[3][1].title == "🎾 아직 비어 있는 코트 2건"

    # 모든 알림에 이 알림의 토큰이 실려 '이 알림 끄기' 버튼이 쓸 수 있다.
    assert {notice.token for _, notice in sender.sent} == {alert.token}


def test_check_no_reminder_when_nothing_empty(session):
    make_alert(session)
    sender = FakeSender()
    check_alerts(session, sender, NOW + timedelta(hours=2))
    assert sender.sent == []


def test_create_confirmation_carries_token(session):
    sender = FakeSender()
    alert = create_alert(session, SUB, cond(), sender, NOW)
    assert sender.sent[0][1].token == alert.token


def test_check_range_day_type_and_time(session):
    # 화~일 중 주말만, 10~14시 시작만
    make_alert(session, cond(TUE, SUN, day_type="weekend", time_from="10:00", time_to="14:00"))
    add_slot(session, 230, TUE, "20:00")  # 평일이라 제외
    add_slot(session, 230, SAT, "08:00")  # 시각 범위 밖
    add_slot(session, 230, SAT, "14:00")  # 범위 끝 포함
    add_slot(session, 231, SUN, "10:00")
    sender = FakeSender()
    check_alerts(session, sender, NOW)
    msg = sender.text(0)
    assert "11/3" not in msg and "08:00" not in msg
    assert msg.index("11/7(토) 14:00–16:00") < msg.index("11/8(일) 10:00–12:00")
    # 여러 자리면 우리 사이트 목록을 연다.
    assert sender.sent[0][1].url == "/"


def test_notice_shows_count_beyond_max_lines(session):
    make_alert(session, cond(SAT))
    for begin in ["06:00", "08:00", "10:00", "12:00", "14:00", "16:00", "18:00"]:
        add_slot(session, 230, SAT, begin)
    sender = FakeSender()
    check_alerts(session, sender, NOW)
    notice = sender.sent[0][1]
    assert notice.title == "🎾 빈 코트 7건"
    assert len(notice.body.splitlines()) == alerts.MAX_LINES + 1 and notice.body.endswith("외 2건")


def test_check_applies_weekday_time_rule(session):
    make_alert(session, cond(TUE))
    add_slot(session, 230, TUE, "08:00")
    sender = FakeSender()
    check_alerts(session, sender, NOW)
    assert sender.sent == []
    add_slot(session, 230, TUE, "20:00")
    check_alerts(session, sender, NOW)
    assert len(sender.sent) == 1


def test_check_skips_unopened_month(session):
    now = datetime(2026, 10, 20, 12, tzinfo=KST)  # 11월은 10/27 10시에 열린다.
    make_alert(session, now=now)
    add_slot(session, 230, SAT, "08:00")
    sender = FakeSender()
    check_alerts(session, sender, now)
    assert sender.sent == []
    check_alerts(session, sender, datetime(2026, 10, 27, 10, tzinfo=KST))
    assert len(sender.sent) == 1


def test_check_removes_expired_and_unsubscribed_alerts(session):
    make_alert(session, cond(date(2026, 11, 2)))
    make_alert(session, cond(date(2026, 11, 2), SAT))  # 기간이 아직 남아 있다.
    make_alert(session, cond(SAT, facilities=["중동"]))
    add_slot(session, 230, SAT, "08:00")
    result = check_alerts(session, FakeSender(SubscriptionGone("410")), datetime(2026, 11, 3, 9, tzinfo=KST))
    # 지난 알림 1개 삭제, 보낼 게 있던 알림 1개는 구독이 사라져 삭제, 보낼 게 없던 중동 알림은 남는다.
    assert result == {"sent": 0, "failed": 0, "removed": 2}
    assert [a.facilities for a in session.scalars(select(Alert))] == ["중동"]


def test_check_removes_alert_when_key_changed(session):
    alert = make_alert(session)
    alert.subscription_enc = "복호화할 수 없는 값"
    session.commit()
    add_slot(session, 230, SAT, "08:00")
    assert check_alerts(session, FakeSender(), NOW)["removed"] == 1


def test_check_retries_after_send_failure(session):
    make_alert(session)
    add_slot(session, 230, SAT, "08:00")
    assert check_alerts(session, FakeSender(NotifyError("500")), NOW)["failed"] == 1
    sender = FakeSender()
    check_alerts(session, sender, NOW)
    assert len(sender.sent) == 1


def test_alert_targets(session):
    make_alert(session, cond(date(2026, 11, 29), date(2026, 12, 2), ["여울공원"]))
    make_alert(session, cond(SAT, facilities=["중동"]))
    targets = alert_targets(session, [(2026, 11), (2026, 12)], NOW.date())
    assert targets == {(c, 2026, m) for c in (193, 195, 196) for m in (11, 12)} | {(245, 2026, 11), (246, 2026, 11)}
    assert alert_targets(session, [(2026, 10)], NOW.date()) == set()


def test_send_webpush_maps_status(monkeypatch):
    calls = []

    def fake_webpush(status):
        def send(subscription_info, **kw):
            calls.append((subscription_info, kw))
            if status > 202:
                res = requests.Response()
                res.status_code = status
                raise push.WebPushException("fail", response=res)
        return send

    monkeypatch.setattr(push, "webpush", fake_webpush(201))
    send_webpush(SUB, Notice("제목", "본문", "/x"))
    info, kw = calls[0]
    assert info == SUB_JSON
    assert kw["ttl"] == 1800 and kw["headers"]["Urgency"] == "high"
    assert '"url": "/x"' in kw["data"]
    send_webpush(SUB, Notice("제목", "본문", "/x", "tok123"))
    assert '"token": "tok123"' in calls[1][1]["data"]

    for status in (404, 410):
        monkeypatch.setattr(push, "webpush", fake_webpush(status))
        with pytest.raises(SubscriptionGone):
            send_webpush(SUB, Notice("제목", "본문"))
    monkeypatch.setattr(push, "webpush", fake_webpush(429))
    with pytest.raises(NotifyError) as e:
        send_webpush(SUB, Notice("제목", "본문"))
    assert not isinstance(e.value, SubscriptionGone)


def test_public_key_is_uncompressed_p256_point():
    import base64

    key = push.public_key()
    raw = base64.urlsafe_b64decode(key + "=" * (-len(key) % 4))
    assert len(raw) == 65 and raw[0] == 4


# API

def test_rate_limiter():
    limiter = RateLimiter(limit=2, window_sec=60)
    assert limiter.allow("a", 0) and limiter.allow("a", 1)
    assert not limiter.allow("a", 2)
    assert limiter.allow("b", 2)  # 키(IP)마다 따로 센다.
    assert limiter.allow("a", 60.5)  # 창이 지나면 다시 허용


@pytest.fixture
def api(session):
    sender = FakeSender()
    app.dependency_overrides[get_session] = lambda: session
    app.dependency_overrides[get_sender] = lambda: sender
    yield TestClient(app)
    app.dependency_overrides.clear()


def test_alert_api_flow(api):
    d = now_kst().date()
    res = api.post("/api/alerts", json={"subscription": SUB_JSON, "date_from": d.isoformat(), "facilities": ["왕배산"],
                                        "day_type": "weekend", "time_from": "18:00", "time_to": ""})
    assert res.status_code == 201
    body = res.json()
    assert "subscription" not in body and "subscription_enc" not in body and ENDPOINT not in res.text
    assert body["date_to"] == d.isoformat() and body["time_to"] is None
    token = body["token"]

    bad = {**SUB_JSON, "endpoint": "https://x.test"}
    assert api.post("/api/alerts", json={"subscription": bad, "date_from": d.isoformat()}).status_code == 422

    listed = api.get("/api/alerts", params={"token": [token, "없는토큰"]}).json()
    assert [a["facilities"] for a in listed] == [["왕배산"]]
    assert api.get("/api/alerts").json() == []

    assert api.delete(f"/api/alerts/{token}").status_code == 204
    assert api.delete(f"/api/alerts/{token}").status_code == 404


def test_push_public_key_api(api):
    assert api.get("/api/push/public-key").json() == {"public_key": push.public_key()}


def test_alert_api_rate_limit(api):
    body = {"subscription": {**SUB_JSON, "endpoint": "https://x.test"}, "date_from": now_kst().date().isoformat()}
    codes = [api.post("/api/alerts", json=body).status_code for _ in range(11)]
    assert codes == [422] * 10 + [429]
