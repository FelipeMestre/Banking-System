"""add outbox_events table for Debezium CDC

Revision ID: 5d1c0b7e9a42
Revises: afbd19e21814
Create Date: 2026-12-08 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB, UUID as PgUUID

revision: str = "5d1c0b7e9a42"
down_revision: Union[str, Sequence[str], None] = "afbd19e21814"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "outbox_events",
        # No server default: the application generates the id so the same
        # value can travel inside the payload as `event_id`.
        sa.Column("id", PgUUID(as_uuid=True), primary_key=True),
        sa.Column("aggregate_type", sa.String(length=30), nullable=False),
        sa.Column("aggregate_id", sa.String(length=64), nullable=False),
        sa.Column("event_type", sa.String(length=50), nullable=False),
        sa.Column("payload", JSONB, nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.CheckConstraint(
            "aggregate_type IN ('customer','account','card-account')",
            name="outbox_events_aggregate_type_check",
        ),
    )
    op.create_index("outbox_events_created_at_idx", "outbox_events", ["created_at"])


def downgrade() -> None:
    op.drop_index("outbox_events_created_at_idx", table_name="outbox_events")
    op.drop_table("outbox_events")
