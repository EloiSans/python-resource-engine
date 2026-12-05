# Changelog: resource-engine-fastapi

Notable changes to this package, newest first. Versions follow
[semantic versioning](https://semver.org) with the project's
[stability rules](https://github.com/EloiSans/python-resource-engine/blob/main/docs/stability.md).

## Unreleased

First release (0.1.0.dev0 is a development version, not on PyPI yet).

- HTTP adapter: generated routes, document routes, bearer auth, error mapping, event push endpoint
- Lists take `q` (search) and `field[op]` filters (`amount[gte]=100`, `status[in]=a,b`), exports too
- `mount_email_events(app, parser, handler, *, token, path="/webhooks/email")`: `path` is a keyword with a default, like the other `mount_*` functions; `install_access_log` names its options; `mount_explorer` and `mount_docs` are typed
