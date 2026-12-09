# Benchmarks

What Resource Engine costs over writing the same thing by hand. Each scenario
runs the same work twice against the same database: once written directly
(FastAPI and SQLAlchemy, or a plain handler) and once through the engine.

The point is to know the overhead, not to beat a bare implementation. The
engine's version also validates input, checks permissions, runs hooks, keeps
the audit trail and the outbox, and serves the same rules over REST, GraphQL
and MCP; the direct version does none of that.

## Running

```bash
uv run python benchmarks/run.py                     # a SQLite file
uv run python benchmarks/run.py --database postgresql+psycopg://user:pass@host/db
uv run python benchmarks/run.py --iterations 2000 --only get list
uv run python benchmarks/run.py --only related --related-records 10000 --memberships 100000
```

The `related` scenario fills its own tables first: 100,000 records and
1,000,000 membership rows by default (`--related-records`, `--memberships`).

Each variant runs 50 warm-up iterations, then the timed ones one after
another, in one process. HTTP goes through the ASGI app in process (no
network). The numbers depend on the machine: compare variants within one run,
not runs across machines. The benchmarks are not part of CI.

| Scenario | Direct | Through the engine |
|---|---|---|
| get (HTTP) | a FastAPI route reading one row with SQLAlchemy | `GET /orders/{id}` from `mount_resources` |
| list (HTTP) | a page of 50 and a count | `GET /orders?limit=50` |
| create | one insert in a transaction | `manager.create` |
| transition | read the row and change its status | `manager.transition` (state machine) |
| permissions | the manager without an authorizer | `PolicyAuthorizer` with a row condition |
| related | the manager without an authorizer | `PolicyAuthorizer` with a `related` condition: 100k records, 1M membership rows indexed `(record_id, user_id)`, the caller a member of one record in ten |
| relations | 50 orders, then a `get` per customer | `expand=["customer"]`, batched in one query |
| consumer | the handler called directly | `MessageProcessor` with the inbox: the handler's write and the inbox mark in one transaction (exactly-once effects) |

## Results

### PostgreSQL 17 (local container)

Python 3.12.16, Linux x86_64, postgresql, 1000 iterations per variant, 2000 orders, 2026-12-03.

| Scenario | Variant | p50 ms | p95 ms | p99 ms | ops/s | vs. the first (p50) |
|---|---|---|---|---|---|---|
| get (HTTP) | FastAPI + SQLAlchemy | 2.38 | 3.13 | 3.81 | 410 |  |
| get (HTTP) | Resource Engine | 2.94 | 3.52 | 4.48 | 334 | 1.2× (+0.56 ms) |
| list (HTTP, 50 per page) | FastAPI + SQLAlchemy | 4.17 | 5.95 | 7.01 | 228 |  |
| list (HTTP, 50 per page) | Resource Engine | 5.13 | 7.16 | 8.47 | 184 | 1.2× (+0.96 ms) |
| create | SQLAlchemy | 2.42 | 3.68 | 4.00 | 393 |  |
| create | ResourceManager | 3.24 | 4.89 | 5.43 | 297 | 1.3× (+0.83 ms) |
| transition (read + change) | SQLAlchemy | 2.94 | 4.42 | 5.09 | 328 |  |
| transition (read + change) | ResourceManager | 3.69 | 5.00 | 5.98 | 262 | 1.3× (+0.75 ms) |
| permissions (get) | no authorizer | 1.64 | 2.11 | 2.42 | 593 |  |
| permissions (get) | PolicyAuthorizer | 2.04 | 3.11 | 3.65 | 454 | 1.2× (+0.40 ms) |
| permissions (list 50) | no authorizer | 3.54 | 5.38 | 6.19 | 266 |  |
| permissions (list 50) | PolicyAuthorizer | 5.46 | 7.86 | 9.32 | 173 | 1.5× (+1.92 ms) |
| relations (50 orders + customer) | a get per order | 89.38 | 127.52 | 140.48 | 11 |  |
| relations (50 orders + customer) | expand (batched) | 6.25 | 9.03 | 10.04 | 149 | 0.1× (−83.13 ms) |
| consumer (one write) | bare handler | 3.35 | 4.46 | 7.33 | 289 |  |
| consumer (one write) | MessageProcessor + inbox | 6.09 | 8.47 | 10.29 | 156 | 1.8× (+2.74 ms) |

#### Access through related records (PostgreSQL 17)

Python 3.12.16, Linux x86_64, postgresql, 1000 iterations per variant, 100,000 records, 1,000,000 memberships, 2026-12-09.

| Scenario | Variant | p50 ms | p95 ms | p99 ms | ops/s | vs. the first (p50) |
|---|---|---|---|---|---|---|
| related (get) | no authorizer | 1.72 | 2.58 | 3.03 | 548 |  |
| related (get) | PolicyAuthorizer + related | 4.39 | 5.97 | 6.68 | 220 | 2.6× (+2.68 ms) |
| related (list 50) | no authorizer | 7.58 | 9.02 | 13.05 | 129 |  |
| related (list 50) | PolicyAuthorizer + related | 55.94 | 72.54 | 82.23 | 17 | 7.4× (+48.36 ms) |

### SQLite (a file)

Python 3.12.16, Linux x86_64, sqlite, 1000 iterations per variant, 2000 orders, 2026-12-03.

| Scenario | Variant | p50 ms | p95 ms | p99 ms | ops/s | vs. the first (p50) |
|---|---|---|---|---|---|---|
| get (HTTP) | FastAPI + SQLAlchemy | 1.61 | 2.57 | 2.84 | 561 |  |
| get (HTTP) | Resource Engine | 2.07 | 2.77 | 3.31 | 465 | 1.3× (+0.45 ms) |
| list (HTTP, 50 per page) | FastAPI + SQLAlchemy | 2.70 | 4.31 | 4.88 | 339 |  |
| list (HTTP, 50 per page) | Resource Engine | 3.62 | 5.54 | 6.64 | 253 | 1.3× (+0.91 ms) |
| create | SQLAlchemy | 1.05 | 1.65 | 2.20 | 879 |  |
| create | ResourceManager | 1.58 | 1.98 | 2.58 | 618 | 1.5× (+0.52 ms) |
| transition (read + change) | SQLAlchemy | 1.46 | 2.46 | 3.10 | 601 |  |
| transition (read + change) | ResourceManager | 1.96 | 2.58 | 3.52 | 491 | 1.3× (+0.50 ms) |
| permissions (get) | no authorizer | 1.03 | 1.56 | 1.79 | 917 |  |
| permissions (get) | PolicyAuthorizer | 1.22 | 2.16 | 2.34 | 746 | 1.2× (+0.19 ms) |
| permissions (list 50) | no authorizer | 2.23 | 3.52 | 3.93 | 414 |  |
| permissions (list 50) | PolicyAuthorizer | 3.43 | 5.07 | 5.77 | 276 | 1.5× (+1.19 ms) |
| relations (50 orders + customer) | a get per order | 56.54 | 89.41 | 100.54 | 16 |  |
| relations (50 orders + customer) | expand (batched) | 4.21 | 6.50 | 7.69 | 219 | 0.1× (−52.33 ms) |
| consumer (one write) | bare handler | 1.71 | 2.29 | 2.73 | 566 |  |
| consumer (one write) | MessageProcessor + inbox | 3.98 | 6.29 | 7.27 | 229 | 2.3× (+2.26 ms) |

#### Access through related records (SQLite)

Python 3.12.16, Linux x86_64, sqlite, 1000 iterations per variant, 100,000 records, 1,000,000 memberships, 2026-12-09.

| Scenario | Variant | p50 ms | p95 ms | p99 ms | ops/s | vs. the first (p50) |
|---|---|---|---|---|---|---|
| related (get) | no authorizer | 1.19 | 1.60 | 1.88 | 819 |  |
| related (get) | PolicyAuthorizer + related | 3.29 | 4.62 | 5.20 | 288 | 2.8× (+2.09 ms) |
| related (list 50) | no authorizer | 2.79 | 4.06 | 4.81 | 338 |  |
| related (list 50) | PolicyAuthorizer + related | 48.41 | 64.51 | 75.87 | 20 | 17.3× (+45.62 ms) |

## Reading them

- **The lifecycle costs about half a millisecond to one millisecond** per
  operation: 1.2–1.5× a hand-written route or transaction. That is
  validation, the permission gate, hooks, the read schema and the engine's
  bookkeeping.
- **Policies with a row condition** add about 0.2–0.4 ms to a read, and
  1–2 ms to a page of 50: every row is checked and filtered.
- **A `related` condition** adds about 2–3 ms to a read: the engine checks
  the record with one more query (`EXISTS` on the memberships). On a list,
  the page itself stays cheap (on PostgreSQL the 50 rows take about 0.3 ms,
  one index lookup each), but the total walks every record: about 45–50 ms
  with 100k records and 1M memberships. The `(record_id, user_id)` index
  serves the lookup per record; for the total, PostgreSQL scans the
  memberships for the caller instead. A second index starting with the
  `where` column, `(user_id, record_id)`, cut that count from 40 to 16 ms
  in a manual check. The engine creates no index.
- **Exactly-once consumers** cost about 2–3 ms per message: the inbox check
  and mark are two more statements in the transaction. A bare handler is
  faster, and runs twice on a redelivery.
- **Batching wins by an order of magnitude** on related records: `expand`
  reads 50 orders and their customers in two queries instead of 51.
- **When it matters:** an endpoint that must answer well under a millisecond,
  or a very high-volume consumer that is idempotent anyway, may be better
  written directly. See "when not to use it" in the
  [README](../README.md#when-to-use-it-and-when-not).
