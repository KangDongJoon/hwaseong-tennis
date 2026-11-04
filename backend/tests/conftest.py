import os

# app을 불러오기 전에 정해야 설정에 반영된다. 테스트가 data/secret.key, data/vapid_private.pem을 만들지 않게 한다.
os.environ.setdefault("ALERT_SECRET_KEY", "dGVzdC1rZXktdGVzdC1rZXktdGVzdC1rZXktdGVzdDE=")
os.environ.setdefault("VAPID_PRIVATE_KEY", "m97pVoOMgQuVLkvhxz-VdeevuLxYm-RuofChK4d9bls")

import pytest
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from sqlalchemy import create_engine

from app import collector
from app.db import init_db


@pytest.fixture
def session():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    init_db(engine)
    with sessionmaker(bind=engine)() as s:
        yield s


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch):
    monkeypatch.setattr(collector.time, "sleep", lambda _: None)


@pytest.fixture(autouse=True)
def reset_rate_limit():
    from app.api import alert_limiter, chat_limiter

    alert_limiter.reset()
    chat_limiter.reset()


def make_item(sor_date, begin, end, status=None, pay=None):
    return {
        "sorDate": sor_date,
        "stadiumBeginHm": begin,
        "stadiumEndHm": end,
        "applyStatusCd": status,
        "payDivCd": pay,
        "applicantNm": "홍*동" if status else None,
    }
