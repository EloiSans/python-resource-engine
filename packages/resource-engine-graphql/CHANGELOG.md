# Changelog: resource-engine-graphql

Notable changes to this package, newest first. Versions follow
[semantic versioning](https://semver.org) with the project's
[stability rules](https://github.com/EloiSans/python-resource-engine/blob/main/docs/stability.md).

## Unreleased

- Dry runs: Write mutations take `dryRun: Boolean`, and the response's `extensions.dryRun.events` lists the events each would publish ([dry runs](https://eloisans.github.io/python-resource-engine/dry-runs.html))

First release (0.1.0.dev0 is a development version, not on PyPI yet).

- GraphQL adapter: schema generated from the resources, batched relations, subscriptions, cost limits, persisted queries, `mount_graphql`
- Lists take `search`, and filters take operator fields (`amountGte`, `statusIn`)
