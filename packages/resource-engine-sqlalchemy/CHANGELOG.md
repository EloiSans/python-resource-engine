# Changelog: resource-engine-sqlalchemy

Notable changes to this package, newest first. Versions follow
[semantic versioning](https://semver.org) with the project's
[stability rules](https://github.com/EloiSans/python-resource-engine/blob/main/docs/stability.md).

## Unreleased

First release (0.1.0.dev0 is a development version, not on PyPI yet).

- Persistence adapter: repository, unit of work, outbox, inbox, documents, permission and audit tables, job leases, Alembic setup (`[alembic]`)
- Search (`icontains`) compiled to `ILIKE`, with `LIKE` wildcards escaped
- `authz_tables` takes its prefix without the trailing `_` (`resource_engine_authz`), like `activity_tables`; the table names don't change. Every `map_*` helper calls the ORM registry `mapper_registry`
