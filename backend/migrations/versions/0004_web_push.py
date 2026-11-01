"""알림 수신처를 디스코드 웹훅에서 웹 푸시 구독으로 바꾼다

- webhook_enc → subscription_enc (구독 정보 JSON 암호문)
- webhook_hash → endpoint_hash (같은 기기인지 비교)
- 디스코드 웹훅은 푸시 구독으로 옮길 방법이 없어 기존 알림은 지운다. 되돌릴 때도 같은 이유로 지운다.

Revision ID: 0004
Revises: 0003
Create Date: 2026-10-30
"""

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(sa.text("DELETE FROM alerts"))
    with op.batch_alter_table("alerts") as b:
        b.drop_index("ix_alerts_webhook_hash")
        b.alter_column("webhook_enc", new_column_name="subscription_enc")
        b.alter_column("webhook_hash", new_column_name="endpoint_hash")
    # 이름을 바꾼 컬럼의 인덱스는 같은 batch 안에서 만들 수 없어 따로 만든다.
    op.create_index("ix_alerts_endpoint_hash", "alerts", ["endpoint_hash"])


def downgrade() -> None:
    op.execute(sa.text("DELETE FROM alerts"))
    with op.batch_alter_table("alerts") as b:
        b.drop_index("ix_alerts_endpoint_hash")
        b.alter_column("subscription_enc", new_column_name="webhook_enc")
        b.alter_column("endpoint_hash", new_column_name="webhook_hash")
    op.create_index("ix_alerts_webhook_hash", "alerts", ["webhook_hash"])
