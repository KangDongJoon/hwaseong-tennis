"""알림 조건 확장(기간·요일·시작 시각)과 웹훅 주소 암호화

- date → date_from으로 바꾸고 date_to를 추가한다. 기존 알림은 하루짜리 기간이 된다.
- webhook_url(평문) → webhook_enc(암호문) + webhook_hash(비교용)
- notified 키 형식이 "court/begin"에서 "date/court/begin"으로 바뀌어 비운다.
  그래서 기존 알림은 지금 비어 있는 자리를 한 번 더 받을 수 있다.

Revision ID: 0003
Revises: 0002
Create Date: 2026-10-28
"""

import sqlalchemy as sa
from alembic import op

from app.security import decrypt, encrypt
from app.security import keyed_hash as webhook_hash

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

alerts = sa.table(
    "alerts",
    sa.column("id"),
    sa.column("webhook_enc"),
    sa.column("webhook_hash"),
    sa.column("date_from"),
    sa.column("date_to"),
    sa.column("notified"),
)


def upgrade() -> None:
    with op.batch_alter_table("alerts") as b:
        b.drop_index("ix_alerts_date")
        b.alter_column("date", new_column_name="date_from")
        b.alter_column("webhook_url", new_column_name="webhook_enc")
        b.add_column(sa.Column("date_to", sa.Date(), nullable=True))
        b.add_column(sa.Column("webhook_hash", sa.String(64), nullable=True))
        b.add_column(sa.Column("day_type", sa.String(8), nullable=False, server_default="all"))
        b.add_column(sa.Column("time_from", sa.String(5), nullable=True))
        b.add_column(sa.Column("time_to", sa.String(5), nullable=True))

    # 기존 행을 새 형식으로 옮긴다. 스키마 변경과 데이터 변환을 한 마이그레이션에서 처리한다.
    conn = op.get_bind()
    for row in conn.execute(sa.select(alerts.c.id, alerts.c.webhook_enc, alerts.c.date_from)).all():
        conn.execute(
            alerts.update()
            .where(alerts.c.id == row.id)
            .values(webhook_enc=encrypt(row.webhook_enc), webhook_hash=webhook_hash(row.webhook_enc),
                    date_to=row.date_from, notified="")
        )

    with op.batch_alter_table("alerts") as b:
        b.alter_column("date_to", existing_type=sa.Date(), nullable=False)
        b.alter_column("webhook_hash", existing_type=sa.String(64), nullable=False)
        b.alter_column("day_type", existing_type=sa.String(8), server_default=None)
        b.create_index("ix_alerts_date_to", ["date_to"])
        b.create_index("ix_alerts_webhook_hash", ["webhook_hash"])


def downgrade() -> None:
    conn = op.get_bind()
    for row in conn.execute(sa.select(alerts.c.id, alerts.c.webhook_enc)).all():
        conn.execute(alerts.update().where(alerts.c.id == row.id).values(webhook_enc=decrypt(row.webhook_enc), notified=""))
    with op.batch_alter_table("alerts") as b:
        b.drop_index("ix_alerts_date_to")
        b.drop_index("ix_alerts_webhook_hash")
        b.drop_column("date_to")
        b.drop_column("webhook_hash")
        b.drop_column("day_type")
        b.drop_column("time_from")
        b.drop_column("time_to")
        b.alter_column("date_from", new_column_name="date")
        b.alter_column("webhook_enc", new_column_name="webhook_url")
    # 이름을 바꾼 컬럼의 인덱스는 같은 batch 안에서 만들 수 없어 따로 만든다.
    op.create_index("ix_alerts_date", "alerts", ["date"])
