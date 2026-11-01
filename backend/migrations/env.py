from alembic import context

from app import models  # noqa: F401  테이블 등록
from app.config import settings
from app.db import Base, make_engine

config = context.config
target_metadata = Base.metadata


def run(connection) -> None:
    # SQLite는 ALTER TABLE이 제한적이라, 새 테이블을 만들어 옮기는 batch 모드를 쓴다.
    context.configure(connection=connection, target_metadata=target_metadata, render_as_batch=True)
    with context.begin_transaction():
        context.run_migrations()


if context.is_offline_mode():
    context.configure(url=settings.db_url, target_metadata=target_metadata, render_as_batch=True, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()
elif (connection := config.attributes.get("connection")) is not None:
    # init_db()가 넘겨준 연결 (테스트의 메모리 DB 포함)
    run(connection)
else:
    with make_engine(settings.db_url).connect() as connection:
        run(connection)
