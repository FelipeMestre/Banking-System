# Sign-up: architecture and security changes

This document explains what changed so a new user can sign up and get a
customer, accounts and a credit card in one step: the architecture change that
publishes master data through **CDC**, the sign-up itself, and the **security
fixes** that building it uncovered.

It spans five stacked pull requests:

| PR | Branch | What it delivers |
|----|--------|------------------|
| #33 | `feature/outbox-cdc-1-outbox` | Transactional outbox + Debezium CDC |
| #34 | `feature/outbox-cdc-2-admin-onboarding` | Admin onboarding wizard |
| #35 | `feature/outbox-cdc-3-self-service-signup` | Atomic self-service sign-up |
| #36 | `feature/outbox-cdc-4-customer-access` | Customer access by ownership |
| #37 | `feature/outbox-cdc-5-ws-security` | Owner-only request status, ticketed websockets |

---

## 1. Architecture change: master data reaches Kafka through CDC

### The problem: master data never left Postgres

Payments were already event-driven: the API publishes a command to Kafka, Flink
decides it, workers project the result into Postgres. Master data was not.
Creating or changing a customer, an account, a card account or a card only
wrote Postgres, so nothing else in the system could react to it.

Publishing from the request (`INSERT` then `producer.publish`) would be a
**dual write**. The two systems share no transaction, so whatever the order,
a crash between the two steps either loses the event or publishes one for a
row that never committed.

### Why Postgres first, not Kafka first

The alternative was to route sign-up through Kafka and Flink like a transfer:
publish `account_requested`, let Flink create it, let a worker write the row.
It was rejected for master data:

- **Flink has nothing to decide.** Flink is here to serialize *contested*
  state (two transfers competing for one balance). A new account has no prior
  state and nothing competing for it; Flink already initialises an unseen
  account's ledger at 0.
- **Creation needs global checks.** "The customer exists", "the
  identification number is unique" span many keys. A stream keyed by one
  account cannot answer them; a Postgres `UNIQUE` constraint can.
- **It would split authority.** The codebase already treats Postgres as the
  source of truth for master data (the card limit travels on every purchase
  event) and Flink as the owner of derived ledger state only.
- **UX.** Creating something that cannot be refused for contention should not
  turn into "accepted, wait for a verdict".

Rule of thumb that came out of it: **contested state → event first, Flink
decides; master data with global invariants → Postgres first, published by
the outbox.**

### Transactional outbox + Debezium

```mermaid
flowchart LR
    API["OpenBankAPI request"] -- "one transaction" --> PG[("Postgres<br/>customer / account rows<br/>+ outbox_events row")]
    PG -- "WAL (logical replication slot)" --> DBZ["Debezium<br/>(kafka-connect)"]
    DBZ -- "outbox event router" --> K1["customer-lifecycle"]
    DBZ --> K2["account-lifecycle"]
    DBZ --> K3["card-account-lifecycle"]
```

- **`outbox_events` table** (migration `5d1c0b7e9a42`, reversible): `id`,
  `aggregate_type` (CHECK: `customer`, `account`, `card-account`),
  `aggregate_id`, `event_type`, `payload` (JSONB), `created_at`.
- **Same transaction as the data.** Every HTTP request shares one
  `AsyncSession` that only commits in `get_db_session`; repositories only
  flush. `IOutboxRepository.append` writes through that same session, so the
  row and its event commit together or not at all.
- **Every master-data write emits an event**: customer created / updated /
  deactivated; account opened / updated / closed; card account issued / limit
  changed / status changed; card renewed / status changed. The seed emits them
  too.
- **Debezium** (`quay.io/debezium/connect:3.7`, connector in
  `debezium/outbox-connector.json`) reads the committed inserts from the WAL
  through the `openbank_outbox` slot (`pgoutput`) and a publication filtered to
  `outbox_events`. Its outbox event router sends each row to
  `<aggregate_type>-lifecycle`, keyed by `aggregate_id`, with the event id and
  type as headers.

| Topic | Key | Why that key |
|-------|-----|--------------|
| `customer-lifecycle` | `customer_id` | per-customer order |
| `account-lifecycle` | `account_number` | same key as `account-events`, so the two can be co-partitioned |
| `card-account-lifecycle` | `card_account_id` | same key as `card-events`; card events ride the card account's stream |

**Payload**: the aggregate's state after the change (event-carried state
transfer) plus `event_id`, `type` and `occurred_at`. It never carries a full
card number (last four digits only), an identification number, a date of
birth or a gender: Kafka retains and replicates data beyond this database.

### Guarantees and failure modes

- **Atomic with the data.** A rolled-back write never produces an event.
- **At-least-once.** After a restart Debezium resumes from its stored WAL
  position and may republish; consumers deduplicate on `event_id`.
- **Debezium down does not lose events.** The replication slot keeps the WAL
  until Debezium reads it. Verified: a write made while `kafka-connect` was
  stopped was published exactly once after it restarted. The cost: a
  long-stopped connector grows the Postgres volume.
- **A quiet outbox does not hold the WAL.** The workers write far more than the
  outbox does, and Debezium only confirms what it receives, so a heartbeat writes
  a message to the WAL every 10 seconds to keep the slot moving. Why the usual
  setting is not enough: [debezium-heartbeat.md](debezium-heartbeat.md).
- `wal_level=logical` was already set on the Postgres service for this.

---

## 2. The sign-up

### One atomic endpoint

`POST /onboarding/me` opens, in **one transaction**:

1. the caller's **customer**, when their Auth0 identity is new (from the KYC
   fields; adults only),
2. one **account per currency**: USD, EUR and GBP,
3. a **credit card account and card** with the server's standard limit
   (`STANDARD_CREDIT_LIMIT`, default `1000.00`), paid from the USD account,

and the five lifecycle events (`customer_created`, three `account_opened`,
`card_account_issued`) in the outbox. If any step fails, nothing remains:
pinned by a real-Postgres test that fails the card step and finds no customer,
account or event afterwards.

- A customer who already has an account gets `409` and nothing is written.
- An already-linked identity is onboarded and any KYC body is ignored; a new
  identity must send KYC (`422` otherwise, including under 18).
- The client cannot choose the limit or the currencies (`extra="ignore"` drops
  them). A real bank would score the applicant at this point; this is the
  demo's flat policy.
- `AccountService` gained `ensure_customer_for_identity` and
  `open_first_accounts`; `POST /accounts/me` keeps using them and behaves as
  before.

### The flow in the app

```mermaid
sequenceDiagram
    participant U as User
    participant A0 as Auth0
    participant FE as Frontend
    participant API as OpenBankAPI
    U->>A0: Create account (email + password)
    A0-->>FE: back to /, signed in
    FE->>API: GET /accounts
    API-->>FE: 404 (no customer linked yet)
    FE->>U: sign-up dialog opens on its own
    U->>FE: KYC + Accept
    FE->>API: POST /onboarding/me
    API-->>FE: 201 (customer, 3 accounts, card)
    FE->>API: GET /accounts, /customers/me, /card-accounts
```

- The dialog reuses the admin customer form and its validation (the backend's
  rules: names up to 100 characters, adults only), so a value the backend
  would reject is explained field by field before any request.
- It names what the user gets (three accounts and a credit card) and **never
  shows the credit limit**.
- An admin can also onboard a customer step by step from the **Onboarding**
  tab (#34); each step is its own request and a failed one is retried alone.

---

## 3. Security improvements the sign-up forced

The first real sign-up failed: a brand-new user got
`missing permissions ['read:admin'], had ['openid', 'profile', 'email']` on the
home page. Since `ae7b780` the customer screens required **admin**
permissions; it only worked because the existing users were admins. Fixing it
properly meant reviewing who can call every endpoint, which surfaced several
holes.

### 3.1 Access by ownership instead of admin permissions (#36)

Customer endpoints now require a **signed-in caller who owns the data**;
admin endpoints keep `read:admin` / `write:admin`.

| Endpoint | Before | After |
|----------|--------|-------|
| `GET /accounts`, `GET /accounts/{n}/transactions` | `read:admin` | the caller's own accounts |
| `POST /transfer` | `write:admin`, **source account never checked** | linked customer; the source must be theirs (404 unknown, 403 someone else's) and active, and the destination must exist and be active (404 / 409), checked by `TransferService.authorize_transfer` before anything is published |
| Recipient lookup in the transfer form | two admin endpoints exposing the full account and customer | `GET /accounts/{n}/recipient`: account number, currency and holder name only, for linked customers |
| `GET /card-accounts?customer_id=`, `GET /card-accounts/{id}` | **no authentication** | the owner, or `read:admin` (admin panel) |
| `POST /card-accounts/{id}/payments` | **no authentication** | only the card account's owner |
| `GET /cards`, `POST /cards/{n}/purchases` (purchase simulator) | **no authentication** | `read:admin` / `write:admin` |
| Payment and purchase status | **no authentication** | signed-in caller (owner only since #37); the frontend now sends the token |

A fresh sign-up now gets **404** on `GET /accounts` (the "no customer yet"
signal that opens the sign-up dialog) instead of 403.

### 3.2 Request status and websockets (#37)

After #36 the status of a transfer, card payment or purchase was still
readable by anyone holding its `request_id`, and the status **websockets
needed no authentication at all** (browsers cannot send an `Authorization`
header on a websocket, and CORS does not apply to websockets). Three layers
close it:

1. **Owner in Redis.** When a request is accepted, the caller's Auth0 `sub` is
   stored as `request-owner:{domain}:{request_id}` with the status TTL,
   **before** the request is published: if Redis is down nothing is sent, so a
   retry cannot duplicate a transfer or payment. Status reads serve only the
   owner or a `read:admin` caller; anyone else, and an unknown id, get the
   same `404`, so ids cannot be probed.
2. **One-time websocket ticket.** The client trades its bearer token for a
   ticket at `POST /ws-tickets` (`secrets.token_urlsafe(32)`, valid 30
   seconds, bound to one domain and request) and opens `/ws/...?ticket=`. The
   ticket is redeemed once (`SET ... NX` on a used-marker, safe across API
   replicas); missing, reused or mismatched tickets close the handshake with
   1008. The long-lived JWT never travels in a URL; the ticket may, because it
   is single-use and short-lived.
3. **Origin check.** The handshake rejects an `Origin` outside
   `CORS_ALLOW_ORIGINS` (cross-site websocket hijacking).

Why a ticket and not the alternatives: a token in the query string leaks a
long-lived JWT into proxy and server logs; a token in the first message keeps
unauthenticated sockets open for a while; a token in `Sec-WebSocket-Protocol`
abuses protocol negotiation and is logged by some proxies.

### 3.3 Transfers to accounts that do not exist (#38)

Flink credits whatever account key a transfer names. A transfer to a number no
account owns debited the source and parked the money in a ledger nobody could
reach. The API now refuses it before publishing: the destination must exist
(404) and be active (409), and so must the caller's source. Postgres is the
source of truth for which accounts exist; a Flink-side compensation fed by
`account-lifecycle` remains possible as defense in depth.

---

## 4. How it was verified

- **Tests**: every rule above has tests through the public HTTP interface,
  with test-first RED/GREEN (outbox, lifecycle events per write path, sign-up,
  customer access, status access, tickets, websockets, frontend validation and
  watchers). Each of the five branches was exported and run on its own; the
  only failures are the ones already on `develop`.
- **Real Postgres**: outbox atomicity, migration downgrade/upgrade, sign-up
  all-or-nothing (mutation-checked).
- **Live stack**: committed write published, rolled-back write never
  published, write during a Debezium outage delivered once; a brand-new Auth0
  user signed up in the browser and loaded the home page without admin
  permissions; a transfer's verdict arrived over a ticketed websocket, and a
  reused ticket was refused.
- **Independent verifiers** on #33, #35, #36 and #37: no blockers; their
  advisories that pointed at real defects were fixed (recipient lookup
  limited to customers; owner recorded before publishing; empty `sub`
  refused).

---

## 5. Known limits and follow-ups

- **Only card charges are consumed so far.** card-service (Flink) reads
  `late_fee_charged` and `interest_charged` from `card-account-lifecycle`. The
  other events are published for future consumers (notifications, search,
  analytics), which must deduplicate on `event_id`.
- **The outbox table is never pruned**; rows stay as an audit trail.
- **A long-stopped `kafka-connect` grows the WAL** kept by its slot.
- **Single Kafka broker** (replication factor 1): `acks=all` means one copy.
- **The Kafka Connect REST API on :8083 exposes the dev database password**
  (`GET /connectors/.../config`); use a config provider before any non-dev
  use.
- **The standard credit limit is not risk-based**; a real bank would score
  the applicant.
- **The recipient lookup has no rate limit.**
- **Admins who are not customers can no longer transfer or pay cards**; no
  admin screen does.
- **The seed's opening balance is still a Postgres-then-Kafka dual write**
  (pre-existing; the seed is demo-only).
