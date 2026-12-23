"""Interest and late fees arrive from the billing batch through
`card-account-lifecycle` and use up credit like a purchase does."""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import card_domain as domain
import pytest

NOW = datetime(2026, 12, 23, tzinfo=timezone.utc)


def _charge(event_type="late_fee_charged", **overrides):
    return {
        "event_id": "charge-1",
        "type": event_type,
        "occurred_at": NOW.isoformat(),
        "card_account_id": "acct-1",
        "amount_usd": 3500,
        **overrides,
    }


@pytest.mark.parametrize("event_type", ["late_fee_charged", "interest_charged"])
def test_a_charge_raises_used_credit_and_publishes_the_balance(event_type):
    decision = domain.decide(domain.CardState(used_credit=10000), _charge(event_type), NOW)

    assert decision.new_used_credit == 13500
    assert decision.dedup_keys == ("charge-1",)
    assert decision.card_balance_events == (
        {"card_account_id": "acct-1", "used_credit": 13500, "ts": NOW.isoformat()},
    )
    assert decision.card_events == decision.status_events == decision.payment_status_events == ()


def test_a_redelivered_charge_is_a_noop():
    state = domain.CardState(used_credit=13500, processed=frozenset({"charge-1"}))
    assert domain.decide(state, _charge(), NOW) == domain.Decision.noop()


def test_a_purchase_is_declined_once_a_charge_has_used_the_credit():
    purchase = {
        "type": "purchase_requested", "request_id": "req-1", "card_id": "card-1",
        "card_account_id": "acct-1", "amount_usd": 90000, "credit_limit": 100000,
    }
    before = domain.decide(domain.CardState(used_credit=10000), purchase, NOW)
    charged = domain.decide(domain.CardState(used_credit=10000), _charge(), NOW).new_used_credit
    after = domain.decide(domain.CardState(used_credit=charged), purchase, NOW)

    assert before.status_events[0]["status"] == "approved"
    assert after.status_events[0]["status"] == "declined"


def test_the_job_reads_the_lifecycle_topic_and_admits_both_charges():
    text = (Path(__file__).resolve().parents[1] / "job.py").read_text()
    assert ".set_topics(CARD_EVENTS_TOPIC, CARD_ACCOUNT_LIFECYCLE_TOPIC)" in text
    assert "*CARD_CHARGES" in text
