# Changelog: resource-engine

Notable changes to this package, newest first. Versions follow
[semantic versioning](https://semver.org) with the project's
[stability rules](https://github.com/EloiSans/python-resource-engine/blob/main/docs/stability.md).

## Unreleased

- Jobs at times of day: `runner.add(..., at="07:00")` or `cron="5 * * * *"`, in the runner's or the job's `timezone`, once per slot however many workers run, with `catch_up=` for slots missed during a deploy. Times stay on the wall clock across daylight-saving changes. `run_once(names)` runs only some jobs, and `JobInfo` carries the schedule and the next run ([jobs](https://eloisans.github.io/python-resource-engine/jobs.html#clock-times-and-cron))
- `Access(owner_field=...)`: records that belong to their creator. The engine sets the field to the caller's id on create, and writing it needs an explicit `<resource>:write:<field>` grant. Policies limit a role to its own records with `{"eq": [{"attr": "resource.<field>"}, {"attr": "subject.id"}]}`; the catalogue (`/authz/catalog`) gives each resource's `owner` field and that condition for an editor's "only their own records" switch ([permissions](https://eloisans.github.io/python-resource-engine/permissions.html#own-records))

## 0.1.2 (2026-12-06)

- Query-engine stores (Trino, Athena, BigQuery) keep the same rows as the in-memory store when a value is missing: `ne`, `nin` and `not` no longer drop the records without a value, a list for `in` may hold `None`, and rows without a value sort last (first when descending) on every engine. Found by the new property-based tests (Hypothesis)
- `Dialect(nulls_order=False)` for engines without `NULLS FIRST/LAST`, and `Compiler.negated`, `missing` and `same` to override how a dialect writes a negation, a missing value and two equal columns

## 0.1.1 (2026-12-05)

Documentation only: no change to the code's behaviour.

- The README describes the framework, with an example that runs, and links to the [documentation site](https://eloisans.github.io/python-resource-engine/)
- The Documentation link points to the documentation site
- Docstrings fixed so the API reference renders them (`Action`, `AuthzConfig`, `EventPublishing`)

## 0.1.0 (2026-12-05)

First release.

- Core: `Resource`, registry, hooks, `ResourceManager`, documents, messaging, ports, in-memory adapters
- The public API is defined ([stability](https://github.com/EloiSans/python-resource-engine/blob/main/docs/stability.md#public-api)): every public module has an `__all__`, and `resource_engine.integration` gathers what the packages built on the engine need from its internals
- `ResourceManager.run_action(resource, entity_id, action, data)` takes the record id before the action, like `transition` (`None` for a collection action); `rate_limiter`, `cache` and `generator` are typed, and so are `Resource.view`, `api_versions`, `deprecation` and `printouts`
- Search and filter operators on lists: `Listing(searchable=[...])` and `ListQuery(search=...)`, `field[gte]`-style filters, the `icontains` condition operator
