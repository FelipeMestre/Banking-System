"""The heartbeat only works if three settings in two files agree, and getting it
wrong is silent: the connector stays RUNNING while Postgres keeps every WAL
segment. See docs/debezium-heartbeat.md."""
from __future__ import annotations

import json
import re
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
_CONNECTOR = json.loads((_ROOT / "debezium" / "outbox-connector.json").read_text())
_COMPOSE = (_ROOT / "docker-compose.yml").read_text()


def _emitted_message() -> tuple[str, str]:
    query = _CONNECTOR["heartbeat.action.query"]
    match = re.search(r"pg_logical_emit_message\((true|false), '([^']+)'", query)
    assert match, f"the heartbeat must write to the WAL, got: {query}"
    return match.group(1), match.group(2)


def test_every_heartbeat_writes_a_transactional_wal_message():
    transactional, _ = _emitted_message()

    assert int(_CONNECTOR["heartbeat.interval.ms"]) > 0
    assert transactional == "true"  # a non-transactional message does not advance the slot


def test_the_heartbeat_message_is_not_sent_to_a_topic_that_does_not_exist():
    _, prefix = _emitted_message()

    assert prefix in _CONNECTOR["message.prefix.exclude.list"].split(",")


def test_kafka_init_creates_the_heartbeat_topic():
    """Broker auto-create is off, and a missing topic blocks the connector."""
    assert f"--topic __debezium-heartbeat.{_CONNECTOR['topic.prefix']} " in _COMPOSE
