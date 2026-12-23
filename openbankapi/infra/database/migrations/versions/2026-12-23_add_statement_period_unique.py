"""one statement per card account and period

Fails if duplicates already exist, on purpose: which of two statements is the
real one is a billing decision, not something a migration should delete.

Revision ID: 8c3e5a1f0d27
Revises: 5d1c0b7e9a42
Create Date: 2026-12-23 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op

revision: str = "8c3e5a1f0d27"
down_revision: Union[str, Sequence[str], None] = "5d1c0b7e9a42"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

CONSTRAINT = "statements_card_account_id_period_end_key"


def upgrade() -> None:
    op.create_unique_constraint(CONSTRAINT, "statements", ["card_account_id", "period_end"])


def downgrade() -> None:
    op.drop_constraint(CONSTRAINT, "statements", type_="unique")
