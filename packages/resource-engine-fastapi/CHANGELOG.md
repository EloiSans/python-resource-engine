# Changelog: resource-engine-fastapi

Notable changes to this package, newest first. Versions follow
[semantic versioning](https://semver.org) with the project's
[stability rules](https://github.com/EloiSans/python-resource-engine/blob/main/docs/stability.md).

## Unreleased

## 0.1.4 (2026-12-09)

- Needs `resource-engine` 0.1.5 or later
- `POST /authz/explain` lists each `related` condition of the decision, with `found` on a record (whether a row matched, never the row), and the SQL the store applies with `"debug": true`
- `FileExtensionNotAllowed` (RE-E609) answers 415
## 0.1.3 (2026-12-07)

- Needs `resource-engine` 0.1.4 or later
- Dry runs: every write route takes `?dry_run=true` and answers with the real status and body plus the headers `Dry-Run: true` and `Dry-Run-Events` (the events the real call would publish, such as `EmailRequested`), without saving anything. `DryRunNotSupported` (RE-E013) is a 422. The explorer's write forms have a "Try without saving" button that works without "Allow changes" ([dry runs](https://eloisans.github.io/python-resource-engine/dry-runs.html))

## 0.1.2 (2026-12-06)

- Needs `resource-engine` 0.1.3 or later
- `TransitionLoop` (RE-E203) answers 409
- The explorer's Jobs tab shows `at=` and `cron=` schedules and the next run, in English, Catalan and Spanish

## 0.1.1 (2026-12-05)

Documentation only: no change to the code's behaviour.

- The README describes the adapter and the routes it serves, and links to the [documentation site](https://eloisans.github.io/python-resource-engine/)
- The Documentation link points to the documentation site

## 0.1.0 (2026-12-05)

First release.

- HTTP adapter: generated routes, document routes, bearer auth, error mapping, event push endpoint
- Lists take `q` (search) and `field[op]` filters (`amount[gte]=100`, `status[in]=a,b`), exports too
- `mount_email_events(app, parser, handler, *, token, path="/webhooks/email")`: `path` is a keyword with a default, like the other `mount_*` functions; `install_access_log` names its options; `mount_explorer` and `mount_docs` are typed
