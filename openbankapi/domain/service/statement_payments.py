"""How much of what a customer has paid belongs to one statement.

Not a date range on purpose. A statement is due after the next period has
started, so ranges that begin at `period_start` count a payment twice, and
ranges that end at the due date lose one made later that day, after the hourly
batch has already finalized the statement.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal

from ..model import Statement
from ...infra.database.interfaces.card_movement_repository import ICardMovementRepository
from ...infra.database.interfaces.statement_repository import IStatementRepository


async def paid_towards(
    statement: Statement,
    through: date,
    statements: IStatementRepository,
    card_movements: ICardMovementRepository,
) -> Decimal:
    """Everything paid through that day, minus what earlier statements took."""
    paid = await card_movements.sum_payments(statement.card_account_id, date.min, through)
    already_counted = await statements.sum_paid_before(statement.card_account_id, statement.period_end)
    return max(paid - already_counted, Decimal("0"))
