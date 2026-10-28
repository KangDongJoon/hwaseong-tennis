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


def make_item(sor_date, begin, end, status=None, pay=None):
    return {
        "sorDate": sor_date,
        "stadiumBeginHm": begin,
        "stadiumEndHm": end,
        "applyStatusCd": status,
        "payDivCd": pay,
        "applicantNm": "홍*동" if status else None,
    }
