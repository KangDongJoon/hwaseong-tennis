from datetime import date

import sqlalchemy as sa
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from sqlalchemy.pool import StaticPool

from app import models  # noqa: F401
from app.config import BACKEND_DIR
from app.db import Base, init_db
from app.security import decrypt, keyed_hash

HOOK = "https://discord.com/api/webhooks/1/abc"


def memory_engine():
    return sa.create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)


def alembic(engine, fn, revision):
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    with engine.begin() as conn:
        cfg.attributes["connection"] = conn
        fn(cfg, revision)


def make_legacy(engine, revision):
    """Alembic 도입 전 create_all로 만든 DB를 흉내 낸다: 테이블은 있고 버전 기록은 없다."""
    alembic(engine, command.upgrade, revision)
    with engine.begin() as conn:
        conn.execute(sa.text("DROP TABLE alembic_version"))


def test_migrations_match_models():
    engine = memory_engine()
    init_db(engine)
    with engine.connect() as conn:
        # 모델을 고치고 마이그레이션을 빠뜨리면 여기서 차이가 나온다.
        assert compare_metadata(MigrationContext.configure(conn), Base.metadata) == []


def test_legacy_db_without_alerts():
    engine = memory_engine()
    make_legacy(engine, "0001")
    init_db(engine)
    assert "alerts" in sa.inspect(engine).get_table_names()


def test_legacy_alerts_are_migrated_and_encrypted():
    engine = memory_engine()
    make_legacy(engine, "0002")
    with engine.begin() as conn:
        conn.execute(sa.text(
            "INSERT INTO alerts (token, webhook_url, date, facilities, notified, created_at) "
            "VALUES ('t1', :url, '2026-11-01', '왕배산', '231/12:00', '2026-10-28 20:37:57')"
        ), {"url": HOOK})

    # 0004가 디스코드 알림을 지우므로 0003까지만 올려서 변환 결과를 본다.
    alembic(engine, command.stamp, "0002")
    alembic(engine, command.upgrade, "0003")

    with engine.connect() as conn:
        row = conn.execute(sa.text("SELECT * FROM alerts")).mappings().one()
    assert decrypt(row["webhook_enc"]) == HOOK
    assert row["webhook_hash"] == keyed_hash(HOOK)
    assert (row["date_from"], row["date_to"], row["day_type"]) == ("2026-11-01", "2026-11-01", "all")
    assert row["notified"] == ""  # 키 형식이 바뀌어 비운다.

    # 되돌리기도 동작해야 한다.
    alembic(engine, command.downgrade, "0002")
    with engine.connect() as conn:
        row = conn.execute(sa.text("SELECT webhook_url, date FROM alerts")).one()
    assert row == (HOOK, date(2026, 11, 1).isoformat())


def test_web_push_migration_drops_discord_alerts():
    engine = memory_engine()
    alembic(engine, command.upgrade, "0003")
    with engine.begin() as conn:
        conn.execute(sa.text(
            "INSERT INTO alerts (token, webhook_enc, webhook_hash, date_from, date_to, facilities, day_type, notified, "
            "created_at) VALUES ('t1', 'enc', 'hash', '2026-11-01', '2026-11-01', '', 'all', '', '2026-10-28 20:37:57')"
        ))

    init_db(engine)
    columns = {c["name"] for c in sa.inspect(engine).get_columns("alerts")}
    assert {"subscription_enc", "endpoint_hash"} <= columns and "webhook_enc" not in columns
    with engine.connect() as conn:
        # 디스코드 웹훅은 푸시 구독으로 옮길 수 없어 지운다.
        assert conn.execute(sa.text("SELECT count(*) FROM alerts")).scalar() == 0

    alembic(engine, command.downgrade, "0003")
    assert "webhook_hash" in {c["name"] for c in sa.inspect(engine).get_columns("alerts")}
