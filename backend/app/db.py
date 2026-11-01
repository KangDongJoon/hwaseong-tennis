from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from app.config import BACKEND_DIR, settings


class Base(DeclarativeBase):
    pass


def make_engine(url: str):
    if url.startswith("sqlite:///") and not url.startswith("sqlite:///:memory:"):
        Path(url.removeprefix("sqlite:///")).parent.mkdir(parents=True, exist_ok=True)
    return create_engine(url, connect_args={"check_same_thread": False} if url.startswith("sqlite") else {})


engine = make_engine(settings.db_url)
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)


def legacy_revision(tables: set[str]) -> str | None:
    """Alembic 도입 전(create_all 시절)에 만든 DB가 어느 마이그레이션 단계에 해당하는지."""
    if "alembic_version" in tables or "slots" not in tables:
        return None
    return "0002" if "alerts" in tables else "0001"


def init_db(bind=engine) -> None:
    """스키마를 마이그레이션으로 최신 버전까지 올린다. 새 DB면 처음부터 만든다."""
    from alembic import command
    from alembic.config import Config
    from sqlalchemy import inspect

    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    with bind.begin() as conn:
        cfg.attributes["connection"] = conn
        legacy = legacy_revision(set(inspect(conn).get_table_names()))
        if legacy:
            # 테이블은 이미 있으니 새로 만들지 않고, "이 단계까지 적용됨"으로 표시만 한다.
            command.stamp(cfg, legacy)
        command.upgrade(cfg, "head")
