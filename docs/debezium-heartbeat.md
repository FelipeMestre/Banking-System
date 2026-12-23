# Decision: a heartbeat that writes to the WAL for the outbox connector

- **Date**: 2026-12-23
- **Status**: accepted
- **Applies to**: `debezium/outbox-connector.json`, `kafka-init` in `docker-compose.yml`

## Problem

Debezium reads the Postgres WAL through a replication slot, which works like a
bookmark: Postgres keeps every WAL segment after it until Debezium confirms
having read further. That is what makes a Debezium outage lossless, and it also
means that **a bookmark that does not move fills the disk**.

The bookmark stops in two situations:

1. **Debezium is down.** Expected, and it recovers when it comes back.
2. **Debezium is healthy but has nothing to read.** The publication covers only
   `outbox_events`, which changes when master data changes. The workers write
   balances and transactions all the time in the same database. Postgres filters
   those changes out before sending them, so Debezium receives nothing it could
   confirm, and the WAL they produce is kept.

The second case is the dangerous one, because everything looks fine: the
connector reports `RUNNING` and the slot is active.

## Decision

Every 10 seconds the connector writes a small message of its own to the WAL,
reads it back and confirms its position:

```json
"heartbeat.interval.ms": "10000",
"heartbeat.action.query": "SELECT pg_logical_emit_message(true, 'debezium-heartbeat', '')",
"message.prefix.exclude.list": "debezium-heartbeat"
```

- `pg_logical_emit_message` is a Postgres function that writes to the WAL
  without touching any table.
- The first argument must be `true` (transactional). See the measurements.
- The prefix is excluded so the message is not published to Kafka.
- `kafka-init` creates `__debezium-heartbeat.openbank`, the topic the heartbeat
  itself goes to. Broker auto-create is off, and **a missing topic blocks the
  connector while it still reports `RUNNING`** (only producer warnings in the
  log).

## Measurements

Postgres 16.15, Debezium 3.7.1. Each option ran in its own database, with a real
outbox event, a connector restart, and then about 76 MB of WAL that no captured
table produced. The value is the WAL not yet confirmed after 149 seconds.

| Option | Unconfirmed WAL | Verdict |
|--------|-----------------|---------|
| No heartbeat (control) | 76 MB, only grows | the problem |
| `heartbeat.interval.ms` alone | 76 MB, only grows | same as no heartbeat |
| Non-transactional WAL message | 76 MB, only grows | does not help |
| **Transactional WAL message** | drops every minute | **chosen** |
| Upsert into a heartbeat table | drops every minute | works, more parts |

Every option delivered the events written before and after exactly once.

On the real connector, 225 MB of retained WAL was released at the first
confirmation, and the backlog kept dropping about once a minute under constant
load.

**Expect a sawtooth, not zero.** Kafka Connect saves offsets every 60 seconds
(`offset.flush.interval.ms`), and the slot only moves then. Up to a minute of WAL
is always pending. A measurement shorter than two minutes proves nothing.

## Alternatives

- **`heartbeat.interval.ms` alone.** Debezium's documentation suggests it for
  this case, but in this setup it had no effect.
- **A heartbeat table.** This is the approach the documentation describes in
  detail, and it works equally well. It needs a table and its migration, a second
  table in the publication, and a filter so its rows do not reach the outbox
  router. It is the fallback if a future version stops confirming WAL messages.
- **`lsn.flush.mode=connector_and_driver`.** Avoids the extra write, but it is a
  Technology Preview feature and can move the slot past the stored offset. Not
  measured in isolation.
- **`max_slot_wal_keep_size`.** Complements this decision, it does not replace
  it. It caps the disk usage by invalidating the slot, which loses events that
  were not read yet. Not configured.

## Checking it

```sql
SELECT slot_name, active, wal_status,
       pg_size_pretty(pg_wal_lsn_diff(pg_current_wal_lsn(), confirmed_flush_lsn)) AS unconfirmed
FROM pg_replication_slots;
```

`unconfirmed` should drop about once a minute. If it only grows for several
minutes, look for `UNKNOWN_TOPIC_OR_PARTITION` in the `kafka-connect` log first.

`openbankapi/tests/test_outbox_connector_config.py` checks that the message is
transactional, that its prefix is excluded and that the heartbeat topic is
created, since getting any of them wrong fails silently.

## Not covered

- While `kafka-connect` is stopped the WAL still grows. Nothing alerts on it.
- Nothing limits how much WAL the slot may retain.
