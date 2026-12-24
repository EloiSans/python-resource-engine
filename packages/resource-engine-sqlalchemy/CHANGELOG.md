# Changelog: resource-engine-sqlalchemy

Notable changes to this package, newest first. Versions follow
[semantic versioning](https://semver.org) with the project's
[stability rules](https://github.com/EloiSans/python-resource-engine/blob/main/docs/stability.md).

## Unreleased

## 0.2.2 (2026-12-24)

- A create or update that a unique constraint refuses raises `DuplicateRecord` (RE-E112) instead of the driver's `IntegrityError`, for SQLite, PostgreSQL and MySQL; other integrity errors are unchanged. Over HTTP it is a 409 (it was a 500). Found by the generated API contract tests
- Integers beyond 64 bits never reach the database as a 500: a filter on one matches no rows (as `get` already found no record), an `offset` past it gives an empty page, and a write the database refuses as out of range (SQLite's `OverflowError`, SQLSTATE 22003, MySQL 1264) is invalid input (`ValidationFailed`, RE-E101). A hook listing with such an id answered 500
- Needs `resource-engine` 0.1.10 or later

## 0.2.1 (2026-12-15)

- `get` with an integer id outside the 64-bit range finds no record instead of failing in the database (`OverflowError` on SQLite): `/invoices/9223372036854775808` answers 404, not 500
## 0.2.0 (2026-12-11)

- Needs `resource-engine` 0.1.6 or later
- **Breaking:** the API keys table needs the new columns before upgrading. Add them with a migration (the example's `api_key_controls` revision shows one); `resource-engine upgrade` lists this change
- `api_keys_table` has the columns of the new API key controls (`scopes`, `allowed_networks`, `rate_limit`, `previous_secret_hash`, `previous_valid_until`, `status_changed_at`): add them with a migration
## 0.1.5 (2026-12-09)

- Needs `resource-engine` 0.1.5 or later
- `related` conditions become a correlated `EXISTS (SELECT 1 FROM <table> AS r<n> ...)` with bound parameters, nested as deep as the condition; table and column names come only from mapped resources. `SqlAlchemyRepository.explain_condition()` returns the SQL for `/authz/explain` in debug mode. Checked by `RelatedContract` on SQLite and PostgreSQL, and by a property test against the in-memory store ([permissions](https://eloisans.github.io/python-resource-engine/permissions.html#access-through-related-records))
## 0.1.4 (2026-12-07)

- Needs `resource-engine` 0.1.4 or later
- `PostgresSearch`: full-text search on PostgreSQL for `Listing(full_text=True)`, with `to_tsvector` over the resource's own table (no separate index to keep up to date), `websearch_to_tsquery` for what the caller types, `ts_rank` for the order, and a text search configuration (`simple`, `english`, `catalan`…). `search_index(table, fields)` declares the GIN index it uses ([full-text search](https://eloisans.github.io/python-resource-engine/search.html))

## 0.1.3 (2026-12-06)

- The activity log keeps scheduled jobs' schedule and next run, and reads jobs registered by newer workers (unknown keys are left out)

## 0.1.2 (2026-12-06)

- Row conditions keep the same rows as the in-memory store when a value is missing: `ne`, `nin` and `not` (filters such as `status[ne]=paid`, and permission policies) no longer drop the records without a value, and a list for `in` may hold `None`. Lists sort rows without a value last (first when descending) on SQLite too, as on PostgreSQL. Found by the new property-based tests (Hypothesis)

## 0.1.1 (2026-12-05)

Documentation only: no change to the code's behaviour.

- The README describes the adapter, with an example that runs, and links to the [documentation site](https://eloisans.github.io/python-resource-engine/)
- The Documentation link points to the documentation site

## 0.1.0 (2026-12-05)

First release.

- Persistence adapter: repository, unit of work, outbox, inbox, documents, permission and audit tables, job leases, Alembic setup (`[alembic]`)
- Search (`icontains`) compiled to `ILIKE`, with `LIKE` wildcards escaped
- `authz_tables` takes its prefix without the trailing `_` (`resource_engine_authz`), like `activity_tables`; the table names don't change. Every `map_*` helper calls the ORM registry `mapper_registry`
