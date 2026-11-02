"""하루 단위 고유 방문자를 세는 visits 테이블

Revision ID: 0006
Revises: 0005
Create Date: 2026-11-03
"""

import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "visits",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("visitor_hash", sa.String(64), nullable=False),
        sa.Column("views", sa.Integer(), nullable=False),
        sa.UniqueConstraint("date", "visitor_hash", name="uq_visits_date_visitor"),
    )


def downgrade() -> None:
    op.drop_table("visits")
