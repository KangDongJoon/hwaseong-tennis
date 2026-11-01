"""기준 스키마: 슬롯 캐시와 수집 기록

Alembic 도입 전 create_all로 만들던 테이블 그대로다.

Revision ID: 0001
Revises:
Create Date: 2026-10-28
"""

import sqlalchemy as sa
from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "slots",
        sa.Column("court_id", sa.Integer(), primary_key=True),
        sa.Column("date", sa.Date(), primary_key=True),
        sa.Column("begin", sa.String(5), primary_key=True),
        sa.Column("end", sa.String(5), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("fetched_at", sa.DateTime(), nullable=False),
    )
    op.create_table(
        "fetch_logs",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("court_id", sa.Integer(), nullable=False),
        sa.Column("year_month", sa.String(7), nullable=False),
        sa.Column("ok", sa.Boolean(), nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("fetched_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_fetch_logs_court_id", "fetch_logs", ["court_id"])
    op.create_index("ix_fetch_logs_fetched_at", "fetch_logs", ["fetched_at"])


def downgrade() -> None:
    op.drop_table("fetch_logs")
    op.drop_table("slots")
